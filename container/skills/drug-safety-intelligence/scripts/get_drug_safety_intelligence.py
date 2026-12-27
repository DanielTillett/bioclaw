#!/usr/bin/env python3
"""Resolve a safety query, collect evidence and build the risk report."""

import argparse
import os
import re
import sys
from contextlib import ExitStack
from functools import partial
from typing import Any, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp_client import McpClient
from progress_tracker import create_progress_tracker
from target_biology import analyze_target_biology
from label_comparator import compare_labels
from trial_safety_scanner import scan_trial_safety_signals
from literature_synthesizer import synthesize_literature
from interaction_analyzer import analyze_interactions
from epidemiology_context import get_epidemiology_context
from risk_matrix_builder import build_risk_matrix
from visualization_utils import generate_full_report
from dynamic_vocabulary import (
    fetch_faers_top_aes,
    faers_terms_to_warning_vocabulary,
    faers_terms_to_ar_vocabulary,
    build_canonical_map_from_faers,
)


SERVERS = {
    'drugbank': ('drugbank_info', {
        'drugbank_search': {'method': 'search_by_target'},
    }),
    'fda': ('fda_info', {
        'fda_lookup': {'method': 'lookup_drug'},
    }),
    'ema': ('ema_info', {
        'ema_search': {'method': 'search_medicines'},
    }),
    'opentargets': ('opentargets_info', {
        'opentargets_search': {'method': 'search_targets'},
        'opentargets_get_target': {'method': 'get_target_details'},
        'opentargets_get_associations': {'method': 'get_target_disease_associations'},
    }),
    'ctgov': ('ct_gov_studies', {
        'ctgov_search': {'method': 'search'},
    }),
    'pubmed': ('pubmed_articles', {
        'pubmed_search': {'method': 'search_keywords'},
    }),
    'biorxiv': ('biorxiv_info', {
        'biorxiv_search': {'method': 'search_preprints'},
    }),
    'cdc': ('cdc_health_data', {
        'cdc_health_data': {},
    }),
    'chembl': ('chembl_info', {
        'chembl_drug_search': {'method': 'drug_search', 'search_type': 'molecule_name'},
        'chembl_get_mechanism': {'method': 'get_mechanism'},
        'chembl_target_search': {'method': 'target_search'},
        'chembl_get_admet': {'method': 'get_admet'},
    }),
}


def _close_client(client):
    try:
        client.close()
    except OSError as error:
        print(f"  Warning: Could not close {client.server_name} cleanly: {error}")


def _connect_clients(stack):
    functions = {}
    for name, (tool, methods) in SERVERS.items():
        try:
            client = McpClient(name)
            stack.callback(_close_client, client)
            client.connect()
        except Exception:
            continue  # Each source is optional.
        for key, defaults in methods.items():
            functions[key] = partial(client.call, tool, **defaults)
    print(f"  BioClaw MCP: {len(functions)} functions loaded")
    return functions


def _records(response, key):
    if not isinstance(response, dict):
        return []
    return [row for row in response.get(key) or [] if isinstance(row, dict)]


def _matching_id(rows, query, name_field, id_field):
    if not rows:
        return None
    match = next((row for row in rows if (row.get(name_field) or '').lower() == query.lower()), {})
    return match.get(id_field) or rows[0].get(id_field)


def _resolve_drugs_via_opentargets(
    opentargets_search_func, opentargets_get_target_func, target_name, min_phase=3
):
    """Keep one name per active ingredient, in the order returned by OpenTargets."""
    try:
        response = opentargets_search_func(method='search_targets', query=target_name, size=5)
        hits = _records((response or {}).get('data', {}).get('search'), 'hits')
        if not hits or not hits[0].get('id'):
            return []
        details = opentargets_get_target_func(method='get_target_details', id=hits[0]['id'])
        target = (details or {}).get('data', {}).get('target') or {}
        names = {}
        for row in _records(target.get('knownDrugs'), 'rows'):
            phase = row.get('phase')
            name = (row.get('prefName') or '').partition(' ')[0]
            if name and len(name) <= 80 and phase is not None and phase >= min_phase:
                names[name.lower()] = name[:1].upper() + name[1:].lower()
        return list(names.values())
    except Exception as error:
        print(f"  Warning: OpenTargets drug resolution failed: {error}")
        return []


