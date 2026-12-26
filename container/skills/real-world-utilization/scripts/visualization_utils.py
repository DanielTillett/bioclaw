"""Visualization utilities for real-world utilization analysis.

Provides ASCII table formatting and chart generation.
"""

from typing import List, Dict, Any, Optional
from constants import format_currency, format_number, get_state_name


STATUS_LABELS = {
    'disabled': 'Not requested',
    'unavailable': 'Unavailable',
    'no_records': 'No records',
    'partial': 'Partial',
    'withheld': 'Withheld',
}


def format_amount(value: Optional[float], status: str = 'unavailable') -> str:
    """Format an amount, or say why it is missing."""
    if value is None:
        return STATUS_LABELS[status]
    return format_currency(value) + (' (partial)' if status == 'partial' else '')


def format_count(value: Optional[int]) -> str:
    """Format a count that may be missing."""
    return STATUS_LABELS['unavailable'] if value is None else format_number(value)


def build_subheader(title: str, width: int = 80) -> str:
    """Build a subsection header.

    Args:
        title: Subheader title
        width: Total width

    Returns:
        Formatted subheader string
    """
    return f"\n{title}\n{'─' * width}"


def build_prescriber_table(
    prescriber_data: List[Dict[str, Any]],
    width: int = 80
) -> str:
    """Build ASCII table for prescriber specialty breakdown.

    Args:
        prescriber_data: List of specialty dictionaries
        width: Table width

    Returns:
        Formatted ASCII table
    """
    lines = []
    lines.append(build_subheader("PRESCRIBER ANALYSIS (Medicare Part D sample)", width))

    # Header row
    header = f"{'Specialty':<30} {'% Claims':>10} {'Claims':>12} {'Beneficiaries':>14} {'Providers':>10}"
    lines.append(header)
    lines.append("─" * width)

    # Data rows
    for item in prescriber_data[:10]:  # Top 10
        specialty = item.get('specialty', 'Unknown')[:29]
        pct = item.get('pct_of_claims', 0)
        claims = item.get('total_claims', 0)
        beneficiaries = item.get('total_beneficiaries', 0)
        providers = item.get('provider_count', 0)

        row = f"{specialty:<30} {pct:>9.1f}% {format_number(claims):>12} {format_number(beneficiaries):>14} {format_number(providers):>10}"
        lines.append(row)

    return "\n".join(lines)


def build_geographic_table(
    geographic_data: List[Dict[str, Any]],
    width: int = 80
) -> str:
    """Build ASCII table for geographic breakdown.

    Args:
        geographic_data: List of state dictionaries
        width: Table width

    Returns:
        Formatted ASCII table
    """
    lines = []
    lines.append(build_subheader("GEOGRAPHIC HOTSPOTS (Top States in Prescriber Sample)", width))

    # Header row
    header = f"{'State':<15} {'Spending':>12} {'% Sample':>10} {'Claims':>12} {'Per Capita':>12}"
    lines.append(header)
    lines.append("─" * width)

    # Data rows
    for item in geographic_data[:10]:  # Top 10
        state_code = item.get('state', '')
        state_name = get_state_name(state_code)[:14]
        spending = item.get('total_spending', 0)
        pct = item.get('pct_of_total', 0)
        claims = item.get('total_claims', 0)
        per_capita = item.get('per_capita_index', 1.0)

        row = f"{state_name:<15} {format_currency(spending):>12} {pct:>9.1f}% {format_number(claims):>12} {per_capita:>10.1f}x"
        lines.append(row)

    return "\n".join(lines)


def build_spending_summary(summary: Dict[str, Any], width: int = 80) -> str:
    """Build spending summary section with Part B support.

    Args:
        summary: Summary statistics dict, with None for unsupported amounts
        width: Section width

    Returns:
        Formatted summary string
    """
    lines = []
    lines.append(build_subheader("SPENDING SUMMARY (GROSS - Pre-Rebate)", width))

    part_d_year = summary.get('medicare_part_d_year')
    part_b_year = summary.get('medicare_part_b_year')
    medicaid_years = '-'.join(str(year) for year in summary.get('medicaid_years', []))
    if medicaid_years and not summary.get('medicaid_full_year'):
        medicaid_years += ', part year' if len(summary['medicaid_years']) == 1 else ', several years'
    rows = [
        ('Medicare Part D', part_d_year, summary['total_medicare_part_d_spending']),
        ('Medicare Part B', part_b_year, summary['total_medicare_part_b_spending']),
        ('  Combined Medicare', None, summary['total_medicare_spending']),
        ('Medicaid', medicaid_years, summary['total_medicaid_spending']),
        ('Total Government Spend', None, summary['combined_spending']),
    ]
    for label, year, amount in rows:
        label = f"{label} ({year}):" if year else f"{label}:"
        lines.append(f"{label:<30} {amount:>15}")
    lines.append("")
    lines.append(f"{'Part D Beneficiaries:':<30} {format_count(summary.get('medicare_beneficiaries')):>15}")
    lines.append(f"{'Part D Claims:':<30} {format_count(summary.get('medicare_claims')):>15}")

    return "\n".join(lines)


