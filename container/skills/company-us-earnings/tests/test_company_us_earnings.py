"""Offline filing provenance and client lifetime tests using synthetic XBRL."""

import contextlib
import http.client
import io
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import get_company_us_earnings as module

AXIS = 'us-gaap:StatementBusinessSegmentsAxis'
GEO_AXIS = 'us-gaap:StatementGeographicalAxis'
REVENUE = 'Revenues'
QUARTERS = {
    'q1': ('2024-01-01', '2024-03-31', '2024-05-01'),
    'q2': ('2024-04-01', '2024-06-30', '2024-08-01'),
    'q3': ('2024-07-01', '2024-09-30', '2024-11-01'),
}


def xbrl(start, end, facts):
    contexts, values = [], []
    for index, (concept, axis, member, value) in enumerate(facts):
        segment = (
            f'<segment><d:explicitMember dimension="{axis}">x:{member}Member</d:explicitMember></segment>'
            if axis else ''
        )
        contexts.append(
            f'<context id="c{index}"><entity>{segment}</entity><period>'
            f'<startDate>{start}</startDate><endDate>{end}</endDate></period></context>'
        )
        values.append(f'<g:{concept} contextRef="c{index}">{value}</g:{concept}>')
    return (
        '<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:d="http://xbrl.org/2006/xbrldi"'
        f' xmlns:g="http://fasb.org/us-gaap/2024">{"".join(contexts + values)}</xbrl>'
    ).encode()


def quarter(name):
    start, end, _ = QUARTERS[name]
    return xbrl(start, end, [
        (REVENUE, None, None, 300), (REVENUE, AXIS, 'Alpha', 200), (REVENUE, AXIS, 'Beta', 100),
    ])


def injected():
    def offline(**params):
        raise RuntimeError('synthetic outage')

    return {
        'sec_get_cik': lambda **kw: {'cik': '0000000001'},
        'sec_get_filing': lambda **kw: {
            'name': 'Example', 'fiscalYearEnd': '1231',
            'recentFilings': [{
                'form': '10-Q', 'accessionNumber': f'0-0-{name}', 'filingDate': filed,
                'primaryDocument': f'{name}.htm', 'reportDate': end,
            } for name, (_, end, filed) in reversed(QUARTERS.items())],
        },
        'financials_lookup': offline,
    }


