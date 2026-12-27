"""Assemble the regulatory table and phase summaries for the report."""

import re
from typing import Optional

from brand_lookup import get_drug_base_name, get_generic_name

_MULTI_WORD_FORMS = [
    r'\s+Injectable\s+Product\s*$',
    r'\s+Subcutaneous\s+Injection\s*$',
    r'\s+Intramuscular\s+Injection\s*$',
    r'\s+Intravenous\s+Injection\s*$',
    r'\s+Intravenous\s+Infusion\s*$',
    r'\s+Oral\s+Solution\s*$',
    r'\s+Oral\s+Suspension\s*$',
    r'\s+Oral\s+Tablet\s*$',
    r'\s+Oral\s+Capsule\s*$',
    r'\s+Extended\s+Release\s*$',
    r'\s+Immediate\s+Release\s*$',
    r'\s+Delayed\s+Release\s*$',
    r'\s+Controlled\s+Release\s*$',
    r'\s+Reference\s+Formulation\s*$',
    r'\s+Test\s+Formulation\s*$',
    r'\s+For\s+Injection\s*$',
    r'\s+For\s+Infusion\s*$',
]


def clean_drug_for_regulatory_display(name: str) -> Optional[str]:
    if name.lower().startswith(('optional', 'rescue', 'placebo', 'vehicle', 'saline', 'standard')):
        return None
    for pattern in (
        r'\s*\([^)]*\)\s*$',
        r'\s+\d+(\.\d+)?\s*(mg|mg/ml|ml|mcg|g|iu|units?|bid|tid|qd)\b.*$',
        *_MULTI_WORD_FORMS,
        r'\s+(Injection|Injectable|Solution|Tablet|Capsule|Suspension|Infusion|Product|Formulation)s?\s*$',
    ):
        name = re.sub(pattern, '', name, flags=re.I).strip()
    return name or None


def _unique_generics(names):
    indexed = {}
    for name in names:
        generic = get_generic_name(name)
        indexed.setdefault(get_drug_base_name(generic), generic)
    return list(indexed.values())


def dedupe_and_normalize_drugs(drug_list: list) -> list:
    return _unique_generics(filter(None, map(clean_drug_for_regulatory_display, drug_list)))


def dedupe_by_base_name(drug_dict: dict) -> list:
    return _unique_generics(drug_dict)


def normalize_brand_case(brand: str) -> Optional[str]:
    if not brand:
        return None
    return brand.title() if brand.isupper() else brand


def build_regulatory_data(
    fda_approved: set, ema_approved: set, fda_brand_map: dict, ema_brand_map: dict,
    fda_in_trials_lower: set, fda_in_trials_base: set,
    ema_in_trials_lower: set, ema_in_trials_base: set,
) -> dict:
    names = fda_in_trials_lower | ema_in_trials_lower
    bases = fda_in_trials_base | ema_in_trials_base
    rows = []
    for drug in fda_approved | ema_approved:
        key = drug.lower()
        us, eu = drug in fda_approved, drug in ema_approved
        rows.append(dict(
            drug=drug,
            fda_brand=normalize_brand_case(fda_brand_map.get(key)) if us else None,
            ema_brand=normalize_brand_case(ema_brand_map.get(key)) if eu else None,
            in_fda=us, in_ema=eu, in_trials=_is_drug_approved(drug, names, bases),
        ))
    rows.sort(key=lambda row: (not row['in_fda'], not row['in_ema'], row['drug'].lower()))
    return {
        'drugs': rows,
        'summary': dict(
            fda=len(fda_approved), ema=len(ema_approved), both=len(fda_approved & ema_approved),
            in_trials=sum(row['in_trials'] for row in rows),
        ),
    }


def _is_drug_approved(drug: str, approved_lower: set, approved_base: set) -> bool:
    return drug.lower() in approved_lower or get_drug_base_name(drug) in approved_base


def build_pipeline_highlights(
    phase_breakdown: dict, fda_approved: set, ema_approved: set, max_drugs_per_phase: int = 8,
) -> dict:
    approved = fda_approved | ema_approved
    names = {drug.lower() for drug in approved}
    bases = {get_drug_base_name(drug) for drug in approved}

    # Keep the first spelling and record each phase once, in numerical order.
    first_name = {}
    history = {}
    phases = {}
    for phase in ('Phase 1', 'Phase 2', 'Phase 3', 'Phase 4'):
        drugs = phase_breakdown.get(phase, {}).get('drugs', [])
        phases[phase] = set(drugs)
        for drug in drugs:
            base = get_drug_base_name(drug)
            first_name.setdefault(base, drug)
            history.setdefault(base, {})[phase] = None

    novel_by_phase = []
    repurposed = {}
    for phase in ('Phase 3', 'Phase 2', 'Phase 1', 'Phase 4'):
        novel, known = [], []
        for drug in phases[phase]:
            if _is_drug_approved(drug, names, bases):
                known.append(drug)
                base = get_drug_base_name(drug)
                highest = next(reversed(history[base]))
                repurposed.setdefault(base, dict(drug=drug, highest_phase=highest))
            else:
                novel.append(drug)
        novel.sort(key=str.lower)
        top = novel[:max_drugs_per_phase]
        if top:
            novel_by_phase.append(dict(
                phase=phase, drugs=top, total_novel=len(novel), is_late_stage=phase == 'Phase 3',
            ))
        if phase == 'Phase 3':
            focus = dict(
                novel=novel, repurposed=sorted(known, key=str.lower),
                total_novel=len(novel), total_repurposed=len(known),
            )

    priority = ('Phase 3', 'Phase 2', 'Phase 4', 'Phase 1')
    ranked = sorted(repurposed.values(), key=lambda r: (priority.index(r['highest_phase']), r['drug'].lower()))
    journeys = [
        dict(drug=first_name[base], phases=list(stages), phase_count=len(stages),
             is_approved=_is_drug_approved(first_name[base], names, bases))
        for base, stages in history.items() if len(stages) > 1
    ]
    journeys.sort(key=lambda row: (-row['phase_count'], row['drug'].lower()))
    return {
        'novel_by_phase': novel_by_phase,
        'phase3_focus': focus,
        'repurposed': ranked[:10],
        'drug_journeys': journeys[:10],
        'summary': dict(
            total_novel=sum(row['total_novel'] for row in novel_by_phase),
            phase3_novel=focus['total_novel'], phase3_repurposed=focus['total_repurposed'],
            total_repurposed=len(ranked), drugs_multi_phase=len(journeys),
        ),
    }
