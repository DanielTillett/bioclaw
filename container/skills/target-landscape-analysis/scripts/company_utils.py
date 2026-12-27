"""Attribute drugs and active trials to companies for the landscape report."""

import re
from collections import defaultdict
from typing import Any, Dict, List

_ACTIVE = {'recruiting', 'active_not_recruiting', 'not_yet_recruiting'}
_PORTFOLIO_STATUSES = _ACTIVE | {'enrolling_by_invitation'}
_SPONSOR = re.compile(r'\*\*Lead Sponsor:\*\*\s*(.+?)(?:\s*\([^)]+\))?(?:\n|$)')
_SUFFIXES = (
    ' Inc.',
    ' Inc',
    ' LLC',
    ' Ltd.',
    ' Ltd',
    ' GmbH',
    ' S.A.',
    ' plc',
    ' (UK)',
    ' (US)',
    ' Corporation',
    ' Corp.',
    ' Corp',
    ' Co.',
    ' Co',
    ' Limited',
    ' Pharmaceuticals',
    ' Pharma',
)


def _sponsors(trials, get_study, *, identify=False):
    statuses = _ACTIVE if identify else _PORTFOLIO_STATUSES
    for trial in trials:
        identifier = trial.get('nct_id')
        if trial.get('status', '').lower() not in statuses or (identify and not identifier):
            continue
        try:
            sponsor = extract_sponsor_from_study(get_study(nctId=identifier))
        except Exception:
            continue
        if sponsor and (not identify or sponsor != 'Unknown'):
            yield clean_company_name(sponsor), trial.get('phase', 'Unknown')


def extract_company_from_drug(
    drug: Dict, regulatory_data: Dict = None, trial_data: Dict = None, get_study_func=None
) -> str:
    for source, field in (('ema_status', 'company'), ('fda_status', 'manufacturer')):
        value = (regulatory_data or {}).get(source, {}).get(field)
        if value and value != 'Unknown':
            return clean_company_name(value)
    if trial_data and get_study_func:
        sponsors = _sponsors(trial_data.get('trials', [])[:10], get_study_func, identify=True)
        return next((company for company, _ in sponsors), 'Unknown')
    return 'Unknown'


def extract_sponsor_from_study(study_data: str) -> str:
    match = _SPONSOR.search(study_data) if isinstance(study_data, str) else None
    return match[1].strip() if match else None


def clean_company_name(company: str) -> str:
    if not company or company.lower() == 'unknown':
        return 'Unknown'
    name = company.strip()
    suffix = next((s for s in _SUFFIXES if name.endswith(s)), '')
    return name.removesuffix(suffix).strip()


def _portfolio():
    return {
        'drugs': [],
        'total_drugs': 0,
        'approved_drugs': 0,
        'investigational_drugs': 0,
        'total_trials': 0,
        'phase_distribution': defaultdict(int),
    }


def aggregate_by_company(
    drugs: List[Dict], regulatory_batch: Dict = None, trials_by_drug: Dict = None, get_study_func=None
) -> Dict[str, Any]:
    records = (regulatory_batch or {}).get('regulatory_data', [])
    approvals = {row['drug_name']: row for row in records if row.get('drug_name')}
    portfolios = defaultdict(_portfolio)
    for drug in drugs:
        name = drug.get('drug_name', '')
        trials = (trials_by_drug or {}).get(name)
        company = extract_company_from_drug(drug, approvals.get(name), trials, get_study_func)
        entry = portfolios[company]
        groups = drug.get('groups', [])
        entry['drugs'].append(
            {
                'drug_name': name,
                'drugbank_id': drug.get('drugbank_id'),
                'groups': groups,
                'indication': drug.get('indication', 'Not specified'),
            }
        )
        entry['total_drugs'] += 1
        labels = {g.lower() for g in groups}
        for status in ('approved', 'investigational'):
            if status in labels:
                entry[status + '_drugs'] += 1
                break
        if trials and get_study_func:
            for sponsor, phase in _sponsors(trials.get('trials', []), get_study_func):
                if sponsor == company:
                    entry['total_trials'] += 1
                    entry['phase_distribution'][phase] += 1

    def rank(company):
        row = portfolios[company]
        return row['total_drugs'], row['total_trials']

    ordered = {c: portfolios[c] for c in sorted(portfolios, key=rank, reverse=True)}
    summary = {'total_companies': len(ordered)}
    for status in ('approved', 'investigational'):
        summary['companies_with_' + status] = sum(p[status + '_drugs'] > 0 for p in ordered.values())
    return {'company_portfolios': ordered, 'summary': summary}


def get_top_companies(company_aggregation: Dict, top_n: int = 10) -> List[Dict[str, Any]]:
    entries = company_aggregation['company_portfolios'].items()
    return [
        {
            'company': name,
            'total_drugs': row['total_drugs'],
            'approved': row['approved_drugs'],
            'investigational': row['investigational_drugs'],
            'total_trials': row['total_trials'],
            'leading_phase': get_leading_phase(row['phase_distribution']),
        }
        for name, row in list(entries)[:top_n]
    ]


def get_leading_phase(phase_distribution: Dict[str, int]) -> str:
    if not phase_distribution:
        return 'Unknown'
    phases = ('Phase 4', 'Phase 3', 'Phase 2', 'Phase 1', 'Early Phase 1')
    return next((p for p in phases if phase_distribution.get(p, 0) > 0), 'Not Applicable')
