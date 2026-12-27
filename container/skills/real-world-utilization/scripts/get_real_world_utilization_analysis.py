#!/usr/bin/env python3
"""Combine annual spending and sample-based utilisation reports."""

import argparse
import math
import os
import sys
from collections import defaultdict
from contextlib import ExitStack
from datetime import datetime
from functools import partial
from operator import itemgetter
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from constants import format_currency, format_number, get_brand_names, get_state_name, normalize_drug_name
from mcp_client import McpClient
from prescriber_sample import SAMPLE_SCOPE, geographic_sample, prescriber_sample
from progress_tracker import create_progress_tracker
from utilization_context import asp_prices, characteristics, drug_details, fda_safety, interactions, nadac_prices, switching
from visualization_utils import STATUS_LABELS, build_full_visualization, format_amount, format_count


SERVERS = {
    'medicare': ('medicare_info', {
        'medicare_prescribers': {'method': 'search_prescribers'},
        'medicare_spending': {'method': 'search_spending'},
        'medicare_asp_pricing': {'method': 'get_asp_pricing'},
    }),
    'medicaid': ('medicaid_info', {
        'medicaid_info': {},
    }),
    'pubmed': ('pubmed_articles', {
        'pubmed_search': {'method': 'search_keywords'},
    }),
    'nlm': ('nlm_ct_codes', {
        'nlm_search_codes': {},
    }),
    'drugbank': ('drugbank_info', {
        'drugbank_search': {},
    }),
    'fda': ('fda_info', {
        'fda_lookup': {'method': 'lookup_drug'},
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


def _to_number(value: Any) -> Optional[float]:
    """Convert a reported value, keeping missing or invalid values distinct from zero."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _aggregate_annual_records(drugs):
    """Missing amounts invalidate that measure for the whole year."""
    years = {}
    for drug in drugs:
        if drug.get('manufacturer') and drug['manufacturer'] != 'Overall':
            continue
        for year, row in drug.get('spending_by_year', {}).items():
            totals = years.setdefault(int(year), dict(spending=0, claims=0, beneficiaries=0))
            measures = {
                'spending': row.get('total_spending'),
                'claims': row.get('total_claims', row.get('total_services')),
                'beneficiaries': row.get('total_beneficiaries'),
            }
            for key, raw in measures.items():
                value = _to_number(raw)
                if value is None:
                    totals[key] = None
                elif totals[key] is not None:
                    totals[key] += value if key == 'spending' else int(value)
    return years


def _add_annual_metrics(by_year):
    for year, row in by_year.items():
        amount, claims = row['spending'], row['claims']
        row['avg_cost_per_claim'] = amount / claims if amount is not None and claims else None
        prior = by_year.get(year - 1, {})
        for field in ('spending', 'beneficiaries'):
            base = prior.get(field)
            growth = None
            if base and row[field] is not None:
                growth = (row[field] - base) / base * 100
            row[f'yoy_{field}_growth'] = growth


def _annual_source(fetch, names, part, enabled, progress):
    source = dict(status='disabled', by_year={}, latest_year=None, spending=None, claims=None,
                  beneficiaries=None, matched_name=None, failed_names=[], unsearched_names=[])
    if not enabled:
        return source

    retail = part == 'part_d'
    label = 'Medicare Part D' if retail else 'Medicare Part B'
    message = f"Collecting {label} spending data"
    progress.start_step('spending_data' if retail else 'part_b_spending', message + '...')
    note = '' if retail else ' (physician-administered)'
    print(f"\n{'─' * 60}\n{message}{note}...")
    for index, name in enumerate(names):
        try:
            response = fetch(spending_drug_name=name, spending_type=part, size=50)
            if not isinstance(response.get('drugs'), list):
                raise ValueError(response.get('error') or 'unexpected response')
            years = _aggregate_annual_records(response['drugs'])
        except Exception as error:
            print(f"  Warning: {part} error for '{name}': {error}")
            source['failed_names'].append(name)
            continue
        valid = [year for year, row in years.items() if row['spending'] is not None]
        if valid:
            latest = max(valid)
            source.update(years[latest], status='available', matched_name=name, latest_year=latest,
                          by_year=years, unsearched_names=names[index + 1:])
            _add_annual_metrics(years)
            print(f"  Found {part} spending data for '{name}' ({len(valid)} years)")
            break
        if years:
            source['failed_names'].append(name)
    else:
        source['status'] = 'unavailable' if source['failed_names'] else 'no_records'
    _print_annual_spending(source, label if retail else label + ' - Physician-Administered')
    progress.complete_step("Spending data complete" if retail else "Part B spending complete")
    return source


def _annual_spending_output(annual: Dict[str, Any]) -> Dict[str, Any]:
    """Build the public spending trend fields."""
    latest = annual['by_year'].get(annual['latest_year'], {})
    return {
        'status': annual['status'],
        'matched_name': annual['matched_name'],
        'total_spending': annual['spending'],
        'total_claims': annual['claims'],
        'avg_cost_per_claim': latest.get('avg_cost_per_claim'),
        'total_beneficiaries': annual['beneficiaries'],
        'latest_year': annual['latest_year'],
        'by_year': [{'year': year, **annual['by_year'][year]} for year in sorted(annual['by_year'])],
    }


def _annual_spending_caveats(annual: Dict[str, Any], label: str) -> List[str]:
    """Explain missing annual figures and any limit on the names they cover."""
    if annual['status'] == 'unavailable':
        return [f"⚠️ {label} annual figures are unavailable. This does not mean spending was zero."]
    if annual['status'] == 'no_records':
        return [f"⚠️ No {label} annual records matched. This does not confirm zero spending."]
    missing = annual['failed_names'] + annual['unsearched_names']
    if annual['status'] == 'available' and missing:
        return [
            f"⚠️ {label} figures cover records matching '{annual['matched_name']}'. "
            f"Other names not included: {', '.join(missing)}."
        ]
    return []


def _print_annual_spending(annual: Dict[str, Any], label: str) -> None:
    """Print annual figures, or say why they are missing."""
    if annual['status'] != 'available':
        print(f"  {label}: {format_amount(None, annual['status'])}")
        return

    print(f"\n  Spending Trends ({label}):")
    by_year = annual['by_year']
    for year in sorted(by_year):
        data = by_year[year]
        growth = data['yoy_spending_growth']
        yoy = f" ({growth:+.0f}% YoY)" if growth is not None else ""
        print(f"    {year}: {format_amount(data['spending'])} | {format_count(data['beneficiaries'])} patients{yoy}")

    # Calculate CAGR if we have multiple years
    reported_years = [year for year in sorted(by_year) if by_year[year]['spending'] is not None]
    first_year, last_year = reported_years[0], reported_years[-1]
    first_val, last_val = by_year[first_year]['spending'], by_year[last_year]['spending']
    if first_val > 0 and last_val >= 0 and last_year > first_year:
        cagr = ((last_val / first_val) ** (1 / (last_year - first_year)) - 1) * 100
        print(f"\n    CAGR ({first_year}-{last_year}): {cagr:.1f}%")


def _complete_calendar_year(periods: Set[Tuple[Optional[float], Optional[float]]]) -> Optional[int]:
    """Return the year if the records cover all four quarters of one year only."""
    years = {year for year, _ in periods}
    if len(years) == 1 and None not in years and {quarter for _, quarter in periods} == {1, 2, 3, 4}:
        return int(years.pop())
    return None


def _combine_annual_spending(
    components: List[Tuple[str, Optional[float], str, Optional[int]]]
) -> Tuple[Optional[float], Optional[str]]:
    """Add (label, amount, status, year) figures, or explain why no total is supported."""
    reasons = [
        f"{label} is {STATUS_LABELS[status].lower()}"
        for label, _, status, _ in components if status != 'available'
    ]
    reasons += [
        f"{label} does not cover one full calendar year"
        for label, _, status, year in components if status == 'available' and year is None
    ]
    years = {label: year for label, _, _, year in components if year is not None}
    if len(set(years.values())) > 1:
        reasons.append("data years differ (" + ", ".join(f"{label} {year}" for label, year in years.items()) + ")")
    if reasons:
        return None, "; ".join(reasons)
    return sum(amount for _, amount, _, _ in components), None


def _medicaid_pages(fetch, name):
    """Stop at the source count or the five-page limit. Flag incomplete coverage."""
    for offset in range(0, 5000, 1000):
        response = fetch(method='get_drug_utilization', drug_name=name, limit=1000, offset=offset)
        rows = response.get('data')
        if not isinstance(rows, list):
            raise ValueError('missing Medicaid records')
        yield from rows
        count = response.get('meta', {}).get('total_count')
        if count is not None and offset + len(rows) >= int(count):
            return
        if len(rows) < 1000:
            if count is None:
                return
            break
    raise ValueError('incomplete Medicaid results')


def _medicaid(fetch, names, progress):
    result = dict(status='disabled', partial=False, total_spending=None, total_prescriptions=None, by_state=[])
    periods = set()
    if not names:
        return result, periods

    message = "Collecting Medicaid utilization data..."
    progress.start_step('medicaid_utilization', message)
    print(f"\n{'─' * 60}\n{message}")
    seen = set()
    states = defaultdict(lambda: dict(total_spending=0, total_prescriptions=0))
    for index, name in enumerate(names, 1):
        try:
            for row in _medicaid_pages(fetch, name):
                state = row.get('state')
                key = (state, row.get('ndc'), row.get('year'), row.get('quarter'), row.get('utilization_type'))
                if not state or state == 'XX' or key in seen:
                    continue
                seen.add(key)
                amount = _to_number(row.get('total_amount_reimbursed'))
                prescriptions = _to_number(row.get('number_of_prescriptions'))
                if amount is None or prescriptions is None:
                    result['partial'] = True
                    continue
                periods.add((_to_number(row.get('year')), _to_number(row.get('quarter'))))
                states[state]['total_spending'] += amount
                states[state]['total_prescriptions'] += int(prescriptions)
        except Exception as error:
            result['partial'] = True
            print(f"    Warning: Error for '{name}' Medicaid: {error}")
        progress.update_step_progress(index / len(names))

    if states:
        result['status'] = 'partial' if result['partial'] else 'available'
        for field in ('total_spending', 'total_prescriptions'):
            result[field] = sum(row[field] for row in states.values())
    else:
        result['status'] = 'unavailable' if result['partial'] else 'no_records'
    rows = [dict(values, state=state, state_name=get_state_name(state))
            for state, values in states.items() if any(value > 0 for value in values.values())]
    rows.sort(key=itemgetter('total_spending'), reverse=True)
    result['by_state'] = rows
    if rows:
        print(f"\n  Medicaid Utilization ({len(rows)} states):")
        for row in rows[:3]:
            print(f"    {row['state']}: {format_currency(row['total_spending'])} ({format_number(row['total_prescriptions'])} Rx)")
    else:
        print("  No Medicaid utilization data found (API limitation)")
    print(f"\n  Total Medicaid Spending: {format_amount(result['total_spending'], result['status'])}")
    progress.complete_step("Medicaid data complete")
    return result, periods


def _route_caveats(part_d, part_b, details, caveats):
    retail, administered = part_d['spending'], part_b['spending']
    if not retail or not administered:
        return
    ratio = administered / retail
    if ratio <= 2:
        return
    message = (
        f"⚠️ Medicare Part B spending ({format_currency(administered)}) is "
        f"{ratio:.1f}x larger than Part D ({format_currency(retail)}). "
        "This drug is primarily physician-administered"
    )
    caveats.append(message + '.')
    print(f"\n  {caveats[-1]}")
    if ratio >= 5 and not details['is_iv_infusion']:
        details.update(is_iv_infusion=True, part_b_relevant=True, detection_method='spending_ratio')
        caveats.insert(0, message + ' (IV/infusion).')
        print(f"\n  {caveats[0]}")


def _summary(part_d, part_b, medicaid, periods, specialties, states, caveats):
    parts = [('Medicare Part D', part_d), ('Medicare Part B', part_b)]
    components = [(label, row['spending'], row['status'], row['latest_year']) for label, row in parts]
    medicare, reason = _combine_annual_spending(components)
    year = _complete_calendar_year(periods)
    combined, combined_reason = _combine_annual_spending([
        *components, ('Medicaid', medicaid['total_spending'], medicaid['status'], year)
    ])
    limits = [note for label, row in parts for note in _annual_spending_caveats(row, label)]
    if combined_reason:
        limits.append(f"⚠️ Combined government total withheld: {combined_reason}.")
    caveats[:0] = limits
    latest_year = part_d['latest_year']
    part_b_latest_year = part_b['latest_year']
    standard_caveats = [
        "💰 Spending figures are GROSS (pre-rebate). Actual government cost is 20-40% lower after manufacturer rebates.",
        f"📅 Medicare Part D data year: {latest_year or 'Unknown'}. Medicare Part B data year: {part_b_latest_year or 'Unknown'}.",
        "⏰ Medicare data typically lags 18-24 months behind current date.",
        "🏥 340B hospitals receive significant discounts not reflected in these figures.",
    ]
    caveats.extend(standard_caveats)
    specialty = "N/A"
    if specialties:
        first = specialties[0]
        specialty = f"{first['specialty']} ({first['pct_of_claims']:.1f}% of sampled claims)"
    summary = {
        'total_medicare_spending': format_amount(medicare, 'withheld'),
        'total_medicare_spending_raw': medicare,
        'total_medicare_spending_withheld_reason': reason,
        'medicaid_partial': medicaid['partial'],
        'medicaid_status': medicaid['status'],
        'medicaid_years': [int(y) for y in sorted({y for y, _ in periods if y is not None})],
        'medicaid_full_year': year is not None,
        'total_medicaid_spending': format_amount(medicaid['total_spending'], medicaid['status']),
        'total_medicaid_spending_raw': medicaid['total_spending'],
        'combined_spending': format_amount(combined, 'withheld'),
        'combined_spending_raw': combined,
        'combined_spending_withheld_reason': combined_reason,
        'medicare_beneficiaries': part_d['beneficiaries'],
        'medicare_claims': part_d['claims'],
        'top_prescribing_specialty': specialty,
        'top_state': states[0]['state'] if states else "N/A",
        'is_gross_spending': True,
        'rebate_caveat': "Figures are gross spending before manufacturer rebates (actual cost is 20-40% lower)",
    }
    for key, row in [('medicare_part_d', part_d), ('medicare_part_b', part_b)]:
        summary[f'total_{key}_spending'] = format_amount(row['spending'], row['status'])
        summary[f'total_{key}_spending_raw'] = row['spending']
        summary[f'{key}_status'] = row['status']
        summary[f'{key}_year'] = row['latest_year']
    summary['spending_note'] = (
        f"Medicare Part D (retail): {summary['total_medicare_part_d_spending']} | "
        f"Medicare Part B (physician-admin): {summary['total_medicare_part_b_spending']} | "
        f"Medicaid: {summary['total_medicaid_spending']}"
    )
    return summary


def _print_summary(result):
    sample = result['prescriber_analysis']
    summary = result['summary']
    print(f"\n{'=' * 60}\n✅ ANALYSIS COMPLETE\n{'=' * 60}")
    for key, label in [('part_d', 'Part D (retail pharmacy)'), ('part_b', 'Part B (physician-admin)')]:
        value = summary[f'total_medicare_{key}_spending']
        year = summary[f'medicare_{key}_year'] or 'N/A'
        print(f"Medicare {label}: {value} ({year})")
    print(f"Combined Medicare Spending: {summary['total_medicare_spending']}")
    print(f"Medicaid Spending: {summary['total_medicaid_spending']}")
    print(f"Total Government Spending: {summary['combined_spending']}")
    if sample['sample']['status'] == 'available':
        print(f"Prescribers in Sample: {format_number(sample['total_prescribers'])}")
    print(f"\n{'─' * 60}\nDATA CAVEATS:")
    for note in result['data_caveats'][:5]:
        print(f"  {note}")


def get_real_world_utilization_analysis(
    drug_name: str,
    include_prescriber_analysis: bool = True,
    include_spending_trends: bool = True,
    include_geographic_breakdown: bool = True,
    include_nadac_pricing: bool = True,
    include_medicaid: bool = True,
    include_asp_pricing: bool = True,
    include_drug_interactions: bool = True,
    include_fda_safety: bool = True,
    include_switching_analysis: bool = True,
    include_part_b_spending: bool = True,
    top_states: int = 10,
    top_specialties: int = 10,
    progress_callback=None,
    mcp_funcs: Dict[str, Any] = None
) -> Dict[str, Any]:
    """Keep sampled claims separate from full-year, comparable source totals."""
    progress = create_progress_tracker(callback=progress_callback, skip_medicaid=not include_medicaid)
    analysis_date = datetime.now().strftime("%Y-%m-%d")
    generic = normalize_drug_name(drug_name)
    brands = get_brand_names(generic)
    caveats = []
    progress.start_step('init', f"Analyzing utilization for {drug_name}...")
    print(f"\n{'=' * 60}\nREAL-WORLD UTILIZATION ANALYSIS: {drug_name.upper()}\n{'=' * 60}")
    print(f"Generic name: {generic}")
    if brands:
        print(f"Brand names: {', '.join(brands)}")

    def start(key, message, detail=None):
        progress.start_step(key, message)
        print(f"\n{'─' * 60}\n{detail or message}")

    with ExitStack() as stack:
        functions = mcp_funcs or _connect_clients(stack)
        drugbank = functions.get('drugbank_search')
        spending = functions.get('medicare_spending')
        medicaid_info = functions.get('medicaid_info')
        details = characteristics(drugbank, drug_name, generic, caveats)
        sample, demographics = prescriber_sample(
            functions.get('medicare_prescribers'), drug_name, include_prescriber_analysis, progress
        )

        names = list(dict.fromkeys([*brands, drug_name]))
        part_d = _annual_source(spending, names, 'part_d', include_spending_trends, progress)
        part_b_names = names.copy()
        if generic and generic not in {name.lower() for name in names}:
            part_b_names.append(generic)
        part_b = _annual_source(spending, part_b_names, 'part_b', include_part_b_spending, progress)
        _route_caveats(part_d, part_b, details, caveats)
        states = geographic_sample(functions, drug_name, caveats) if include_geographic_breakdown else []
        aliases = list(dict.fromkeys(name.upper() for name in names)) if include_medicaid else []
        medicaid, periods = _medicaid(medicaid_info, aliases, progress)

        price_names = {}
        for name in (drug_name, generic, *brands):
            if name:
                price_names.setdefault(name.lower(), name)
        formulations, codes = [], []
        if include_nadac_pricing:
            start('nadac_pricing', "Collecting NADAC pricing data...")
            formulations = nadac_prices(medicaid_info, price_names.values())
            progress.complete_step("NADAC pricing complete")
        if include_asp_pricing:
            start('asp_pricing', "Collecting ASP pricing data...", "Collecting ASP pricing data (Medicare Part B)...")
            codes = asp_prices(functions.get('nlm_search_codes'), functions.get('medicare_asp_pricing'),
                               price_names.values())

        identifier, drug = None, {}
        if include_drug_interactions:
            start('drug_interactions', "Collecting drug interaction data...", "Collecting drug interaction data (DrugBank)...")
            identifier, drug = drug_details(drugbank, drug_name, generic, exact=False)
            if not identifier:
                print("  Drug not found in DrugBank")
        interaction_data = interactions(drug_name, identifier, drug)
        if include_fda_safety:
            start('fda_safety', "Collecting FDA safety data...")
        safety = fda_safety(drug_name, functions.get('fda_lookup') if include_fda_safety else None)
        if include_switching_analysis:
            start('switching_analysis', "Analyzing competitive switching patterns...")
        switching_data = switching(drug_name, functions if include_switching_analysis else None)
        if include_switching_analysis:
            progress.complete_step("Switching analysis complete")

    progress.start_step('visualization', "Building summary and visualization...")
    specialties = sample['by_specialty']
    summary = _summary(part_d, part_b, medicaid, periods, specialties, states, caveats)
    years = summary['medicaid_years']
    result = {
        'drug_name': drug_name, 'analysis_date': analysis_date, 'summary': summary,
        'prescriber_analysis': dict(sample, by_specialty=specialties[:top_specialties]),
        'patient_demographics': demographics,
        'geographic_analysis': dict(by_state=states[:top_states], scope=SAMPLE_SCOPE),
        'spending_trends': {
            'medicare_part_d': _annual_spending_output(part_d),
            'medicare_part_b': _annual_spending_output(part_b),
            'medicaid': medicaid.copy(),
        },
        'nadac_pricing': dict(drug_name=drug_name, formulations=formulations),
        'asp_pricing': dict(drug_name=drug_name, hcpcs_codes=codes),
        'drug_interactions': interaction_data, 'fda_safety': safety,
        'medicaid_utilization': medicaid, 'switching_analysis': switching_data,
        'data_sources': {
            'medicare_part_d_year': part_d['latest_year'], 'medicare_part_b_year': part_b['latest_year'],
            'medicaid_year': years[0] if len(years) == 1 else None, 'nadac_effective_date': None,
            'data_lag_warning': "Medicare data is typically 18-24 months behind current date",
        },
        'drug_characteristics': details, 'data_caveats': caveats,
        'visualization': build_full_visualization(
            drug_name=drug_name, analysis_date=analysis_date, summary=summary,
            prescriber_data=specialties, geographic_data=states, nadac_data=formulations,
            medicaid_data=medicaid['by_state'], total_prescribers=sample['total_prescribers'],
            avg_beneficiaries_per_prescriber=sample['avg_beneficiaries_per_prescriber'],
            data_caveats=caveats,
        ),
    }
    progress.complete_step("Analysis complete")
    _print_summary(result)
    return result


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 get_real_world_utilization_analysis.py <DRUG_NAME> [OPTIONS]")
        print("\nExamples:")
        print("  python3 get_real_world_utilization_analysis.py semaglutide")
        print("  python3 get_real_world_utilization_analysis.py tirzepatide --top-states=15")
        print("  python3 get_real_world_utilization_analysis.py metformin --skip-medicaid")
        print("\nOptions:")
        print("  --top-states=N     Number of top states to show (default: 10)")
        print("  --top-specialties=N  Number of top specialties (default: 10)")
        print("  --skip-medicaid    Skip Medicaid data collection (faster)")
        print("  --skip-nadac       Skip NADAC pricing data")
        sys.exit(1)

    parser = argparse.ArgumentParser(description="Real-world utilization analysis")
    parser.add_argument('drug_name')
    parser.add_argument('--top-states', type=int, default=10)
    parser.add_argument('--top-specialties', type=int, default=10)
    parser.add_argument('--skip-medicaid', dest='include_medicaid', action='store_false')
    parser.add_argument('--skip-nadac', dest='include_nadac_pricing', action='store_false')
    report = get_real_world_utilization_analysis(**vars(parser.parse_args()))
    print("\n")
    print(report['visualization'])


if __name__ == '__main__':
    main()
