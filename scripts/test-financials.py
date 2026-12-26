"""Offline checks for FINANCIALS stdio calls, guides and container staging."""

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


class FinancialsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SKILLS / 'clinical-trial-landscape/scripts'))
        from mcp_client import McpClient

        cls.checkout = Path(
            os.getenv('FINANCIALS_MCP_SERVER_PATH') or ROOT.parent / 'financials-mcp'
        ).resolve()
        fixture = cls.checkout / 'fixtures/api.js'
        if not fixture.is_file():
            raise FileNotFoundError(f'Missing FINANCIALS fixture at {fixture}')
        cls.client = McpClient('financials', str(cls.checkout))
        with patch.dict(
            os.environ,
            {
                'NODE_OPTIONS': '--import=' + fixture.as_uri(),
                'FRED_API_KEY': 'fixture-only',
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
        self.assertEqual(self.tool['name'], 'financial-intelligence')
        schema = self.tool['inputSchema']
        self.assertFalse({'allOf', 'anyOf', 'oneOf'} & schema.keys())
        methods = schema['properties']['method']['enum']
        self.assertEqual(len(methods), 28)
        for guide in ['pharma-financial-analyst', 'pharma-deal-valuation']:
            text = (SKILLS / guide / 'SKILL.md').read_text()
            self.assertEqual(
                set(re.findall(r'mcp__financials__[\w-]+', text)),
                {'mcp__financials__financial-intelligence'},
            )
            section = text.split('### `mcp__financials__financial-intelligence`')[
                1
            ].split('\n#')[0]
            rows = re.findall(r'^\| `(\w+)`', section, re.MULTILINE)
            self.assertIn('stock_financials', rows)
            self.assertFalse(set(rows) - set(methods))

    def call(self, method, symbol=None):
        args = {} if symbol is None else {'symbol': symbol}
        return self.client.call('financial-intelligence', method=method, **args)

    def test_market(self):
        self.assertEqual(self.call('stock_summary', 'PFE')['dividendYieldPct'], 2)
        self.assertEqual(
            self.call('stock_earnings_history', 'PFE')['history'][0]['actual'], 0
        )
        self.assertEqual(
            len(self.call('stock_revenue_breakdown', 'LLY')['breakdowns']), 2
        )
        self.assertEqual(
            self.call('stock_news', 'PFE')['items'][0]['title'], 'Good results'
        )

    def test_analytics(self):
        result = self.call('stock_screener', '{"symbols":["NONE","ZERO"],"maxPE":0}')
        self.assertEqual([row['symbol'] for row in result['results']], ['ZERO'])
        self.assertAlmostEqual(
            self.call('stock_correlation', 'AAA,BBB')['correlationMatrix']['AAA'][
                'BBB'
            ],
            -1,
        )

    def test_fred(self):
        data = self.call('fred_series_data', 'UNRATE')
        self.assertEqual([v['value'] for v in data['observations']], [0, 3, None])
        self.assertEqual(
            self.call('fred_categories')['categories'][0]['parent_id'], '0'
        )
        self.assertIn('error', self.call('stock_profile', 'BROKEN'))
        failure = self.call('fred_series_data', 'FAIL')
        self.assertIn('429', failure['error'])
        self.assertNotIn('fixture-only', failure['error'])

    def test_earnings_report(self):
        with patch.object(
            sys, 'path', [str(SKILLS / 'company-us-earnings/scripts'), *sys.path]
        ):
            import financials_data
            from formatters import format_analyst_estimates_section

            valuation = financials_data.valuation(self.call('stock_summary', 'PFE'))
            self.assertEqual(valuation['shares_outstanding'], 123)
            self.assertEqual(valuation['dividend_yield'], 0.02)
            estimates = financials_data.estimates(self.call('stock_estimates', 'NVO'))
            self.assertEqual(estimates['consensus_eps'], 0)
            report = format_analyst_estimates_section(estimates, valuation)
            self.assertIn('DKK 0.00', report)
            self.assertIn('$110.00', report)
            peers = financials_data.peers(self.call('stock_peers', 'PFE'))
            self.assertEqual(peers['peer_tickers'], ['OTHER'])
            self.assertEqual(peers['valuation'][1]['pb_ratio'], 3)

    def test_swot(self):
        with patch.object(
            sys, 'path', [str(SKILLS / 'company-swot-analysis/scripts'), *sys.path]
        ):
            import financial_collector
            import market_collector

            funcs = {'financials_lookup': self.call}
            with patch.object(
                financial_collector, 'get_historical_exchange_rate', return_value=0.15
            ) as rate:
                data = financial_collector.get_financial_data_from_yahoo(
                    'Example', 'NVO', 'US', funcs
                )
                rate.assert_called_once_with('DKK', strict=True)
                self.assertEqual(data['revenue_current'], 150)
                self.assertEqual(data['revenue']['original_value'], 1000)
                self.assertFalse(
                    financial_collector.get_financial_data_from_yahoo(
                        'Example', 'BROKEN', 'US', funcs
                    )['success']
                )
            with patch.object(
                market_collector, '_find_ticker_for_market', return_value='PFE'
            ):
                self.assertEqual(
                    market_collector.get_market_performance('Example', funcs)[
                        'market_cap'
                    ],
                    2000000000,
                )
                self.assertEqual(
                    market_collector.get_peer_comparison('Example', funcs)['peers'][0][
                        'ticker'
                    ],
                    'OTHER',
                )

    def test_sales_forecasting(self):
        with patch.object(
            sys, 'path', [str(SKILLS / 'drug-sales-forecasting/scripts'), *sys.path]
        ):
            from comparable_drugs import get_manufacturer_segment_revenue_yahoo

            data = get_manufacturer_segment_revenue_yahoo(
                'LLY', mcp_funcs={'financials_lookup': self.call}
            )
            self.assertEqual(data['total_revenue'], 2e9)
            self.assertEqual(
                data['all_segments'], {'Product A': 1.5e9, 'Product B': 5e8}
            )
            self.assertEqual(data['source'], 'Stock Analysis')

    def test_forecast_rejects_foreign_currency_and_quarterly_totals(self):
        with patch.object(
            sys, 'path', [str(SKILLS / 'drug-sales-forecasting/scripts'), *sys.path]
        ):
            from comparable_drugs import get_manufacturer_segment_revenue_yahoo

            for symbol in ['NVO', 'QTR']:
                self.assertIsNone(
                    get_manufacturer_segment_revenue_yahoo(
                        symbol, mcp_funcs={'financials_lookup': self.call}
                    )
                )

    def test_truncated_filing(self):
        from http.client import IncompleteRead

        with patch.object(
            sys, 'path', [str(SKILLS / 'company-swot-analysis/scripts'), *sys.path]
        ):
            import financial_collector

            def filings(**kwargs):
                return {
                    'recentFilings': [
                        {
                            'form': '10-K',
                            'accessionNumber': '1',
                            'primaryDocument': 'example.htm',
                        }
                    ]
                }

            with patch('urllib.request.urlopen') as fetch, patch('time.sleep'):
                fetch.return_value.__enter__.return_value.read.side_effect = (
                    IncompleteRead(b'')
                )
                data = financial_collector.get_segment_revenue_from_xbrl(
                    '1', 'Example', {'sec_get_filing': filings}
                )
                fetch.assert_called_once()
                self.assertFalse(data['success'])

    def test_container_registration(self):
        runner = (ROOT / 'container/agent-runner/src/index.ts').read_text()
        mounts = (ROOT / 'src/container-runner.ts').read_text()
        self.assertIn('mcp__financials__*', runner)
        entry = '/tmp/financials-mcp-server/build/index.js'
        self.assertIn(f"fs.existsSync('{entry}')", runner)
        self.assertRegex(
            runner,
            rf"financials: \{{\s+command: 'node',\s+args: \['{re.escape(entry)}'\],\s+env: financialsEnv,",
        )
        self.assertRegex(
            mounts,
            r"envPath: FINANCIALS_MCP_SERVER_PATH,\s+containerName: 'financials-mcp-server'",
        )
        self.assertIn("'FRED_API_KEY'", mounts)
        for filename in ['Dockerfile', 'Dockerfile.mcp-bundled']:
            self.assertIn('beautifulsoup4', (ROOT / 'container' / filename).read_text())
            self.assertIn('sentiment@5', (ROOT / 'container' / filename).read_text())
        self.assertIn(' financials ', (ROOT / 'container/entrypoint.sh').read_text())

    def test_bundled_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            container = base / 'container'
            container.mkdir()
            script = container / 'build-mcp-bundled.sh'
            copyfile(ROOT / 'container' / script.name, script)
            runtime = base / 'inspect'
            runtime.write_text(
                '#!/bin/bash\nset -e\ncd "$PWD/container/mcp-servers-stage/financials-mcp-server"\n'
                'diff -r build "$FINANCIALS_MCP_SERVER_PATH/build"\n'
                'cmp package.json "$FINANCIALS_MCP_SERVER_PATH/package.json"\n'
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
                    'FINANCIALS_MCP_SERVER_PATH': str(self.checkout),
                    'STAGED': str(marker),
                },
                check=True,
                stdout=subprocess.DEVNULL,
            )
            self.assertTrue(marker.exists())


if __name__ == '__main__':
    unittest.main()
