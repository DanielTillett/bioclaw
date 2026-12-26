"""Offline regression tests using synthetic utilisation data."""

import contextlib
import inspect
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import get_real_world_utilization_analysis as module

analyse = module.get_real_world_utilization_analysis
FLAGS = [name for name in inspect.signature(analyse).parameters if name.startswith('include_')]


def prescribers(**params):
    if params.get('include_demographics'):
        return {}
    return {
        'returned_count': 1,
        'prescribers': [{
            'npi': '42', 'state': 'NY', 'prescriber_type': 'Example',
            'total_drug_cost': 123, 'total_claims': 4, 'total_beneficiaries': 2,
        }],
    }


def annual(spending, year='2023', claims=10, beneficiaries=5):
    return {'drugs': [{
        'manufacturer': 'Overall',
        'spending_by_year': {year: {
            'total_spending': spending,
            'total_claims': claims,
            'total_beneficiaries': beneficiaries,
        }},
    }]}


def medicaid(quarters=(1, 2, 3, 4), amount=5, year=2023):
    rows = [{
        'state': 'NY', 'ndc': '1', 'year': year, 'quarter': quarter,
        'utilization_type': 'FFSU', 'total_amount_reimbursed': amount,
        'number_of_prescriptions': 1,
    } for quarter in quarters]
    return {'meta': {'total_count': len(rows)}, 'data': rows}


def respond(value):
    if isinstance(value, Exception):
        raise value
    return value


def run(part_d=None, part_b=None, medicaid_page=None, include=(), drug='example'):
    """Analyse injected responses; an omitted source is disabled."""
    flags = dict.fromkeys(FLAGS, False)
    flags.update(
        include_spending_trends=part_d is not None,
        include_part_b_spending=part_b is not None,
        include_medicaid=medicaid_page is not None,
    )
    flags.update(dict.fromkeys(include, True))
    sources = {'part_d': part_d, 'part_b': part_b}
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        result = analyse(drug, mcp_funcs={
            'medicare_prescribers': prescribers,
            'medicare_spending': lambda **kw: respond(sources[kw['spending_type']]),
            'medicaid_info': lambda **kw: respond(medicaid_page),
        }, **flags)
    return result, output.getvalue()