class FilingTests(unittest.TestCase):
    def analyse(self, **replacements):
        def urlopen(request, *args, **kwargs):
            name = request.full_url.rsplit('/', 1)[1].removesuffix('_htm.xml')
            document = replacements.get(name, quarter(name))
            if isinstance(document, Exception):
                raise document
            return io.BytesIO(document)

        self.output = io.StringIO()
        with (
            patch.object(module.urllib.request, 'urlopen', urlopen),
            patch.object(module.time, 'sleep'),
            patch.object(module, 'get_peers_from_disfold', return_value={}),
            contextlib.redirect_stdout(self.output),
        ):
            return module.get_company_us_earnings('EXMP', mcp_funcs=injected())

    def periods(self, result):
        return [row['period'] for row in result['consolidated_quarters']]

    def test_missing_quarter_does_not_inflate_the_next_quarter(self):
        cumulative = {'2024-03-31': 100, '2024-09-30': 360, '2024-12-31': 480}
        self.assertEqual(
            module.convert_cumulative_to_quarterly(cumulative),
            {'2024-03-31': 100, '2024-12-31': 120},
        )
        cumulative['2024-06-30'] = 210
        self.assertEqual(
            module.convert_cumulative_to_quarterly(cumulative),
            {'2024-03-31': 100, '2024-06-30': 110, '2024-09-30': 150, '2024-12-31': 120},
        )

    def test_complete_run_reports_no_gaps(self):
        result = self.analyse()
        self.assertEqual(result['skipped_filings'], [])
        self.assertEqual((result['filings_attempted'], result['filings_processed']), (3, 3))
        self.assertEqual(result['quarters_displayed'], 3)
        self.assertNotIn('SKIPPED FILINGS', self.output.getvalue())

    def test_failed_filing_is_reported_among_valid_neighbours(self):
        cases = {
            'http_error': (urllib.error.HTTPError('https://example.invalid', 404, 'Not Found', {}, None), 'download'),
            'network_error': (urllib.error.URLError('offline'), 'download'),
            'truncated': (http.client.IncompleteRead(b''), 'download'),
            'timeout': (TimeoutError('timed out'), 'download'),
            'invalid_xml': (b'<xbrl>', 'parse'),
            'no_facts': (b'<xbrl/>', 'extract'),
        }
        for name, (failure, stage) in cases.items():
            with self.subTest(name):
                result = self.analyse(q2=failure)
                (skipped,) = result['skipped_filings']
                expected = 'network_error' if name in ('truncated', 'timeout') else name
                self.assertEqual(skipped['reason'], expected)
                self.assertEqual(skipped['stage'], stage)
                self.assertEqual(skipped['accession'], '00q2')
                self.assertEqual(skipped['form'], '10-Q')
                self.assertEqual(skipped['filing_date'], '2024-08-01')
                self.assertEqual(skipped['report_date'], '2024-06-30')
                self.assertTrue(skipped['url'].endswith('/00q2/q2_htm.xml'))
                self.assertTrue(skipped['detail'])
                self.assertFalse(skipped['partially_included'])
                self.assertEqual(skipped['http_status'], 404 if name == 'http_error' else None)
                self.assertEqual((result['filings_attempted'], result['filings_processed']), (3, 2))
                self.assertEqual(self.periods(result), ['2024-09-30', '2024-03-31'])
                self.assertEqual(result['segment_revenue']['Alpha']['latest_revenue'], 200)
                self.assertRegex(self.output.getvalue(), r'SKIPPED FILINGS[\s\S]*2024-06-30')

    def test_extraction_failure_is_reported(self):
        original = module.extract_dimensional_revenue
        calls = []

        def fail_once(*args):
            calls.append(args)
            if len(calls) == 1:
                raise ValueError('synthetic extraction failure')
            return original(*args)

        with patch.object(module, 'extract_dimensional_revenue', fail_once):
            (skipped,) = self.analyse()['skipped_filings']
        self.assertEqual((skipped['stage'], skipped['reason']), ('extract', 'processing_error'))
        self.assertIn('synthetic extraction failure', skipped['detail'])

    def test_failure_while_combining_facts_discloses_partial_data(self):
        original = module.calculate_duration
        calls = []

        def fail_later(*args):
            calls.append(args)
            if len(calls) == 3:
                raise ValueError('synthetic aggregation failure')
            return original(*args)

        with patch.object(module, 'calculate_duration', fail_later):
            (skipped,) = self.analyse()['skipped_filings']
        self.assertEqual(skipped['stage'], 'aggregate')
        self.assertTrue(skipped['partially_included'])

    def test_all_failures_keep_reasons_with_the_error(self):
        failure = urllib.error.URLError('offline')
        result = self.analyse(q1=failure, q2=failure, q3=failure)
        self.assertEqual(result['error'], 'No financial data extracted')
        self.assertEqual(result['filings_attempted'], 3)
        self.assertEqual(len(result['skipped_filings']), 3)
        self.assertNotIn('Processed 3 filings', result['detail'])

    def test_geographic_operating_income_can_arrive_first(self):
        start, end, _ = QUARTERS['q3']
        document = xbrl(start, end, [('OperatingIncomeLoss', GEO_AXIS, 'Europe', 10)])
        self.assertEqual(self.analyse(q3=document)['skipped_filings'], [])


class ClientLifetimeTests(unittest.TestCase):
    def analyse(self, failing=(), broken_close=(), **kwargs):
        instances = self.instances = []

        class Client:
            def __init__(self, name):
                self.name, self.closed, self.connected = name, False, False
                instances.append(self)

            def __enter__(self):
                self.connect()
                return self

            def __exit__(self, *args):
                self.close()

            def connect(self):
                if self.name in failing:
                    raise FileNotFoundError(self.name)
                self.connected = True

            def close(self):
                self.closed = True
                if self.name in broken_close:
                    raise BrokenPipeError(self.name)

            def call(self, tool, **params):
                return {'error': 'synthetic'}

        with patch.object(module, 'McpClient', Client), contextlib.redirect_stdout(io.StringIO()):
            return module.get_company_us_earnings('EXMP', **kwargs)

    def test_closes_owned_clients(self):
        for name, options in {
            'success': {}, 'partial startup': {'failing': ('financials',)},
            'failed close': {'broken_close': ('financials',)},
        }.items():
            with self.subTest(name):
                self.assertIn('error', self.analyse(**options))
                self.assertTrue(all(c.closed for c in self.instances if c.connected))

    def test_injected_functions_stay_with_the_caller(self):
        self.analyse(mcp_funcs={'sec_get_cik': lambda **kw: {'error': 'synthetic'}})
        self.assertEqual(self.instances, [])


if __name__ == '__main__':
    unittest.main()
