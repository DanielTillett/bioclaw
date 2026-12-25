"""Offline checks for NCBI stdio calls, guides and container staging."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from shutil import copyfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'container/skills'


class NcbiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SKILLS / 'clinical-trial-landscape/scripts'))
        from mcp_client import McpClient

        cls.checkout = Path(
            os.getenv('NCBI_MCP_SERVER_PATH') or ROOT.parent / 'ncbi-mcp-server'
        ).resolve()
        fixture = cls.checkout / 'fixtures/api.js'
        if not fixture.is_file():
            raise FileNotFoundError(f'Missing NCBI fixture at {fixture}')
        cls.client = McpClient('ncbi', str(cls.checkout))
        with patch.dict(
            os.environ,
            {
                'NODE_OPTIONS': '--import=' + fixture.as_uri(),
                'NCBI_EMAIL': 'test@example.org',
            },
        ):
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

    def test_guides(self):
        self.assertEqual(self.tool['name'], 'ncbi_data')
        schema = self.tool['inputSchema']
        self.assertFalse({'allOf', 'oneOf', 'anyOf'} & schema.keys())
        methods = schema['properties']['method']['enum']
        self.assertEqual(len(methods), 7)
        guides = set()
        for path in SKILLS.glob('*/SKILL.md'):
            text = path.read_text()
            if 'mcp__ncbi__' not in text:
                continue
            guides.add(path.parent.name)
            self.assertEqual(
                set(re.findall(r'mcp__ncbi__\w+', text)), {'mcp__ncbi__ncbi_data'}
            )
            section = text.split('### `mcp__ncbi__ncbi_data`')[1].split('\n#')[0]
            self.assertIn('`gene_id`', section)
            self.assertIn('`omim`', section)
            rows = re.findall(r'^\| `(\w+)`', section, re.MULTILINE)
            self.assertIn('get_gene_links', rows)
            self.assertFalse(set(rows) - set(methods))
        self.assertTrue(
            {'drug-target-analyst', 'variant-interpretation', 'rare-disease-diagnosis'}
            <= guides
        )

    def test_searches(self):
        for db in ['gene', 'protein', 'nucleotide', 'omim']:
            page = self.client.call(
                'ncbi_data', method=f'search_{db}', query='example', limit=1
            )
            self.assertEqual(page['total'], 3)
            self.assertEqual(
                [(row['db'], row['uid']) for row in page['results']], [(db, '11')]
            )

    def test_lookups(self):
        gene = self.client.call('ncbi_data', method='get_gene', gene_id='11')
        self.assertEqual(gene['uid'], '11')
        links = self.client.call(
            'ncbi_data', method='get_gene_links', gene_id=gene['uid']
        )
        self.assertEqual(links['linksets'][0]['linksetdbs'][0]['dbto'], 'omim')
        protein = self.client.call(
            'ncbi_data', method='get_protein', protein_id='NP_000199.2'
        )
        self.assertEqual(protein['uid'], '119395736')

    def test_errors_are_distinct_from_no_matches(self):
        for term in ['broken', 'invalid', 'error']:
            self.assertIn(
                'error', self.client.call('ncbi_data', method='search_gene', query=term)
            )
        self.assertEqual(
            self.client.call('ncbi_data', method='search_gene', query='empty')[
                'results'
            ],
            [],
        )
        self.assertIn(
            'error', self.client.call('ncbi_data', method='get_gene', gene_id='99')
        )

    def test_container_registration(self):
        runner = (ROOT / 'container/agent-runner/src/index.ts').read_text()
        mounts = (ROOT / 'src/container-runner.ts').read_text()
        self.assertIn('mcp__ncbi__*', runner)
        entry = '/tmp/ncbi-mcp-server/build/index.js'
        self.assertIn(f"fs.existsSync('{entry}')", runner)
        self.assertRegex(
            runner,
            rf"ncbi: \{{\s+command: 'node',\s+args: \['{re.escape(entry)}'\],\s+env: ncbiEnv,",
        )
        self.assertIn(
            "envPath: NCBI_MCP_SERVER_PATH, containerName: 'ncbi-mcp-server'", mounts
        )
        self.assertIn(' ncbi ', (ROOT / 'container/entrypoint.sh').read_text())

    def test_bundled_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            container = base / 'container'
            container.mkdir()
            script = container / 'build-mcp-bundled.sh'
            copyfile(ROOT / 'container' / script.name, script)
            runtime = base / 'inspect'
            runtime.write_text(
                '#!/bin/bash\nset -e\ncd "$PWD/container/mcp-servers-stage/ncbi-mcp-server"\n'
                'cmp build/index.js "$NCBI_MCP_SERVER_PATH/build/index.js"\n'
                'cmp package.json "$NCBI_MCP_SERVER_PATH/package.json"\n'
                'touch "$STAGED"\n'
            )
            runtime.chmod(0o700)
            marker = base / 'checked'
            subprocess.run(
                ['bash', str(script)],
                cwd=base,
                env={
                    'PATH': os.environ['PATH'],
                    'CONTAINER_RUNTIME': str(runtime),
                    'NCBI_MCP_SERVER_PATH': str(self.checkout),
                    'STAGED': str(marker),
                },
                check=True,
                stdout=subprocess.DEVNULL,
            )
            self.assertTrue(marker.exists())


if __name__ == '__main__':
    unittest.main()
