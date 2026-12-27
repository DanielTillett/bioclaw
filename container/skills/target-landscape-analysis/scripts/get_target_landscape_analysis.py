#!/usr/bin/env python3
"""Combine target, drug, trial, company and safety data into a landscape report."""

import os
import sys
from contextlib import ExitStack
from functools import partial
from typing import Any, Dict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from company_utils import aggregate_by_company
from deduplication_utils import add_data_quality_indicators, deduplicate_drugs
from drug_utils import (
    classify_drugs_by_status, filter_active_drugs, get_drug_details_batch,
    search_drugs_hybrid, summarize_drug_discovery,
)
from mcp_client import McpClient
from regulatory_utils import get_regulatory_status_batch
from safety_utils import aggregate_class_wide_safety, get_safety_profile_batch
from target_utils import get_druggability_assessment, get_genetic_validation, resolve_target_identity
from trial_utils import (
    aggregate_trials_by_drug, generate_trial_intelligence_summary, get_phase_distribution_summary,
)
from visualization_utils import (
    create_progress_printer, format_summary_stats, generate_ascii_visualization, generate_radial_chart_data,
)


def _connect(stack):
    tools = {}
    for server, tool, methods in (
        ('opentargets', 'opentargets_info', {
            'opentargets_search': 'search_targets',
            'opentargets_get_target': 'get_target_details',
            'opentargets_get_associations': 'get_target_disease_associations',
        }),
        ('drugbank', 'drugbank_info', {
            'drugbank_search_by_target': 'search_by_target',
            'drugbank_get_drug': 'get_drug_details',
            'drugbank_search_by_indication': 'search_by_indication',
        }),
        ('ctgov', 'ct_gov_studies', {'ctgov_search': 'search', 'ctgov_get_study': 'get'}),
        ('fda', 'fda_info', {'fda_lookup': 'lookup_drug'}),
        ('ema', 'ema_info', {'ema_search': 'search_medicines'}),
    ):
        try:
            client = stack.enter_context(McpClient(server))
        except Exception as exc:
            print(f"  Warning: {server}: {exc}", file=sys.stderr)
            continue
        for key, method in methods.items():
            tools[key] = partial(client.call, tool, method=method)
    print(f"  BioClaw MCP: {len(tools)} functions loaded")
    return tools


def _discover(tools, target, validation, limit, report):
    gene = target['gene_symbol']
    report(25, f"Searching for drugs targeting {gene}...")
    associations = (validation or {}).get('key_associations') or []
    search = search_drugs_hybrid(
        drugbank_search_by_target=tools.get('drugbank_search_by_target'),
        drugbank_get_drug_details=tools.get('drugbank_get_drug'),
        drugbank_search_by_indication=tools.get('drugbank_search_by_indication'),
        opentargets_get_target_details=tools.get('opentargets_get_target'),
        ctgov_search=tools.get('ctgov_search'), ctgov_get_study=tools.get('ctgov_get_study'),
        gene_symbol=gene, target_name=target['official_name'], target_id=target['ensembl_id'],
        key_indications=[row['disease'] for row in associations[:3]], max_drugs=limit,
    )
    if 'error' in search:
        return search

    source = search.get('source', 'unknown')
    strategy = search.get('strategy', 'unknown')
    report(30, f"Found {search['total']} drugs (strategy: {strategy})")
    rows = search['drugs']
    if source == 'drugbank':
        report(35, "Fetching detailed drug information...")
        rows = get_drug_details_batch(
            tools.get('drugbank_get_drug'), rows, max_details=limit,
            target_gene=gene, target_name=target['official_name'], classify=True,
        )
    else:
        label = 'Open Targets' if source == 'open_targets' else 'trial-derived'
        report(35, f"Processing {label} drug data...")
    report(40, f"Retrieved details for {len(rows)} drugs")

    filtered = filter_active_drugs(rows)
    active = filtered['active_drugs']
    counts = filtered['excluded_counts']
    excluded = filtered['total_excluded']
    report(42, f"Filtered to {len(active)} active drugs (excluded {excluded}: "
               f"{counts['withdrawn']} withdrawn, {counts['illicit']} illicit, "
               f"{counts['nutraceutical']} nutraceutical, {counts['vet_only']} vet-only)")
    report(43, "Deduplicating drugs across data sources...")
    unique = deduplicate_drugs(active, threshold=0.85)
    removed = len(active) - len(unique)
    if removed:
        report(44, f"Deduplicated {removed} duplicate drugs, {len(unique)} unique drugs remain")
    else:
        report(44, f"No duplicates found, {len(unique)} unique drugs")
    report(45, "Calculating data quality metrics...")
    drugs = add_data_quality_indicators(unique)
    status = summarize_drug_discovery(classify_drugs_by_status(drugs), len(drugs))['by_status']
    summary = {
        'total_drugs_found': len(rows), 'total_drugs': len(drugs),
        'drugs_excluded': excluded, 'excluded_breakdown': counts,
        **{name: status[name] for name in ('approved', 'investigational', 'experimental')},
        'drug_discovery_source': source, 'drug_discovery_tier': search.get('tier'),
        'drug_discovery_strategy': strategy, 'duplicates_removed': removed,
        **_quality_summary(drugs),
    }
    # The radial chart uses active records before cross-source deduplication.
    return {'active': active, 'drugs': drugs, 'summary': summary}


