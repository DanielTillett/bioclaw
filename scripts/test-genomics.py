"""Exercise built Genomics & Variants servers with isolated offline transports."""

import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'container' / 'skills'
SERVERS = ('clinvar', 'cosmic', 'gwas', 'gnomad', 'ensembl', 'gtex', 'geo', 'jaspar')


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


class GenomicsTests(unittest.TestCase):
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
                        if 'enum' in props.get(key, {}):
                            self.assertIn(value, props[key]['enum'])

    def test_bioclaw_registration(self):
        runner = (ROOT / 'container/agent-runner/src/index.ts').read_text()
        host = (ROOT / 'src/container-runner.ts').read_text()
        for name in SERVERS:
            self.assertIn(f'mcp__{name}__*', runner)
            self.assertIn(f'/tmp/{name}-mcp-server/build/index.js', runner)
            self.assertIn(
                f"{name.upper()}_MCP_SERVER_PATH, containerName: '{name}-mcp-server'",
                host,
            )

    def test_clinvar(self):
        result = self.clients['clinvar'].call(method='get_variant_details', id='9')
        self.assertEqual(result['variation_name'], 'A & B')

    def test_cosmic(self):
        result = self.clients['cosmic'].call(
            method='get_mutation', mutation_id='COSM123'
        )
        self.assertEqual(result['mutation_id'], 'COSM123')

    def test_gwas(self):
        result = self.clients['gwas'].call(
            method='search_associations', query='example'
        )
        self.assertEqual(result['associations'][0]['associationId'], 42)

    def test_gnomad(self):
        result = self.clients['gnomad'].call(method='get_gene_info', gene='example')
        self.assertEqual(result['symbol'], 'example')

    def test_geo(self):
        result = self.clients['geo'].call(method='search_datasets', query='ok')
        self.assertEqual(result['ids'], ['10'])

    def test_ensembl(self):
        result = self.clients['ensembl'].call('search_genes', query='example', limit=1)
        self.assertEqual(result, [{'id': 'one'}])

    def test_gtex(self):
        result = self.clients['gtex'].call('search_genes', query='example')
        self.assertIn('No genes', result)

    def test_jaspar(self):
        result = self.clients['jaspar'].call(method='list_species', page=2, limit=1)
        self.assertTrue(result['has_more'])


if __name__ == '__main__':
    unittest.main()