class AnnualSpendingTests(unittest.TestCase):
    def test_sample_never_becomes_the_annual_total(self):
        cases = {
            'disabled': (None, 'disabled'),
            'error response': ({'error': 'unavailable'}, 'unavailable'),
            'empty response': (RuntimeError('offline'), 'unavailable'),
            'malformed response': ({'drugs': [None]}, 'unavailable'),
            'no matching drug': ({'drugs': []}, 'no_records'),
            'missing amount': (annual(None), 'unavailable'),
        }
        for name, (response, status) in cases.items():
            with self.subTest(name):
                result, output = run(
                    part_d=response,
                    include=['include_prescriber_analysis', 'include_geographic_breakdown'],
                )
                summary = result['summary']
                for key in (
                    'total_medicare_part_d_spending_raw', 'total_medicare_spending_raw',
                    'combined_spending_raw', 'medicare_claims', 'medicare_beneficiaries',
                    'medicare_part_d_year',
                ):
                    self.assertIsNone(summary[key], key)
                trend = result['spending_trends']['medicare_part_d']
                self.assertEqual(trend['status'], status)
                self.assertIsNone(trend['total_spending'])
                self.assertIsNone(trend['avg_cost_per_claim'])
                sample = result['prescriber_analysis']['sample']
                self.assertEqual(sample['total_drug_cost'], 123)
                self.assertEqual(sample['total_claims'], 4)
                self.assertNotIn('$123', summary['spending_note'])
                self.assertNotIn('$0', summary['spending_note'])
                self.assertNotIn('Part D (retail pharmacy): $', output)

    def test_booleans_are_not_spending_amounts(self):
        for amount in (True, False):
            result, _ = run(part_d=annual(amount), part_b=annual(0))
            self.assertIsNone(result['summary']['total_medicare_part_d_spending_raw'])
            self.assertIsNone(result['summary']['total_medicare_spending_raw'])

    def test_reported_zero_is_a_value(self):
        result, _ = run(part_d=annual(0, claims=0, beneficiaries=0), part_b=annual(0))
        summary = result['summary']
        self.assertEqual(result['spending_trends']['medicare_part_d']['status'], 'available')
        self.assertEqual(summary['total_medicare_part_d_spending_raw'], 0)
        self.assertEqual(summary['total_medicare_part_d_spending'], '$0')
        self.assertEqual(summary['medicare_claims'], 0)
        self.assertEqual(summary['total_medicare_spending_raw'], 0)

    def test_matching_annual_data_is_combined(self):
        result, _ = run(annual(100), annual(50), medicaid())
        summary = result['summary']
        self.assertEqual(summary['total_medicare_spending_raw'], 150)
        self.assertEqual(summary['total_medicaid_spending_raw'], 20)
        self.assertEqual(summary['combined_spending_raw'], 170)
        self.assertEqual(summary['combined_spending'], '$170')
        self.assertEqual(result['data_sources']['medicaid_year'], 2023)
        self.assertRegex(result['visualization'], r'Total Government Spend.*\$170')

    def test_missing_part_b_withholds_the_medicare_total(self):
        for name, response in {
            'disabled': None, 'failed': {'error': 'offline'}, 'not listed': {'drugs': []},
        }.items():
            with self.subTest(name):
                result, output = run(annual(100), response, medicaid())
                summary = result['summary']
                self.assertEqual(summary['total_medicare_part_d_spending_raw'], 100)
                self.assertIsNone(summary['total_medicare_part_b_spending_raw'])
                self.assertIsNone(summary['total_medicare_spending_raw'])
                self.assertIsNone(summary['combined_spending_raw'])
                self.assertIn('Part B', summary['combined_spending_withheld_reason'])
                self.assertRegex(result['visualization'], r'Total Government Spend.*Withheld')
                self.assertRegex(output, r'Total Government Spending: Withheld')

    def test_different_years_are_not_combined(self):
        result, _ = run(annual(100, '2023'), annual(50, '2022'))
        self.assertIsNone(result['summary']['total_medicare_spending_raw'])
        self.assertIn('year', result['summary']['total_medicare_spending_withheld_reason'])

    def test_unsupported_medicaid_periods_are_not_combined(self):
        pages = {
            'part year': medicaid(quarters=(1, 2)),
            'other year': medicaid(year=2024),
            'missing amount': medicaid(amount=None),
            'offline': RuntimeError('offline'),
            'empty': {'meta': {'total_count': 0}, 'data': []},
        }
        for name, page in pages.items():
            with self.subTest(name):
                summary = run(annual(100), annual(50), page)[0]['summary']
                self.assertEqual(summary['total_medicare_spending_raw'], 150)
                self.assertIsNone(summary['combined_spending_raw'])
                self.assertIn('Medicaid', summary['combined_spending_withheld_reason'])

    def test_unavailable_medicaid_is_not_zero(self):
        result, output = run(medicaid_page={'error': 'offline'})
        self.assertIsNone(result['summary']['total_medicaid_spending_raw'])
        self.assertIsNone(result['medicaid_utilization']['total_prescriptions'])
        self.assertTrue(result['medicaid_utilization']['partial'])
        self.assertNotIn('Medicaid Spending: $0', output)
        self.assertRegex(result['visualization'], r'Medicaid:\s+Unavailable')

    def test_part_year_medicaid_is_labelled(self):
        self.assertIn('Medicaid (2023, part year):', run(medicaid_page=medicaid((1, 2)))[0]['visualization'])
        self.assertIn('Medicaid (2023):', run(medicaid_page=medicaid())[0]['visualization'])

    def test_partial_medicaid_is_labelled(self):
        page = medicaid()
        page['data'][0]['total_amount_reimbursed'] = None
        result, _ = run(medicaid_page=page)
        self.assertEqual(result['summary']['total_medicaid_spending_raw'], 15)
        self.assertIn('partial', result['summary']['total_medicaid_spending'])

    def test_missing_annual_counts_stay_missing(self):
        summary = run(annual(100, claims='', beneficiaries=None))[0]['summary']
        self.assertEqual(summary['total_medicare_part_d_spending_raw'], 100)
        self.assertIsNone(summary['medicare_claims'])
        self.assertIsNone(summary['medicare_beneficiaries'])

    def test_growth_uses_the_previous_year(self):
        response = annual(100, '2022')
        response['drugs'][0]['spending_by_year'].update(
            annual(50, '2023')['drugs'][0]['spending_by_year']
        )
        result, output = run(part_d=response)
        self.assertEqual(result['spending_trends']['medicare_part_d']['by_year'][1]['yoy_spending_growth'], -50)
        self.assertIn('(-50% YoY)', output)

    def test_sample_displays_are_labelled(self):
        result, output = run(
            part_d=annual(1000),
            include=['include_prescriber_analysis', 'include_geographic_breakdown'],
        )
        report = result['visualization']
        self.assertIn('PRESCRIBER ANALYSIS (Medicare Part D sample)', report)
        self.assertIn('GEOGRAPHIC HOTSPOTS (Top States in Prescriber Sample)', report)
        self.assertNotIn('Total Prescribers', report + output)
        self.assertNotIn('Total Spending from Prescribers', output)
        self.assertIn('sample', result['geographic_analysis']['scope'])
        self.assertIn('sampled claims', result['summary']['top_prescribing_specialty'])

    def test_unsearched_brands_are_disclosed(self):
        with patch.object(module, 'get_brand_names', return_value=['BrandA', 'BrandB']):
            result, _ = run(part_d=annual(100))
        trend = result['spending_trends']['medicare_part_d']
        self.assertEqual(trend['matched_name'], 'BrandA')
        self.assertTrue(any('BrandB' in caveat for caveat in result['data_caveats']))


