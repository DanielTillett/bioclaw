#!/usr/bin/env python3
import re
import sys
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, Dict, List

# Resolve the sibling skill even when launched outside the checkout.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'company-pipeline-breakdown' / 'scripts'))

# BioClaw adaptation: MCP functions via McpClient
from mcp_client import McpClient

# Import comprehensive pipeline skill
from get_company_pipeline_breakdown import get_company_pipeline_breakdown

from progress_tracker import create_progress_tracker

# Import constants and utilities from refactored modules
from swot_constants import (
    NON_DRUG_ITEMS,
)
from market_collector import (
    get_market_performance,
    get_peer_comparison,
)
from financial_collector import (
    get_financial_data,
)
from regulatory_products import (
    get_approved_products,
    get_patent_data,
    get_ema_products,
)
from swot_categorizer import categorize_swot
from report_formatter import format_swot_report

def _trial_counts(groups):
    return {name: group.get('trials', 0) for name, group in groups.items()}


def _normalize_drug_name(name: str) -> str:
    """Normalize drug name by stripping dose/formulation suffixes.

    Collapses dose-level entries like 'CV09070101 5μg' and 'CV09070101 12μg'
    into the base drug name 'CV09070101'. Also normalizes Greek characters.
    """
    normalized = name.translate(str.maketrans('ΜμΓαβγδ', 'MuGabgd'))

    # Strip trailing dose patterns: "5μg", "12 mcg", "100mg", "0.5 mL", etc.
    normalized = re.sub(
        r'\s+[\d.]+\s*(?:mg|mcg|ug|Mg|μg|ΜG|ml|mL|g|kg|IU|U|units?)\s*$',
        '', normalized, flags=re.IGNORECASE
    ).strip()

    return normalized


def _extract_lead_drugs(drugs: Dict) -> List[Dict]:
    """Extract lead drugs with trial counts and highest phase from drugs dict.

    Deduplicates dose-level entries (e.g., 'CV09070101 5μg' and 'CV09070101 12μg')
    by merging them into a single entry with combined trial counts.
    """
    # First pass: collect and merge dose-level duplicates
    merged: Dict[str, Dict] = {}  # normalized_name -> merged drug_data

    for drug_name, drug_data in drugs.items():
        # Filter out non-drug items (PK probes, trial title noise, placebo, etc.)
        if drug_name.lower() in NON_DRUG_ITEMS:
            continue
        # Skip very short names (likely parsing artifacts)
        if len(drug_name) < 3:
            continue

        # Get highest phase (Phase 3 > Phase 2 > Phase 1)
        phases = drug_data.get('phases', [])
        if not phases:
            continue

        base_name = _normalize_drug_name(drug_name)
        if len(base_name) < 3:
            continue

        if base_name in merged:
            # Merge into existing entry
            existing = merged[base_name]
            existing['trial_count'] += drug_data.get('total_trials', 0)
            existing['phases'].update(phases)
            # Keep richer indication list
            for ind in drug_data.get('indications', []):
                if ind and ind not in existing['indications']:
                    existing['indications'].append(ind)
        else:
            merged[base_name] = {
                'name': base_name,
                'trial_count': drug_data.get('total_trials', 0),
                'phases': set(phases),
                'indications': list(drug_data.get('indications', [])),
            }

    # Second pass: build lead_drugs list
    phase_order = {'Phase 4': 4, 'Phase 3': 3, 'Phase 2': 2, 'Phase 1': 1}
    lead_drugs = []
    for entry in merged.values():
        highest_phase = max(entry['phases'], key=lambda p: phase_order.get(p, 0))
        indication = entry['indications'][0] if entry['indications'] else 'Unknown'
        lead_drugs.append({
            'name': entry['name'],
            'trial_count': entry['trial_count'],
            'highest_phase': highest_phase,
            'indication': indication,
            'reason': None  # Not available from pipeline skill
        })

    # Sort by trial count and take top drugs
    lead_drugs.sort(key=lambda x: x['trial_count'], reverse=True)
    return lead_drugs[:10]  # Return top 10


