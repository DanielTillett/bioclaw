"""Offline regression checks. Build the included FDA and six sibling MCP servers first."""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'container' / 'skills'
sys.path.insert(0, str(SKILLS / 'drug-safety-intelligence' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'target-landscape-analysis' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'indication-drug-pipeline-breakdown' / 'scripts'))


def server(name):
    key = {'ct-gov-mcp': 'CTGOV', 'drugbank-mcp-server': 'DRUGBANK'}.get(
        name, name.split('-')[0].upper()
    )
    return Path(os.environ.get(key + '_MCP_SERVER_PATH', ROOT.parent / name)).resolve()


def report(*ids):
    return ''.join(
        f'### {i}. {nct}\n**Link:** [View Study](https://clinicaltrials.gov/study/{nct})\n'
        for i, nct in enumerate(ids, 1)
    )


class BioClawTests(unittest.TestCase):
    def test_pagination(self):
        from trial_utils import search_phase_trials

        def page(**params):
            if params.get('pageToken') == 'next':
                return report('NCT00000002', 'NCT00000003')
            return report('NCT00000001', 'NCT00000002') + '`pageToken: "next"`'

        self.assertEqual(
            search_phase_trials('test', 'PHASE3', mcp_funcs={'ctgov_search': page}),
            ['NCT00000001', 'NCT00000002', 'NCT00000003'],
        )

    def test_shared_trial(self):
        from get_indication_drug_pipeline_breakdown import (
            get_indication_drug_pipeline_breakdown,
        )

        calls = []

        def detail(**kw):
            calls.append(kw['nctId'])
            return '**Lead Sponsor:** Example\n**Enrollment:** 30 participants\n### Drug: Aspirin\n'

        def search(**kw):
            return (
                report('NCT00000001')
                if kw['phase'] in ('PHASE2', 'PHASE3')
                else 'No studies'
            )

        with contextlib.redirect_stdout(io.StringIO()):
            result = get_indication_drug_pipeline_breakdown(
                'Example',
                skip_regulatory=True,
                mcp_funcs={
                    'ctgov_search': search,
                    'ctgov_get_study': detail,
                    'ema_search': lambda **kw: {'results': []},
                },
            )
        self.assertEqual(calls, ['NCT00000001'])
        self.assertEqual(
            (result['total_trials'], result['sample_size'], result['total_enrollment']),
            (1, 1, 30),
        )
        self.assertEqual(result['phase_breakdown']['Phase 2']['trials'], 1)
        self.assertEqual(result['phase_breakdown']['Phase 3']['trials'], 1)

    def test_authorisation(self):
        from regulatory_checks import check_ema_approval_for_indication

        def check(response):
            return check_ema_approval_for_indication(
                'demo', ['example'], {'ema_search': lambda **kw: response}
            )['approved']

        self.assertIsNone(check({'error': 'service offline'}))
        self.assertIs(check({'results': []}), False)
        for status in ['Application withdrawn', 'Expired', 'Opinion', 'Authorised']:
            row = {
                'active_substance': 'Demo',
                'medicine_status': status,
                'therapeutic_indication': 'Example',
            }
            self.assertEqual(check({'results': [row]}), status == 'Authorised')

    def test_ema_identity(self):
        from regulatory_checks import check_ema_approval_for_indication

        def approved(inn, substance):
            row = {
                'medicine_status': 'Authorised',
                'international_non_proprietary_name_common_name': inn,
                'active_substance': substance,
                'therapeutic_indication': 'Lung cancer',
            }
            return check_ema_approval_for_indication(
                'osimertinib', ['lung cancer'], {'ema_search': lambda **kw: {'results': [row]}}
            )['approved']

        self.assertTrue(approved('Osimertinib', 'osimertinib mesilate'))
        self.assertTrue(approved('osimertinib', ''))
        self.assertFalse(approved('osimertinib;other', 'osimertinib;other'))
        self.assertFalse(approved('other', 'pegosimertinib'))

    def test_ema_precedent_coverage(self):
        scripts = SKILLS / 'regulatory-precedent-pathway/scripts'
        with patch.object(sys, 'path', [str(scripts), *sys.path]):
            from precedent_finder import search_ema_precedents

        rows = [{'active_substance': str(i), 'medicine_status': 'Authorised'} for i in range(150)]

        def search(**params):
            return {'total_count': len(rows), 'results': rows[:params['limit']]}

        self.assertEqual(len(search_ema_precedents('diabetes', [], search)), 150)
        with self.assertRaises(RuntimeError):
            search_ema_precedents('diabetes', [], lambda **kw: {'total_count': 150, 'results': rows[:100]})

    def test_target_data(self):
        from target_utils import get_druggability_assessment
        from target_biology import analyze_target_biology

        for record in [
            {'error': 'HTTP 400'},
            {'data': {'target': {'tractability': []}}},
        ]:
            self.assertIsNone(
                get_druggability_assessment(
                    lambda record=record, **kw: record, 'ENSG1'
                )['score']
            )
        data = {
            'data': {
                'target': {
                    'approvedSymbol': 'TEST',
                    'safetyLiabilities': [{'event': 'example'}],
                    'tractability': [
                        {'label': 'Approved Drug', 'modality': 'SM', 'value': True}
                    ],
                }
            }
        }
        self.assertEqual(
            get_druggability_assessment(lambda **kw: data, 'ENSG1')['score'], 0.95
        )

        def details(id):
            self.assertEqual(id, 'ENSG1')
            return data

        result = analyze_target_biology(
            lambda **kw: {
                'data': {'search': {'hits': [{'name': 'TEST', 'id': 'ENSG1'}]}}
            },
            details,
            None,
            'TEST',
        )
        self.assertEqual(result['safety_liabilities'], ['example'])


