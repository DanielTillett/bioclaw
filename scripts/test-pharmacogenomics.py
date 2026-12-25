"""Offline tests for the CLINPGX stdio server and BioClaw guides."""

import ast
import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'container/skills'


class PharmacogenomicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SKILLS / 'clinical-trial-landscape/scripts'))
        from mcp_client import McpClient

        checkout = Path(
            os.getenv('CLINPGX_MCP_SERVER_PATH') or ROOT.parent / 'clinpgx-mcp-server'
        ).resolve()
        fixture = checkout / 'fixtures/api.js'
        if not fixture.is_file():
            raise FileNotFoundError(f'Missing CLINPGX fixture at {fixture}')
        cls.client = McpClient('clinpgx', str(checkout))
        with patch.dict(os.environ, {'NODE_OPTIONS': '--import=' + fixture.as_uri()}):
            cls.client.connect()
        cls.addClassCleanup(cls.client.close)
        cls.client.msg_id += 1
        cls.client._send(
            {
                'jsonrpc': '2.0',
                'id': cls.client.msg_id,
                'method': 'tools/list',
                'params': {},
            }
        )
        (cls.tool,) = cls.client._recv()['result']['tools']

    def test_tool(self):
        self.assertEqual(self.tool['name'], 'clinpgx_data')
        schema = self.tool['inputSchema']
        self.assertFalse({'allOf', 'oneOf', 'anyOf'} & schema.keys())
        self.assertEqual(len(schema['properties']['method']['enum']), 9)

    def test_guides(self):
        rules = {
            rule['if']['properties']['method']['const']: rule['then']
            for rule in self.tool['_meta']['methodRules']
        }
        covered = set()
        for guide in SKILLS.glob('*/SKILL.md'):
            text = guide.read_text()
            if 'mcp__clinpgx__' not in text:
                continue
            with self.subTest(guide=guide.parent.name):
                self.assertEqual(
                    set(re.findall(r'mcp__clinpgx__\w+', text)),
                    {'mcp__clinpgx__clinpgx_data'},
                )
                for body in re.findall(r'mcp__clinpgx__clinpgx_data\(([^)]*)\)', text):
                    call = ast.parse(f"tool({body})", mode="eval").body
                    self.assertFalse(call.args)
                    args = {
                        keyword.arg: ast.literal_eval(keyword.value)
                        for keyword in call.keywords
                    }
                    rule = rules[args["method"]]
                    self.assertFalse(args.keys() - rule["properties"].keys())
                    self.assertFalse(set(rule["required"]) - args.keys())
                    if "anyOf" in rule:
                        self.assertTrue(
                            any(
                                set(option["required"]) <= args.keys()
                                for option in rule["anyOf"]
                            )
                        )
                    if "rsid" in args:
                        self.assertRegex(args["rsid"], r"^rs[1-9]\d*$")
                section = (
                    text.split('### `mcp__clinpgx__clinpgx_data`', 1)[1]
                    .split('\n\n|', 1)[1]
                    .split('\n\n', 1)[0]
                )
                lines = section.splitlines()[2:]
                self.assertTrue(lines)
                for line in lines:
                    method, _, parameters = (
                        cell.strip() for cell in line.strip('|').split('|')
                    )
                    method = method.strip('`')
                    rule = rules[method]
                    covered.add(method)
                    self.assertEqual(
                        set(re.findall(r'`(\w+)`', parameters)),
                        set(rule['properties']) - {'method', 'limit', 'offset'},
                    )
                    self.assertEqual(
                        set(re.findall(r'`(\w+)` \(required\)', parameters)),
                        set(rule['required']) - {'method'},
                    )
        self.assertEqual(
            covered, set(self.tool['inputSchema']['properties']['method']['enum'])
        )

    def test_registration(self):
        container = ROOT / 'container'
        runner = (container / 'agent-runner/src/index.ts').read_text()
        self.assertIn('mcp__clinpgx__*', runner)
        self.assertIn('/tmp/clinpgx-mcp-server/build/index.js', runner)
        self.assertIn(
            "envPath: CLINPGX_MCP_SERVER_PATH, containerName: 'clinpgx-mcp-server'",
            ' '.join((ROOT / 'src/container-runner.ts').read_text().split()),
        )
        for path in ['entrypoint.sh', 'build-mcp-bundled.sh']:
            self.assertIn('clinpgx', (container / path).read_text().split())
        for path in ['Dockerfile', 'Dockerfile.mcp-bundled']:
            dependencies = (container / path).read_text().split()
            for package in [
                'axios@1',
                '@modelcontextprotocol/sdk@1',
            ]:
                self.assertIn(package, dependencies)

    def call(self, method, **kwargs):
        return self.client.call('clinpgx_data', method=method, **kwargs)

    def test_source_and_filters(self):
        result = self.call('get_guidelines', source='CPIC', gene='TEST', drug='example')
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['excluded_retired'], 1)
        self.assertEqual(result['results'][0]['source'], 'CPIC')
        self.assertIn('record_url', result['results'][0])

    def test_alleles(self):
        result = self.call('get_alleles', gene='TEST', limit=2)
        self.assertEqual(result['total'], 3)
        self.assertEqual(result['source'], 'CPIC')
        self.assertTrue(result['has_more'])
        self.assertEqual(result['alleles'][0]['activityvalue'], '0')

    def test_summary(self):
        result = self.call('get_clinical_annotations', rsid='rs123')
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['results'][0]['location'], 'rs123')

    def test_invalid_arguments(self):
        self.assertIn('error', self.call('search_variants', query='text'))
        self.assertIn('error', self.call('get_drug_labels'))

    def test_empty_and_unavailable(self):
        self.assertEqual(self.call('get_gene', gene='MISSING')['total'], 0)
        self.assertIn('error', self.call('get_gene', gene='ERROR'))


if __name__ == '__main__':
    unittest.main()