def _resolve_drugs_from_drugbank(drugbank_search_func, target_name):
    try:
        response = drugbank_search_func(method='search_by_target', target=target_name, limit=20)
        return [row['name'] for row in _records(response, 'results')
                if row.get('name') and len(row['name']) <= 80]
    except Exception as error:
        print(f"  Warning: DrugBank target search failed: {error}")
        return []


def _with_peers(drug, peers):
    return [drug, *dict.fromkeys(peer for peer in peers if peer.lower() != drug.lower())]


def _resolve_drugs_from_name_drugbank(drugbank_search_func, drug_name):
    try:
        response = drugbank_search_func(method='search_by_name', query=drug_name, limit=3)
        identifier = _matching_id(_records(response, 'results'), drug_name, 'name', 'drugbank_id')
        if not identifier:
            return [drug_name]
        details = drugbank_search_func(method='get_drug_details', drugbank_id=identifier)
        targets = (details or {}).get('drug', {}).get('targets')
        if targets and isinstance(targets, list):
            target = targets[0]
            if isinstance(target, dict):
                target = target.get('name', target.get('gene_name'))
            if isinstance(target, str) and target:
                return _with_peers(drug_name, _resolve_drugs_from_drugbank(drugbank_search_func, target))
    except Exception as error:
        print(f"  Warning: Drug peer resolution failed: {error}")
    return [drug_name]


def _chembl_target(functions, drug):
    response = functions['chembl_drug_search'](
        method='drug_search', search_type='molecule_name', query=drug, limit=3
    )
    identifier = _matching_id(_records(response, 'results'), drug, 'pref_name', 'molecule_chembl_id')
    if not identifier:
        return None, None
    details = functions['chembl_get_mechanism'](method='get_mechanism', chembl_id=identifier)
    mechanisms = _records(details, 'mechanisms')
    if not mechanisms:
        return None, None

    mechanism = mechanisms[0]
    target_id = mechanism.get('target_chembl_id')
    search = functions.get('chembl_target_search')
    target_name = None
    if target_id and search:
        targets = _records(search(method='target_search', query=target_id, limit=1), 'targets')
        if targets:
            components = _records(targets[0], 'target_components')
            target_name = next((row['accession'] for row in components if row.get('accession')),
                               targets[0].get('pref_name'))
    return target_name, mechanism.get('mechanism_of_action')


ACTION = r'(?:inhibitor|agonist|antagonist|blocker|modulator)'


def _drug_peers(functions, drug, lookup, tracker):
    resolved = None
    if functions.get('chembl_drug_search') and functions.get('chembl_get_mechanism'):
        tracker.update_step(0.2, f"Looking up {drug} mechanism via ChEMBL...")
        try:
            target, mechanism = _chembl_target(functions, drug)
            if lookup and target:
                tracker.update_step(0.5, f"Found target '{target}', searching peers...")
                resolved = target
                names = _with_peers(drug, lookup(target))
                if len(names) > 1:
                    return names, resolved
            if lookup and mechanism:
                action = re.sub(r'\s*' + ACTION + '$', '', mechanism, flags=re.I).strip()
                if len(action) > 3:
                    tracker.update_step(0.6, f"Trying MoA: '{action}'...")
                    resolved = action
                    names = _with_peers(drug, lookup(action))
                    if len(names) > 1:
                        return names, resolved
        except Exception as error:
            print(f"  Warning: ChEMBL peer resolution failed: {error}")

    if functions.get('drugbank_search'):
        tracker.update_step(0.6, "Trying DrugBank for peers...")
        return _resolve_drugs_from_name_drugbank(functions['drugbank_search'], drug), resolved
    return [drug], resolved


def _resolve_query(functions, drug, target, category, tracker):
    tracker.start_step('drug_resolution', "Resolving drug/target to drug list...")
    search = functions.get('opentargets_search')
    details = functions.get('opentargets_get_target')
    lookup = partial(_resolve_drugs_via_opentargets, search, details) if search and details else None
    resolved = target or category
    if resolved:
        description = f"Target: {target}" if target else f"Class: {category}"
        term = target or re.sub(' ' + ACTION + 's?$', '', category, flags=re.I).strip()
        names = []
        if lookup:
            tracker.update_step(0.2, f"Searching OpenTargets for {term} drugs...")
            names = lookup(term)
        if not names and functions.get('drugbank_search'):
            tracker.update_step(0.5, "OpenTargets empty, trying DrugBank..." if target else "Trying DrugBank...")
            names = _resolve_drugs_from_drugbank(functions['drugbank_search'], resolved)
        relation = 'targeting' if target else 'in class'
        tracker.update_step(0.8, f"Found {len(names)} drugs {relation} {resolved}")
        names = names or [drug or resolved]
    else:
        description = f"Drug: {drug}"
        names, resolved = _drug_peers(functions, drug, lookup, tracker)
        tracker.update_step(0.8, f"Found {len(names)} drugs (including class peers)")
    tracker.complete_step(f"Resolved {len(names)} drugs: {', '.join(names[:8])}")
    return dict(drug_name=drug, target_name=target, drug_class=category, resolved_target=resolved,
                drug_names=names, query_description=description)


