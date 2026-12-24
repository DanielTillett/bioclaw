"""Check built Literature servers and their BioClaw callers without network access."""

import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'container' / 'skills'
SERVERS = {
    'pubmed': ('pubmed-mcp', 'pubmed_articles'),
    'biorxiv': ('biorxiv-mcp', 'biorxiv_info'),
    'nlm': ('nlm-codes-mcp', 'nlm_ct_codes'),
    'openalex': ('openalex-mcp-server', 'openalex_data'),
}


def server(name):
    from mcp_client import McpClient

    directory, _ = SERVERS[name]
    path = Path(os.getenv(name.upper() + '_MCP_SERVER_PATH') or ROOT.parent / directory).resolve()
    fixture = path / 'fixtures' / 'api.js'
    if not fixture.is_file():
        raise FileNotFoundError(f'Expected the {directory} checkout at {path}')
    client = McpClient(name, str(path))
    with patch.dict(os.environ, {'NODE_OPTIONS': '--import=' + fixture.as_uri()}):
        client.connect()
    return client


class LiteratureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for skill in ('clinical-trial-landscape', 'drug-safety-intelligence',
                      'indication-drug-pipeline-breakdown'):
            sys.path.append(str(SKILLS / skill / 'scripts'))
        cls.clients = {}
        for name in SERVERS:
            client = server(name)
            cls.addClassCleanup(client.close)
            cls.clients[name] = client

    def test_guides_use_advertised_tools_and_methods(self):
        schemas = {}
        for name, client in self.clients.items():
            client.msg_id += 1
            client._send({'jsonrpc': '2.0', 'id': client.msg_id, 'method': 'tools/list', 'params': {}})
            tool, = client._recv()['result']['tools']
            self.assertEqual(tool['name'], SERVERS[name][1])
            schemas[name] = tool['inputSchema']['properties']

        tool_ref = r'mcp__(pubmed|biorxiv|nlm|openalex)__(\w+)'
        call = tool_ref + r'(\.\w+)?\(((?:[^()"]|"(?:[^"\\]|\\.)*")*)\)'
        for guide in SKILLS.rglob('*.md'):
            contents = guide.read_text()
            for name, tool in re.findall(tool_ref, contents):
                self.assertEqual(tool, SERVERS[name][1], str(guide))
            for name, _, suffix, body in re.findall(call, contents):
                self.assertFalse(suffix, str(guide))
                method = re.search(r'\bmethod:\s*"([\w-]+)"', body)
                self.assertIsNotNone(method, str(guide))
                self.assertIn(method[1], schemas[name]['method']['enum'], str(guide))
                for key in re.findall(r'(?:^|[,{])\s*(\w+)\s*:', body):
                    self.assertIn(key, list(schemas[name]), f'{guide}: {key}')

            section = None
            for line in contents.splitlines():
                if line.startswith('#'):
                    section = re.search(tool_ref, line)
                if not section or not line.startswith('| `'):
                    continue
                schema = schemas[section[1]]
                method = line.split('`')[1]
                self.assertIn(method, schema['method']['enum'], str(guide))
                if line.count('|') == 4:
                    for key in re.findall(r'`(\w+)`', line.split('|')[-2]):
                        self.assertIn(key, list(schema), f'{guide}: {key}')

    def test_pubmed_metadata_and_failure(self):
        client = self.clients['pubmed']
        rows = client.call(method='search_keywords', keywords='example', num_results=2)
        self.assertEqual([r['pmid'] for r in rows], ['2', '1'])
        with self.assertRaisesRegex(RuntimeError, 'offline'):
            client.call(method='search_keywords', keywords='offline')

    def test_preprints_and_citations(self):
        details = self.clients['biorxiv'].call(method='get_preprint_details', doi='10.1101/123')
        self.assertEqual(details['version_count'], 1)
        response = self.clients['openalex'].call(method='search_works', query='example', max_results=5)
        self.assertEqual(response['meta']['per_page'], 5)
        self.assertEqual(response['results'][0]['abstract'], 'start end')

    def test_nlm_terms_and_display(self):
        from indication_utils import resolve_indication_synonyms

        rows = self.clients['nlm'].call(method='conditions', terms='example', offset=2, maxList=3)
        self.assertEqual(rows[0]['display'], 'Example')
        lookup = Mock(return_value=[{'display': 'MSUD'}])
        self.assertEqual(resolve_indication_synonyms('MS', {'nlm_search_codes': lookup}), ['MS'])
        lookup.assert_called_once_with(method='conditions', terms='MS', maxList=5)

    def test_endpoint_search_uses_keywords(self):
        from get_clinical_trial_landscape import _build_endpoints

        search = Mock(return_value=[{'title': 'Example', 'publication_date': '2025', 'pmid': '2'}])
        result = _build_endpoints({}, None, search, 'example', 'drug', Mock())
        self.assertIn('keywords', search.call_args.kwargs)
        self.assertEqual(result['pubmed_endpoint_trends'][0]['pmid'], '2')

    def test_synthesis_checks_both_servers(self):
        from literature_synthesizer import synthesize_literature

        def search(**args):
            return {'preprints': [{'title': args['server']}]}

        result = synthesize_literature(lambda **args: [], search, drug_names=['example'])
        self.assertEqual({row['source'] for row in result['preprints']}, {'medRxiv', 'bioRxiv'})


if __name__ == '__main__':
    unittest.main()
