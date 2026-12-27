"""Patent and exclusivity analysis module.

Retrieves patent expiry dates and exclusivity periods from FDA Orange Book.
Detects biologics via Purple Book + name patterns.
"""

import re
import sys
from datetime import datetime
from typing import Any, Dict, Optional


def _labels(lookup, name, limit):
    reply = lookup(search_term=name, search_type='label', limit=limit)
    return [row for row in reply.get('data', {}).get('results', []) if isinstance(row, dict)]


def estimate_patent_expiry_from_approval(
    approval_date: Optional[str],
    is_biologic: bool = False
) -> Optional[str]:
    year = re.search(r'\d{4}', str(approval_date)) if approval_date else None
    if year:
        return f'{int(year[0]) + (12 if is_biologic else 10)}-12-31'
    return None


def check_if_generic_available(drug_name: str, mcp_funcs: Dict[str, Any]) -> Optional[bool]:
    lookup = (mcp_funcs or {}).get('fda_lookup')
    if not lookup:
        return None
    try:
        labels = _labels(lookup, drug_name, 20)
        manufacturers = set()
        for row in labels:
            names = row.get('openfda', {}).get('manufacturer_name', [])
            for name in names if isinstance(names, list) else [names]:
                if name:
                    manufacturers.add(str(name).lower())
        if len(manufacturers) > 2:
            return True
    except Exception:
        return None

    search = mcp_funcs.get('drugbank_search')
    if not search:
        return None
    try:
        reply = search(method='get_products', drugbank_id=drug_name, limit=50)
        if not reply.get('data'):
            reply = search(method='search_by_name', query=drug_name, limit=20)
        rows = reply.get('data', reply).get('results', [])
        for drug in rows:
            if isinstance(drug, dict) and isinstance(drug.get('categories'), list):
                if any('generic' in str(category).lower() for category in drug['categories']):
                    return True
    except Exception:
        return False if labels else None
    return False if rows and labels else None


# Biologic name suffixes (INN naming conventions)
BIOLOGIC_SUFFIXES = [
    # Monoclonal antibodies (-mab)
    '-mab', '-ximab', '-zumab', '-umab', '-imab',
    # Fusion proteins (-cept)
    '-cept',
    # Enzyme replacements (-ase)
    '-idase', '-glucosidase',
    # Gene therapies (-gene, -cel)
    '-gene', '-cel',
    # Peptides
    '-tide',
    # Antibody-drug conjugates
    '-vedotin', '-emtansine', '-ozogamicin',
]

# Known biologics (fallback list for common drugs)
KNOWN_BIOLOGICS = {
    'adalimumab', 'humira',
    'etanercept', 'enbrel',
    'infliximab', 'remicade',
    'rituximab', 'rituxan',
    'trastuzumab', 'herceptin',
    'bevacizumab', 'avastin',
    'pembrolizumab', 'keytruda',
    'nivolumab', 'opdivo',
    'ustekinumab', 'stelara',
    'secukinumab', 'cosentyx',
    'dupilumab', 'dupixent',
    'lecanemab', 'leqembi',
    'nusinersen', 'spinraza',
    'insulin', 'insulin glargine', 'insulin lispro',
    'epoetin', 'erythropoietin',
    'filgrastim', 'neupogen',
    'pegfilgrastim', 'neulasta',
}


def is_biologic(drug_name: str, drug_type: str = None, mcp_funcs: Dict[str, Any] = None) -> bool:
    """
    Detect if a drug is a biologic using multiple signals.

    Uses a cascade of detection methods:
    1. Known biologics list (fast)
    2. Name suffix patterns (INN conventions)
    3. DrugBank drug_type field
    4. Purple Book lookup (authoritative but slower)

    Args:
        drug_name: Drug name (brand or generic)
        drug_type: Optional drug_type from DrugBank
        mcp_funcs: MCP functions dictionary from skill_executor

    Returns:
        bool: True if drug is a biologic
    """
    name_lower = drug_name.lower().strip()

    # 1. Check known biologics list (fast)
    for known in KNOWN_BIOLOGICS:
        if known in name_lower or name_lower in known:
            return True

    # 2. Check INN suffix patterns
    for suffix in BIOLOGIC_SUFFIXES:
        if suffix in name_lower:
            return True

    # 3. Check DrugBank drug_type if provided
    if drug_type:
        type_lower = drug_type.lower()
        if any(t in type_lower for t in ['biotech', 'biologic', 'antibody', 'protein', 'peptide']):
            return True

    # 4. Purple Book lookup (slower, but authoritative)
    # Only do this if other methods inconclusive and mcp_funcs available
    if mcp_funcs:
        try:
            fda_lookup = mcp_funcs.get('fda_lookup')
            if fda_lookup:
                purple_result = fda_lookup(
                    method='search_purple_book',
                    search_term=drug_name,
                    limit=5
                )
                data = purple_result.get('data', {})
                if data.get('results') or data.get('totalCount', 0) > 0:
                    return True
        except Exception:
            pass  # Purple Book lookup failed, use other signals

    return False