def _clinical_data(pipeline):
    trials = pipeline.get('total_active_trials', 0)
    phases = pipeline.get('phase_summary', {})
    drugs = pipeline.get('drugs', {})
    return {
        'total_trials': trials,
        'phase_distribution': _trial_counts(phases),
        'status_distribution': {'Recruiting': trials},
        'therapeutic_areas': _trial_counts(pipeline.get('therapeutic_areas', {})),
        'lead_drugs': _extract_lead_drugs(drugs),
        'drugs_by_phase': {phase: [] for phase in phases},
        'notable_trials': [],
        'all_drugs': list(drugs),
        'total_enrollment': pipeline.get('total_enrollment', 0),
        'success': trials > 0,
    }


def _search_names(segments):
    """Include product suffixes of compound XBRL labels in the FDA search."""
    names = set(segments)
    categories = {'sales', 'revenue', 'products', 'total', 'other'}
    for segment in segments:
        words = segment.split()
        if len(words) < 2:
            continue
        last = words[-1]
        if len(last) >= 4 and last[0].isupper() and last.lower() not in categories:
            names.add(last)
        if len(words) >= 3:
            names.add(' '.join(words[-2:]))
    return list(names)


def _product_segments(segments, fda):
    def normalise(name):
        return ' '.join(re.sub(r'[^a-z0-9\s]', '', name.lower()).split())

    products = fda.get('product_names', [])
    if not segments or not products:
        return segments
    names = {normalise(name) for name in products + fda.get('generic_names', [])}
    matches = {}
    for segment, amount in segments.items():
        label = normalise(segment)
        if any(name in label or (len(label) > 3 and label in name) for name in names):
            matches[segment] = amount
    if matches:
        if len(matches) < len(segments):
            print(f"   Filtered {len(segments) - len(matches)} category segments using FDA cross-reference")
        print(f"   Keeping {len(matches)} FDA-verified products")
    return matches or segments


def _study_text(result):
    return result if isinstance(result, str) else result.get('text', str(result))


def _resolve_brand(code, names, search, get_study):
    result = search(intervention=code, pageSize=1)
    trial = re.search(r'NCT\d{8}', _study_text(result))
    if not trial:
        return
    text = _study_text(get_study(nctId=trial.group()))
    # Accept CODE [Brand] or Brand (CODE), including escaped Markdown brackets.
    code_pattern = re.escape(code)
    brand_pattern = r'([A-Z][a-z]{2,})'
    excluded = {'also', 'with', 'from', 'that', 'this', 'were', 'been', 'have',
                'will', 'dose', 'each', 'after', 'prior'}
    for first, second in [(code_pattern, brand_pattern), (brand_pattern, code_pattern)]:
        pattern = first + r'\s*(?:\\?\[|\()' + second + r'(?:\\?\]|\))'
        for brand in re.findall(pattern, text, re.IGNORECASE):
            if len(brand) >= 4 and brand.lower() not in excluded and brand not in names:
                return brand


def _pipeline_names(segments, clinical, funcs):
    leads = [drug.get('name') if isinstance(drug, dict) else drug for drug in clinical['lead_drugs']]
    others = [name for name in clinical['all_drugs']
              if name and len(name) >= 3 and name.lower() not in NON_DRUG_ITEMS]
    names = list(dict.fromkeys([*segments, *filter(None, leads), *others]))
    print(f"   Total {len(names)} drug names for EMA lookup: {names[:10]}...")
    search, get_study = funcs.get('ctgov_search'), funcs.get('ctgov_get_study')
    if search and get_study:
        codes = [name for name in names if re.match(r'^[A-Z]{2,5}-?\d{3,}', name, re.IGNORECASE)]
        if codes:
            print(f"   Resolving {len(codes)} internal codes via CT.gov study details...")
        for code in codes[:3]:
            try:
                brand = _resolve_brand(code, names, search, get_study)
                if brand:
                    names.insert(0, brand)
                    print(f"   Resolved {code} → {brand}")
            except Exception as exc:
                print(f"   Warning: Failed to resolve {code}: {exc}")
    return names


