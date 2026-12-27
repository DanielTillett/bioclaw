"""Drug Sales & Patent Cliff Forecasting - Main Entry Point

A sophisticated analytical skill that predicts drug sales trajectories using:
1. Phase 1: Market Sizing - Estimate potential sales without historical data
2. Phase 2: Time-Series Forecasting - Project sales with patent cliff modeling

Usage:
    python drug_sales_forecasting.py "Ozempic" "type 2 diabetes" --years 5
"""

import sys
import os
from contextlib import ExitStack
from functools import partial

# Add script directory to path for local imports
_script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _script_dir)

from mcp_client import McpClient
from progress_tracker import create_progress_tracker
from patent_analysis import get_patent_exclusivity, get_patent_cliff_risk
from market_sizing import estimate_market_size
from comparable_drugs import find_comparable_drugs, get_drug_details, get_brand_name, get_generic_name
from time_series_forecast import generate_all_scenarios

from typing import Dict, Any


def drug_sales_forecasting(
    drug_name: str,
    indication: str,
    forecast_years: int = 5,
    include_comparables: bool = True,
    scenario: str = "base",
    progress_callback=None,
    mcp_funcs: Dict[str, Any] = None
) -> Dict[str, Any]:
    """
    Comprehensive drug sales forecasting with patent cliff modeling.

    This skill performs two-phase analysis:
    1. Market Sizing: Estimate market potential using prevalence, spending, and pricing data
    2. Time-Series Forecasting: Project sales with patent expiry impact modeling

    Args:
        drug_name (str): Drug name - brand (e.g., "Ozempic") or generic (e.g., "semaglutide")
        indication (str): Primary indication for market sizing (e.g., "type 2 diabetes", "obesity").
            REQUIRED because many drugs have multiple approved indications with vastly different
            market sizes (e.g., semaglutide treats both diabetes ~29M patients and obesity ~110M patients).
        forecast_years (int, optional): Number of years to forecast (default: 5)
        include_comparables (bool, optional): Whether to analyze comparable drugs (default: True)
        scenario (str, optional): Forecast scenario - "base", "optimistic", "pessimistic" (default: "base")
        progress_callback: Optional callback(percent, message) for progress reporting
        mcp_funcs: MCP function dictionary from skill_executor

    Returns:
        dict: Comprehensive forecast including:
            - drug_info: Drug identification and details
            - patent_analysis: Patent/exclusivity expiry and risk assessment
            - market_model: Market size estimates and spending data
            - comparable_drugs: Similar drugs with market benchmarks
            - sales_forecast: Year-by-year projections with scenarios
            - risk_factors: Key risks affecting the forecast

    Raises:
        ValueError: If indication is not provided
    """
    # Validate required parameters
    if not indication or not indication.strip():
        raise ValueError(
            "indication is required. Many drugs have multiple approved indications with "
            "vastly different market sizes (e.g., semaglutide treats both 'type 2 diabetes' "
            "and 'obesity'). Please specify which indication to analyze."
        )
    with ExitStack() as stack:
        funcs = mcp_funcs or _connect_sources(stack)
        progress = create_progress_tracker(callback=progress_callback)
        return _analyse(drug_name, indication, forecast_years, include_comparables, scenario, progress, funcs)


def _connect_sources(stack):
    sources = {
        'fda': ('fda_info', {
            'fda_lookup': 'lookup_drug', 'fda_patent_exclusivity': 'get_patent_exclusivity',
            'fda_analyze_patent_cliff': 'analyze_patent_cliff',
        }),
        'medicare': ('medicare_info', {
            'medicare_spending': 'search_spending', 'medicare_prescribers': 'search_prescribers',
        }),
        'medicaid': ('medicaid_info', {'medicaid_info': None}),
        'drugbank': ('drugbank_info', {'drugbank_search': None}),
        'ctgov': ('ct_gov_studies', {'ctgov_search': 'search'}),
        'financials': ('financial-intelligence', {'financials_lookup': None}),
        'sec': ('sec-edgar', {'sec_search_companies': 'search_companies'}),
        'cdc': ('cdc_health_data', {'cdc_health_data': None}),
    }
    funcs = {}
    for server, (tool, methods) in sources.items():
        try:
            client = stack.enter_context(McpClient(server))
        except Exception:
            continue
        for key, method in methods.items():
            defaults = {'method': method} if method else {}
            funcs[key] = partial(client.call, tool, **defaults)
    print(f"  BioClaw MCP: {len(funcs)} functions loaded")
    return funcs


