"""Build a phase-by-phase report of drugs under study for one indication."""

import os
import random
import sys
from collections import defaultdict
from contextlib import ExitStack
from functools import partial

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from brand_lookup import (
    get_all_ema_approved_for_indication, get_all_fda_approved_for_indication,
    get_brand_name_from_ema, get_brand_name_from_fda, get_brand_name_from_pubchem,
    get_drug_base_name, get_generic_name,
)
from constants import DRUG_NAME_MAPPINGS
from drug_utils import clean_brand_name, clean_drug_name_for_display, normalize_drug_name
from mcp_client import McpClient
from progress_tracker import create_progress_tracker
from indication_utils import resolve_indication_synonyms
from regulatory_checks import check_ema_approval_for_indication, check_fda_approval_for_indication
from sponsor_utils import attribute_company, classify_sponsor_type
from trial_utils import (
    extract_drugs_from_trial, extract_enrollment_from_trial, extract_sponsor_from_trial,
    get_trial_detail, search_phase_trials,
)
from visualization_utils import (
    build_pipeline_highlights, build_regulatory_data,
    dedupe_and_normalize_drugs, dedupe_by_base_name,
)


def _connect(stack):
    tools = {}
    for server, tool, methods in (
        ('ctgov', 'ct_gov_studies', {'ctgov_search': 'search', 'ctgov_get_study': 'get'}),
        ('fda', 'fda_info', {'fda_lookup': 'lookup_drug'}),
        ('ema', 'ema_info', {'ema_search': 'search_medicines'}),
        ('pubchem', 'pubchem', {
            'pubchem_search': 'search_compounds', 'pubchem_synonyms': 'get_compound_synonyms',
        }),
        ('drugbank', 'drugbank_info', {
            'drugbank_get_products': 'get_products', 'drugbank_search_indication': 'search_by_indication',
        }),
        ('nlm', 'nlm_ct_codes', {'nlm_search_codes': None}),
    ):
        try:
            client = stack.enter_context(McpClient(server))
        except Exception as exc:
            print(f"  Warning: {server}: {exc}", file=sys.stderr)
            continue
        for key, method in methods.items():
            defaults = {'method': method} if method else {}
            tools[key] = partial(client.call, tool, **defaults)
    print(f"  BioClaw MCP: {len(tools)} functions loaded")
    return tools


def _discover(condition, limit, tools, progress):
    print("\n📊 Step 1: Discovering active drug trials by phase...")
    progress.start_step('discovery', "Discovering active drug trials by phase...")
    phases = {}
    for number in range(1, 5):
        progress.report_phase_discovery(number, 4)
        ids = search_phase_trials(condition, f'PHASE{number}', mcp_funcs=tools)
        phases[f'Phase {number}'] = ids
        print(f"  Phase {number}: {len(ids):,} trials")
    total = len(set().union(*phases.values()))
    progress.complete_step("Phase discovery complete")
    print(f"✓ Total: {total:,} active drug trials across all phases")
    if limit:
        for name, ids in phases.items():
            if len(ids) > limit:
                phases[name] = random.sample(ids, limit)

    # One detail request per trial. Shared studies contribute to each phase.
    membership = defaultdict(list)
    for phase, ids in phases.items():
        for identifier in ids:
            membership[identifier].append(phase)
    if limit:
        print(f"✓ Sampling up to {limit} trials per phase ({len(membership)} total)")
    else:
        print(f"✓ Analyzing ALL {len(membership):,} trials (100% coverage)")
    return total, tuple(phases), membership