def _supplement_products(fda, company, new_names, funcs):
    """Retry sparse FDA results with names found in trials, keeping the richer data."""
    if fda.get('total_products', 0) >= 2 or not new_names:
        return
    print(f"\n   Second-pass FDA lookup with {len(new_names)} pipeline drug names...")
    extra = get_approved_products(company, drug_names=new_names, mcp_funcs=funcs)
    if extra.get('total_products', 0) <= fda.get('total_products', 0):
        return
    brands = {name.upper() for name in fda.get('product_names', [])}
    for name in extra.get('product_names', []):
        if name.upper() not in brands:
            fda.setdefault('product_names', []).append(name)
    for name in extra.get('generic_names', []):
        if name not in fda.get('generic_names', []):
            fda.setdefault('generic_names', []).append(name)
    if extra.get('products'):
        fda.setdefault('products', []).extend(extra['products'])
    fda['total_products'] = extra['total_products']
    fda['total_brands'] = extra.get('total_brands', extra['total_products'])
    for key in ('drug_franchises', 'franchise_names'):
        if extra.get(key):
            fda[key] = extra[key]
    if extra.get('therapeutic_areas'):
        fda.setdefault('therapeutic_areas', {}).update(extra['therapeutic_areas'])
    print(f"   Second pass found {extra['total_products']} products → total {fda['total_products']}")