def _analyse(drug_name, indication, forecast_years, include_comparables, scenario, progress, mcp_funcs):
    # Normalize drug name: try to get generic name if brand was provided
    # This ensures DrugBank lookups work (they need generic names)
    original_name = drug_name
    generic_name = get_generic_name(drug_name, mcp_funcs)
    if generic_name and generic_name.lower() != drug_name.lower():
        print(f"  → Normalized '{drug_name}' to generic name: {generic_name}")
        drug_name = generic_name

    result = {
        'drug_name': drug_name,
        'original_query': original_name if original_name.lower() != drug_name.lower() else None,
        'indication': indication,
        'forecast_years': forecast_years,
        'scenario': scenario,
        'data_quality': {
            'drug_details_found': False,
            'patent_data_found': False,
            'spending_data_found': False,
            'prevalence_data_found': False,
            'comparables_found': False
        }
    }

    print(f"\n💊 Drug Sales Forecasting: {drug_name}")
    print("=" * 70)
    progress.start_step('init', f"Analyzing {drug_name}...")

    print("\n📋 Step 1: Identifying drug details...")
    progress.start_step('drug_id', "Identifying drug details from DrugBank...")

    try:
        drug_details = get_drug_details(drug_name, mcp_funcs)
        result['drug_info'] = drug_details

        if drug_details.get('drugbank_id'):
            result['data_quality']['drug_details_found'] = True
            print(f"  ✓ Found: {drug_details.get('generic_name', drug_name)}")
            print(f"    DrugBank ID: {drug_details.get('drugbank_id')}")
            print(f"    Type: {drug_details.get('drug_type', 'Unknown')}")
            print(f"    Analyzing for indication: {indication}")
        else:
            print("  ⚠ Drug not found in DrugBank, using provided name")

    except Exception as e:
        print(f"  ⚠ Could not identify drug: {e}")
        result['drug_info'] = {'drug_name': drug_name, 'error': str(e)}

    progress.complete_step("Drug identification complete")

    print("\n📜 Step 2: Analyzing patent and exclusivity...")
    progress.start_step('patent', "Analyzing patent and exclusivity status...")

    # Get drug_type from DrugBank (if found) for biologic detection
    drug_type = result.get('drug_info', {}).get('drug_type')

    try:
        patent_data = get_patent_exclusivity(drug_name, drug_type=drug_type, mcp_funcs=mcp_funcs)
        risk_assessment = get_patent_cliff_risk(drug_name, drug_type=drug_type, mcp_funcs=mcp_funcs)

        result['patent_analysis'] = {
            'patent_expiry_date': patent_data.get('patent_expiry_date'),
            'exclusivity_expiry_date': patent_data.get('exclusivity_expiry_date'),
            'is_biologic': patent_data.get('is_biologic', False),
            'risk_level': risk_assessment.get('risk_level'),
            'years_to_cliff': risk_assessment.get('years_to_cliff'),
            'data_sources': patent_data.get('data_sources', [])
        }

        if patent_data.get('data_sources'):
            result['data_quality']['patent_data_found'] = True
            print(f"  ✓ Patent data found from: {', '.join(patent_data['data_sources'])}")
            print(f"    Is Biologic: {patent_data.get('is_biologic', False)}")
            print(f"    Risk Level: {risk_assessment.get('risk_level', 'Unknown').upper()}")
            if risk_assessment.get('years_to_cliff'):
                print(f"    Years to Cliff: {risk_assessment['years_to_cliff']:.1f}")
        else:
            print("  ⚠ Limited patent data available")

    except Exception as e:
        print(f"  ⚠ Patent analysis error: {e}")
        result['patent_analysis'] = {'error': str(e)}

    progress.complete_step("Patent analysis complete")

    print("\n📊 Step 3: Estimating market size...")
    progress.start_step('market', "Estimating market size from prevalence and spending data...")

    info = result['drug_info']
    brand_name = info.get('brand_name') or get_brand_name(info.get('generic_name', drug_name), mcp_funcs)
    try:
        market = estimate_market_size(
            drug_name, indication, brand_name=brand_name, drug_indication_text=info.get('indication'),
            mcp_funcs=mcp_funcs,
        )
        result['market_model'] = market
        sizing = market.get('market_sizing', {})
        if sizing.get('total_addressable_market_usd'):
            result['data_quality']['spending_data_found'] = True
            print("  ✓ Market sizing complete")
            print(f"    US Patient Population: {sizing.get('us_patient_population', 0):,}")
            print(f"    Addressable Patients: {sizing.get('addressable_patients', 0):,}")
            print(f"    TAM: ${sizing['total_addressable_market_usd']:,.0f}")
        result['data_quality']['prevalence_data_found'] = bool(market.get('prevalence_data', {}).get('us_prevalence_pct'))
        spending = market.get('spending_data', {})
        if spending.get('total_spending'):
            print(f"    Medicare Part D Spending: ${spending['total_spending']:,.0f}")
    except Exception as e:
        print(f"  ⚠ Market sizing error: {e}")
        result['market_model'] = {'error': str(e)}

    progress.complete_step("Market sizing complete")

    if include_comparables:
        print("\n🔍 Step 4: Analyzing comparable drugs...")
        progress.start_step('comparables', "Finding and analyzing comparable drugs...")

        try:
            comparables = find_comparable_drugs(drug_name, indication, mcp_funcs)
            result['comparable_drugs'] = comparables

            if comparables.get('comparable_drugs'):
                result['data_quality']['comparables_found'] = True
                print(f"  ✓ Found {len(comparables['comparable_drugs'])} comparable drugs")
                for comp in comparables['comparable_drugs'][:3]:
                    spend = comp.get('medicare_spending')
                    spend_str = f"${spend:,.0f}" if spend else "N/A"
                    print(f"    • {comp['name']}: {spend_str}")

            landscape = comparables.get('competitive_landscape', {})
            if landscape.get('total_active_trials'):
                print(f"  ✓ Competitive Landscape: {landscape['total_active_trials']} active trials")

        except Exception as e:
            print(f"  ⚠ Comparable analysis error: {e}")
            result['comparable_drugs'] = {'error': str(e)}

        progress.complete_step("Comparable analysis complete")
    else:
        print("\n🔍 Step 4: Skipping comparable analysis (disabled)")
        progress.start_step('comparables', "Skipping comparable analysis...")
        progress.complete_step()

    print("\n📈 Step 5: Generating sales forecast...")
    progress.start_step('forecast', "Running time-series forecast with patent cliff modeling...")

    try:
        result['sales_forecast'] = _forecast(result)

    except Exception as e:
        print(f"  ⚠ Forecast error: {e}")
        result['sales_forecast'] = {'error': str(e)}

    progress.complete_step("Forecast complete")

    print("\n⚠️  Step 6: Compiling risk factors...")
    progress.start_step('visualization', "Compiling risk factors and summary...")

    _summarise(result)
    progress.complete_step("Analysis complete!")
    _print_report(result)
    return result


