"""Clinical trial safety signal scanner for drug safety intelligence.

Searches ClinicalTrials.gov for TERMINATED and SUSPENDED trials,
classifies termination reasons, and aggregates safety signals.
"""

from typing import Dict, Any, List, Optional
import re

# Safety-related termination reason keywords
SAFETY_REASON_PATTERNS = {
    'safety_concern': [
        'safety', 'adverse', 'toxicity', 'toxic', 'serious adverse',
        'death', 'fatal', 'mortality', 'risk',
    ],
    'lack_of_efficacy': [
        'efficacy', 'futility', 'lack of efficacy', 'insufficient efficacy',
        'no benefit', 'did not meet', 'failed to demonstrate',
    ],
    'benefit_risk': [
        'benefit-risk', 'benefit risk', 'unfavorable',
        'risk-benefit', 'risk benefit',
    ],
    'regulatory': [
        'fda', 'regulatory', 'clinical hold', 'partial clinical hold',
        'dsmb', 'data safety', 'monitoring board',
    ],
    'business': [
        'business', 'strategic', 'funding', 'sponsor decision',
        'portfolio', 'commercial', 'financial',
    ],
    'enrollment': [
        'enrollment', 'recruitment', 'accrual', 'slow enrollment',
        'insufficient enrollment',
    ],
}


def _classify_termination_reason(reason_text: str) -> str:
    """Classify termination reason into category."""
    if not reason_text:
        return 'unknown'

    reason_lower = reason_text.lower()

    # Check patterns in priority order (safety first)
    for category, patterns in SAFETY_REASON_PATTERNS.items():
        for pattern in patterns:
            if pattern in reason_lower:
                return category

    return 'other'


def _parse_trial_from_markdown(section: str) -> Dict[str, Any]:
    trial = {}
    nct = re.search(r'NCT\d{7,8}', section)
    if nct:
        trial['nct_id'] = nct.group()
    for title, field in (
        ('Title', 'title'), ('Status', 'status'), ('Phase', 'phase'),
        ('Enrollment', 'enrollment'), ('Lead Sponsor', 'sponsor'),
        ('Conditions', 'conditions'), ('Interventions', 'interventions'), ('Why Stopped', 'why_stopped'),
    ):
        value = r'(\d+)' if field == 'enrollment' else r'(.+?)(?:\n|$)'
        match = re.search(rf'\*\*{title}:\*\*\s*{value}', section)
        if match:
            trial[field] = int(match[1]) if field == 'enrollment' else match[1].strip()
    return trial


def _parse_ctgov_response(result, status):
    if isinstance(result, str):
        trials = []
        for section in re.split(r'\n###\s+\d+\.\s+', result)[1:]:
            trial = _parse_trial_from_markdown(section)
            if trial.get('nct_id') or trial.get('title'):
                trials.append({**trial, 'status': status})
        return trials
    if not isinstance(result, dict):
        return []
    studies = result.get('studies')
    trials = []
    if isinstance(studies, list):
        for row in studies:
            if isinstance(row, dict):
                trials.append({
                    'nct_id': row.get('nctId', ''), 'title': row.get('title', ''), 'status': status,
                    'phase': row.get('phase', ''), 'enrollment': row.get('enrollment', 0),
                    'sponsor': row.get('sponsor', ''), 'conditions': row.get('conditions', ''),
                    'why_stopped': row.get('whyStopped', ''),
                })
    text = result.get('text')
    if isinstance(text, str) and text:
        seen = {trial['nct_id'] for trial in trials}
        trials.extend(row for row in _parse_ctgov_response(text, status)
                      if row.get('nct_id') and row['nct_id'] not in seen)
    return trials


def scan_trial_safety_signals(
    ctgov_search_func,
    drug_names: List[str],
    target_name: str = None,
    tracker=None,
) -> Dict[str, Any]:
    """
    Scan CT.gov for terminated/suspended trials with safety signals.

    Args:
        ctgov_search_func: CT.gov search wrapper function
        drug_names: List of drug names to search
        target_name: Optional target name for broader search
        tracker: ProgressTracker instance

    Returns:
        dict with terminated_trials, suspended_trials, safety_signals, summary
    """
    if tracker:
        tracker.start_step('trial_signals', "Searching for terminated/suspended trials...")

    safety_signals = []
    intervention = ' OR '.join(drug[:80] for drug in drug_names[:3])

    def search(status):
        try:
            response = ctgov_search_func(intervention=intervention, status=status, pageSize=50)
            return _parse_ctgov_response(response, status.upper())
        except Exception as exc:
            print(f"  Warning: {status.title()} trial search failed: {exc}")
            return []

    if tracker:
        tracker.update_step(0.2, "Searching terminated trials...")
    terminated_trials = search('terminated')
    if tracker:
        tracker.update_step(0.5, f"Found {len(terminated_trials)} terminated trials. Searching suspended...")
    suspended_trials = search('suspended')
    if tracker:
        tracker.update_step(0.7, f"Found {len(suspended_trials)} suspended trials. Classifying reasons...")

    # Classify termination/suspension reasons
    all_trials = terminated_trials + suspended_trials
    reason_counts = {
        'safety_concern': 0,
        'lack_of_efficacy': 0,
        'benefit_risk': 0,
        'regulatory': 0,
        'business': 0,
        'enrollment': 0,
        'other': 0,
        'unknown': 0,
    }

    for trial in all_trials:
        reason = trial.get('why_stopped', '')
        category = _classify_termination_reason(reason)
        trial['reason_category'] = category
        reason_counts[category] += 1

        # Add to safety signals if safety-related
        if category in ('safety_concern', 'benefit_risk', 'regulatory'):
            safety_signals.append({
                'nct_id': trial.get('nct_id', ''),
                'title': trial.get('title', ''),
                'status': trial.get('status', ''),
                'phase': trial.get('phase', ''),
                'reason': reason,
                'reason_category': category,
                'sponsor': trial.get('sponsor', ''),
            })

    if tracker:
        tracker.complete_step(
            f"Trial scan: {len(terminated_trials)} terminated, "
            f"{len(suspended_trials)} suspended, "
            f"{len(safety_signals)} safety signals"
        )

    return {
        'terminated_trials': terminated_trials,
        'suspended_trials': suspended_trials,
        'safety_signals': safety_signals,
        'reason_breakdown': reason_counts,
        'summary': {
            'total_terminated': len(terminated_trials),
            'total_suspended': len(suspended_trials),
            'safety_related': len(safety_signals),
            'safety_concern_count': reason_counts['safety_concern'],
            'benefit_risk_count': reason_counts['benefit_risk'],
            'regulatory_count': reason_counts['regulatory'],
        },
    }
