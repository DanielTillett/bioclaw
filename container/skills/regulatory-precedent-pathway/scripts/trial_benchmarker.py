#!/usr/bin/env python3
"""Collect trial benchmarks for indications with few approved drugs."""

import re
from collections import Counter
from typing import Any, Callable, Dict, List


def build_trial_benchmarks(
    indication: str,
    mcp_funcs: Dict[str, Callable] = None,
    progress_callback=None,
) -> Dict[str, Any]:
    search = (mcp_funcs or {}).get('ctgov_search')
    if not search:
        return {'trial_benchmarks': [], 'summary': 'No CT.gov access available'}

    by_id = {}
    for phase, status in [(3, 'RECRUITING'), (2, 'RECRUITING'), (3, 'ACTIVE_NOT_RECRUITING')]:
        label = f'Phase {phase}'
        if progress_callback and status == 'RECRUITING':
            progress_callback((3 - phase) / 2, f"Searching active {label} trials for {indication}...")
        try:
            response = search(method='search', condition=indication, phase=f'PHASE{phase}',
                              status=status, pageSize=50)
            text = response.get('text') if isinstance(response, dict) else response
            for trial in _parse_benchmark_trials(text, label):
                by_id.setdefault(trial['nct_id'], trial)
        except Exception as error:
            print(f"  [Benchmarker] Error searching {label}: {error}")

    trials = sorted(by_id.values(), key=lambda trial: trial['enrollment'], reverse=True)
    if progress_callback:
        progress_callback(1.0, f"Found {len(trials)} active trial benchmarks")
    return {
        'trial_benchmarks': trials, 'total_found': len(trials),
        'design_patterns': _extract_design_patterns(trials),
        'sources': ['ClinicalTrials.gov (active Phase 2/3 trials)'],
    }


def _parse_benchmark_trials(text: str, phase_label: str) -> List[Dict[str, Any]]:
    fields = {
        'title': r'\*\*Title:\*\*\s*(.+)',
        'status': r'\*\*Status:\*\*\s*(.+)',
        'sponsor': r'\*\*(?:Lead\s+)?Sponsor:\*\*\s*(.+)',
        'primary_endpoints': r'\*\*Primary\s+Outcomes?:\*\*\s*([\s\S]+?)(?:\n\*\*|\n###|\Z)',
        'estimated_completion': r'\*\*(?:Estimated\s+)?Completion[:\s]+(.+)',
    }
    trials = []
    for entry in re.split(r'###\s+\d+\.', text or ''):
        identifier = re.search(r'NCT\d{8}', entry)
        if not identifier:
            continue
        size = re.search(r'\*\*Enrollment:\*\*\s*(\d+)', entry)
        trial = dict(phase=phase_label, nct_id=identifier[0], enrollment=int(size[1]) if size else 0)
        for key, pattern in fields.items():
            match = re.search(pattern, entry)
            if match:
                trial[key] = match[1].strip()
        drugs = re.findall(r'###\s+(?:Drug|Biological):\s*(.+)', entry)
        if drugs:
            trial['interventions'] = drugs
        trials.append(trial)
    return trials


def _extract_design_patterns(benchmarks: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not benchmarks:
        return {}
    institutions = ('university', 'hospital', 'institute', 'medical center', 'clinic')
    sponsors = {'industry': 0, 'academic': 0, 'other': 0}
    endpoints = []
    for trial in benchmarks:
        sponsor = (trial.get('sponsor') or '').lower()
        if sponsor:
            academic = any(word in sponsor for word in institutions)
            sponsors['academic' if academic else 'industry'] += 1
        if trial.get('primary_endpoints') and len(endpoints) < 5:
            endpoints.append(trial['primary_endpoints'][:200])
    return {
        'total_benchmarks': len(benchmarks),
        'phase_distribution': dict(Counter(t.get('phase', 'Unknown') for t in benchmarks)),
        'sponsor_types': sponsors,
        'average_enrollment': sum(t.get('enrollment', 0) for t in benchmarks) // len(benchmarks),
        'sample_endpoints': endpoints,
    }
