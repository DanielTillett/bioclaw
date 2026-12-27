"""
Financial data parsing utilities for SWOT analysis.

This module provides functions for:
- Currency conversion (API-based with fallback)
- XBRL parsing (units, contexts, segment revenue)
"""

from collections import Counter
import json
import re
import urllib.request
from datetime import datetime

from swot_constants import CURRENCY_TO_USD, CURRENCY_TO_USD_FALLBACK

# ============================================================================
# Currency Conversion (API-based with fallback)
# ============================================================================

# Cache for exchange rates to avoid repeated API calls
_exchange_rate_cache: dict[str, float] = {}


def get_historical_exchange_rate(currency: str, date: str | None = None, *, strict: bool = False) -> float:
    """Fetch historical exchange rate from Frankfurter API (uses ECB rates).

    Args:
        currency: ISO 4217 currency code (e.g., 'DKK', 'EUR', 'GBP')
        date: Date string in YYYY-MM-DD format. If None, uses latest rate.

    Returns:
        float: Exchange rate to USD (how many USD per 1 unit of foreign currency)
    """
    currency = currency.upper()

    if currency == 'USD':
        return 1.0

    # Check cache first
    cache_key = (currency, date or 'latest', strict)
    if cache_key in _exchange_rate_cache:
        return _exchange_rate_cache[cache_key]

    try:
        # Frankfurter API uses ECB rates, base is EUR
        # We need to convert: Foreign Currency -> EUR -> USD
        # Rate = (1/foreign_to_eur) * eur_to_usd

        # Get the date endpoint
        date_path = date if date else 'latest'

        # First get EUR to USD rate
        eur_url = f"https://api.frankfurter.app/{date_path}?from=EUR&to=USD"
        req = urllib.request.Request(eur_url, headers={'User-Agent': 'SWOT-Analysis-Tool/1.0'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status != 200:
                raise ValueError(f"Failed to fetch EUR/USD rate: {resp.status}")
            eur_data = json.loads(resp.read().decode('utf-8'))
        eur_to_usd = eur_data.get('rates', {}).get('USD')
        if not eur_to_usd or eur_to_usd <= 0:
            raise ValueError('No valid EUR to USD exchange rate')

        if currency == 'EUR':
            rate = eur_to_usd
        else:
            # Get foreign currency to EUR rate
            fx_url = f"https://api.frankfurter.app/{date_path}?from={currency}&to=EUR"
            req = urllib.request.Request(fx_url, headers={'User-Agent': 'SWOT-Analysis-Tool/1.0'})
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status != 200:
                    raise ValueError(f"Failed to fetch {currency}/EUR rate: {resp.status}")
                fx_data = json.loads(resp.read().decode('utf-8'))
            foreign_to_eur = fx_data.get('rates', {}).get('EUR')

            if not foreign_to_eur or foreign_to_eur <= 0:
                if strict:
                    raise ValueError('No valid exchange rate for ' + currency)
                # Currency not supported by API, use fallback
                print(f"   Currency {currency} not supported by API, using fallback rate")
                return CURRENCY_TO_USD_FALLBACK.get(currency, 1.0)

            # Calculate: 1 foreign currency -> EUR -> USD
            rate = foreign_to_eur * eur_to_usd

        # Cache the result
        _exchange_rate_cache[cache_key] = rate
        print(f"   Fetched exchange rate: 1 {currency} = {rate:.4f} USD (date: {date_path})")
        return rate

    except Exception as e:
        if strict:
            raise
        print(f"   Failed to fetch exchange rate for {currency}: {e}. Using fallback.")
        return CURRENCY_TO_USD_FALLBACK.get(currency, 1.0)


# ============================================================================
# XBRL Unit and Currency Parsing
# ============================================================================

def parse_xbrl_units(xml_root) -> dict[str, str]:
    ns = '{http://www.xbrl.org/2003/instance}'
    units = {}
    for unit in xml_root.iterfind('.//' + ns + 'unit'):
        key = unit.get('id')
        measure = (unit.findtext(ns + 'measure') or '').strip().upper()
        if key and ('ISO4217' in measure or measure in CURRENCY_TO_USD):
            units[key] = measure.split(':')[-1]
    return units


def detect_reporting_currency(xml_root) -> str:
    refs = Counter(elem.get('unitRef') for elem in xml_root.iter())
    totals = Counter()
    for key, currency in parse_xbrl_units(xml_root).items():
        if refs[key]:
            totals[currency] += refs[key]
    return max(totals, key=totals.get, default='USD')


# ============================================================================
# XBRL Context and Dimensional Parsing
# ============================================================================

def normalize_xbrl_segment_name(raw_segment: str) -> str | None:
    """Normalize XBRL segment names for readability.

    Handles garbled CamelCase concatenations (e.g., 'EYLEAHDAndEYLEAMember')
    by detecting repeated substrings and keeping the clean version.

    Args:
        raw_segment: Raw segment name from XBRL (e.g., 'PharmaceuticalsMember')

    Returns:
        str: Normalized segment name or None if should be filtered
    """
    if not raw_segment:
        return None

    # Remove "Member" suffix
    segment = re.sub(r'Member$', '', raw_segment)

    # Detect garbled CamelCase concatenations before splitting.
    # Pattern: a recognizable product name appears twice in the segment
    # e.g., "EYLEAHDAndEYLEA" → "EYLEA" (the second clean occurrence)
    # Strategy: if "And" or "Or" joins two parts, check if any part is
    # a clean prefix/suffix of the other → keep the shorter clean one.
    and_split = re.split(r'(?<=[a-z])And(?=[A-Z])|(?<=[A-Z])And(?=[A-Z])', segment)
    if len(and_split) >= 2:
        # Check if parts share a common root (garbled concatenation)
        parts = [p.strip() for p in and_split if p.strip()]
        if len(parts) == 2:
            p1, p2 = parts
            # If one part ends with the other (e.g., "EYLEAHD" ends with overlap of "EYLEA")
            # or one contains the other, keep the shorter clean version
            if p2 in p1 or p1 in p2:
                segment = min(parts, key=len)
            elif len(p1) > len(p2) and p1.startswith(p2[:3]):
                segment = p2  # Second part is likely the clean name
            elif len(p2) > len(p1) and p2.startswith(p1[:3]):
                segment = p1

    # Convert camelCase to readable format
    segment = re.sub(r'([a-z])([A-Z])', r'\1 \2', segment)

    # Also split between consecutive uppercase followed by lowercase (e.g., "HIVProducts" → "HIV Products")
    segment = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1 \2', segment)

    # Remove common suffixes
    for suffix in ['Segment', 'Business', 'Product Line', 'Division']:
        segment = re.sub(rf'\s*{suffix}\s*$', '', segment, flags=re.IGNORECASE)

    # Clean up
    segment = ' '.join(segment.split())

    # Filter out corporate/other segments that aren't product-specific
    skip_terms = ['corporate', 'eliminations', 'other', 'unallocated', 'reconciling']
    if any(term in segment.lower() for term in skip_terms):
        return None

    # Filter out generic aggregation terms (not specific products)
    generic_terms = [
        'product', 'products', 'product gross', 'product net', 'product revenue',
        'reportable', 'total', 'consolidated', 'combined', 'aggregate',
        'service', 'services', 'license', 'collaboration',
        'product sales discounts', 'allowances', 'adjustments'
    ]
    if segment.lower() in generic_terms:
        return None

    return segment if segment else None


def normalize_xbrl_geography_name(raw_geography: str) -> str | None:
    """Normalize XBRL geography names for readability.

    Args:
        raw_geography: Raw geography name from XBRL (e.g., 'UnitedStatesMember')

    Returns:
        str: Normalized geography name or None
    """
    if not raw_geography:
        return None

    # Remove "Member" suffix
    geography = re.sub(r'Member$', '', raw_geography)

    # Convert camelCase to readable format
    geography = re.sub(r'([a-z])([A-Z])', r'\1 \2', geography)

    geography = ' '.join(geography.split())

    return geography if geography else None


def parse_xbrl_contexts(xml_root) -> dict[str, dict]:
    contexts = {}
    instance = '{http://www.xbrl.org/2003/instance}'
    member = '{http://xbrl.org/2006/xbrldi}explicitMember'
    for context in xml_root.iterfind('.//' + instance + 'context'):
        period = instance + 'period/' + instance
        instant = context.find(period + 'instant')
        if instant is None:
            start = context.findtext(period + 'startDate') or None
            end = context.findtext(period + 'endDate') or None
        else:
            start, end = None, instant.text
        segments, regions = {}, {}
        for item in context.iterfind(instance + 'entity/.//' + member):
            dimension = item.get('dimension')
            if not dimension or not item.text:
                continue
            axis = dimension.split(':')[-1]
            kind = dimension.lower()
            value = item.text.split(':')[-1]
            if any(word in kind for word in ('segment', 'product', 'business')):
                name = normalize_xbrl_segment_name(value)
                if name:
                    segments[dimension] = {'segment': name, 'axis': axis}
            elif (any(word in kind for word in ('geograph', 'country', 'region', 'territory', 'market'))
                  or ('statement' in kind and 'axis' in kind)):
                name = normalize_xbrl_geography_name(value)
                if name:
                    regions[dimension] = name
        contexts[context.get('id')] = {
            'start_date': start, 'end_date': end,
            'segments_by_axis': segments, 'geographies_by_axis': regions,
        }
    return contexts


def extract_xbrl_segment_revenue(xml_root, contexts: dict) -> list[dict]:
    namespaces = {}
    for elem in xml_root.iter():
        ns, separator, _ = elem.tag.partition('}')
        if not separator:
            continue
        if 'us-gaap' in ns:
            namespaces['us-gaap'] = ns
        elif 'ifrs-full' in ns.lower():
            namespaces['ifrs-full'] = ns
        if len(namespaces) == 2:
            break

    facts = []
    for concept in ('RevenueFromContractWithCustomerExcludingAssessedTax', 'Revenues', 'SalesRevenueNet', 'Revenue'):
        for ns in namespaces.values():
            for elem in xml_root.iterfind('.//' + ns + '}' + concept):
                ref = elem.get('contextRef')
                context = contexts.get(ref)
                if not ref or not context or not context['end_date']:
                    continue
                try:
                    value = float(elem.text)
                except (ValueError, TypeError):
                    continue
                base = dict(concept=concept, value=value, start_date=context['start_date'],
                            end_date=context['end_date'], segment=None, geography=None, axis=None)
                segments = context.get('segments_by_axis', {})
                regions = context.get('geographies_by_axis', {})
                if not segments and not regions:
                    facts.append(base)
                for item in segments.values():
                    facts.append(dict(base, segment=item['segment'], axis=item['axis']))
                for axis, region in regions.items():
                    facts.append(dict(base, geography=region, axis=axis))
    return facts


# ============================================================================
# XBRL Period Helpers
# ============================================================================

def is_annual_period(start_date: str, end_date: str) -> bool:
    """Check if the period is approximately 1 year (350-380 days).

    Args:
        start_date: Period start date (YYYY-MM-DD format)
        end_date: Period end date (YYYY-MM-DD format)

    Returns:
        bool: True if period is approximately 1 year
    """
    if not start_date or not end_date:
        return False
    try:
        start = datetime.strptime(start_date[:10], '%Y-%m-%d')
        end = datetime.strptime(end_date[:10], '%Y-%m-%d')
        days = (end - start).days
        return 350 <= days <= 380
    except (ValueError, TypeError):
        return False


def extract_year(date_str: str) -> int:
    """Extract year from date string.

    Args:
        date_str: Date string in YYYY-MM-DD or similar format

    Returns:
        int: Year or 0 if parsing fails
    """
    if not date_str:
        return 0
    try:
        return int(date_str[:4])
    except (ValueError, TypeError):
        return 0