def _forecast(result):
    market = result['market_model']
    spending = market.get('spending_data', {})
    patent = result['patent_analysis']
    trials = result.get('comparable_drugs', {}).get('competitive_landscape', {}).get('total_active_trials', 0)
    pressure = next((rate for limit, rate in [(100, 0.15), (50, 0.10), (20, 0.05)] if trials > limit), 0.0)

    # Medicare Part D is estimated to cover about 30% of total sales.
    scale = 3.3
    current_sales = (spending.get('total_spending') or 0) * scale
    history = spending.get('historical_spending', {})
    historical_sales = [
        {'date': f'{year}-06-30', 'sales': entry['total_spending'] * scale, 'source': 'Medicare Part D (scaled)'}
        for year, entry in sorted(history.items()) if entry.get('total_spending')
    ] if history else None
    if historical_sales:
        first, last = historical_sales[0]['date'][:4], historical_sales[-1]['date'][:4]
        print(f"    Historical data: {len(historical_sales)} years ({first}-{last})")

    forecast_years = result['forecast_years']
    if not current_sales:
        print("  ⚠ No spending data - using $1B default for illustration")
    all_scenarios = generate_all_scenarios(
        drug_name=result['drug_name'], forecast_years=forecast_years,
        current_sales=current_sales or 1_000_000_000,
        patent_expiry_date=patent.get('patent_expiry_date'),
        is_biologic=patent.get('is_biologic', False),
        run_monte_carlo=True, competitive_pressure=pressure,
        segment_revenue=market.get('segment_revenue_data', {}).get('segment_revenue') or None,
        tam=market.get('market_sizing', {}).get('total_addressable_market_usd') or None,
        **({'historical_sales': historical_sales} if current_sales else {}),
    )
    if not current_sales:
        all_scenarios['note'] = 'Using default $1B - actual sales data not available'
        return all_scenarios

    print(f"  ✓ Forecast generated for {forecast_years} years")
    print(f"    Model used: {all_scenarios.get('model_used', 'simple')}")
    print(f"    Current Sales (estimated): ${current_sales:,.0f}")
    print(f"    Peak Sales (base): ${all_scenarios['summary']['peak_sales_base']:,.0f}")
    print(f"    Peak Year: {all_scenarios['summary']['peak_year']}")

    # Show Monte Carlo results if available
    if all_scenarios.get('monte_carlo'):
        mc = all_scenarios['monte_carlo']
        print("    Monte Carlo (1000 simulations, logistic growth):")
        cap = mc.get('carrying_capacity', {})
        if cap.get('mean'):
            print(f"      Market Ceiling (median): ${cap.get('sampled_median', cap['mean'])/1e9:.1f}B")
        print(f"      Final Year P10-P90: ${mc['summary']['final_year_p10_p90'][0]/1e9:.1f}B - ${mc['summary']['final_year_p10_p90'][1]/1e9:.1f}B")
        print(f"      Coefficient of Variation: {mc['summary']['coefficient_of_variation']:.1%}")
    return all_scenarios


