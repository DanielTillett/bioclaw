"""Read trial search Markdown and summarise the report's active studies."""

import re
from collections import Counter
from typing import Any, Dict, List

_PHASES = ('Phase 1', 'Phase 2', 'Phase 3', 'Phase 4')
_ORDER = ('Early Phase 1', *_PHASES, 'Not Applicable')
_LABELS = {p.replace(' ', '').upper(): p for p in _ORDER[:-1]}
_LABELS.update({'NA': 'Not Applicable', 'N/A': 'Not Applicable'})
_HEADER = re.compile(r'\n### \d+\. (NCT\d{8})')


def _field(body, key, default='Unknown'):
    match = re.search(r'\*\*' + key + r':\*\* (.+)', body)
    return match[1].strip() if match else default


def _primary(name, title, phase):
    remove = str.maketrans('', '', ' -')
    if name.translate(remove) in title.translate(remove):
        return True
    parts = name.split()
    if len(parts) <= 1:
        if title.startswith(name[:5]):
            return True
        if phase not in _ORDER[:3]:
            return False
    return any(word in title for word in parts if len(word) > 3)


def search_trials_for_drug(
    search_studies_func, drug_name: str, max_trials: int = 1000
) -> List[Dict[str, Any]]:
    try:
        result = search_studies_func(intervention=drug_name, pageSize=min(1000, 3 * max_trials))
        if not result:
            return []
        sections = iter(_HEADER.split(str(result)))
        next(sections)
        matches = []
        for identifier, body in zip(sections, sections):
            title = _field(body, 'Title')
            phase = normalize_phase_from_markdown(_field(body, 'Phase', 'NA'))
            if _primary(drug_name.lower(), title.lower(), phase):
                matches.append(
                    {
                        'nct_id': identifier,
                        'title': title,
                        'phase': phase,
                        'status': _field(body, 'Status'),
                    }
                )
                if len(matches) >= max_trials:
                    break
        return matches[:max_trials]
    except Exception as exc:
        print(f'Warning: Could not search trials for {drug_name}: {exc}')
        return []


def normalize_phase_from_markdown(phase_text: str) -> str:
    return _LABELS.get(phase_text.replace(' ', '').upper(), phase_text)


def aggregate_trials_by_drug(
    search_studies_func, drugs: List[Dict], max_trials_per_drug: int = 1000
) -> Dict[str, Any]:
    grouped, rows = {}, []
    for drug in drugs:
        name = drug['drug_name']
        trials = search_trials_for_drug(search_studies_func, name, max_trials_per_drug)
        if trials:
            grouped[name] = {'trials': trials, 'count': len(trials)}
            rows.extend(dict(t, drug=name) for t in trials)
    phases = Counter(t['phase'] for t in rows)
    return {
        'trials_by_drug': grouped,
        'phase_distribution': dict(phases),
        'all_trials': rows,
        'summary': {'total_trials': len(rows), 'drugs_with_trials': len(grouped)},
    }


def get_phase_distribution_summary(phase_distribution: Dict[str, int]) -> Dict[str, int]:
    return {phase: phase_distribution[phase] for phase in _ORDER if phase in phase_distribution}


def generate_trial_intelligence_summary(
    trials_by_drug: Dict[str, Any], phase_distribution: Dict[str, int], total_trials: int
) -> Dict[str, Any]:
    ranking = []
    counts = Counter()
    for name, group in trials_by_drug.items():
        trials = group.get('trials', [])
        active = 0
        for trial in trials:
            if any(word in trial.get('status', '') for word in ('Recruiting', 'Active', 'Enrolling')):
                active += 1
                phase = trial.get('phase')
                counts['Phase 1' if phase == 'Early Phase 1' else phase] += 1
        if active:
            ranking.append({'drug': name, 'active_trials': active, 'total_trials': len(trials)})
    ranking.sort(key=lambda row: -row['active_trials'])
    total = sum(counts.values())
    percentages = {
        p: {'count': counts[p], 'percentage': round(counts[p] / total * 100, 1)}
        for p in _PHASES
        if counts[p]
    }
    return {
        'total_active_trials': total,
        'drugs_with_active_trials': len(ranking),
        'top_5_active': ranking[:5],
        'active_phase_distribution': percentages,
        'key_insights': generate_active_trial_insights(ranking, percentages, total),
    }


def generate_active_trial_insights(
    active_by_drug: List[Dict], phase_percentages: Dict[str, Dict[str, Any]], total_active: int
) -> List[str]:
    lines = []
    if active_by_drug:
        first = active_by_drug[0]
        lines.append(f'{first["drug"]} dominates with {first["active_trials"]} active trials')
    counts = {p: row.get('count', 0) for p, row in phase_percentages.items()}
    total = sum(counts.values())
    for label, number, phases in (
        ('late', '3/4', _PHASES[2:]),
        ('mid', '2', _PHASES[1:2]),
        ('early', '1', _PHASES[:1]),
    ):
        count = sum(counts.get(p, 0) for p in phases)
        if count > 0:
            share = round(count / total * 100, 1) if total > 0 else 0
            lines.append(f'{count} {label}-stage trials (Phase {number}, {share}%)')
    return lines