def _collect(phases, membership, tools, progress):
    breakdown = {phase: dict(trials=0, drugs=set(), enrollment=0) for phase in phases}
    companies = {}
    all_drugs = set()
    print("\n💊 Step 2: Fetching detailed trial information by phase...")
    sectors = dict.fromkeys(('Industry', 'Academic', 'Government', 'Unknown'), 0)
    size = len(membership)
    progress.start_step('trial_details', f"Fetching detailed info for {size} trials...")
    for index, (identifier, labels) in enumerate(membership.items(), 1):
        progress.report_trial_progress(index, size, labels[0])
        try:
            detail = get_trial_detail(identifier, mcp_funcs=tools)
            interventions = extract_drugs_from_trial(detail)
            if not interventions:
                continue
            names = {name for drug in interventions for name in clean_drug_name_for_display(drug) if name}
            sponsor = extract_sponsor_from_trial(detail)
            company = attribute_company(sponsor)
            sector = classify_sponsor_type(sponsor)
            count = extract_enrollment_from_trial(detail)
        except Exception as exc:
            print(f"  Warning: {identifier}: {exc}", file=sys.stderr)
            continue
        sectors[sector] += 1
        all_drugs.update(names)
        row = companies.setdefault(company, dict(trials=0, enrollment=0, phases=set(), drugs=set()))
        row['type'] = sector
        row['trials'] += 1
        row['enrollment'] += count
        row['drugs'].update(names)
        row['phases'].update(labels)
        for label in labels:
            phase = breakdown[label]
            phase['trials'] += 1
            phase['enrollment'] += count
            phase['drugs'].update(names)
    for label, row in breakdown.items():
        print(f"  ✓ {label}: {row['trials']} drug trials, {len(row['drugs'])} unique drugs, "
              f"{row['enrollment']:,} pts")
    print(f"\n✓ Processed {sum(sectors.values())} trials total")
    print(f"✓ Total unique drugs extracted: {len(all_drugs)}")
    return breakdown, companies, sectors, all_drugs


_INN_SUFFIXES = (
    ' alfa', ' beta', ' gamma', ' delta', ' epsilon', ' zeta', ' eta', ' theta',
    ' pegol', ' vedotin', ' emtansine', ' mertansine', ' ozogamicin', ' sudotox',
    ' tansine', '-ailt', '-adnp', '-bsph', '-ccit', '-cwdp', '-dtin', '-fhsr',
    '-hcpx', '-jjmc', '-kaaz', '-nxsg', '-onrg', '-pdon', '-pkpw', '-rwmc',
    '-svza', '-swsk', '-treg', '-twsp', '-xevg',
)


def _original_names(matches, aliases):
    unique = {}
    for key in matches:
        for name in aliases[key]:
            base = name.strip().lower()
            for suffix in _INN_SUFFIXES:
                if base.endswith(suffix):
                    base = base[:-len(suffix)]
                    break
            unique.setdefault(base, name)
    return list(unique.values())


def _check_approvals(names, synonyms, skip, limit, tools, progress):
    if skip:
        print("\n🏛️  Step 3: Skipping regulatory checks (skip_regulatory=True)")
        progress.start_step('regulatory', "Skipping regulatory checks...")
        progress.complete_step()
        return [], [], {}

    print("\n🏛️  Step 3: Cross-checking FDA & EMA for approved drugs...")
    progress.start_step('regulatory', "Preparing regulatory checks...")
    aliases = defaultdict(list)
    for name in names:
        key = normalize_drug_name(name)
        key = DRUG_NAME_MAPPINGS.get(key, key)
        if len(key) >= 2:
            aliases[key].append(name)
    checks = list(aliases)[:limit or None]
    fda, ema, errors = set(), set(), {}
    for index, key in enumerate(checks, 1):
        progress.report_regulatory_progress(index, len(checks))
        if check_fda_approval_for_indication(key, synonyms)['approved']:
            fda.add(key)
        result = check_ema_approval_for_indication(key, synonyms, mcp_funcs=tools)
        if result['approved'] is None:
            errors[key] = result['error']
        elif result['approved']:
            ema.add(key)
    us = _original_names(fda, aliases)
    eu = _original_names(ema, aliases)
    progress.complete_step(f"Regulatory checks complete: {len(us)} FDA, {len(eu)} EMA")
    return us, eu, errors


