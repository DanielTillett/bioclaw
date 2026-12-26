"""Offline checks for SEC stdio calls, guides and container staging."""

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


class SecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SKILLS / 'clinical-trial-landscape/scripts'))
        from mcp_client import McpClient

        cls.checkout = Path(
            os.getenv('SEC_MCP_SERVER_PATH') or ROOT.parent / 'sec-mcp'
        ).resolve()
        fixture = cls.checkout / 'fixtures/api.js'
        if not fixture.is_file():
            raise FileNotFoundError(f'Missing SEC fixture at {fixture}')
        cls.client = McpClient('sec', str(cls.checkout))
        with patch.dict(
            os.environ,
            {
                'NODE_OPTIONS': '--import=' + fixture.as_uri(),
                'SEC_USER_AGENT': 'fixture-only',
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

    def call(self, method, **args):
        return self.client.call('sec-edgar', method=method, **args)

    def test_guides(self):
        self.assertEqual(self.tool['name'], 'sec-edgar')
        for skill in ('pharma-deal-valuation', 'pharma-financial-analyst'):
            text = (SKILLS / skill / 'SKILL.md').read_text()
            self.assertEqual(
                set(re.findall(r'mcp__sec__[\w-]+', text)), {'mcp__sec__sec-edgar'}
            )
            section = text.split('### `mcp__sec__sec-edgar`')[1].split('###')[0]
            methods = re.findall(r'^\| `(\w+)`', section, re.MULTILINE)
            self.assertIn('get_company_submissions', methods)
            self.assertTrue(
                set(methods)
                <= set(self.tool['inputSchema']['properties']['method']['enum'])
            )

    def test_registration(self):
        runner = (ROOT / 'container/agent-runner/src/index.ts').read_text()
        self.assertIn("'mcp__sec__*'", runner)
        self.assertRegex(
            runner,
            r"sec: \{\s+command: 'node',\s+args: \['/tmp/sec-mcp-server/build/index.js'\],\s+env: secEnv,",
        )
        self.assertIn(
            "'SEC_USER_AGENT'", (ROOT / 'src/container-runner.ts').read_text()
        )
        self.assertIn(
            'sec', (ROOT / 'container/build-mcp-bundled.sh').read_text().split()
        )

    def test_submissions_and_filters(self):
        cik = self.call('get_company_cik', ticker='ABC')['cik']
        data = self.call('get_company_submissions', cik_or_ticker=cik)
        result = self.call(
            'filter_filings', filings=data['recentFilings'], form_type='10-K'
        )
        self.assertEqual(result['filteredCount'], 1)
        self.assertEqual(result['filings'][0]['reportDate'], '2024-12-31')
        self.assertIn(
            '403', self.call('get_company_submissions', cik_or_ticker='403')['error']
        )

    def test_swot(self):
        with patch.object(
            sys, 'path', [str(SKILLS / 'company-swot-analysis/scripts'), *sys.path]
        ):
            import financial_collector as collector

            with patch.object(
                collector, 'lookup_company_in_sec_tickers', return_value=None
            ):
                cik, ticker = collector._find_company_cik(
                    'Example Inc',
                    {
                        'sec_search_companies': lambda **kw: self.call(
                            'search_companies', **kw
                        )
                    },
                )
            self.assertEqual((cik, ticker), ('0000000123', 'ABC'))
            facts = self.call('get_company_facts', cik_or_ticker=cik)
            self.assertEqual(
                collector.extract_annual_values(facts['facts']['us-gaap']['Revenues']),
                {'2024': 135},
            )

    def test_forecasting(self):
        with patch.object(
            sys, 'path', [str(SKILLS / 'drug-sales-forecasting/scripts'), *sys.path]
        ):
            import comparable_drugs as drugs

            with patch.object(
                drugs, 'lookup_company_in_sec_tickers', return_value=None
            ):
                funcs = {
                    'sec_search_companies': lambda **kw: self.call(
                        'search_companies', **kw
                    )
                }
                self.assertEqual(
                    drugs.search_manufacturer_ticker('Example Inc', funcs), 'ABC'
                )

    def test_earnings(self):
        with patch.object(
            sys, 'path', [str(SKILLS / 'company-us-earnings/scripts'), *sys.path]
        ):
            from peer_mapping import get_company_sic

            result = get_company_sic(
                'ABC',
                {
                    'sec_get_filing': lambda **kw: self.call(
                        'get_company_submissions', **kw
                    )
                },
            )
            self.assertEqual(result['sic'], '2834')
            self.assertEqual(result['company_name'], 'Example Inc')

    def test_missing_ticker_closes_both_clients(self):
        with patch.object(
            sys, 'path', [str(SKILLS / 'company-us-earnings/scripts'), *sys.path]
        ):
            import get_company_us_earnings as earnings

            with patch.object(earnings, 'McpClient') as mock:
                mock.return_value.__enter__.return_value.call.return_value = {
                    'cik': None
                }
                self.assertIn('error', earnings.get_company_us_earnings('UNKNOWN'))
                self.assertEqual(mock.return_value.__exit__.call_count, 2)

    def test_company_identity(self):
        with patch.object(
            sys,
            'path',
            [
                str(SKILLS / 'company-swot-analysis/scripts'),
                str(SKILLS / 'drug-sales-forecasting/scripts'),
                *sys.path,
            ],
        ):
            import comparable_drugs
            import sec_lookup

            rows = {
                0: {'title': 'Example Group', 'ticker': 'EG', 'cik_str': 1},
                1: {
                    'title': 'Example Therapeutics, Inc.',
                    'ticker': 'ET',
                    'cik_str': 2,
                },
            }
            for module in (comparable_drugs, sec_lookup):
                with patch.object(module, 'get_sec_company_tickers', return_value=rows):
                    lookup = module.lookup_company_in_sec_tickers
                    self.assertEqual(lookup('ET'), ('0000000002', 'ET'))
                    self.assertEqual(
                        lookup('Example Therapeutics, Inc.'), ('0000000002', 'ET')
                    )
                    self.assertIsNone(lookup('Example Other'))
                    self.assertIsNone(lookup('amp'))

    def test_share_classes_and_fiscal_years(self):
        with patch.object(
            sys,
            'path',
            [
                str(SKILLS / 'company-swot-analysis/scripts'),
                str(SKILLS / 'drug-sales-forecasting/scripts'),
                *sys.path,
            ],
        ):
            import comparable_drugs as drugs
            import financial_collector as collector

            rows = [
                {'cik': '123', 'ticker': 'ABC', 'title': 'Example'},
                {'cik': '0000000123', 'ticker': 'ABC-B', 'title': 'Example'},
            ]
            funcs = {'sec_search_companies': lambda **kw: {'companies': rows}}
            with (
                patch.object(
                    collector, 'lookup_company_in_sec_tickers', return_value=None
                ),
                patch.object(drugs, 'lookup_company_in_sec_tickers', return_value=None),
            ):
                self.assertEqual(
                    collector._find_company_cik('Example', funcs), ('0000000123', 'ABC')
                )
                self.assertEqual(
                    drugs.search_manufacturer_ticker('Example', funcs), 'ABC'
                )
                rows[1]['cik'] = '456'
                self.assertEqual(
                    collector._find_company_cik('Example', funcs), (None, None)
                )
                self.assertIsNone(drugs.search_manufacturer_ticker('Example', funcs))
            annual = [
                {
                    'form': '10-K',
                    'filed': '2024-02-14',
                    'start': '2022-01-03',
                    'end': '2023-01-01',
                    'val': 50,
                },
                {
                    'form': '10-K',
                    'filed': '2024-02-14',
                    'start': '2023-01-02',
                    'end': '2023-12-31',
                    'val': 60,
                },
                {
                    'form': '10-K/A',
                    'filed': '2024-02-15',
                    'start': '2023-01-02',
                    'end': '2023-12-31',
                    'val': 65,
                },
            ]
            self.assertEqual(
                collector.extract_annual_values({'units': {'USD': annual}}),
                {'2022': 50, '2023': 65},
            )

    def test_bundled_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            container = base / 'container'
            container.mkdir()
            script = container / 'build-mcp-bundled.sh'
            copyfile(ROOT / 'container' / script.name, script)
            runtime = base / 'inspect'
            runtime.write_text(
                '#!/bin/bash\nset -e\ncd "$PWD/container/mcp-servers-stage/sec-mcp-server"\n'
                'diff -r build "$SEC_MCP_SERVER_PATH/build"\n'
                'cmp package.json "$SEC_MCP_SERVER_PATH/package.json"\n'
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
                    'SEC_MCP_SERVER_PATH': str(self.checkout),
                    'STAGED': str(marker),
                },
                check=True,
                stdout=subprocess.DEVNULL,
            )
            self.assertTrue(marker.exists())


if __name__ == '__main__':
    unittest.main()
