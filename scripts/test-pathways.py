"""Exercise built Pathways & Ontology servers with isolated offline transports."""

import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'container' / 'skills'
SERVERS = ('reactome', 'kegg', 'geneontology', 'hpo', 'monarch')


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


class PathwayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SKILLS / 'clinical-trial-landscape' / 'scripts'))
        cls.clients = {}
        cls.tools = {}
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
                cls.tools[f"mcp__{name}__{tool['name']}"] = tool['inputSchema']

    def test_guide_examples(self):
        reference = r'mcp__(?:' + '|'.join(SERVERS) + r')__\w+'
        call = re.compile(r'(' + reference + r')\(((?:[^()"]|"(?:[^"\\]|\\.)*")*)\)')
        for guide in SKILLS.rglob('*.md'):
            contents = guide.read_text()
            for name in re.findall(reference, contents):
                self.assertIn(name, list(self.tools), str(guide))
            for name, body in call.findall(contents):
                with self.subTest(guide=guide.parent.name, tool=name):
                    schema = self.tools[name]
                    props = schema['properties']
                    keys = set(re.findall(r'(?:^|[,{])\s*(\w+)\s*[:=]', body))
                    self.assertFalse(keys - props.keys(), keys - props.keys())
                    missing = set(schema.get('required', [])) - keys
                    self.assertFalse(missing, missing)
                    for key, value in re.findall(r'(\w+)\s*[:=]\s*"([^"]+)"', body):
                        if 'pattern' in props.get(key, {}):
                            self.assertRegex(value, props[key]['pattern'])
                        if 'enum' in props.get(key, {}):
                            self.assertIn(value, props[key]['enum'])

    def test_guide_tables(self):
        heading = re.compile(r'### `mcp__(' + '|'.join(SERVERS) + r')__\w+`')
        for guide in SKILLS.rglob('*.md'):
            server = None
            for number, line in enumerate(guide.read_text().splitlines(), 1):
                if line.startswith('#'):
                    match = heading.match(line)
                    server = match[1] if match else None
                if not server or not line.startswith('| `'):
                    continue
                cells = [cell.strip() for cell in line.strip('| ').split('|')]
                tool = cells[0].strip('`')
                if tool.startswith('mcp__') or len(cells) < 2:
                    continue
                with self.subTest(guide=guide.parent.name, line=number):
                    if server == 'monarch':
                        schema = self.tools['mcp__monarch__monarch_data']
                        self.assertIn(tool, schema['properties']['method']['enum'])
                    else:
                        schema = self.tools[f'mcp__{server}__{tool}']
                    keys = set(re.findall(r'`(\w+)`', cells[-1]))
                    self.assertFalse(keys - schema['properties'].keys(), keys)
                    if len(cells) >= 3:
                        missing = set(schema.get('required', [])) - keys - {'method'}
                        self.assertFalse(missing, missing)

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

    def test_reactome(self):
        data = self.clients['reactome'].call('get_pathway_hierarchy', id='R-HSA-1')
        self.assertEqual(data['ancestors'][0]['id'], 'R-HSA-2')

    def test_kegg(self):
        data = self.clients['kegg'].call('get_pathway_genes', pathway_id='hsa00010')
        self.assertEqual(data['gene_count'], 2)

    def test_geneontology(self):
        data = self.clients['geneontology'].call('get_go_term', id='0008150')
        self.assertEqual(data['namespace'], 'biological_process')

    def test_hpo(self):
        data = self.clients['hpo'].call(
            'search_hpo_terms', query='example', max=2, offset=1
        )
        self.assertIn('Showing results 2-3 of 4', data)

    def test_monarch(self):
        data = self.clients['monarch'].call(
            'monarch_data', method='search', query='example'
        )
        self.assertEqual(data['items'][0]['id'], 'HP:0000001')


if __name__ == '__main__':
    unittest.main()