def _summarise(result):
    risk_factors = []
    patent_risk = result['patent_analysis'].get('risk_level')
    warnings = {
        'high': 'HIGH: Patent/exclusivity expiry within 2 years',
        'medium': 'MEDIUM: Patent/exclusivity expiry within 5 years',
        'expired': 'CRITICAL: Patent/exclusivity already expired - generic competition active',
    }
    if patent_risk in warnings:
        risk_factors.append(warnings[patent_risk])

    # Biologic vs small molecule
    if result.get('patent_analysis', {}).get('is_biologic'):
        risk_factors.append('Biologic: Biosimilar erosion typically 30-40% slower than generic erosion')
    else:
        risk_factors.append('Small molecule: Expect 80-90% erosion within 12 months of generic entry')

    # Competitive landscape
    landscape = result.get('comparable_drugs', {}).get('competitive_landscape', {})
    if landscape.get('total_active_trials', 0) > 50:
        risk_factors.append(f'Competitive threat: {landscape["total_active_trials"]} active trials in indication')

    # Data quality warnings
    dq = result['data_quality']
    missing = []
    if not dq['patent_data_found']:
        missing.append('patent expiry')
    if not dq['spending_data_found']:
        missing.append('sales/spending')
    if missing:
        risk_factors.append(f'Data gap: Limited {", ".join(missing)} data - forecast uncertainty higher')

    result['risk_factors'] = risk_factors

    score = sum(dq.values())
    result['summary'] = {
        'drug': result['drug_name'],
        'indication': result['indication'] or 'Not specified',
        'is_biologic': result['patent_analysis'].get('is_biologic', False),
        'patent_cliff_risk': patent_risk or 'Unknown',
        'data_quality_score': score / len(dq) * 100,
        'forecast_confidence': 'High' if score >= 4 else 'Medium' if score >= 2 else 'Low',
    }