def generate_company_swot_analysis(
    company_name: str,
    skip_patents: bool = False,
    skip_ema: bool = False,
    skip_peers: bool = False,
    progress_callback=None,
    mcp_funcs: Dict[str, Any] = None
) -> Dict[str, Any]:
    """Generate comprehensive company SWOT analysis.

    Args:
        company_name: Company name (e.g., "Exelixis", "Pfizer")
        skip_patents: Skip Orange Book patent lookup (faster)
        skip_ema: Skip EMA data (US-only analysis)
        skip_peers: Skip peer comparison data
        progress_callback: Optional callback(percent, step) for progress reporting
        mcp_funcs: Dictionary of MCP functions (injected by skill_executor)

    Returns:
        dict: Contains data_sources, swot_analysis, formatted_report
    """
    # Create progress tracker
    progress = create_progress_tracker(callback=progress_callback)

    print(f"\n{'='*80}")
    print(f"Generating SWOT Analysis for {company_name}")
    print(f"{'='*80}")
    skip_info = []
    if skip_patents:
        skip_info.append("patents")
    if skip_ema:
        skip_info.append("EMA")
    if skip_peers:
        skip_info.append("peers")
    if skip_info:
        print(f"Skipping: {', '.join(skip_info)}")
    progress.start_step('init', f"Starting SWOT analysis for {company_name}")

    analysis_date = datetime.now().strftime("%Y-%m-%d")

    # Collect financial data first (needed for segment revenue drug names)
    progress.start_step('financial', "Retrieving financial data from SEC EDGAR...")
    financial_data = get_financial_data(company_name, mcp_funcs=mcp_funcs)

    segments = financial_data.get('segment_revenue', {})
    print(f"   Found {len(segments)} segments from XBRL")
    fda_search_names = _search_names(segments)
    print(f"   Extracted {len(fda_search_names)} drug names for FDA lookup")
    progress.start_step('fda', "Checking FDA approved products...")
    fda_data = get_approved_products(company_name, drug_names=fda_search_names, mcp_funcs=mcp_funcs)
    fda_product_names = fda_data.get('product_names', [])
    fda_generic_names = fda_data.get('generic_names', [])
    filtered = _product_segments(segments, fda_data)
    if len(filtered) < len(segments):
        financial_data['segment_revenue'] = filtered
    print(f"   Found {len(fda_product_names)} FDA products, {len(fda_generic_names)} generic names")
    if fda_generic_names:
        print(f"   Generic names: {fda_generic_names[:5]}...")

    # Now collect clinical pipeline using comprehensive company pipeline skill
    progress.start_step('pipeline', "Collecting clinical pipeline from ClinicalTrials.gov...")

    # Use comprehensive pipeline skill with progress callback
    # Skip regulatory checks since SWOT does its own FDA/EMA lookups
    def pipeline_progress(percent, step):
        # Pipeline reports 0-100, convert to 0.0-1.0 for update_step
        # ProgressTracker will map this to the correct absolute % (34-65%) based on step weight
        progress.update_step(percent / 100.0, step)

    raw_pipeline = get_company_pipeline_breakdown(
        company=company_name,
        include_subsidiaries=True,  # Include M&A for comprehensive view
        skip_regulatory=True,       # SWOT does its own FDA/EMA checks
        include_drugs=True,
        include_devices=False,      # SWOT focuses on drugs
        include_marketed=False,     # SWOT gets marketed products separately
        progress_callback=pipeline_progress,
        mcp_funcs=mcp_funcs
    )

    clinical_data = _clinical_data(raw_pipeline)
    if not fda_data.get('therapeutic_areas') and clinical_data['therapeutic_areas']:
        fda_data['therapeutic_areas'] = dict(list(clinical_data['therapeutic_areas'].items())[:3])
        print(f"   Enriched FDA data with {len(fda_data['therapeutic_areas'])} therapeutic areas from pipeline")

    drug_names = _pipeline_names(filtered, clinical_data, mcp_funcs or {})
    new_names = [name for name in drug_names if name not in fda_search_names]
    _supplement_products(fda_data, company_name, new_names, mcp_funcs)
    fda_product_names = fda_data.get('product_names', [])

    # Get Orange Book patent data for FDA products (small molecules only)
    if skip_patents:
        print("   Skipping Orange Book patent lookup")
        patent_data = {'success': False, 'skipped': True}
    else:
        progress.start_step('patent', "Checking Orange Book patent data...")
        patent_data = get_patent_data(fda_product_names, mcp_funcs=mcp_funcs)
    fda_data['patent_data'] = patent_data  # Attach to FDA data for use in SWOT analysis

    # Get EMA approved products
    # Extract subsidiary names from pipeline for EMA MAH matching
    # (e.g., J&J → Janssen discovered via CT.gov sponsor analysis)
    subsidiary_names = raw_pipeline.get('subsidiaries', [])
    if isinstance(subsidiary_names, dict):
        subsidiary_names = list(subsidiary_names.keys())

    if skip_ema:
        print("   Skipping EMA lookup")
        ema_data = {'success': False, 'skipped': True, 'total_products': 0}
    else:
        progress.start_step('ema', "Checking EMA approved products...")
        ema_data = get_ema_products(company_name, drug_names=drug_names, fda_product_names=fda_product_names,
                                   subsidiary_names=subsidiary_names, mcp_funcs=mcp_funcs)

    progress.start_step('market', "Getting market performance data...")
    market_data = get_market_performance(company_name, mcp_funcs=mcp_funcs)

    # Get peer comparison data
    peer_data = {'success': False, 'skipped': True}
    if not skip_peers:
        progress.update_step(0.5, "Getting peer comparison data...")
        peer_data = get_peer_comparison(company_name, mcp_funcs=mcp_funcs)

        # Use P/E from peer comparison as fallback (more reliable for ADRs)
        if peer_data.get('target_pe') and not market_data.get('pe_ratio'):
            market_data['pe_ratio'] = peer_data['target_pe']
            print(f"   Using P/E from peer comparison: {peer_data['target_pe']}")

    # Categorize into SWOT
    progress.start_step('categorize', "Categorizing data into SWOT framework...")
    swot_analysis = categorize_swot(
        clinical_data, financial_data, fda_data,
        market_data, ema_data, company_name, peer_data
    )

    # Format report
    progress.start_step('report', "Generating final report...")
    data_sources = {
        'clinical_pipeline': clinical_data,
        'financial_data': financial_data,
        'approved_products': fda_data,
        'ema_products': ema_data,
        'market_performance': market_data,
        'peer_comparison': peer_data
    }

    formatted_report = format_swot_report(
        company_name,
        data_sources,
        swot_analysis,
        analysis_date
    )

    progress.complete_step("Analysis complete!")

    return {
        'company_name': company_name,
        'last_updated': analysis_date,
        'data_sources': data_sources,
        'swot_analysis': swot_analysis,
        'formatted_report': formatted_report
    }


