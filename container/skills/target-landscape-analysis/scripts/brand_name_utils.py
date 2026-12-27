"""Resolve a generic name to the first matching brand in FDA label order."""

from typing import Dict, List, Optional

_BRAND_NAME_CACHE: Dict[str, Optional[str]] = {}


def _get_all_brand_names_from_fda(fda_lookup_func, generic_name: str) -> List[str]:
    query = generic_name.lower().strip()
    try:
        response = fda_lookup_func(
            method='lookup_drug', search_term=generic_name, search_type='label', limit=50
        )
        labels = (response or {}).get('data', {}).get('results') or []
        brands = {}
        for label in labels:
            fields = label.get('openfda', {})
            names = (name.lower() for name in fields.get('generic_name', []))
            if any(query in name or name in query for name in names):
                for brand in fields.get('brand_name', []):
                    if brand.strip():
                        brands[brand.strip()] = None
        return list(brands)
    except Exception as exc:
        print(f'Warning: Could not fetch FDA brand names for {generic_name}: {exc}')
        return []


def get_brand_name(fda_lookup_func, generic_name: str, use_cache: bool = True) -> Optional[str]:
    if not generic_name:
        return None
    key = generic_name.strip().lower()
    if not use_cache or key not in _BRAND_NAME_CACHE:
        names = _get_all_brand_names_from_fda(fda_lookup_func, generic_name)
        _BRAND_NAME_CACHE[key] = next(iter(names), None)
    return _BRAND_NAME_CACHE[key]


def get_brand_or_generic(fda_lookup_func, drug_name: str, use_cache: bool = True) -> str:
    return get_brand_name(fda_lookup_func, drug_name, use_cache) or drug_name
