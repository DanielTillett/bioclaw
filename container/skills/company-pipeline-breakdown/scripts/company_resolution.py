"""Company name resolution and normalization utilities.

Handles company name variations via COMPANY_ALIASES reverse-index,
and discovers CT.gov sponsor name variations via the suggest API.
Known M&A relationships are maintained in KNOWN_SUBSIDIARIES (lightweight map).
"""

import re
from typing import List, Dict

# Add script directory to path for local imports
import sys
import os
_script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _script_dir)

from constants import (
    COMPANY_ALIASES,
    KNOWN_SUBSIDIARIES,
)

# =============================================================================
# Build reverse alias index at module load time (O(1) lookups)
# =============================================================================
# Maps any known alias (lowercased) → canonical company name.
# Example: 'bms' → 'Bristol Myers Squibb', 'lilly' → 'Eli Lilly'
_ALIAS_REVERSE = {}
for _canonical, _aliases in COMPANY_ALIASES.items():
    for _alias in _aliases:
        _ALIAS_REVERSE[_alias.lower()] = _canonical


def normalize_company_name(company_input: str) -> str:
    name = (company_input or '').strip()
    canonical = _ALIAS_REVERSE.get(name.lower())
    if canonical:
        return canonical
    short = _strip_legal_suffixes(name) or name
    return _ALIAS_REVERSE.get(short.lower(), short)


def _strip_legal_suffixes(name: str) -> str:
    """Remove common legal suffixes from company names."""
    suffixes = [
        r',?\s+Inc\.?$',
        r',?\s+Corp\.?$',
        r',?\s+Corporation$',
        r',?\s+Ltd\.?$',
        r',?\s+Limited$',
        r',?\s+LLC$',
        r',?\s+L\.L\.C\.$',
        r',?\s+PLC$',
        r',?\s+plc$',
        r',?\s+AG$',
        r',?\s+GmbH$',
        r',?\s+S\.A\.$',
        r',?\s+SE$',
        r',?\s+A/S$',
        r',?\s+Co\.$',
        r',?\s+& Co\.$',
        r',?\s+and Company$',
    ]

    result = name
    for pattern in suffixes:
        result = re.sub(pattern, '', result, flags=re.IGNORECASE)

    return result.strip()


def get_all_company_names(company_input: str) -> List[str]:
    canonical = normalize_company_name(company_input)
    names = {canonical}
    names.update(COMPANY_ALIASES.get(canonical, []))
    names.add(company_input)
    return list(names)


def get_subsidiary_companies(company_name: str) -> List[str]:
    return KNOWN_SUBSIDIARIES.get(normalize_company_name(company_name), [])


def discover_sponsor_names_from_ctgov(company_name: str, ct_search=None) -> List[str]:
    if not ct_search:
        return [company_name]
    try:
        result = ct_search(method='suggest', dictionary='LeadSponsorName', input=company_name)
        text = result if isinstance(result, str) else result.get('text', str(result))
        return re.findall(r'\d+\.\s+\*\*([^*]+)\*\*', text) or [company_name]
    except Exception as error:
        print(f"Warning: CT.gov suggest API failed: {error}")
        return [company_name]


def resolve_company_names(
    company_input: str,
    include_subsidiaries: bool = True,
    use_ctgov_discovery: bool = True,
    ct_search=None,
) -> Dict:
    def discover(name):
        return discover_sponsor_names_from_ctgov(name, ct_search) if use_ctgov_discovery and ct_search else []

    normalized = normalize_company_name(company_input)
    discovered = discover(normalized)
    subsidiaries = get_subsidiary_companies(normalized) if include_subsidiaries else []
    names = [*get_all_company_names(company_input), *discovered]
    for sub in subsidiaries:
        names.extend([sub, *get_all_company_names(sub), *discover(sub)])
    return {
        'normalized': normalized, 'search_names': list(dict.fromkeys(names)),
        'discovered_names': discovered, 'subsidiaries': subsidiaries, 'subsidiary_evidence': {},
        'aliases': COMPANY_ALIASES.get(normalized, [normalized]), 'original_input': company_input,
    }


if __name__ == "__main__":
    # Test the resolution
    test_companies = [
        "Lilly",
        "Eli Lilly",
        "Eli Lilly and Company",
        "BMS",
        "Bristol Myers Squibb",
        "Bristol-Myers Squibb Company",
        "Pfizer Inc.",
        "Genentech",
        "Novo Nordisk",
        "AbbVie",
        "Gilead Sciences",
        "Merck & Co., Inc.",
        "MSD",
        "ModernaTX",
        "Sanofi-Aventis",
        "Biogen Idec",
    ]

    print("Company Resolution Test")
    print("=" * 80)

    for company in test_companies:
        normalized = normalize_company_name(company)
        print(f"  {company:<35} → {normalized}")

    # Test subsidiary lookup
    print("\nSubsidiary Lookup Test")
    print("=" * 80)
    for parent in ['Bristol Myers Squibb', 'Roche', 'AbbVie', 'Johnson & Johnson', 'Pfizer']:
        subs = get_subsidiary_companies(parent)
        print(f"  {parent:<30} → {subs if subs else '(none)'}")