def _quality_summary(drugs):
    quality = [drug.get('data_quality', {}) for drug in drugs]
    scores = [row.get('confidence_score', 0) for row in quality]
    return {
        'high_quality_drugs': sum(score >= 0.85 for score in scores),
        'medium_quality_drugs': sum(0.70 <= score < 0.85 for score in scores),
        'low_quality_drugs': sum(score < 0.70 for score in scores),
        'deduplicated_drugs': sum(bool(row.get('is_deduplicated')) for row in quality),
        'avg_confidence_score': round(sum(scores) / len(scores), 2) if scores else 0,
    }


def _company_report(tools, drugs, trials, report):
    report(77, "Checking FDA/EMA approval status...")
    approvals = get_regulatory_status_batch(
        tools.get('fda_lookup'), tools.get('ema_search'), drugs, include_fda=True, include_ema=True,
    )
    totals = approvals['summary']
    report(78, f"Found {totals['fda_approved']} FDA approved, {totals['ema_approved']} EMA approved")
    report(79, "Aggregating drugs by company...")
    companies = aggregate_by_company(
        drugs, regulatory_batch=approvals, trials_by_drug=trials, get_study_func=tools.get('ctgov_get_study'),
    )
    report(80, f"Found {companies['summary']['total_companies']} companies")
    return approvals, companies


def _safety_report(tools, drugs, target, report):
    report(81, "Analyzing safety profiles (FAERS adverse events)...")
    safety = get_safety_profile_batch(
        tools.get('fda_lookup'), drugs, include_adverse_events=True, include_warnings=True,
    )
    signals = aggregate_class_wide_safety(safety, target_name=target['gene_symbol'] or target['official_name'])
    safety['class_wide_safety'] = signals
    report(82, f"Safety data: {safety['summary']['drugs_with_adverse_event_data']} "
               f"with AE data, {signals['total_reaction_reports']:,} total reaction reports")
    return safety


def _features(approvals, companies, safety):
    completed = ['Target resolution', 'Genetic validation', 'Drug discovery', 'Clinical trials']
    pending = []
    current = 'Phase 1'
    for name, data, phase in (
        ('Regulatory status', approvals, 2),
        ('Company analysis', companies, 2),
        ('Safety profiling', safety, 3),
    ):
        if data:
            completed.append(name)
            current = 'Phase 3 (Complete)' if phase == 3 else 'Phase 2'
        else:
            pending.append(f"{name} (Phase {phase})")
    return dict(current=current, completed=completed, pending=pending)