def _print_report(result):
    forecast_years = result['forecast_years']
    print(f"\n{'=' * 70}")
    print("✅ DRUG SALES FORECAST COMPLETE")
    print(f"{'=' * 70}")

    print("\n📋 Summary:")
    print(f"   Drug: {result['summary']['drug']}")
    print(f"   Indication: {result['summary']['indication']}")
    print(f"   Is Biologic: {result['summary']['is_biologic']}")
    print(f"   Patent Cliff Risk: {result['summary']['patent_cliff_risk'].upper()}")
    print(f"   Forecast Confidence: {result['summary']['forecast_confidence']}")
    print(f"   Data Quality: {result['summary']['data_quality_score']:.0f}%")

    print("\n⚠️  Risk Factors:")
    for risk in result['risk_factors']:
        print(f"   • {risk}")

    # PRIMARY FORECAST: Monte Carlo with logistic growth (best-in-class)
    mc = result.get('sales_forecast', {}).get('monte_carlo')
    if mc and mc.get('percentiles_by_year'):
        years = sorted(mc['percentiles_by_year'].keys())

        print("\n📈 Sales Forecast - Logistic Growth Monte Carlo (1,000 simulations):")

        # Show carrying capacity (market ceiling)
        cap = mc.get('carrying_capacity', {})
        if cap.get('mean'):
            cap_p10, cap_p90 = cap.get('sampled_p10_p90', (0, 0))
            print(f"   Market Ceiling: ${cap.get('sampled_median', cap['mean'])/1e9:.1f}B (P10-P90: ${cap_p10/1e9:.1f}B - ${cap_p90/1e9:.1f}B)")

        # Show historical CAGR if available
        params = mc.get('parameters', {})
        if params.get('historical_cagr'):
            print(f"   Historical CAGR: {params['historical_cagr']*100:.0f}% → Adjusted growth rate: {params['market_growth_mean']*100:.0f}%")

        print(f"\n   {'Year':<8} {'P10 (Bear)':>14} {'P50 (Base)':>14} {'P90 (Bull)':>14}")
        print(f"   {'-'*8} {'-'*14} {'-'*14} {'-'*14}")
        for year in years[:forecast_years + 1]:
            pct = mc['percentiles_by_year'].get(year, {})
            if pct:
                print(f"   {year:<8} ${pct['p10']/1e9:>12.1f}B ${pct['p50']/1e9:>12.1f}B ${pct['p90']/1e9:>12.1f}B")

        # Summary stats
        cv = mc['summary']['coefficient_of_variation']
        uncertainty = 'Low' if cv < 0.15 else 'Medium' if cv < 0.30 else 'High'
        print(f"\n   Forecast Uncertainty: {uncertainty} (CV: {cv:.1%})")

    elif result.get('sales_forecast', {}).get('scenarios'):
        # Fallback to simple scenarios if Monte Carlo not available
        scenarios = result['sales_forecast']['scenarios']
        print(f"\n📈 Sales Forecast (next {forecast_years} years):")
        print(f"   {'Year':<8} {'Pessimistic':>15} {'Base':>15} {'Optimistic':>15}")
        print(f"   {'-'*8} {'-'*15} {'-'*15} {'-'*15}")

        years = sorted(scenarios['base'].keys())
        for year in years[:forecast_years + 1]:
            pess = scenarios['pessimistic'].get(year, 0)
            base = scenarios['base'].get(year, 0)
            opt = scenarios['optimistic'].get(year, 0)
            print(f"   {year:<8} ${pess/1e9:>13.1f}B ${base/1e9:>13.1f}B ${opt/1e9:>13.1f}B")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description='Drug Sales & Patent Cliff Forecasting')
    parser.add_argument('drug_name', help='Drug name (brand or generic)')
    parser.add_argument('indication', help='Primary indication for market sizing (e.g., "type 2 diabetes", "obesity")')
    parser.add_argument('--years', '-y', type=int, default=5, help='Forecast years (default: 5)')
    parser.add_argument('--no-comparables', action='store_true', help='Skip comparable drug analysis')
    parser.add_argument('--scenario', '-s', choices=['base', 'optimistic', 'pessimistic'], default='base')

    args = parser.parse_args()

    result = drug_sales_forecasting(
        drug_name=args.drug_name,
        indication=args.indication,
        forecast_years=args.years,
        include_comparables=not args.no_comparables,
        scenario=args.scenario
    )