def _catalogue(trial_names, products):
    brands = {}
    for generic, brand in products.items():
        normal = get_generic_name(generic)
        cleaned = clean_brand_name(brand, normal) if brand else None
        if cleaned:
            brands.setdefault(normal.lower(), cleaned)

    # Keep the trial index independent from the wider indication catalogue.
    exact = {name.lower() for name in trial_names}
    bases = {get_drug_base_name(name) for name in trial_names}
    approved = set(trial_names)
    seen = bases.copy()
    for name in dedupe_by_base_name(products):
        base = get_drug_base_name(name)
        if name.lower() not in exact and base not in seen:
            approved.add(name)
            seen.add(base)
    return approved, brands, exact, bases


def _fill_brands(names, brands, tools, sources):
    for name in names:
        if name.lower() in brands:
            continue
        for lookup in sources:
            brand = lookup(name, mcp_funcs=tools)
            if brand:
                cleaned = clean_brand_name(brand, name)
                if cleaned:
                    brands[name.lower()] = cleaned
                break


def _regulatory_report(synonyms, phases, fda, ema, errors, tools, progress):
    print("\n📈 Step 4: Creating pipeline visualization...")
    progress.start_step('visualization', "Creating pipeline visualization...")
    progress.update_step(0.1, "Normalizing drug names to generic (PubChem)...")
    us_trials = dedupe_and_normalize_drugs(fda)
    eu_trials = dedupe_and_normalize_drugs(ema)
    progress.update_step(0.3, "Searching for all approved drugs (DrugBank + EMA)...")
    us_products = get_all_fda_approved_for_indication(synonyms, tools)
    try:
        eu_products = get_all_ema_approved_for_indication(synonyms, tools)
    except Exception as exc:
        errors['indication_search'] = str(exc)
        eu_products = {}
    progress.update_step(0.5, "Building brand name mappings...")
    us, us_brands, us_exact, us_bases = _catalogue(us_trials, us_products)
    eu, eu_brands, eu_exact, eu_bases = _catalogue(eu_trials, eu_products)
    progress.update_step(0.6, "Looking up brand names (FDA, PubChem, EMA)...")
    _fill_brands(us, us_brands, tools, (
        get_brand_name_from_fda, get_brand_name_from_pubchem, get_brand_name_from_ema,
    ))
    _fill_brands(eu, eu_brands, tools, (get_brand_name_from_ema, get_brand_name_from_pubchem))
    progress.update_step(0.8, "Building regulatory status table...")
    status = build_regulatory_data(us, eu, us_brands, eu_brands, us_exact, us_bases, eu_exact, eu_bases)
    progress.update_step(0.9, "Building pipeline highlights...")
    if errors:
        status['ema_lookup_errors'] = errors
        status['summary'].update(ema=None, both=None)
        for drug in status['drugs']:
            if not drug['in_ema']:
                drug['in_ema'] = None
        return status, {}
    return status, build_pipeline_highlights(phases, us, eu)


def _industry_leaders(companies, approved):
    rows = [
        dict(row, company=name, phases=sorted(row['phases']), drugs=sorted(row['drugs']),
             approved_count=len(row['drugs'].intersection(approved)))
        for name, row in companies.items() if row['type'] == 'Industry'
    ]
    rows.sort(key=lambda row: (len(row['drugs']), row['trials']), reverse=True)
    return rows[:10]


