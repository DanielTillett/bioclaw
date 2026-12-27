"""Format adverse event and label responses for landscape reports."""

from collections import Counter
from typing import Any, Dict, List


def get_adverse_events(fda_lookup_func, drug_name: str, top_reactions: int = 10) -> Dict[str, Any]:
    empty = {'total_reports': 0, 'common_reactions': [], 'data_source': 'FDA FAERS'}
    try:
        response = fda_lookup_func(
            search_term=drug_name,
            search_type='adverse_events',
            limit=top_reactions,
            count='patient.reaction.reactionmeddrapt.exact',
        )
        if not response:
            return dict(empty, error='No adverse event data found')
        total = response.get('meta', {}).get('results', {}).get('total', 0)
        rows = response.get('data', {}).get('results')
        if not rows:
            return dict(empty, total_reports=total, error='No reaction counts found')
        counts = [
            {'reaction': r.get('term', 'Unknown'), 'count': r.get('count', 0)}
            for r in rows[:top_reactions]
        ]
        return dict(empty, total_reports=total, common_reactions=counts)
    except Exception as exc:
        return dict(empty, error=str(exc))


def _excerpt(value, limit=300):
    if value and len(value) > limit:
        return value[:limit] + '...'
    return value


def get_safety_warnings(fda_lookup_func, drug_name: str) -> Dict[str, Any]:
    empty = {'boxed_warning': None, 'contraindications': None, 'warnings_and_precautions': None}
    try:
        response = fda_lookup_func(
            search_term=drug_name, search_type='label', limit=1, count='openfda.brand_name.exact'
        )
        if not response:
            return dict(empty, error='No label data found')
        data = response.get('data') or {}
        if 'results' not in data:
            return dict(empty, error='No label results')
        if not data['results'] or not data['results'][0]:
            return empty
        row = data['results'][0]
        boxed = row.get('boxed_warning')
        warnings = row.get('warnings_and_cautions') or row.get('warnings')
        return {
            'boxed_warning': _excerpt(boxed, 500),
            'contraindications': _excerpt(row.get('contraindications')),
            'warnings_and_precautions': _excerpt(warnings),
            'has_boxed_warning': bool(boxed),
        }
    except Exception as exc:
        return dict(empty, error=str(exc))


def get_safety_profile_batch(
    fda_lookup_func,
    drugs: List[Dict],
    max_drugs: int = 1000,
    include_adverse_events: bool = True,
    include_warnings: bool = True,
) -> Dict[str, Any]:
    profiles = []
    with_events = with_boxed = 0
    for drug in drugs[:max_drugs]:
        name = drug.get('drug_name')
        if not name:
            continue
        events = get_adverse_events(fda_lookup_func, name) if include_adverse_events else None
        warnings = get_safety_warnings(fda_lookup_func, name) if include_warnings else None
        profiles.append(
            {
                'drug_name': name,
                'drugbank_id': drug.get('drugbank_id'),
                'adverse_events': events,
                'warnings': warnings,
            }
        )
        if events and (events['total_reports'] > 0 or events['common_reactions']):
            with_events += 1
        if warnings and warnings.get('has_boxed_warning'):
            with_boxed += 1
    summary = {
        'total_drugs_analyzed': len(profiles),
        'drugs_with_adverse_event_data': with_events,
        'drugs_with_boxed_warnings': with_boxed,
    }
    return {'safety_profiles': profiles, 'summary': summary}


def calculate_safety_risk_score(safety_profile: Dict) -> float:
    events = safety_profile.get('adverse_events', {})
    serious = events.get('serious_percentage', 0)
    score = min(0.4, serious / 25) if serious > 0 else 0.0
    if safety_profile.get('warnings', {}).get('has_boxed_warning'):
        score += 0.3
    outcomes = events.get('serious_outcomes')
    deaths = outcomes.get('Death', 0) if isinstance(outcomes, dict) else 0
    if isinstance(outcomes, list):
        deaths = sum('death' in str(item).lower() for item in outcomes)
    if deaths > 0:
        score += min(0.3, deaths / events.get('total_reports', 1) * 100)
    return min(1.0, round(score, 2))


def classify_by_safety_risk(safety_batch: Dict) -> Dict[str, List[Dict]]:
    groups = {'high_risk': [], 'moderate_risk': [], 'low_risk': [], 'insufficient_data': []}
    for row in safety_batch['safety_profiles']:
        score = calculate_safety_risk_score(row)
        group = 'insufficient_data' if score == 0 else 'low_risk'
        if score >= 0.3:
            group = 'high_risk' if score >= 0.6 else 'moderate_risk'
        groups[group].append({'drug_name': row['drug_name'], 'risk_score': score})
    return groups


def aggregate_class_wide_safety(safety_batch: Dict, target_name: str = None) -> Dict[str, Any]:
    counts = Counter()
    contributors = []
    for profile in safety_batch['safety_profiles']:
        reactions = profile.get('adverse_events', {}).get('common_reactions', [])
        if reactions:
            contributors.append(profile['drug_name'])
            for row in reactions:
                counts[row.get('reaction', 'Unknown')] += row.get('count', 0)
    common = [{'reaction': name, 'total_count': count} for name, count in counts.most_common(15)]
    return {
        'target_name': target_name or 'this target',
        'class_wide_reactions': common,
        'total_drugs_analyzed': safety_batch['summary']['total_drugs_analyzed'],
        'drugs_with_data': len(contributors),
        'drugs_contributing': contributors,
        'total_reaction_reports': sum(counts.values()),
        'unique_reactions': len(counts),
    }