def _vocabulary(fda, names):
    terms = []
    if fda:
        try:
            terms = fetch_faers_top_aes(fda, names, limit=50)
            if terms:
                return (terms, faers_terms_to_warning_vocabulary(terms),
                        faers_terms_to_ar_vocabulary(terms), build_canonical_map_from_faers(terms))
        except Exception as error:
            print(f"  Warning: FAERS vocabulary build failed: {error}")
    return terms, None, None, None


def _finish(query, tracker, evidence, terms, canonical):
    tracker.start_step('risk_matrix', "Building risk matrix...")
    matrix = build_risk_matrix(**evidence, canonical_map=canonical, faers_terms=terms)
    tracker.update_step(0.5, "Generating report...")
    report = generate_full_report(input_summary=query, **evidence, risk_matrix=matrix)
    tracker.complete_step("Analysis complete!")
    print(report)
    return {
        'input_summary': query,
        'target_biology': evidence['target_biology'],
        'label_comparison': evidence['label_data'],
        'trial_signals': evidence['trial_signals'],
        'literature': evidence['literature_data'],
        'interactions': evidence['interaction_data'],
        'epidemiology': evidence['epidemiology_data'],
        'risk_matrix': matrix, 'recommendations': matrix.get('recommendations', []),
        'visualization': report,
    }


def get_drug_safety_intelligence(
    drug_name: str = None,
    target_name: str = None,
    drug_class: str = None,
    include_target_biology: bool = True,
    include_label_comparison: bool = True,
    include_trial_signals: bool = True,
    include_literature: bool = True,
    include_interactions: bool = True,
    include_epidemiology: bool = False,
    mcp_funcs: Optional[Dict] = None,
    progress_callback=None,
) -> Dict[str, Any]:
    """Build a safety report. Only clients opened here are closed here."""
    if not (target_name or drug_name or drug_class):
        return {'error': 'Must provide drug_name, target_name, or drug_class'}

    tracker = create_progress_tracker(callback=progress_callback, include_epidemiology=include_epidemiology)

    def skip(step, label, source):
        tracker.start_step(step, f"Skipping {label} (no {source})")
        tracker.complete_step(f"Skipped: {source} not available")

    with ExitStack() as stack:
        functions = mcp_funcs or _connect_clients(stack)
        query = _resolve_query(functions, drug_name, target_name, drug_class, tracker)
        names, target = query['drug_names'], query['resolved_target']
        evidence = dict(target_biology=None, label_data=None, trial_signals=None,
                        literature_data=None, interaction_data=None, epidemiology_data=None)
        search = functions.get('opentargets_search')
        if include_target_biology and target and search:
            evidence['target_biology'] = analyze_target_biology(
                opentargets_search_func=search,
                opentargets_get_target_func=functions.get('opentargets_get_target') or search,
                opentargets_get_associations_func=functions.get('opentargets_get_associations'),
                target_name=target, tracker=tracker,
            )
        elif include_target_biology:
            skip('target_biology', 'target biology', 'OpenTargets')

        fda = functions.get('fda_lookup')
        terms, warnings, reactions, canonical = _vocabulary(fda, names)
        if include_label_comparison and fda:
            evidence['label_data'] = compare_labels(
                fda_lookup_func=fda, ema_search_func=functions.get('ema_search'), drug_names=names,
                tracker=tracker, faers_warning_stems=warnings, faers_ar_terms=reactions,
            )
        elif include_label_comparison:
            skip('label_comparison', 'labels', 'FDA')

        context = dict(drug_names=names, target_name=target, tracker=tracker)
        if include_trial_signals and functions.get('ctgov_search'):
            evidence['trial_signals'] = scan_trial_safety_signals(
                ctgov_search_func=functions['ctgov_search'], **context
            )
        elif include_trial_signals:
            skip('trial_signals', 'trials', 'CT.gov')
        if include_literature and functions.get('pubmed_search'):
            evidence['literature_data'] = synthesize_literature(
                pubmed_search_func=functions['pubmed_search'],
                biorxiv_search_func=functions.get('biorxiv_search'), **context,
            )
        elif include_literature:
            skip('literature', 'literature', 'PubMed')

        if include_interactions and (functions.get('drugbank_search') or functions.get('chembl_get_admet')):
            evidence['interaction_data'] = analyze_interactions(
                drugbank_search_func=functions.get('drugbank_search'), drug_names=names, tracker=tracker,
                chembl_get_admet_func=functions.get('chembl_get_admet'),
                chembl_drug_search_func=functions.get('chembl_drug_search'),
                chembl_get_mechanism_func=functions.get('chembl_get_mechanism'),
            )
        elif include_interactions:
            tracker.start_step('interactions', "Skipping interactions (no DrugBank or ChEMBL)")
            tracker.complete_step("Skipped: No interaction data sources available")

        cdc, who = functions.get('cdc_health_data'), functions.get('who_health_data')
        if include_epidemiology and (cdc or who):
            labels = evidence['label_data'] or {}
            trials = evidence['trial_signals'] or {}
            events = [row.get('event', '') for row in labels.get('class_effects', [])[:5]]
            events.extend(row.get('reason', '') for row in trials.get('safety_signals', [])[:5])
            evidence['epidemiology_data'] = get_epidemiology_context(
                cdc_health_data_func=cdc, who_health_data_func=who, adverse_events=events, tracker=tracker
            )
        return _finish(query, tracker, evidence, terms, canonical)