class FakeClient:
    instances = []
    failing = ()
    broken_close = ()

    def __init__(self, name):
        self.server_name, self.closed, self.connected = name, False, False
        self.instances.append(self)

    def connect(self):
        if self.server_name in self.failing:
            raise FileNotFoundError(self.server_name)
        self.connected = True

    def close(self):
        self.closed = True
        if self.server_name in self.broken_close:
            raise BrokenPipeError(self.server_name)

    def call(self, tool, **params):
        assert not self.closed, f'{self.server_name} called after close'
        return {'error': 'synthetic'}


class ClientLifetimeTests(unittest.TestCase):
    def analyse(self, failing=(), broken_close=(), **kwargs):
        self.client = type('Client', (FakeClient,), {
            'instances': [], 'failing': failing, 'broken_close': broken_close,
        })
        flags = {**dict.fromkeys(FLAGS, False), 'include_spending_trends': True}
        with patch.object(module, 'McpClient', self.client), contextlib.redirect_stdout(io.StringIO()):
            return analyse('example', **flags, **kwargs)

    def assert_closed(self):
        self.assertTrue(self.client.instances)
        self.assertTrue(all(c.closed for c in self.client.instances if c.connected))

    def test_closes_after_success(self):
        self.assertIn('summary', self.analyse())
        self.assert_closed()

    def test_closes_after_partial_startup(self):
        self.assertIn('summary', self.analyse(failing=('medicaid', 'fda')))
        self.assert_closed()

    def test_runs_when_no_server_starts(self):
        result = self.analyse(failing=('medicare', 'medicaid', 'pubmed', 'nlm', 'drugbank', 'fda'))
        self.assertEqual(result['spending_trends']['medicare_part_d']['status'], 'unavailable')

    def test_closes_after_an_exception(self):
        with patch.object(module, 'build_full_visualization', side_effect=RuntimeError('synthetic')):
            with self.assertRaisesRegex(RuntimeError, 'synthetic'):
                self.analyse()
        self.assert_closed()

    def test_failed_close_keeps_the_report(self):
        self.assertIn('summary', self.analyse(broken_close=('fda', 'medicare')))
        self.assert_closed()

    def test_injected_functions_stay_with_the_caller(self):
        caller = FakeClient('medicare')
        self.analyse(mcp_funcs={'medicare_spending': lambda **kw: caller.call('medicare_info', **kw)})
        self.assertEqual(self.client.instances, [])
        self.assertFalse(caller.closed)


if __name__ == '__main__':
    unittest.main()