def get_indication_drug_pipeline_breakdown(
    indication: str, sample_per_phase: int = None, skip_regulatory: bool = False,
    max_regulatory_checks: int = None, progress_callback=None, mcp_funcs=None,
) -> dict:
    """Summarise sampled trials and indication-wide approvals separately."""
    with ExitStack() as stack:
        tools = mcp_funcs or _connect(stack)
        progress = create_progress_tracker(callback=progress_callback, skip_regulatory=skip_regulatory)
        print(f"\n🔍 Analyzing drug pipeline for: {indication}")
        progress.start_step('init', f"Analyzing drug pipeline for: {indication}")
        progress.start_step('synonyms', "Resolving indication synonyms via NLM...")
        synonyms = resolve_indication_synonyms(indication, tools)
        condition = ' OR '.join(synonyms) if len(synonyms) > 1 else indication
        total, labels, membership = _discover(condition, sample_per_phase, tools, progress)
        phases, companies, sectors, names = _collect(labels, membership, tools, progress)
        fda, ema, errors = _check_approvals(
            names, synonyms, skip_regulatory, max_regulatory_checks, tools, progress,
        )
        status, highlights = _regulatory_report(synonyms, phases, fda, ema, errors, tools, progress)
        progress.complete_step("Analysis complete!")

    return {
        'indication': indication, 'synonyms_used': synonyms,
        'total_trials': total, 'sample_size': len(membership),
        'total_unique_drugs': len(names),
        'total_enrollment': sum(row['enrollment'] for row in companies.values()),
        'approved_drugs': fda, 'ema_approved_drugs': ema, 'ema_lookup_errors': errors,
        'regulatory_status': status, 'pipeline_highlights': highlights,
        'sponsor_breakdown': sectors,
        'phase_breakdown': {
            label: dict(row, unique_drugs=len(row['drugs']), drugs=sorted(row['drugs'])[:10])
            for label, row in phases.items()
        },
        'companies': _industry_leaders(companies, fda),
        'total_companies': len(companies),
    }


if __name__ == "__main__":
    # Parse command line arguments
    if len(sys.argv) < 2:
        print("Usage: python3 get_indication_drug_pipeline_breakdown.py <INDICATION> [SAMPLE_PER_PHASE] [--skip-regulatory] [--max-checks=N]")
        print("\nExamples:")
        print("  # Full analysis (all trials in each phase)")
        print("  python3 get_indication_drug_pipeline_breakdown.py 'obesity'")
        print("")
        print("  # Sample up to N trials per phase (faster)")
        print("  python3 get_indication_drug_pipeline_breakdown.py 'heart failure' 50")
        print("")
        print("  # Skip regulatory checks (fastest)")
        print("  python3 get_indication_drug_pipeline_breakdown.py 'obesity' 20 --skip-regulatory")
        print("")
        print("  # Limit regulatory checks to top 10 drugs")
        print("  python3 get_indication_drug_pipeline_breakdown.py 'obesity' 20 --max-checks=10")
        sys.exit(1)

    test_indication = sys.argv[1]

    # Parse options
    sample = None
    skip_regulatory = False
    max_checks = 20

    for arg in sys.argv[2:]:
        if arg == '--skip-regulatory':
            skip_regulatory = True
        elif arg.startswith('--max-checks='):
            max_checks = int(arg.split('=')[1])
        elif arg.isdigit():
            sample = int(arg)

    result = get_indication_drug_pipeline_breakdown(
        test_indication,
        sample_per_phase=sample,
        skip_regulatory=skip_regulatory,
        max_regulatory_checks=max_checks
    )

    print("\n" + "=" * 80)
    print("✅ PIPELINE ANALYSIS COMPLETE")
    print("=" * 80)
    coverage = 100 if result['sample_size'] == result['total_trials'] else int(100 * result['sample_size'] / result['total_trials'])
    print(f"Coverage: {result['sample_size']} of {result['total_trials']:,} trials ({coverage}%)")
    print(f"Identified {result['total_unique_drugs']} unique drug interventions")
    print(f"Target enrollment: {result['total_enrollment']:,} patients")
    if result["ema_lookup_errors"]:
        print("EMA results incomplete", result["ema_lookup_errors"])
    print(f"FDA approved: {len(result['approved_drugs'])} | EMA approved: {len(result['ema_approved_drugs'])}")
    sb = result['sponsor_breakdown']
    print(f"Sponsors: Industry={sb['Industry']}, Academic={sb['Academic']}, Government={sb['Government']}")
    print(f"Tracked {result['total_companies']} unique companies/sponsors")
    print("=" * 80)