def get_target_landscape_analysis(
    target_name: str = None,
    gene_symbol: str = None,
    include_genetic_validation: bool = True,
    include_company_positioning: bool = True,
    include_safety_analysis: bool = True,
    max_drugs: int = None,
    max_trials_per_drug: int = None,
    progress_callback=None,
    mcp_funcs: Dict[str, Any] = None,
) -> Dict[str, Any]:
    """Resolve a target and report active drugs and associated trials."""
    if not target_name and not gene_symbol:
        raise ValueError("Must provide either target_name or gene_symbol")
    report = progress_callback or (lambda percent, message: None)
    with ExitStack() as stack:
        tools = mcp_funcs or _connect(stack)
        search = tools.get('opentargets_search')
        if not search:
            return {'error': 'Open Targets search function not available'}
        report(0, "Starting target landscape analysis...")
        report(5, "Resolving target identity via Open Targets...")
        identity = resolve_target_identity(search, target_name=target_name, gene_symbol=gene_symbol)
        if 'error' in identity:
            return {'error': identity['error']}
        gene, name = identity['gene_symbol'], identity['official_name']
        identifier = identity['ensembl_id']
        report(10, f"Target resolved: {gene} ({name})")
        report(12, "Assessing druggability...")
        target = {
            'official_name': name, 'gene_symbol': gene, 'ensembl_id': identifier,
            'uniprot_id': identity.get('uniprot_id'), 'target_class': identity['target_class'],
            'druggability_assessment': get_druggability_assessment(tools.get('opentargets_get_target'), identifier),
        }
        validation = None
        if include_genetic_validation:
            report(15, "Analyzing genetic validation...")
            validation = get_genetic_validation(tools.get('opentargets_get_associations'), identifier, top_n=5)
            report(20, f"Genetic validation score: {validation['overall_score']}")

        discovery = _discover(tools, target, validation, 1000 if max_drugs is None else max_drugs, report)
        if 'error' in discovery:
            return {'error': discovery['error']}
        drugs = discovery['drugs']
        report(45, f"Searching clinical trials for {len(drugs)} drugs...")
        trials = aggregate_trials_by_drug(
            tools.get('ctgov_search'), drugs,
            max_trials_per_drug=1000 if max_trials_per_drug is None else max_trials_per_drug,
        )
        total = trials['summary']['total_trials']
        by_drug = trials['trials_by_drug']
        phases = trials['phase_distribution']
        report(75, f"Found {total} total trials")
        intelligence = generate_trial_intelligence_summary(by_drug, phases, total)
        approvals = companies = None
        if include_company_positioning:
            approvals, companies = _company_report(tools, drugs, by_drug, report)
        safety = _safety_report(tools, drugs, target, report) if include_safety_analysis else None

    report(86, "Building competitive landscape summary...")
    summary = discovery['summary']
    summary.update(
        total_trials=total, drugs_with_trials=trials['summary']['drugs_with_trials'],
        fda_approved=approvals['summary']['fda_approved'] if approvals else 0,
        ema_approved=approvals['summary']['ema_approved'] if approvals else 0,
        total_companies=companies['summary']['total_companies'] if companies else 0,
        drugs_with_safety_data=safety['summary']['drugs_with_adverse_event_data'] if safety else 0,
        drugs_with_boxed_warnings=safety['summary']['drugs_with_boxed_warnings'] if safety else 0,
    )
    landscape = {
        'summary': summary, 'drugs': drugs, 'phase_distribution': get_phase_distribution_summary(phases),
        'trials_by_drug': by_drug, 'trial_intelligence': intelligence,
    }
    report(88, "Generating radial chart visualization data...")
    chart = generate_radial_chart_data(drugs=discovery['active'], trials_by_drug=by_drug)
    report(90, "Generating visualization...")
    visual = generate_ascii_visualization(
        target_summary=target, genetic_validation=validation, competitive_landscape=landscape,
        company_analysis=companies, safety_analysis=safety,
    )
    report(100, "Analysis complete!")
    return {
        'query_parameters': {
            'target_name': target_name, 'gene_symbol': gene_symbol,
            'resolved_gene': gene, 'resolved_name': name,
        },
        'target_summary': target, 'genetic_validation': validation,
        'competitive_landscape': landscape, 'regulatory_status': approvals,
        'company_analysis': companies, 'safety_analysis': safety,
        'visualization': visual, 'phase_implementation': _features(approvals, companies, safety),
        'radial_chart': chart,
    }


# CLI execution
if __name__ == "__main__":
    import sys
    import argparse

    parser = argparse.ArgumentParser(
        description='Target Landscape Analysis - Comprehensive competitive intelligence',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python get_target_landscape_analysis.py GLP1R
  python get_target_landscape_analysis.py "GLP-1 receptor"
  python get_target_landscape_analysis.py EGFR --no-phase3
  python get_target_landscape_analysis.py PD-1
        """
    )

    parser.add_argument('target', type=str, nargs='+',
                        help='Target name or gene symbol (e.g., GLP1R, "GLP-1 receptor")')
    parser.add_argument('--no-phase2', action='store_true',
                        help='Disable Phase 2 (regulatory status + company analysis)')
    parser.add_argument('--no-phase3', action='store_true',
                        help='Disable Phase 3 (safety profiling)')

    args = parser.parse_args()

    target_input = " ".join(args.target)

    print(f"\n{'='*80}")
    print("TARGET LANDSCAPE ANALYSIS - COMPLETE (Phases 1-3)")
    print(f"{'='*80}\n")

    result = get_target_landscape_analysis(
        target_name=target_input,
        include_company_positioning=not args.no_phase2,  # Enable Phase 2
        include_safety_analysis=not args.no_phase3,  # Enable Phase 3
        progress_callback=create_progress_printer()
    )

    if 'error' in result:
        print(f"\nError: {result['error']}")
        sys.exit(1)

    print("\n" + result['visualization'])
    print(format_summary_stats(result))

    phase_msg = result['phase_implementation']['current']
    print("\n" + "="*80)
    print(f"{phase_msg} Implementation Complete!")
    print("="*80)
