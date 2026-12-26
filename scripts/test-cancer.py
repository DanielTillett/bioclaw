"""Exercise built Cancer & Dependencies servers with isolated offline transports."""

import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'container' / 'skills'
SERVERS = ('depmap', 'cbioportal')


def connect(name):
    from mcp_client import McpClient

    checkout = Path(
        os.getenv(name.upper() + '_MCP_SERVER_PATH')
        or ROOT.parent / (name + '-mcp-server')
    ).resolve()
    fixture = checkout / 'fixtures' / 'api.js'
    if not fixture.is_file():
        raise FileNotFoundError(f'Missing {name} test fixture at {fixture}')
    client = McpClient(name, str(checkout))
    with patch.dict(os.environ, {'NODE_OPTIONS': '--import=' + fixture.as_uri()}):
        client.connect()
    return client


class CancerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SKILLS / 'clinical-trial-landscape' / 'scripts'))
        cls.clients = {}
        cls.tools = {}
        cls.rules = {}
        for name in SERVERS:
            client = connect(name)
            cls.addClassCleanup(client.close)
            cls.clients[name] = client
            client.msg_id += 1
            client._send(
                {
                    'jsonrpc': '2.0',
                    'id': client.msg_id,
                    'method': 'tools/list',
                    'params': {},
                }
            )
            for tool in client._recv()['result']['tools']:
                key = f"mcp__{name}__{tool['name']}"
                cls.tools[key] = tool['inputSchema']
                cls.rules[key] = tool['_meta']['methodRules']

    def check_fields(self, name, method, keys):
        schema = self.tools[name]
        self.assertIn(method, schema['properties']['method']['enum'])
        rules = next(
            part['then']
            for part in self.rules[name]
            if part['if']['properties']['method']['const'] == method
        )
        self.assertFalse(keys - rules['properties'].keys(), keys)
        self.assertFalse(set(rules['required']) - keys, keys)
        if 'oneOf' in rules:
            self.assertEqual(
                sum(set(option['required']) <= keys for option in rules['oneOf']), 1
            )
        if 'anyOf' in rules:
            self.assertTrue(
                any(set(option['required']) <= keys for option in rules['anyOf'])
            )
            self.assertEqual('profileId' in keys, 'sampleListId' in keys)

    def test_tool_schemas(self):
        for name, schema in self.tools.items():
            self.assertFalse({'oneOf', 'allOf', 'anyOf'} & schema.keys())
            methods = {
                rule['if']['properties']['method']['const'] for rule in self.rules[name]
            }
            self.assertEqual(methods, set(schema['properties']['method']['enum']))

    def test_guide_examples(self):
        reference = r'mcp__(?:depmap|cbioportal)__\w+'
        calls = re.compile(r'(' + reference + r')\(((?:[^()"]|"(?:[^"\\]|\\.)*")*)\)')
        for guide in SKILLS.rglob('*.md'):
            text = guide.read_text()
            self.assertNotRegex(text, r'\b(?:depmap|cbioportal)_data\s*\(', str(guide))
            for name in re.findall(reference, text):
                self.assertIn(name, self.tools, str(guide))
            for name, body in calls.findall(text):
                with self.subTest(guide=guide.parent.name, call=body):
                    method = re.search(r'method\s*[:=]\s*"(\w+)"', body)
                    self.assertIsNotNone(method)
                    fields = dict(re.findall(r'(\w+)\s*[:=]\s*(\[|")', body))
                    self.check_fields(name, method[1], set(fields))
                    for key, token in fields.items():
                        prop = self.tools[name]['properties'][key]
                        self.assertEqual(prop['type'] == 'array', token == '[')

    def test_guide_tables(self):
        reference = re.compile(r'`(mcp__(?:depmap|cbioportal)__\w+)`')
        for guide in SKILLS.rglob('*.md'):
            section = group = None
            for number, line in enumerate(guide.read_text().splitlines(), 1):
                if line.startswith('#'):
                    match = reference.search(line)
                    section = match[1] if match else None
                if not line.startswith('|'):
                    group = None
                    continue
                cells = [cell.strip() for cell in line.strip('| ').split('|')]
                if cells[0]:
                    match = reference.fullmatch(cells[0])
                    group = match[1] if match else None
                name = group or section
                if not name or len(cells) < 2:
                    continue
                key = cells[1 if group else 0]
                if not re.fullmatch(r'`\w+`', key):
                    continue
                method = key.strip('`')
                with self.subTest(guide=guide.parent.name, line=number):
                    self.assertIn(
                        method, self.tools[name]['properties']['method']['enum']
                    )
                    if section and not group and len(cells) == 3:
                        self.check_fields(
                            name, method, set(re.findall(r'`(\w+)`', cells[-1]))
                        )

    def test_bioclaw_registration(self):
        runner = (ROOT / 'container/agent-runner/src/index.ts').read_text()
        host = (ROOT / 'src/container-runner.ts').read_text()
        for name in SERVERS:
            self.assertIn(f'mcp__{name}__*', runner)
            self.assertIn(f'/tmp/{name}-mcp-server/build/index.js', runner)
            self.assertIn(
                f"{name.upper()}_MCP_SERVER_PATH, containerName: '{name}-mcp-server'",
                ' '.join(host.split()),
            )

    def test_depmap_image_dependencies(self):
        for name in ('Dockerfile', 'Dockerfile.mcp-bundled'):
            image = (ROOT / 'container' / name).read_text()
            for package in ('csv-parse@7', 'csv-stringify@6'):
                self.assertIn(package, image, name)

    def test_depmap(self):
        data = self.clients['depmap'].call(
            'depmap_data', method='get_gene_dependency', gene='BIG'
        )
        self.assertEqual(data['summary']['total_cell_lines'], 602)
        self.assertEqual(data['summary']['mean_gene_effect'], 300.5)

    def test_cbioportal(self):
        data = self.clients['cbioportal'].call(
            'cbioportal_data',
            method='get_mutation_frequency',
            studyId='demo',
            genes=['TEST'],
        )
        self.assertEqual(data['totalSamples'], 4)
        self.assertEqual(data['frequencies'][0]['frequency'], 50)

    def test_verification_is_an_error(self):
        result = self.clients['depmap'].call(
            'depmap_data', method='get_gene_expression', gene='HTML'
        )
        self.assertIn('verification', result['error'])


if __name__ == '__main__':
    unittest.main()
