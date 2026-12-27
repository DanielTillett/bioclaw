"""Regression checks for labels derived from separate data sources."""

import sys
import unittest
from pathlib import Path

skills = Path(__file__).resolve().parents[1] / 'container' / 'skills'
for name in ('indication-drug-pipeline-breakdown', 'target-landscape-analysis'):
    sys.path.insert(0, str(skills / name / 'scripts'))

from brand_lookup import get_brand_name_from_ema, verify_fda_approval
from mechanism_classifier import classify_mechanism


class ReportLabels(unittest.TestCase):
    def test_eu_only_record_stays_out_of_us_results(self):
        record = {
            'medicine_status': 'Authorised',
            'active_substance': 'example',
            'name_of_medicine': 'ExampleBrand',
        }
        tools = {
            'ema_search': lambda **kw: {'results': [record]},
            'fda_lookup': lambda **kw: {'success': True, 'data': {'results': []}},
        }
        self.assertEqual(get_brand_name_from_ema('example', tools), 'ExampleBrand')
        self.assertFalse(verify_fda_approval('example', tools))
        tools['fda_lookup'] = lambda **kw: {'success': True, 'data': {'results': [{'term': 'ExampleBrand'}]}}
        self.assertTrue(verify_fda_approval('example', tools))

    def test_dual_target_summary_preserves_the_mechanism(self):
        for kind in ('antagonist', 'agonist'):
            with self.subTest(kind=kind):
                record = {'targets': ['ABC', 'XYZ'], 'mechanism_of_action': kind}
                report = classify_mechanism(record, 'ABC')
                self.assertEqual(report['mechanism_type'], kind)
                self.assertEqual(report['mechanism_summary'], f'ABC/XYZ dual {kind}')
                self.assertEqual(report['mechanism_detail'].startswith('Activates'), kind == 'agonist')


if __name__ == '__main__':
    unittest.main()
