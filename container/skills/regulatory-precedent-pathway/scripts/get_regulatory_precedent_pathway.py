#!/usr/bin/env python3
"""Build a regulatory strategy brief from regional approvals and trial evidence."""

import argparse
import os
import sys
from functools import partial
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from regulatory_constants import DEFAULT_REGIONS
from progress_tracker import create_progress_tracker
from precedent_finder import find_precedents
from trial_benchmarker import build_trial_benchmarks
from pathway_analyzer import analyze_pathways
from designations_analyzer import analyze_designations
from patent_scanner import scan_patent_landscape
from visualization_utils import generate_report


def get_regulatory_precedent_pathway(
    indication: str,
    modality: str = None,
    target_regions: List[str] = None,
    drug_name: str = None,
    phase: str = None,
    include_pathway_analysis: bool = True,
    include_designations: bool = True,
    include_patents: bool = True,
    include_rwe: bool = False,
    include_epidemiology: bool = False,
    mcp_funcs: Optional[Dict] = None,
    progress_callback=None,
) -> Dict[str, Any]:
    """Run the requested analyses using only the supplied sources."""
    regions = list(DEFAULT_REGIONS) if target_regions is None else target_regions
    report = {
        'indication': indication or '',
        'modality': modality or 'Not specified',
        'target_regions': regions,
        'mode': 'error',
    }
    if not indication or not indication.strip():
        message = 'No indication provided. Please specify a disease or condition'
        return {
            **report, 'target_regions': regions or list(DEFAULT_REGIONS),
            'error': message + '.', 'visualization': f'ERROR: {message} to analyze.',
            'provenance': [],
        }

    tracker = create_progress_tracker(progress_callback, include_rwe, include_epidemiology)
    query = dict(indication=indication, mcp_funcs=mcp_funcs or {})
    tracker.start_step('precedent_discovery', f"Phase 1: Searching for approved precedents in {indication}...")
    discovery = find_precedents(**query, target_regions=regions, progress_callback=tracker.update_step)
    mode = discovery['mode']
    report.update(mode=mode, precedent_data=discovery)
    tracker.complete_step(f"Found {discovery['unique_drug_count']} unique drugs ({mode} mode)")

    if mode == 'no_precedent':
        tracker.update_step(0.8, "Switching to no-precedent mode: building trial benchmarks...")
        benchmarks = build_trial_benchmarks(
            **query, progress_callback=lambda fraction, msg: tracker.update_step(0.8 + 0.2 * fraction, msg)
        )
        report['benchmark_data'] = benchmarks
        tracker.complete_step(f"Built {benchmarks.get('total_found', 0)} trial benchmarks")

    drugs = discovery.get('precedents', [])
    if include_patents and drugs:
        tracker.start_step('patent_scan', "Phase 1.5: Scanning patent landscape...")
        patents = scan_patent_landscape(
            precedents=drugs, mcp_funcs=query['mcp_funcs'], progress_callback=tracker.update_step
        )
        report['patent_data'] = patents
        tracker.complete_step(
            f"Scanned {len(patents.get('drug_patents', []))} drugs: "
            f"{patents.get('active_patent_count', 0)} with active patents, "
            f"{patents.get('active_exclusivity_count', 0)} with active exclusivity"
        )

    context = dict(query, modality=modality, target_regions=regions, precedents=drugs)
    if include_pathway_analysis:
        tracker.start_step('pathway_analysis', "Phase 2: Analyzing submission pathways...")
        report['pathway_data'] = analyze_pathways(**context)
        tracker.complete_step("Pathway analysis complete")
    if include_designations:
        tracker.start_step('designations', "Phase 3: Analyzing designations & special considerations...")
        report['designation_data'] = analyze_designations(
            **context, progress_callback=tracker.update_step,
            search_terms=discovery.get('search_terms', [indication]),
        )
        tracker.complete_step("Designation analysis complete")

    for enabled, key, message, label in (
        (include_rwe, 'rwe', 'Phase 4: Gathering real-world evidence context...', 'RWE context'),
        (include_epidemiology, 'epidemiology', 'Phase 5: Gathering epidemiology data...', 'Epidemiology'),
    ):
        if enabled:
            tracker.start_step(key, message)
            report[key + '_data'] = {'status': 'not_implemented'}
            tracker.complete_step(f"{label}: not yet implemented")

    tracker.start_step('report', "Generating regulatory strategy brief...")
    report['visualization'] = generate_report(report)
    tracker.complete_step("Report generated")
    return report


def _close_clients(clients):
    for client in clients.values():
        try:
            client.close()
        except OSError as error:
            print(f"  Warning: Could not close MCP client cleanly: {error}")


def _build_bioclaw_mcp_funcs():
    from mcp_client import McpClient

    servers = {
        'fda': ('fda_info', {'fda_search': 'lookup_drug', 'fda_get_patent_exclusivity': 'get_patent_exclusivity'}),
        'ema': ('ema_info', {'ema_search': 'search_medicines'}),
        'ctgov': ('ct_gov_studies', {'ctgov_search': 'search'}),
        'nlm': ('nlm_ct_codes', {'nlm_search_codes': 'conditions'}),
        'opentargets': ('opentargets_info', {'opentargets_search': 'search_diseases'}),
    }
    clients, functions = {}, {}
    for name, (tool, methods) in servers.items():
        try:
            clients[name] = client = McpClient(name)
            client.connect()
        except Exception as error:
            print(f"  Warning: {name} MCP not available: {error}")
            if name in clients:
                _close_clients({name: clients.pop(name)})
            continue
        for key, method in methods.items():
            functions[key] = partial(client.call, tool, method=method)
    print(f"BioClaw MCP: loaded {len(functions)} functions")
    return functions, clients


def main():
    parser = argparse.ArgumentParser(description="Regulatory Precedent & Pathway Analyzer")
    parser.add_argument("indication", help="Disease/condition to analyze")
    parser.add_argument("--modality", default=None, help="Drug modality (small molecule, biologic, etc.)")
    parser.add_argument("--regions", default="US,EU", help="Comma-separated regions")
    parser.add_argument("--no-pathways", action="store_true", help="Skip pathway analysis")
    parser.add_argument("--no-designations", action="store_true", help="Skip designation analysis")

    args = parser.parse_args()
    regions = [r.strip() for r in args.regions.split(",")]

    def progress(pct, msg):
        print(f"  [{pct:3d}%] {msg}")

    functions, clients = _build_bioclaw_mcp_funcs()
    try:
        result = get_regulatory_precedent_pathway(
            args.indication, args.modality, regions,
            include_pathway_analysis=not args.no_pathways,
            include_designations=not args.no_designations,
            mcp_funcs=functions, progress_callback=progress,
        )
    finally:
        _close_clients(clients)
    print("\n" + result['visualization'])


if __name__ == '__main__':
    main()