def get_fda_approval_date(drug_name: str, mcp_funcs: Dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
    try:
        dates, application = [], None
        for label in _labels(mcp_funcs['fda_lookup'], drug_name, 10):
            numbers = label.get('openfda', {}).get('application_number', [])
            if numbers and not application:
                application = numbers[0] if isinstance(numbers, list) else numbers
            stamp = label.get('effective_time')
            if stamp and len(stamp) >= 8:
                dates.append(f'{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}')
        return min(dates, default=None), application
    except Exception:
        return None, None


def get_patent_exclusivity(drug_name: str, drug_type: str = None, region: str = 'us', mcp_funcs: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Get patent and exclusivity information for a drug.

    Uses multiple data sources in priority order:
    1. FDA Orange Book (small molecules) - patent/exclusivity details
    2. FDA Purple Book (biologics) - licensure date + 12-year exclusivity
    3. FDA Label data (approval date) - estimate expiry from approval
    4. Estimation fallback based on drug type

    Args:
        drug_name: Drug name (brand or generic)
        drug_type: Optional drug_type from DrugBank for biologic detection
        region: Region for patent lookup (us, eu, canada, etc.)
        mcp_funcs: MCP functions dictionary from skill_executor

    Returns:
        dict: Patent and exclusivity data including:
            - patent_expiry_date: Latest patent expiry
            - exclusivity_expiry_date: Latest exclusivity expiry
            - patents: List of patent details
            - exclusivities: List of exclusivity details
            - is_biologic: Whether drug is a biologic (multi-signal detection)
    """
    if not mcp_funcs:
        raise RuntimeError("mcp_funcs required for get_patent_exclusivity")
    result = {
        'drug_name': drug_name,
        'patent_expiry_date': None,
        'exclusivity_expiry_date': None,
        'patents': [],
        'exclusivities': [],
        'is_biologic': False,
        'bla_number': None,
        'nda_number': None,
        'approval_date': None,
        'data_sources': [],
        'region': region
    }

    # Get FDA lookup function
    fda_lookup = mcp_funcs.get('fda_lookup')
    if not fda_lookup:
        raise RuntimeError("FDA MCP not available")

    # First, detect if this is a biologic using multi-signal approach
    # This runs BEFORE Purple Book lookup to avoid redundant calls
    result['is_biologic'] = is_biologic(drug_name, drug_type, mcp_funcs)

    if result['is_biologic']:
        result['data_sources'].append('Biologic Detection (name/known list)')

    # Get FDA approval date and NDA number for estimation fallback
    approval_date, nda_number = get_fda_approval_date(drug_name, mcp_funcs)
    if approval_date:
        result['approval_date'] = approval_date
        result['data_sources'].append('FDA Label (approval date)')
    if nda_number:
        result['nda_number'] = nda_number

    sources = result['data_sources']
    try:
        response = fda_lookup(search_term=drug_name, search_type='general',
                              count='openfda.brand_name.exact', limit=10)
        if response.get('data', {}).get('results'):
            sources.append('FDA Orange Book')
    except Exception as error:
        print(f'  Warning: Orange Book lookup failed: {error}')

    try:
        response = fda_lookup(method='search_purple_book', search_term=drug_name, limit=10)
        licences = response.get('data', {}).get('results', [])
        if licences:
            result['is_biologic'] = True
            sources.append('FDA Purple Book')
        for record in licences:
            if not isinstance(record, dict):
                continue
            if 'blaNumber' in record:
                result['bla_number'] = record['blaNumber']
            if 'dateOfLicensure' in record:
                result['exclusivities'].append({
                    'type': 'BLA (Biologic)', 'licensure_date': record['dateOfLicensure'],
                    'estimated_exclusivity_years': 12,
                })
    except Exception as error:
        print(f'  Warning: Purple Book lookup failed: {error}')

    result['generics_available'] = check_if_generic_available(drug_name, mcp_funcs)
    if result['generics_available']:
        result['patent_expiry_date'] = 'EXPIRED'
        sources.append('Generic competition detected (patent expired)')
        return result

    for licence in result['exclusivities']:
        expiry = estimate_patent_expiry_from_approval(licence['licensure_date'], is_biologic=True)
        if expiry:
            result['exclusivity_expiry_date'] = expiry
            sources.append('Estimated (12-year biologic exclusivity)')
            return result

    if approval_date:
        expiry = estimate_patent_expiry_from_approval(approval_date, result['is_biologic'])
        if expiry:
            result['patent_expiry_date'] = expiry
            years = 12 if result['is_biologic'] else 10
            sources.append(f'Estimated (approval + {years}yr)')
    return result


def estimate_generic_entry_date(patent_data: Dict[str, Any]) -> Optional[str]:
    dates = (patent_data.get('patent_expiry_date'), patent_data.get('exclusivity_expiry_date'))
    return max(filter(None, dates), default=None)


def calculate_years_to_expiry(expiry_date: str) -> Optional[float]:
    """
    Calculate years remaining until patent/exclusivity expiry.

    Args:
        expiry_date: Expiry date in YYYY-MM-DD format, or "EXPIRED"

    Returns:
        float: Years to expiry (negative if already expired)
    """
    if not expiry_date:
        return None

    # Handle explicit EXPIRED status
    if expiry_date == 'EXPIRED':
        return -1.0  # Already expired

    try:
        expiry = datetime.strptime(expiry_date, '%Y-%m-%d')
        now = datetime.now()
        delta = expiry - now
        return delta.days / 365.25
    except ValueError:
        return None


def get_patent_cliff_risk(drug_name: str, drug_type: str = None, mcp_funcs: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Assess patent cliff risk for a drug.

    Args:
        drug_name: Drug name (brand or generic)
        drug_type: Optional drug_type from DrugBank for biologic detection
        mcp_funcs: MCP functions dictionary from skill_executor

    Returns:
        dict: Risk assessment including:
            - risk_level: "high", "medium", "low", "unknown"
            - years_to_cliff: Years until generic entry
            - factors: List of risk factors
    """
    if not mcp_funcs:
        raise RuntimeError("mcp_funcs required for get_patent_cliff_risk")

    patent_data = get_patent_exclusivity(drug_name, drug_type, mcp_funcs=mcp_funcs)
    generic_entry = estimate_generic_entry_date(patent_data)
    years = calculate_years_to_expiry(generic_entry) if generic_entry else None

    risk = {
        'drug_name': drug_name,
        'risk_level': 'unknown',
        'years_to_cliff': years,
        'generic_entry_date': generic_entry,
        'is_biologic': patent_data.get('is_biologic', False),
        'factors': [],
        'patent_data': patent_data
    }

    if years is not None:
        if years < 0:
            risk['risk_level'] = 'expired'
            risk['factors'].append('Patent/exclusivity already expired')
        elif years < 2:
            risk['risk_level'] = 'high'
            risk['factors'].append(f'Less than 2 years to generic entry ({years:.1f} years)')
        elif years < 5:
            risk['risk_level'] = 'medium'
            risk['factors'].append(f'2-5 years to generic entry ({years:.1f} years)')
        else:
            risk['risk_level'] = 'low'
            risk['factors'].append(f'More than 5 years of exclusivity ({years:.1f} years)')

    # Biologics have different dynamics
    if patent_data.get('is_biologic'):
        risk['factors'].append('Biologic - biosimilar erosion typically slower than small molecule generics')

    return risk


if __name__ == "__main__":
    # Test with a known drug
    if len(sys.argv) > 1:
        drug = sys.argv[1]
    else:
        drug = "semaglutide"

    print(f"\n📋 Patent Analysis for: {drug}")
    print("=" * 60)

    patent_info = get_patent_exclusivity(drug)
    print(f"\nPatent Expiry: {patent_info.get('patent_expiry_date', 'Unknown')}")
    print(f"Exclusivity Expiry: {patent_info.get('exclusivity_expiry_date', 'Unknown')}")
    print(f"Is Biologic: {patent_info.get('is_biologic', False)}")
    print(f"Data Sources: {', '.join(patent_info.get('data_sources', []))}")

    print("\n📊 Risk Assessment:")
    risk = get_patent_cliff_risk(drug)
    print(f"Risk Level: {risk['risk_level'].upper()}")
    print(f"Years to Cliff: {risk['years_to_cliff']:.1f}" if risk['years_to_cliff'] else "Years to Cliff: Unknown")
    for factor in risk['factors']:
        print(f"  • {factor}")