def build_nadac_table(
    nadac_data: List[Dict[str, Any]],
    width: int = 80
) -> str:
    """Build ASCII table for NADAC pricing.

    Args:
        nadac_data: List of NADAC pricing dictionaries
        width: Table width

    Returns:
        Formatted ASCII table
    """
    lines = []
    lines.append(build_subheader("NADAC PRICING (Pharmacy Acquisition Cost)", width))

    # Header row
    header = f"{'Formulation':<35} {'NDC':<16} {'Price/Unit':>12} {'Eff. Date':>12}"
    lines.append(header)
    lines.append("─" * width)

    # Data rows
    for item in nadac_data[:10]:  # Top 10 formulations
        description = item.get('description', 'Unknown')[:34]
        ndc = item.get('ndc', '')
        price = item.get('nadac_per_unit', 0)
        unit = item.get('pricing_unit', 'EA')
        eff_date = item.get('effective_date', '')[:10]

        price_str = f"${price:.2f}/{unit}"
        row = f"{description:<35} {ndc:<16} {price_str:>12} {eff_date:>12}"
        lines.append(row)

    return "\n".join(lines)


def build_medicaid_table(
    medicaid_data: List[Dict[str, Any]],
    width: int = 80
) -> str:
    """Build ASCII table for Medicaid utilization.

    Args:
        medicaid_data: List of state Medicaid dictionaries
        width: Table width

    Returns:
        Formatted ASCII table
    """
    lines = []
    lines.append(build_subheader("MEDICAID UTILIZATION (Top States)", width))

    # Header row
    header = f"{'State':<15} {'Spending':>12} {'Prescriptions':>14} {'Avg Cost/Rx':>12}"
    lines.append(header)
    lines.append("─" * width)

    # Data rows
    for item in medicaid_data[:5]:  # Top 5
        state_code = item.get('state', '')
        state_name = get_state_name(state_code)[:14]
        spending = item.get('total_spending', 0)
        prescriptions = item.get('total_prescriptions', 0)
        avg_cost = spending / prescriptions if prescriptions > 0 else 0

        row = f"{state_name:<15} {format_currency(spending):>12} {format_number(prescriptions):>14} {format_currency(avg_cost):>12}"
        lines.append(row)

    return "\n".join(lines)


def build_data_caveats(
    data_caveats: List[str],
    width: int = 80
) -> str:
    """Build data caveats section.

    Args:
        data_caveats: List of caveat strings
        width: Section width

    Returns:
        Formatted caveats string
    """
    if not data_caveats:
        return ""

    lines = []
    lines.append(build_subheader("⚠️ DATA CAVEATS & METHODOLOGY NOTES", width))

    for i, caveat in enumerate(data_caveats[:6], 1):  # Show first 6
        # Wrap long caveats
        if len(caveat) > width - 4:
            words = caveat.split()
            current_line = f"{i}. "
            for word in words:
                if len(current_line) + len(word) + 1 > width - 2:
                    lines.append(current_line)
                    current_line = "   " + word + " "
                else:
                    current_line += word + " "
            if current_line.strip():
                lines.append(current_line.rstrip())
        else:
            lines.append(f"{i}. {caveat}")

    return "\n".join(lines)


def build_full_visualization(
    drug_name: str,
    analysis_date: str,
    summary: Dict[str, Any],
    prescriber_data: List[Dict[str, Any]],
    geographic_data: List[Dict[str, Any]],
    nadac_data: List[Dict[str, Any]],
    medicaid_data: List[Dict[str, Any]],
    total_prescribers: int = 0,
    avg_beneficiaries_per_prescriber: float = 0,
    data_caveats: Optional[List[str]] = None,
    width: int = 80
) -> str:
    """Build complete visualization output.

    Args:
        drug_name: Name of drug analyzed
        analysis_date: Date of analysis
        summary: Summary statistics dict
        prescriber_data: Prescriber specialty breakdown
        geographic_data: Geographic breakdown
        nadac_data: NADAC pricing data
        medicaid_data: Medicaid utilization data
        total_prescribers: Total unique prescribers
        avg_beneficiaries_per_prescriber: Average beneficiaries per prescriber
        data_caveats: List of data caveat strings
        width: Output width

    Returns:
        Complete formatted ASCII output
    """
    lines = []

    # Main header
    lines.append("=" * width)
    lines.append(f"REAL-WORLD UTILIZATION ANALYSIS: {drug_name.upper()}")
    lines.append("=" * width)
    lines.append(f"Analysis Date: {analysis_date}")

    # Data sources with years
    part_d_year = summary.get('medicare_part_d_year', '')
    part_b_year = summary.get('medicare_part_b_year', '')
    data_sources = f"Data Sources: Medicare Part D ({part_d_year or 'N/A'})"
    if summary.get('total_medicare_part_b_spending_raw') is not None:
        data_sources += f", Part B ({part_b_year or 'N/A'})"
    data_sources += ", Medicaid, NADAC"
    lines.append(data_sources)

    # Spending summary with Part B support
    lines.append(build_spending_summary(summary, width))

    # Prescriber analysis
    if prescriber_data:
        lines.append(build_prescriber_table(prescriber_data, width))

        # Prescriber totals
        lines.append("")
        lines.append(f"Prescribers in Sample: {format_number(total_prescribers)}")
        if avg_beneficiaries_per_prescriber > 0:
            lines.append(f"Avg Beneficiaries per Prescriber in Sample: {avg_beneficiaries_per_prescriber:.1f}")

    # Geographic analysis
    if geographic_data:
        lines.append(build_geographic_table(geographic_data, width))

    # NADAC pricing
    if nadac_data:
        lines.append(build_nadac_table(nadac_data, width))

    # Medicaid utilization
    if medicaid_data:
        lines.append(build_medicaid_table(medicaid_data, width))

    # Data caveats section
    if data_caveats:
        lines.append(build_data_caveats(data_caveats, width))

    # Footer
    lines.append("")
    lines.append("=" * width)

    return "\n".join(lines)