def main():
    parser = argparse.ArgumentParser(
        description='Drug Safety Intelligence Analysis',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python get_drug_safety_intelligence.py "BTK"
  python get_drug_safety_intelligence.py --drug ibrutinib
  python get_drug_safety_intelligence.py --target "GLP-1 receptor"
  python get_drug_safety_intelligence.py --drug-class "checkpoint inhibitors"
  python get_drug_safety_intelligence.py "BTK" --include-epidemiology
        """
    )

    parser.add_argument('query', type=str, nargs='*',
                        help='Target name, drug name, or class (positional)')
    parser.add_argument('--drug', type=str, help='Drug name')
    parser.add_argument('--target', type=str, help='Target name')
    parser.add_argument('--drug-class', type=str, help='Drug class name')
    parser.add_argument('--include-epidemiology', action='store_true',
                        help='Include epidemiology context (CDC/WHO)')
    parser.add_argument('--no-target-biology', action='store_true')
    parser.add_argument('--no-labels', action='store_true')
    parser.add_argument('--no-trials', action='store_true')
    parser.add_argument('--no-literature', action='store_true')
    parser.add_argument('--no-interactions', action='store_true')

    args = parser.parse_args()

    # Resolve positional args
    target_name = args.target
    if not (target_name or args.drug or args.drug_class):
        target_name = ' '.join(args.query)
        if not target_name:
            parser.error("Must provide a target, drug, or drug class")

    def progress_printer(pct, msg):
        print(f"[{pct:3d}%] {msg}")

    print(f"\n{'=' * 80}")
    print("DRUG SAFETY INTELLIGENCE ANALYSIS")
    print(f"{'=' * 80}\n")

    # BioClaw: mcp_funcs=None triggers auto-init via McpClient
    result = get_drug_safety_intelligence(
        drug_name=args.drug,
        target_name=target_name,
        drug_class=args.drug_class,
        include_target_biology=not args.no_target_biology,
        include_label_comparison=not args.no_labels,
        include_trial_signals=not args.no_trials,
        include_literature=not args.no_literature,
        include_interactions=not args.no_interactions,
        include_epidemiology=args.include_epidemiology,
        progress_callback=progress_printer,
    )

    if 'error' in result:
        print(f"\nError: {result['error']}")
        sys.exit(1)

    # Summary stats
    rm = result.get('risk_matrix', {})
    summary = rm.get('summary', {})
    print(f"\n{'=' * 80}")
    print("ANALYSIS COMPLETE")
    print(f"Risks: {summary.get('total_risks_identified', 0)} total "
          f"({summary.get('high_risk_count', 0)} HIGH, "
          f"{summary.get('moderate_risk_count', 0)} MODERATE, "
          f"{summary.get('low_risk_count', 0)} LOW)")
    print(f"{'=' * 80}")



if __name__ == '__main__':
    main()