class ServerTests(unittest.TestCase):
    def setUp(self):
        from mcp_client import McpClient

        self.client = McpClient
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_included_fda(self):
        with self.client('fda', str(ROOT / 'container/fda-mcp')) as client:
            self.assertEqual(client._tool_name, 'fda_info')
            result = client.call('resolve_drug', query=' ')
            self.assertIn('error', result)

    def test_half_life_values(self):
        script = """import { parseHalfLifeToHours } from './scripts/half-life.js';
          console.log(JSON.stringify([
            '1,000 hours', 'between 4 and 6 hours', '12 or 14 hours', '25 (±10) hours',
            '12 to 24 minutes', '25 ± 10 hours', '2 days or 8 hours', '2–4 days',
            '1,234.5 hours', '4,5 hours'
          ].map(parseHalfLifeToHours)));"""
        output = subprocess.check_output(
            ['node', '--input-type=module', '-e', script], cwd=server('drugbank-mcp-server')
        )
        self.assertEqual(json.loads(output), [1000, 5, None, 25, 0.3, 25, None, 72, 1234.5, None])

    def test_drugbank(self):
        source = server('drugbank-mcp-server')
        for folder in ('scripts', 'build'):
            shutil.copytree(source / folder, self.root / folder)
        shutil.copyfile(source / 'package.json', self.root / 'package.json')
        (self.root / 'node_modules').symlink_to(source / 'node_modules')
        data = self.root / 'data'
        data.mkdir()
        xml = data / 'full database.xml'
        db = data / 'drugbank.db'
        xml.write_text("""<drugbank><drug type="small molecule"><drugbank-id primary="true">DB00001</drugbank-id>
            <name>Demo</name><half-life>25 ± 10 hours</half-life><drug-interactions>
            <drug-interaction><drugbank-id>DB00002</drugbank-id><name>Other</name></drug-interaction>
            <drug-interaction><drugbank-id>DB00003</drugbank-id><name>Third</name></drug-interaction>
            </drug-interactions><products><product><name>Pack</name><country>AU</country></product></products>
            <pathways><pathway><smpdb-id>S1</smpdb-id><name>Test</name></pathway></pathways>
            </drug></drugbank>""")
        build = ['node', 'scripts/build-db.js']
        subprocess.run(build, cwd=self.root, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(
            ['node', 'scripts/migrate-halflife.js'],
            cwd=self.root,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        with contextlib.closing(sqlite3.connect(db)) as conn:
            self.assertEqual(
                conn.execute('SELECT half_life_hours FROM drugs').fetchone()[0], 25
            )
        saved = db.read_bytes()
        for bad in [
            xml.read_text().split('</drugbank>')[0],
            '<drugbank><drug type="small molecule"><drugbank-id>DB3</drugbank-id></drug></drugbank>',
            '<drugbank>',
            '<drugbank/>',
            '<drugbank><drug type="small molecule"/></drugbank>',
        ]:
            xml.write_text(bad)
            proc = subprocess.run(build, cwd=self.root, capture_output=True)
            self.assertNotEqual(proc.returncode, 0, bad)
            self.assertEqual(db.read_bytes(), saved)
        xml.unlink()
        self.assertNotEqual(
            subprocess.run(build, cwd=self.root, capture_output=True).returncode, 0
        )
        self.assertEqual(db.read_bytes(), saved)
        with contextlib.closing(sqlite3.connect(db)) as conn:
            conn.execute('PRAGMA journal_mode=WAL')
        runtime = self.root / 'runtime'
        runtime.mkdir()
        shutil.copytree(self.root / 'build', runtime / 'build')
        db.chmod(0o444)
        data.chmod(0o555)
        self.addCleanup(data.chmod, 0o755)
        subprocess.run(
            [ROOT / 'container/prepare-drugbank.sh', data, runtime], check=True
        )
        self.assertFalse((runtime / 'data' / 'drugbank.db').samefile(db))
        with self.client('drugbank', str(runtime)) as client:

            def query(method, **kw):
                return client.call(method=method, drugbank_id='DB00001', **kw)

            self.assertEqual(query('get_drug_interactions')['interaction_count'], 2)
            self.assertEqual(
                query('get_drug_interactions')['interactions'][0]['drugbank_id'],
                'DB00002',
            )
            self.assertEqual(
                query('get_products', country='AU')['products'][0]['name'], 'Pack'
            )
            self.assertEqual(query('get_products', country='US')['product_count'], 0)
            self.assertEqual(query('get_pathways')['pathways'][0]['smpdb_id'], 'S1')

    def test_search_requests(self):
        stub = self.root / 'fetch.cjs'
        stub.write_text("""global.fetch = async url => ({
          ok: true, json: async () => ({studies: [{protocolSection: {
            identificationModule: {nctId: 'NCT00000001', briefTitle: decodeURIComponent(url.replaceAll('+',' '))},
            statusModule: {overallStatus: 'COMPLETED'}
          }}], nextPageToken:'second'})
        });""")
        with (
            patch.dict(os.environ, NODE_OPTIONS='--require=' + str(stub)),
            self.client('ctgov', str(server('ct-gov-mcp'))) as client,
        ):
            r = client.call(
                method='search',
                sex='f',
                healthy='y',
                results='with',
                docs='prot',
                ageRange='18y_65y',
                start='2020-01-01_2021-01-01',
                countTotal=False,
            )
            for part in [
                'AREA[Sex]FEMALE',
                'AREA[HealthyVolunteers]YES',
                'AREA[HasResults]true',
                'AREA[LargeDocHasProtocol]true',
                'AREA[StartDate]RANGE',
                'AREA[MinimumAge]RANGE',
                'pageToken: "second"',
                'of unknown',
            ]:
                self.assertIn(part, r)
            for field, value, expected in [
                ('assignment', 'single', 'DesignInterventionModel]SINGLE_GROUP'),
                ('allocation', 'nonrandomized', 'DesignAllocation]NON_RANDOMIZED'),
                ('interventionType', 'dietary', 'InterventionType]DIETARY_SUPPLEMENT'),
                ('interventionType', 'combination', 'InterventionType]COMBINATION_PRODUCT'),
                ('interventionType', 'diagnostic', 'InterventionType]DIAGNOSTIC_TEST'),
                ('purpose', 'diagnostic', 'DesignPrimaryPurpose]DIAGNOSTIC'),
                ('purpose', 'healthservices', 'DesignPrimaryPurpose]HEALTH_SERVICES_RESEARCH'),
                ('purpose', 'supportive', 'DesignPrimaryPurpose]SUPPORTIVE_CARE'),
                ('purpose', 'basicscience', 'DesignPrimaryPurpose]BASIC_SCIENCE'),
                ('whoMasked', 'participant OR careprovider', 'DesignWhoMasked]PARTICIPANT OR AREA[DesignWhoMasked]CARE_PROVIDER'),
                ('whoMasked', 'outcomesassessor', 'DesignWhoMasked]OUTCOMES_ASSESSOR'),
                ('model', 'casecontrol', 'DesignObservationalModel]CASE_CONTROL'),
                ('timePerspective', 'crosssectional', 'DesignTimePerspective]CROSS_SECTIONAL'),
            ]:
                with self.subTest(field=field, value=value):
                    self.assertIn('AREA[' + expected, client.call(method='search', **{field: value}))
            for invalid in [{'phase': 'PHASE0'}, {'studyType': 'observational_patient_registry'}]:
                with self.assertRaises(RuntimeError):
                    client.call(method='search', **invalid)
            with self.assertRaises(RuntimeError):
                client.call(method='search', query='unrecognised')
            with self.assertRaises(RuntimeError):
                client.call(method='search', docs='csr')

    def test_http_adapters(self):
        for repo in ['pubchem-mcp', 'chembl-mcp', 'ema-mcp', 'opentargets-mcp']:
            folder = server(repo)
            stub = self.root / 'adapter.mjs'
            module = (folder / 'node_modules/axios/index.js').as_uri()
            stub.write_text(
                f'import axios from {json.dumps(module)};\n'
                + """
axios.defaults.adapter = async config => {
  const body = JSON.parse(config.data || '{}');
  if (config.url.includes('drug_indication')) throw Error('upstream unavailable');
  let data = {url:config.url};
  if (config.url.includes('/synonyms/')) data.InformationList = {Information:[{CID:1}]};
  if (config.url.includes('/pug_view/')) data.Record = {Section:[{Heading:'Classification'}]};
  if (config.url.includes('medicines-output')) data = {data:[
    {name_of_medicine:'Demo Plus'},
    {name_of_medicine:'Demo', active_substance:'', international_non_proprietary_name_common_name:'Ibrutinib'},
    {name_of_medicine:'Demo Two'}]};
  if (body.query) data = {data:{search:{hits:[{id:'x'}],total:body.variables.size + 1}}};
  if (body.query?.includes('drugAndClinicalCandidates')) {
    const stages = ['UNKNOWN', 'PHASE_2_3', 'PHASE_1_2', 'WITHDRAWAL', 'EARLY_PHASE_1'];
    const rows = stages.map((maxClinicalStage, i) => ({
      maxClinicalStage, drug: {id:'ID'+i, name:'Drug'+i, drugType:'Small molecule'}
    }));
    data = {data:{target:{drugAndClinicalCandidates:{rows}}}};
  }
  return {status:200,statusText:'OK',data,headers:{},config};
};"""
            )
            if repo == 'ema-mcp':
                stub.write_text(
                    stub.read_text().replace(
                        '/axios/index.js', '/axios/dist/node/axios.cjs'
                    )
                )
            with (
                patch.dict(os.environ, NODE_OPTIONS='--import=' + stub.as_uri()),
                self.client(repo.split('-')[0], str(folder)) as client,
            ):
                if repo == 'pubchem-mcp':
                    rows = client.call(
                        method='batch_compound_lookup',
                        operation='synonyms',
                        cids=list(range(1, 13)),
                    )['batch_results']
                    self.assertEqual(len(rows), 12)
                    self.assertTrue(
                        all('/synonyms/' in row['data']['url'] for row in rows)
                    )
                    classification = client.call(
                        method='batch_compound_lookup', operation='classification', cids=[2244]
                    )['batch_results'][0]
                    self.assertIn('/2244/JSON?heading=Classification', classification['data']['url'])
                elif repo == 'chembl-mcp':
                    self.assertIn(
                        'upstream unavailable',
                        client.call(
                            method='drug_search', query='demo', search_type='indication'
                        )['error'],
                    )
                elif repo == 'ema-mcp':
                    self.assertEqual(client._tool_name, 'ema_info')
                    self.assertEqual(
                        client.call(method='search_medicines', active_substance='ibrutinib')['total_count'], 1
                    )
                    self.assertEqual(
                        client.call(method='search_medicines', limit=1)['total_count'],
                        3,
                    )
                    self.assertEqual(
                        client.call(method='get_medicine_by_name', name='Demo')[
                            'medicine'
                        ]['name_of_medicine'],
                        'Demo',
                    )
                    self.assertTrue(
                        client.call(method='get_medicine_by_name', name='Dem')[
                            'ambiguous'
                        ]
                    )
                else:
                    result = client.call(method='search_targets', query='demo', size=50)
                    self.assertEqual(result['data']['search']['total'], 51)
                    details = client.call(method='get_target_details', id='ENSG00000146648')
                    rows = details['data']['target']['knownDrugs']['rows']
                    self.assertEqual([r['phase'] for r in rows], [None, 3, 2, None, 1])
                    # These skills use different modules with the same names.
                    for skill, check in [
                        ('drug-safety-intelligence', """
from get_drug_safety_intelligence import _resolve_drugs_via_opentargets
def search(**kw):
    return {'data': {'search': {'hits': [{'id': 'EGFR'}]}}}
assert _resolve_drugs_via_opentargets(search, lambda **kw: details, 'EGFR') == ['Drug1']
"""),
                        ('target-landscape-analysis', """
from drug_utils import extract_drugs_from_opentargets
drugs = extract_drugs_from_opentargets(lambda **kw: details, 'EGFR')['drugs']
assert [d['groups'][0] for d in drugs] == ['other', 'investigational', 'experimental', 'other', 'experimental']
"""),
                    ]:
                        subprocess.run(
                            [sys.executable, '-B', '-c', 'import json,sys; details=json.load(sys.stdin)\n' + check],
                            input=json.dumps(details), text=True, cwd=SKILLS / skill / 'scripts', check=True
                        )


if __name__ == '__main__':
    unittest.main()
