"""Combine matching report rows in source order and score their completeness."""

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List

_SOURCES = {'drugbank': (3, 0.95, 1), 'open_targets': (2, 0.8, 2), 'clinicaltrials_gov': (1, 0.65, 3)}
_DEFAULT = (0, 0.3, 3)
_MISSING = ('Unknown', 'Not specified', 'N/A')
_FIELDS = (
    'mechanism',
    'indication',
    'type',
    'phase',
    'modality',
    'route',
    'mechanism_summary',
    'mechanism_detail',
)
_REQUIRED = (
    'drug_name',
    'type',
    'groups',
    'mechanism',
    'indication',
    'modality',
    'route',
    'mechanism_summary',
)


def normalize_drug_name(name: str) -> str:
    text = (name or '').lower().strip()
    for word in ('recombinant ', 'human ', 'monoclonal ', 'antibody '):
        text = text.removeprefix(word)
    return re.sub(r'\([^)]*\)', '', text).strip().translate(str.maketrans('', '', '- '))


def calculate_name_similarity(name1: str, name2: str) -> float:
    if not (name1 and name2):
        return 0.0
    if name1.lower() == name2.lower():
        return 1.0
    a, b = map(normalize_drug_name, (name1, name2))
    if a == b:
        return 0.95
    floor = 0.85 if a in b or b in a else 0.0
    return max(floor, SequenceMatcher(None, a, b).ratio())


def match_by_id(drug1: Dict[str, Any], drug2: Dict[str, Any]) -> bool:
    identifier = drug1.get('drugbank_id')
    if identifier and identifier == drug2.get('drugbank_id'):
        return True
    first, second = ((row.get('_opentargets_data') or {}).get('drugId') for row in (drug1, drug2))
    return bool(first and first == second)


def _similarity(left, right):
    return calculate_name_similarity(left.get('drug_name', ''), right.get('drug_name', ''))


def drugs_match(drug1: Dict[str, Any], drug2: Dict[str, Any], threshold: float = 0.85) -> bool:
    return match_by_id(drug1, drug2) or _similarity(drug1, drug2) >= threshold


def get_source_priority(source: str) -> int:
    return _SOURCES.get(source, _DEFAULT)[0]


def _incomplete(value):
    return not value or value in _MISSING or (isinstance(value, str) and len(value) < 10)


def merge_drug_data(primary: Dict[str, Any], secondary: Dict[str, Any]) -> Dict[str, Any]:
    updates = {k: secondary[k] for k in _FIELDS if secondary.get(k) and _incomplete(primary.get(k))}
    result = {**primary, **updates}
    if secondary.get('trials'):
        result['trials'] = sorted(set(primary.get('trials', [])).union(secondary['trials']))
    result['_deduplication'] = {
        'primary_source': primary.get('source', 'unknown'),
        'merged_from': secondary.get('source', 'unknown'),
        'supplemented_fields': list(updates),
        'name_match_score': _similarity(primary, secondary),
    }
    return result


def deduplicate_drugs(drugs: List[Dict[str, Any]], threshold: float = 0.85) -> List[Dict[str, Any]]:
    rows = []
    # Stable ordering keeps the first record primary even for equal priorities.
    for candidate in sorted(drugs or [], key=lambda d: -get_source_priority(d.get('source'))):
        for index, current in enumerate(rows):
            if drugs_match(candidate, current, threshold):
                rows[index] = merge_drug_data(current, candidate)
                break
        else:
            rows.append(candidate)
    return rows


def calculate_data_quality(drug: Dict[str, Any]) -> Dict[str, Any]:
    source = drug.get('source', 'unknown')
    _, reliability, tier = _SOURCES.get(source, _DEFAULT)
    present = [key for key in _REQUIRED if drug.get(key) and drug[key] not in _MISSING]
    completeness = len(present) / len(_REQUIRED)
    merged = bool(drug.get('_deduplication'))
    confidence = 0.6 * reliability + 0.4 * completeness + (0.05 if merged else 0)
    text = drug.get('mechanism') or ''
    mechanism = 'medium' if text and text not in _MISSING[:2] else 'low'
    if tier == 1 or (tier == 2 and len(text) > 20):
        mechanism = 'high'
    selectivity = 'inferred' if drug.get('_opentargets_data') else 'unknown'
    route = 'inferred' if tier == 2 else 'unknown'
    if tier == 1:
        if drug.get('selectivity', 'Unknown') != 'Unknown':
            selectivity = 'high'
        if drug.get('route', 'Unknown') != 'Unknown':
            route = 'confirmed'
    quality = {
        'mechanism': mechanism,
        'selectivity': selectivity,
        'route': route,
        'trials': 'external_source' if drug.get('trials') else 'none',
    }
    return {
        'source': source,
        'reliability_score': reliability,
        'completeness_score': round(completeness, 2),
        'confidence_score': round(min(confidence, 1.0), 2),
        'field_quality': quality,
        'is_deduplicated': merged,
        'data_tier': tier,
    }


def add_data_quality_indicators(drugs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [dict(row, data_quality=calculate_data_quality(row)) for row in drugs]
