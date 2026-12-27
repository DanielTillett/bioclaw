"""Read study records and page through ClinicalTrials.gov searches."""

import re


def _module(study, key):
    if isinstance(study, dict):
        return study.get('protocolSection', {}).get(key, {})
    return {}


def extract_sponsor_from_trial(trial_data) -> str:
    if isinstance(trial_data, str):
        match = re.search(r'\*\*Lead Sponsor:\*\*\s*(.+?)(?:\s*\([^)]+\))?$', trial_data, re.M)
        return match[1].strip() if match else 'Unknown'
    sponsors = _module(trial_data, 'sponsorCollaboratorsModule')
    return sponsors.get('leadSponsor', {}).get('name') or 'Unknown'


def extract_drugs_from_trial(trial_data) -> list:
    if isinstance(trial_data, str):
        return re.findall(r'###\s+Drug:\s*(.+)', trial_data)
    arms = _module(trial_data, 'armsInterventionsModule')
    return [
        item['name'] for item in arms.get('interventions', [])
        if item.get('type', '').upper() == 'DRUG' and item.get('name')
    ]


def extract_enrollment_from_trial(trial_data) -> int:
    if isinstance(trial_data, str):
        match = re.search(r'\*\*Enrollment:\*\*\s*(\d+)', trial_data)
        return int(match[1]) if match else 0
    design = _module(trial_data, 'designModule')
    value = design.get('enrollmentInfo', {}).get('count')
    return value if isinstance(value, int) else 0


def _page(response, phase):
    if isinstance(response, dict) and 'studies' in response:
        records = response['studies']
        ids = [row['protocolSection']['identificationModule']['nctId'] for row in records]
        return ids, response.get('nextPageToken')

    markdown = response if isinstance(response, str) else (response or {}).get('text')
    if not markdown:
        raise RuntimeError(f'ClinicalTrials.gov search failed for {phase}')
    ids = re.findall(r'^###\s+\d+\.\s+(NCT\d{8})\b', markdown, re.M)
    token = re.search(r'`pageToken:\s*"([^"]+)"', markdown)
    return ids, token[1] if token else None


def search_phase_trials(
    condition_query: str, phase: str, status: str = 'recruiting OR active_not_recruiting',
    mcp_funcs=None,
) -> list:
    search = (mcp_funcs or {}).get('ctgov_search')
    if not search:
        return []

    studies = {}
    previous = set()
    cursor = {}
    while True:
        response = search(
            method='search', condition=condition_query, phase=phase, status=status,
            studyType='interventional', interventionType='drug', pageSize=1000, **cursor,
        )
        ids, token = _page(response, phase)
        studies.update(dict.fromkeys(ids))
        if not token:
            return list(studies)
        if token in previous:
            raise RuntimeError('ClinicalTrials.gov repeated a page token')
        previous.add(token)
        cursor = {'pageToken': token}


def get_trial_detail(nct_id: str, mcp_funcs=None):
    fetch = (mcp_funcs or {}).get('ctgov_get_study')
    return fetch(nctId=nct_id) if fetch else None
