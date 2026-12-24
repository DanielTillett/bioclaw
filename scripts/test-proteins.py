"""Exercise built Proteomics & Structure servers with isolated offline transports."""

import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'container' / 'skills'
SERVERS = ('uniprot', 'alphafold', 'pdb', 'stringdb', 'bindingdb')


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


class ProteinTests(unittest.TestCase):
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

    def test_guide_tables(self):
        headings = {
            "UniProt tools": "uniprot",
            "STRING tools": "stringdb",
            "AlphaFold tools": "alphafold",
            "PDB tools": "pdb",
            "BindingDB": "bindingdb",
            "`mcp__bindingdb__bindingdb_data`": "bindingdb",
        }
        for guide in SKILLS.rglob("*.md"):
            section = group = None
            for number, line in enumerate(guide.read_text().splitlines(), 1):
                if line.startswith("#"):
                    title = line.lstrip("# ").strip()
                    section = next(
                        (n for label, n in headings.items() if title.startswith(label)),
                        None,
                    )
                if not line.startswith("|"):
                    group = None
                    continue
                cells = [cell.strip() for cell in line.strip("| ").split("|")]
                if cells[0]:
                    group = headings.get(cells[0])
                server = group or section
                offset = 1 if group else 0
                if not server or len(cells) <= offset:
                    continue
                match = re.fullmatch(r"`([a-z]+_\w+)`", cells[offset])
                if not match:
                    continue
                with self.subTest(guide=guide.parent.name, line=number):
                    tool = match[1]
                    if server == "bindingdb":
                        schema = self.tools["mcp__bindingdb__bindingdb_data"]
                        self.assertIn(tool, schema["properties"]["method"]["enum"])
                    else:
                        key = f"mcp__{server}__{tool}"
                        self.assertTrue(key in self.tools, key)
                        schema = self.tools[key]
                    if len(cells) > offset + 2:
                        args = set(re.findall(r"`(\w+)`", cells[offset + 2]))
                        self.assertFalse(args - schema["properties"].keys(), args)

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

    def test_uniprot(self):
        result = self.clients['uniprot'].call('get_protein_info', accession='EXAMPLE')
        self.assertEqual(result['primaryAccession'], 'EXAMPLE')

    def test_alphafold(self):
        result = self.clients['alphafold'].call(
            'get_prediction_metadata', uniprotId='EXAMPLE'
        )
        self.assertEqual(result['globalMetricValue'], 0)

    def test_pdb(self):
        result = self.clients['pdb'].call('get_structure_quality', pdb_id='1ABC')
        self.assertEqual(result['resolution'], 1.5)
        self.assertIsNone(result['r_free'])

    def test_stringdb(self):
        result = self.clients['stringdb'].call(
            'get_functional_enrichment', protein_ids=['a', 'b']
        )
        self.assertEqual(result['significant_terms'], 1)

    def test_bindingdb(self):
        result = self.clients['bindingdb'].call(
            method='get_ki_by_target', uniprot_id='example'
        )
        self.assertEqual(result['affinities'][0]['affinity'], '>1')


if __name__ == '__main__':
    unittest.main()
