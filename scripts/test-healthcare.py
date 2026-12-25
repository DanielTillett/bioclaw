"""Exercise the four Healthcare servers and their BioClaw registrations offline."""

import contextlib
import io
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
SERVERS = {
    'medicare': ('medicare-mcp', 'medicare_info', 17),
    'medicaid': ('medicaid-mcp-server', 'medicaid_info', 10),
    'cdc': ('cdc-mcp', 'cdc_health_data', 18),
    'eu_filings': ('eu-filings-mcp-server', 'eu-filings', 21),
}


class HealthcareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SKILLS / 'clinical-trial-landscape/scripts'))
        from mcp_client import McpClient

        cls.clients = {}
        cls.checkouts = {}
        cls.tools = {}
        for name, (repo, _, _) in SERVERS.items():
            checkout = Path(
                os.getenv(name.upper() + '_MCP_SERVER_PATH') or ROOT.parent / repo
            ).resolve()
            fixture = checkout / 'fixtures/api.js'
            if not fixture.is_file():
                raise FileNotFoundError(f'Missing fixture at {fixture}')
            cls.checkouts[name] = checkout
            client = McpClient(name, str(checkout))
            cls.addClassCleanup(client.close)
            with patch.dict(
                os.environ, {'NODE_OPTIONS': '--import=' + fixture.as_uri()}
            ):
                client.connect()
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
            (cls.tools[name],) = client._recv()['result']['tools']

    def test_tools(self):
        for name, (_, expected, count) in SERVERS.items():
            with self.subTest(name=name):
                tool = self.tools[name]
                self.assertEqual(tool['name'], expected)
                self.assertEqual(
                    len(tool['inputSchema']['properties']['method']['enum']), count
                )
                self.assertIn(
                    'error', self.clients[name].call(expected, method='invalid')
                )

    def test_medicare(self):
        result = self.clients['medicare'].call(
            'medicare_info',
            method='get_asp_pricing',
            hcpcs_code_asp='90743',
            quarter='2026Q1',
        )
        self.assertEqual(result['payment_limit'], 75.145)

    def test_medicaid(self):
        result = self.clients['medicaid'].call(
            'medicaid_info', method='get_nadac_pricing', drug_name='aspirin'
        )
        self.assertEqual(result['data'][0]['nadac_per_unit'], 0.125)

    def test_cdc(self):
        result = self.clients['cdc'].call(
            'cdc_health_data', method='get_places_data', year='2024'
        )
        self.assertIn('fu4u-a9bh', result['data'][0]['url'])

    def test_eu_filings(self):
        result = self.clients['eu_filings'].call(
            'eu-filings',
            method='filter_filings',
            filings=[{'error_count': 0}, {}],
            max_errors=0,
        )
        self.assertEqual(result['filteredCount'], 1)

    def test_utilisation_caller(self):
        with patch.object(
            sys, 'path', [str(SKILLS / 'real-world-utilization/scripts'), *sys.path]
        ):
            from get_real_world_utilization_analysis import (
                get_real_world_utilization_analysis,
            )

        def utilisation(method, **params):
            self.assertEqual(method, 'get_drug_utilization')
            self.assertLessEqual(params['limit'], 1000)
            return {
                'meta': {'total_count': 2},
                'data': [
                    {
                        'ndc': '123',
                        'state': 'NY',
                        'total_amount_reimbursed': 20,
                        'number_of_prescriptions': 4,
                    },
                    {
                        'ndc': '456',
                        'state': 'NY',
                        'total_amount_reimbursed': None,
                        'number_of_prescriptions': None,
                    },
                ],
            }

        with contextlib.redirect_stdout(io.StringIO()):
            result = get_real_world_utilization_analysis(
                'example',
                include_prescriber_analysis=False,
                include_spending_trends=False,
                include_part_b_spending=False,
                include_geographic_breakdown=False,
                include_nadac_pricing=False,
                include_drug_interactions=False,
                include_fda_safety=False,
                include_switching_analysis=False,
                mcp_funcs={
                    'medicaid_info': utilisation,
                    'nlm_search_codes': lambda **kwargs: {
                        'results': [{'code': 'J9271'}]
                    },
                    'medicare_asp_pricing': lambda **kwargs: self.clients[
                        'medicare'
                    ].call(
                        'medicare_info',
                        method='get_asp_pricing',
                        quarter='2026Q1',
                        **kwargs,
                    ),
                },
            )
        self.assertTrue(result['medicaid_utilization']['partial'])
        self.assertEqual(result['medicaid_utilization']['total_spending'], 20)
        row = result['asp_pricing']['hcpcs_codes'][0]
        self.assertEqual(row['payment_limit'], 59.726)
        self.assertIsNone(row['asp_price'])

    def test_guides(self):
        referenced = set()
        for guide in SKILLS.glob('*/*.md'):
            text = guide.read_text()
            for key, tool in self.tools.items():
                refs = re.findall(r'mcp__' + key + r'__([\w-]+)', text)
                if not refs:
                    continue
                referenced.add(key)
                with self.subTest(guide=guide, key=key):
                    self.assertEqual(set(refs), {tool['name']})
                    schema = tool['inputSchema']['properties']
                    for args in re.findall(
                        'mcp__' + key + '__' + re.escape(tool['name']) + r'\(([^)]*)\)',
                        text,
                    ):
                        method = re.search(r'method:\s*"([^"]+)"', args)
                        self.assertIsNotNone(method)
                        self.assertIn(method[1], schema['method']['enum'])
                        for field, value in re.findall(r'(\w+):\s*"([^"]+)"', args):
                            self.assertIn(field, schema)
                            if 'enum' in schema[field]:
                                self.assertIn(value, schema[field]['enum'])
                    for table in re.findall(
                        r'^#{3,4} `mcp__' + key + r'__[^\n]*\n\n((?:\|.*\n)+)',
                        text,
                        re.MULTILINE,
                    ):
                        for method in re.findall(r'^\| `(\w+)`', table, re.MULTILINE):
                            self.assertIn(method, schema['method']['enum'])
        self.assertEqual(referenced, set(SERVERS))

    def test_container(self):
        runner = (ROOT / 'container/agent-runner/src/index.ts').read_text()
        mounts = (ROOT / 'src/container-runner.ts').read_text()
        entry = (ROOT / 'container/entrypoint.sh').read_text()
        for key in SERVERS:
            server = key.replace('_', '-')
            self.assertIn(f'mcp__{key}__*', runner)
            self.assertIn(f'/tmp/{server}-mcp-server/build/index.js', runner)
            self.assertIn(f"containerName: '{server}-mcp-server'", mounts)
            self.assertIn(f'{key.upper()}_MCP_SERVER_PATH', mounts)
            self.assertIn(' ' + server + ' ', entry)
        for name in ('Dockerfile', 'Dockerfile.mcp-bundled'):
            self.assertIn('csv-parse@7', (ROOT / 'container' / name).read_text())

    def test_staged_data(self):
        # Inspect the stage at the Docker boundary without running Docker.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            container = base / 'container'
            container.mkdir()
            script = container / 'build-mcp-bundled.sh'
            copyfile(ROOT / 'container' / script.name, script)
            checkout = base / 'medicare'
            (checkout / 'build').mkdir(parents=True)
            (checkout / 'package.json').write_text('{}')
            for rel in [
                'asp/2026Q1_ASP_Pricing.csv.gz',
                'formulary/plans.txt.gz',
                'formulary/formulary.txt.gz',
                'formulary/20260819_formulary.txt.gz',
                'formulary/unrelated.txt',
            ]:
                path = checkout / 'data' / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            runtime = base / 'inspect'
            runtime.write_text(
                '#!/bin/bash\nset -e\ncd "$PWD/container/mcp-servers-stage/medicare-mcp-server/data"\ntest -f asp/2026Q1_ASP_Pricing.csv.gz\ntest -f formulary/20260819_formulary.txt.gz\ntest -f formulary/plans.txt.gz\ntest ! -e formulary/unrelated.txt\n'
            )
            runtime.chmod(0o700)
            subprocess.run(
                ['bash', str(script)],
                cwd=base,
                env={
                    'PATH': os.environ['PATH'],
                    'CONTAINER_RUNTIME': str(runtime),
                    'MEDICARE_MCP_SERVER_PATH': str(checkout),
                },
                check=True,
                stdout=subprocess.DEVNULL,
            )


if __name__ == '__main__':
    unittest.main()