def _build_bioclaw_mcp_funcs():
    """Build mcp_funcs dict using McpClient for BioClaw container/local execution."""
    clients = {}
    mcp_funcs = {}

    server_map = {
        'sec': ('sec-edgar', {
            'sec_search_companies': {'method': 'search_companies'},
            'sec_get_facts': {'method': 'get_company_facts'},
            'sec_get_filing': {'method': 'get_company_submissions'},
            'sec_get_cik': {'method': 'get_company_cik'},
        }),
        'financials': ('financial-intelligence', {
            'financials_lookup': {},  # pass method through
        }),
        'fda': ('fda_info', {
            'fda_lookup': {'method': 'lookup_drug'},
            'fda_get_patent_exclusivity': {'method': 'get_patent_exclusivity'},
        }),
        'ema': ('ema_info', {
            'ema_search': {'method': 'search_medicines'},
        }),
        'ctgov': ('ct_gov_studies', {
            'ctgov_search': {'method': 'search'},
            'ctgov_get_study': {'method': 'get'},
        }),
    }

    for srv_name, (tool_name, funcs) in server_map.items():
        try:
            client = McpClient(srv_name)
            client.connect()
            clients[srv_name] = client

            for func_key, defaults in funcs.items():
                mcp_funcs[func_key] = partial(client.call, tool_name, **defaults)
        except Exception as e:
            print(f"  Warning: {srv_name} MCP not available: {e}")

    print(f"BioClaw MCP: loaded {len(mcp_funcs)} functions")
    return mcp_funcs, clients


if __name__ == "__main__":
    company = sys.argv[1] if len(sys.argv) > 1 else "Exelixis"

    _cli_mcp_funcs, _cli_clients = _build_bioclaw_mcp_funcs()

    try:
        result = generate_company_swot_analysis(company, mcp_funcs=_cli_mcp_funcs)
    finally:
        for client in _cli_clients.values():
            client.close()

    print(f"\n{'='*80}")
    print(f"SWOT Analysis Complete: {result['company_name']}")
    print(f"{'='*80}")

    pipeline = result['data_sources']['clinical_pipeline']
    fda = result['data_sources']['approved_products']
    ema = result['data_sources'].get('ema_products', {})
    market = result['data_sources']['market_performance']
    financial = result['data_sources']['financial_data']

    print("\nData Collection:")
    print(f"  Clinical Trials: {pipeline['total_trials']}")

    # Show lead drugs
    lead_drugs = pipeline.get('lead_drugs', [])
    if lead_drugs:
        print(f"  Lead Drugs: {', '.join(d['name'] for d in lead_drugs[:3])}")

    print(f"  FDA Products: {fda.get('total_products', 0)}")
    print(f"  EMA Products: {ema.get('total_products', 0) if ema else 'N/A'}")

    market_cap = market.get('market_cap')
    print(f"  Market Cap: ${market_cap/1e9:.1f}B" if market_cap else "  Market Cap: N/A")

    # Show financial trends
    rev = financial.get('revenue', {})
    if rev.get('current'):
        yoy = rev.get('yoy_growth')
        yoy_str = f" ({'+' if yoy >= 0 else ''}{yoy*100:.0f}% YoY)" if yoy else ""
        print(f"  Revenue: ${rev['current']/1e9:.1f}B{yoy_str}")

    print("\nSWOT Framework:")
    print(f"  Strengths: {len(result['swot_analysis']['strengths'])} points")
    print(f"  Weaknesses: {len(result['swot_analysis']['weaknesses'])} points")
    print(f"  Opportunities: {len(result['swot_analysis']['opportunities'])} points")
    print(f"  Threats: {len(result['swot_analysis']['threats'])} points")
    print(f"\n{'='*80}\n")
