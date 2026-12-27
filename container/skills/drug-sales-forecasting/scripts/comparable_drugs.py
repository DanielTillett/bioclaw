"""Find comparable products, manufacturers and reported sales."""

import http.client
import logging
import os
import re
import sys
import time as _time
import urllib.request
import zlib
from pathlib import Path
from typing import Any

_pipeline_skill_dir = str(Path(__file__).resolve().parents[2] / 'indication-drug-pipeline-breakdown/scripts')
if _pipeline_skill_dir not in sys.path:
    sys.path.insert(0, _pipeline_skill_dir)

try:
    from brand_lookup import (
        get_brand_name_from_drugbank,
        get_brand_name_from_ema,
        get_brand_name_from_pubchem,
    )
    _BRAND_LOOKUP_AVAILABLE = True
except ImportError:
    _BRAND_LOOKUP_AVAILABLE = False
    print("  Warning: brand_lookup module not available, brand name lookup disabled")


# In-memory cache for brand name lookups (avoid repeated API calls)
_BRAND_NAME_CACHE: dict[str, str | None] = {}


logger = logging.getLogger(__name__)
LOOKUP_ERRORS = (http.client.HTTPException, OSError, RuntimeError, LookupError, ValueError, TypeError, AttributeError)


KNOWN_PHARMA_COMPANIES = [
    'Novo Nordisk', 'AbbVie', 'Eli Lilly', 'Pfizer', 'Merck', 'Johnson & Johnson',
    'Bristol-Myers Squibb', 'Roche', 'Novartis', 'Sanofi', 'AstraZeneca',
    'GlaxoSmithKline', 'Amgen', 'Gilead', 'Biogen', 'Regeneron', 'Takeda',
    'Boehringer Ingelheim', 'Bayer', 'Teva', 'Mylan', 'Viatris', 'Moderna',
    'BioNTech', 'Vertex', 'Alexion', 'Incyte', 'Jazz Pharmaceuticals',
    'Horizon Therapeutics', 'Bausch Health', 'Organon', 'Valeant'
]
_GENERIC_NAME_CACHE: dict[str, str | None] = {}
_BRAND_SUFFIXES = (
    'SUBLINGUAL', 'INJECTION', 'ORAL', 'TABLET', 'CAPSULE', 'SOLUTION', 'SUSPENSION',
    'PEN', 'FLEXPEN', 'SOLOSTAR', 'KWIKPEN', 'AUTOINJECTOR', 'SYRINGE',
)


def _optional(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except LOOKUP_ERRORS as error:
        logger.debug('Optional lookup failed: %s', error)
        return None


def _records(response, key='results'):
    data = response.get('data', response) if isinstance(response, dict) else response
    if isinstance(data, dict):
        nested = data.get('data') or {}
        data = data.get(key) or (nested.get(key, []) if isinstance(nested, dict) else [])
    if isinstance(data, dict):
        data = [data]
    return [row for row in data or [] if isinstance(row, dict)]


def _search(funcs, **query):
    search = (funcs or {}).get('drugbank_search')
    return _records(search(**query)) if search else []


def _by_name(funcs, name, limit=5):
    return _search(funcs, method='search_by_name', query=name, limit=limit)


def _identifier(drug):
    return drug.get('drugbank_id', drug.get('primary_id'))


def _details(funcs, identifier):
    reply = funcs['drugbank_search'](method='get_drug_details', drugbank_id=identifier)
    return reply.get('drug', reply.get('data', reply))


def _get_all_brand_names_from_fda(generic_name: str, mcp_funcs: dict[str, Any]) -> list[str]:
    lookup = mcp_funcs.get('fda_lookup')
    if not lookup:
        return []
    brands = {}
    name = generic_name.lower().strip()
    try:
        reply = lookup(search_term=generic_name, search_type='label', limit=50)
        if not reply or not reply.get('success'):
            return []
        for label in _records(reply):
            fields = label.get('openfda', {})
            if not any(name in item.lower() for item in fields.get('generic_name', [])):
                continue
            for brand in fields.get('brand_name', []):
                if not brand or brand.lower() == name:
                    continue
                for suffix in _BRAND_SUFFIXES:
                    if brand.upper().endswith(' ' + suffix):
                        brand = brand[:-len(suffix) - 1].strip()
                if len(brand) > 1:
                    brands.setdefault(brand.upper(), brand)
    except LOOKUP_ERRORS as error:
        print(f'    FDA label search error: {error}')
    return list(brands.values())


def _latest_spending(data):
    for drug in data.get('drugs', []):
        years = drug.get('spending_by_year') if isinstance(drug, dict) else None
        if years:
            amount = float(years[max(years)].get('total_spending', 0))
            if amount:
                return amount
            break
    return sum(float(row.get('Tot_Spndng', row.get('total_spending')) or 0)
               for row in data.get('results', []) if isinstance(row, dict))


def _get_best_brand_for_medicare(generic_name: str, brand_candidates: list[str], mcp_funcs: dict[str, Any]) -> str | None:
    if not brand_candidates:
        return None
    lookup = mcp_funcs.get('medicare_spending')
    best, highest = brand_candidates[0], 0
    if lookup and len(brand_candidates) > 1:
        for brand in brand_candidates[:5]:
            data = _optional(lookup, spending_drug_name=brand, spending_type='part_d', size=1)
            amount = _optional(_latest_spending, data) if data else None
            if amount and amount > highest:
                best, highest = brand, amount
    return best


def get_brand_name(generic_name: str, mcp_funcs: dict[str, Any] | None = None) -> str | None:
    if not generic_name:
        return None
    key = generic_name.lower().strip()
    if key in _BRAND_NAME_CACHE:
        return _BRAND_NAME_CACHE[key]
    if not _BRAND_LOOKUP_AVAILABLE or not mcp_funcs:
        return None

    candidates = _get_all_brand_names_from_fda(generic_name, mcp_funcs)
    brand = _get_best_brand_for_medicare(generic_name, candidates, mcp_funcs)
    if not brand:
        brand = _optional(get_brand_name_from_pubchem, generic_name)
    if not brand:
        rows = _optional(_by_name, mcp_funcs, generic_name, 1)
        identifier = _identifier(rows[0]) if rows else None
        if identifier:
            brand = _optional(get_brand_name_from_drugbank, identifier)
    if not brand:
        brand = _optional(get_brand_name_from_ema, generic_name)
    _BRAND_NAME_CACHE[key] = brand or None
    return _BRAND_NAME_CACHE[key]


def _label_generic(lookup, name, key):
    labels = _records(lookup(search_term=name, search_type='label', limit=5))
    for label in labels:
        fields = label.get('openfda', {})
        names = fields.get('generic_name', [])
        if names and any(brand.lower() == key for brand in fields.get('brand_name', [])):
            return names[0]
        for generic in names:
            if generic.lower() == key:
                return generic
    if labels:
        return next(iter(labels[0].get('openfda', {}).get('generic_name', [])), None)


def get_generic_name(drug_name: str, mcp_funcs: dict[str, Any] | None = None) -> str | None:
    if not drug_name or not mcp_funcs:
        return None
    key = drug_name.lower().strip()
    if key not in _GENERIC_NAME_CACHE:
        lookup = mcp_funcs.get('fda_lookup')
        generic = _optional(_label_generic, lookup, drug_name, key) if lookup else None
        if not generic:
            drugs = _optional(_by_name, mcp_funcs, drug_name)
            if drugs:
                names = [row.get('name') for row in drugs]
                generic = next((name for name in names if name and name.lower() == key), names[0])
        _GENERIC_NAME_CACHE[key] = generic
    return _GENERIC_NAME_CACHE[key]


def get_drug_manufacturer(drug_name: str, mcp_funcs: dict[str, Any] | None = None) -> dict[str, Any] | None:
    try:
        drugs = _by_name(mcp_funcs, drug_name)
        identifier = _identifier(drugs[0]) if drugs else None
    except LOOKUP_ERRORS as error:
        print(f'  Note: Could not get manufacturer from DrugBank: {error}')
        return None
    if not identifier:
        return None

    def manufacturer(name, source):
        return {'manufacturer_name': name, 'drugbank_id': identifier, 'source': 'DrugBank ' + source}

    products = _optional(mcp_funcs['drugbank_search'], method='get_products', drugbank_id=identifier)
    for product in _records(products or {}, 'products'):
        name = product.get('labeller', product.get('manufacturer'))
        if name:
            return manufacturer(name, 'products')

    details = _optional(_details, mcp_funcs, identifier)
    text = (details.get('description') or '') if isinstance(details, dict) else ''
    for verb in ('developed', 'manufactured', 'marketed', 'produced'):
        match = re.search(verb + r' by ([a-z\s&-]+?)(?:\s+and|\s*[,.]|\s+in\s)', text, re.I)
        if match:
            name = match[1].lower().strip()
            for company in KNOWN_PHARMA_COMPANIES:
                if company.lower() in name or name in company.lower():
                    return manufacturer(company, 'description')
    for company in KNOWN_PHARMA_COMPANIES:
        if company.lower() in text.lower():
            return manufacturer(company, 'description (mention)')
    return None


_SEC_TICKERS_CACHE: dict[str, Any] | None = None
_SEC_TICKERS_CACHE_TIME: float | None = None
_SEC_TICKERS_CACHE_TTL = 3600  # Cache for 1 hour


def get_sec_company_tickers() -> dict[str, Any]:
    """Fetch and cache SEC company_tickers.json for CIK/ticker lookup."""
    global _SEC_TICKERS_CACHE, _SEC_TICKERS_CACHE_TIME

    # Check cache validity
    if (
        (_SEC_TICKERS_CACHE and _SEC_TICKERS_CACHE_TIME)
        and (_time.time() - _SEC_TICKERS_CACHE_TIME < _SEC_TICKERS_CACHE_TTL)
    ):
        return _SEC_TICKERS_CACHE

    try:
        url = "https://www.sec.gov/files/company_tickers.json"
        req = urllib.request.Request(
            url,
            headers={
                'User-Agent': (os.getenv('SEC_USER_AGENT') or 'BioClaw SEC Filings https://github.com/DanielTillett/sec-mcp'),
                'Accept-Encoding': 'gzip',
                'Accept': 'application/json'
            }
        )
        with urllib.request.urlopen(req, timeout=30) as response:
            import gzip
            import json
            raw_data = response.read()
            # Handle gzip-compressed response
            if raw_data[:2] == b'\x1f\x8b':  # gzip magic bytes
                raw_data = gzip.decompress(raw_data)
            data = json.loads(raw_data.decode('utf-8'))
            if not isinstance(data, dict):
                return {}
            _SEC_TICKERS_CACHE = data
            _SEC_TICKERS_CACHE_TIME = _time.time()
            return data
    except LOOKUP_ERRORS + (EOFError, zlib.error) as e:
        print(f"    Warning: Failed to fetch SEC tickers: {e}")
        return {}


def lookup_company_in_sec_tickers(company_name: str) -> tuple | None:
    """
    Look up company in SEC tickers JSON by name.
    Returns (cik, ticker) tuple or None if not found.
    """
    tickers_data = get_sec_company_tickers()
    if not tickers_data:
        return None

    def normalize_company_name(name: str) -> str:
        words = name.upper().replace(',', ' ').replace('.', '').replace('-', ' ').split()
        while words and words[-1] in {'INC', 'CORP', 'LLC', 'LTD', 'CO', 'A/S', 'AS', 'SA', 'PLC'}:
            words.pop()
        return ' '.join(words)

    # Do not assign a different issuer just because it shares the first word.
    query = company_name.strip().upper()
    search_name = normalize_company_name(query)
    if not search_name:
        return None
    matches = {}
    for company in tickers_data.values():
        if not isinstance(company, dict) or not company.get('cik_str') or not company.get('ticker'):
            continue
        title = str(company.get('title') or '').strip().upper()
        ticker = company['ticker']
        cik = str(company['cik_str']).zfill(10)
        if query == ticker.upper():
            return cik, ticker
        normal = normalize_company_name(title)
        if query == title:
            score = 3
        elif search_name == normal:
            score = 2
        elif normal.startswith(search_name + ' '):
            score = 1
        else:
            continue
        matches.setdefault(score, {}).setdefault(cik, ticker)

    if matches:
        best = matches[max(matches)]
        if len(best) == 1:
            return next(iter(best.items()))
    return None


def _issuer_ticker(name, search):
    query = re.sub(r'Inc\.?|Corp\.?|LLC|Ltd', '', name).strip()
    result = search(query=query)
    if not result or result.get('error'):
        return None
    data = result.get('data', result)
    rows = data.get('companies', data.get('results', [])) if isinstance(data, dict) else data
    companies = [row for row in rows if isinstance(row, dict)]
    exact = [row for row in companies if any(
        str(row.get(field, '')).casefold() == name.casefold() for field in ('title', 'ticker', 'name')
    )]

    # Multiple share classes are unambiguous only when they refer to one issuer.
    issuers = {}
    for row in exact or companies:
        ticker = row.get('ticker') or row.get('symbol')
        if ticker:
            key = str(row['cik']).zfill(10) if row.get('cik') else ticker
            issuers.setdefault(key, ticker)
    return next(iter(issuers.values())) if len(issuers) == 1 else None


def search_manufacturer_ticker(manufacturer_name: str, mcp_funcs: dict[str, Any] | None = None) -> str | None:
    if not manufacturer_name:
        return None
    match = lookup_company_in_sec_tickers(manufacturer_name)
    if match:
        return match[1]
    search = (mcp_funcs or {}).get('sec_search_companies')
    ticker = _optional(_issuer_ticker, manufacturer_name, search) if search else None
    if not ticker:
        print(f'    Note: Could not find ticker for {manufacturer_name}')
    return ticker


def _match_segment_to_indication(
    segments: dict[str, Any],
    indication: str,
    drug_name: str
) -> dict[str, Any] | None:
    """
    Match SEC/Yahoo segment data to drug indication dynamically.

    Uses fuzzy matching based on indication keywords.

    Args:
        segments: Dict of segment_name -> revenue value or dict
        indication: Drug indication
        drug_name: Drug name

    Returns:
        dict with segment_name, segment_revenue, match_score
    """
    # Build keyword list from indication and drug name
    keywords = []
    if indication:
        keywords.extend(indication.lower().split())
    if drug_name:
        keywords.append(drug_name.lower())

    # Dynamic keyword categories for pharma segment matching
    # These help bridge gap between indication terms and segment names
    segment_keywords = {
        'diabetes': ['diabetes', 'metabolic', 'glp', 'insulin', 'endocrine', 'glucose'],
        'obesity': ['obesity', 'weight', 'metabolic', 'diet'],
        'oncology': ['oncology', 'cancer', 'tumor', 'immuno-oncology', 'hematology'],
        'immunology': ['immunology', 'inflammation', 'rheumatoid', 'arthritis', 'autoimmune', 'tnf'],
        'cardiovascular': ['cardiovascular', 'heart', 'cardio', 'vascular', 'hypertension'],
        'neurology': ['neurology', 'neuro', 'cns', 'brain', 'alzheimer', 'parkinson', 'psych'],
        'respiratory': ['respiratory', 'lung', 'asthma', 'copd', 'pulmonary'],
        'infectious': ['infectious', 'vaccine', 'antiviral', 'antibacterial', 'hiv'],
    }

    best_match = None
    best_score = 0

    for segment_name, segment_data in segments.items():
        segment_lower = segment_name.lower()
        score = 0

        # Direct segment name match with keywords
        for keyword in keywords:
            if keyword in segment_lower:
                score += 10

        # Check category keyword mappings
        for category_keywords in segment_keywords.values():
            # Check if indication matches this category
            if (
                any(kw in segment_lower for kw in category_keywords)
                and any(kw in ' '.join(keywords) for kw in category_keywords)
            ):
                score += 5

        if score > best_score:
            best_score = score
            revenue = segment_data if isinstance(segment_data, (int, float)) else segment_data.get('revenue', segment_data.get('value', 0))
            best_match = {
                'segment_name': segment_name,
                'segment_revenue': revenue,
                'match_score': score
            }

    return best_match


def get_manufacturer_segment_revenue_sec(
    ticker: str,
    indication: str | None = None,
    drug_name: str | None = None,
    mcp_funcs: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """The SEC wrapper does not expose dimensional analysis."""
    return None


def _latest_segments(tables):
    """Read only the latest complete segment row, without geography or totals."""
    import re
    from datetime import datetime

    table = next((item for item in tables if item.get('group') == 'segment'), None)
    # This forecast expects annual revenue in US dollars.
    if not table or table.get('currency') != 'USD' or table.get('period') not in ('Annual', 'TTM'):
        return {}
    if not table.get('rows'):
        return {}
    row = max(table['rows'], key=lambda values: datetime.strptime(values[0], '%b %d, %Y'))
    scales = {'': 1, 'K': 1e3, 'M': 1e6, 'B': 1e9, 'T': 1e12}
    segments = {}
    for name, cell in zip(table['headers'][1:], row[1:], strict=True):
        if name.strip().lower() in ('total', 'total revenue'):
            continue
        match = re.fullmatch(r'\$?(-?[\d,.]+)([KMBT]?)', cell.strip())
        if not match or name in segments:
            return {}
        segments[name] = float(match[1].replace(',', '')) * scales[match[2]]
    return segments


def get_manufacturer_segment_revenue_yahoo(
    ticker: str,
    indication: str | None = None,
    drug_name: str | None = None,
    mcp_funcs: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    lookup = (mcp_funcs or {}).get('financials_lookup')
    if not lookup:
        return None
    try:
        response = lookup(method='stock_revenue_breakdown', symbol=ticker)
        if not isinstance(response, dict):
            return None
        segments = _latest_segments(response.get('breakdowns') or [])
        if not segments:
            print('    No eligible annual USD segments from Stock Analysis')
            return None
        total = sum(segments.values())
        match = _match_segment_to_indication(segments, indication or '', drug_name or '') or {
            'segment_name': 'Reported segment total', 'segment_revenue': total, 'match_score': 0,
        }
        return dict(match, ticker=ticker, source='Stock Analysis', total_revenue=total, all_segments=segments)
    except LOOKUP_ERRORS as error:
        print(f'    Yahoo Finance failed: {error}')
        return None


def get_manufacturer_segment_revenue(
    drug_name: str,
    indication: str | None = None,
    mcp_funcs: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    info = get_drug_manufacturer(drug_name, mcp_funcs) if mcp_funcs else None
    if not info:
        return None
    company = info['manufacturer_name']
    print(f'    Manufacturer: {company}')
    ticker = search_manufacturer_ticker(company, mcp_funcs)
    if not ticker:
        return None
    print(f'    Ticker: {ticker}')
    for source, note, lookup in (
        ('SEC XBRL', 'dimensional analysis', get_manufacturer_segment_revenue_sec),
        ('Yahoo Finance', 'fallback', get_manufacturer_segment_revenue_yahoo),
    ):
        print(f'    Trying {source} {note}...')
        result = lookup(ticker=ticker, indication=indication, drug_name=drug_name, mcp_funcs=mcp_funcs)
        if result and (source != 'SEC XBRL' or result.get('segment_revenue', 0) > 0):
            result['manufacturer'] = company
            print(f"    ✓ {source}: {result['segment_name']} = ${result['segment_revenue']:,.0f}")
            return result
    print('    ✗ No segment revenue found')
    return None


def get_drug_details(drug_name: str, mcp_funcs: dict[str, Any] | None = None) -> dict[str, Any]:
    result = dict(drug_name=drug_name, drugbank_id=None, generic_name=None, brand_name=None,
                  drug_type=None, categories=[], targets=[], mechanism=None, indication=None)
    try:
        rows = _by_name(mcp_funcs, drug_name)
        if not rows:
            return result
        drug = _summary(rows[0])
        result.update(drugbank_id=drug['drugbank_id'], generic_name=drug['name'], drug_type=drug['type'])
        if drug['name']:
            result['brand_name'] = get_brand_name(drug['name'], mcp_funcs)
    except LOOKUP_ERRORS as error:
        print(f'  Warning: DrugBank search failed: {error}')
        return result

    if result['drugbank_id']:
        try:
            details = _details(mcp_funcs, result['drugbank_id'])
            if isinstance(details, dict):
                result.update(categories=details.get('categories', []), targets=details.get('targets', []),
                              mechanism=details.get('mechanism_of_action'), indication=details.get('indication'))
        except LOOKUP_ERRORS as error:
            print(f'  Warning: Could not get drug details: {error}')
    return result


def _summary(drug):
    return {
        'name': drug.get('name', drug.get('generic_name')),
        'drugbank_id': _identifier(drug),
        'type': drug.get('type', drug.get('drug_type')),
    }


def _matches(funcs, field, limit, **query):
    try:
        rows = _search(funcs, method='search_by_' + field, limit=limit, **query)
        return [_summary(row) for row in rows]
    except LOOKUP_ERRORS as error:
        print(f'  Warning: {field.capitalize()} search failed: {error}')
        return []


def find_drugs_by_target(target: str, limit: int = 20, mcp_funcs: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    return _matches(mcp_funcs, 'target', limit, target=target)


def find_drugs_by_indication(indication: str, limit: int = 20, mcp_funcs: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    return _matches(mcp_funcs, 'indication', limit, query=indication)


def get_competitive_landscape(indication: str, mcp_funcs=None) -> dict[str, Any]:
    """
    Analyze competitive landscape for an indication.

    Uses the indication-drug-pipeline-breakdown skill for comprehensive analysis.
    Runs with skip_regulatory=True for fast results (no FDA/EMA approval checks).

    Args:
        indication: Medical indication

    Returns:
        dict: Competitive landscape analysis with trials, phases, sponsors, drugs
    """
    result = {
        'indication': indication,
        'total_active_trials': 0,
        'phase_distribution': {},
        'top_sponsors': [],
        'active_drugs': [],
        'total_unique_drugs': 0,
        'total_enrollment': 0
    }

    try:
        # Both skills have a progress_tracker module. Keep the caller's module intact.
        previous = sys.modules.pop('progress_tracker', None)
        original_path = sys.path.copy()
        sys.path.insert(0, _pipeline_skill_dir)
        try:
            from get_indication_drug_pipeline_breakdown import get_indication_drug_pipeline_breakdown
        finally:
            sys.path[:] = original_path
            if previous is None:
                sys.modules.pop('progress_tracker', None)
            else:
                sys.modules['progress_tracker'] = previous

        pipeline_result = get_indication_drug_pipeline_breakdown(
            indication=indication,
            skip_regulatory=True,  # Fast mode - no regulatory checks needed
            sample_per_phase=30    # Sample for speed, still representative
        )

        # Extract relevant data for competitive landscape
        result['total_active_trials'] = pipeline_result.get('total_trials', 0)
        result['total_unique_drugs'] = pipeline_result.get('total_unique_drugs', 0)
        result['total_enrollment'] = pipeline_result.get('total_enrollment', 0)

        # Phase distribution from pipeline
        phase_breakdown = pipeline_result.get('phase_breakdown', {})
        phase_distribution = {}
        active_drugs = []
        for phase_name, phase_data in phase_breakdown.items():
            if isinstance(phase_data, dict):
                phase_distribution[phase_name] = phase_data.get('trials', 0)
                # Collect drugs from each phase
                phase_drugs = phase_data.get('drugs', [])
                active_drugs.extend(phase_drugs)

        result['phase_distribution'] = phase_distribution
        result['active_drugs'] = list(set(active_drugs))[:30]  # Dedupe, limit for display

        # Top sponsors from pipeline companies data
        companies = pipeline_result.get('companies', [])
        top_sponsors = [
            (c['company'], c['trials'])
            for c in companies
            if isinstance(c, dict) and c.get('company')
        ]
        result['top_sponsors'] = top_sponsors[:10]

        # Include sponsor type breakdown
        result['sponsor_breakdown'] = pipeline_result.get('sponsor_breakdown', {})

    except ImportError as e:
        print(f"  Warning: Pipeline skill not available, using fallback: {e}")
        # Fallback to simple CT.gov search if pipeline skill unavailable
        result = _get_competitive_landscape_fallback(indication, mcp_funcs)
    except LOOKUP_ERRORS as e:
        print(f"  Warning: Competitive landscape analysis failed: {e}")

    return result


def _get_competitive_landscape_fallback(indication: str, mcp_funcs=None) -> dict[str, Any]:
    """
    Fallback competitive landscape using direct CT.gov search.
    Used only if pipeline skill is unavailable.
    """
    import re

    result = {
        'indication': indication,
        'total_active_trials': 0,
        'phase_distribution': {},
        'top_sponsors': [],
        'active_drugs': []
    }

    try:
        search = (mcp_funcs or {}).get('ctgov_search')
        if not search:
            return {**result, 'error': 'Trial search unavailable'}
        trials_response = search(
            condition=indication,
            status='RECRUITING',
            pageSize=100
        )

        text = trials_response if isinstance(trials_response, str) else trials_response.get('text', str(trials_response))

        # Parse total from "X of Y studies found"
        match = re.search(r'(\d+) of (\d+) studies found', text)
        if match:
            result['total_active_trials'] = int(match.group(2))
        else:
            nct_ids = re.findall(r'NCT\d{8}', text)
            result['total_active_trials'] = len(nct_ids)

        # Parse phases
        phase_counts = {}
        for phase in re.findall(r'\*\*Phase:\*\*\s*(\w+)', text):
            phase_counts[phase] = phase_counts.get(phase, 0) + 1
        result['phase_distribution'] = phase_counts

        # Parse sponsors
        sponsors = {}
        for sponsor in re.findall(r'\*\*(?:Sponsor|Lead Sponsor):\*\*\s*([^\n*]+)', text):
            sponsor = sponsor.strip()
            if sponsor:
                sponsors[sponsor] = sponsors.get(sponsor, 0) + 1
        result['top_sponsors'] = sorted(sponsors.items(), key=lambda x: x[1], reverse=True)[:10]

    except LOOKUP_ERRORS as e:
        print(f"  Warning: Fallback competitive landscape failed: {e}")

    return result


def find_comparable_drugs(
    drug_name: str,
    indication: str | None = None,
    mcp_funcs: dict[str, Any] | None = None
) -> dict[str, Any]:
    if not mcp_funcs:
        return {'drug_name': drug_name, 'error': 'mcp_funcs required'}
    print('  Getting drug details...')
    details = get_drug_details(drug_name, mcp_funcs)
    candidates = []
    for target in (details.get('targets') or [])[:2]:
        name = target.get('name', target) if isinstance(target, dict) else target
        if name:
            print(f'  Finding drugs by target: {name}...')
            candidates.extend(find_drugs_by_target(name, limit=10, mcp_funcs=mcp_funcs))

    condition = indication or details.get('indication')
    if condition:
        print(f'  Finding drugs by indication: {condition[:50]}...')
        candidates.extend(find_drugs_by_indication(condition, limit=10, mcp_funcs=mcp_funcs))

    selected = {}
    for candidate in candidates:
        name = (candidate.get('name') or '').lower()
        if name and name != drug_name.lower():
            selected.setdefault(name, candidate)
        if len(selected) == 5:
            break
    print(f'  Getting spending data for {len(selected)} comparables...')
    lookup = mcp_funcs.get('medicare_spending')
    for row in selected.values():
        try:
            brand = get_brand_name(row['name'], mcp_funcs)
            reply = lookup(spending_drug_name=brand or row['name'], spending_type='part_d', size=5) if lookup else {}
            row['medicare_spending'] = _latest_spending(reply.get('data', reply))
            row['brand_name_used'] = brand
        except LOOKUP_ERRORS as error:
            row.update(medicare_spending=0, spending_error=str(error))

    landscape = {}
    if condition:
        print('  Analyzing competitive landscape...')
        landscape = get_competitive_landscape(condition, mcp_funcs)
    return {
        'drug_name': drug_name, 'drug_details': details,
        'comparable_drugs': list(selected.values()), 'competitive_landscape': landscape,
    }


if __name__ == "__main__":
    # Test with a known drug
    if len(sys.argv) > 1:
        drug = sys.argv[1]
        indication = sys.argv[2] if len(sys.argv) > 2 else None
    else:
        drug = "semaglutide"
        indication = "type 2 diabetes"

    print(f"\n🔍 Comparable Drug Analysis for: {drug}")
    print("=" * 60)

    result = find_comparable_drugs(drug, indication)

    print("\nDrug Details:")
    details = result['drug_details']
    print(f"  Generic Name: {details.get('generic_name')}")
    print(f"  DrugBank ID: {details.get('drugbank_id')}")
    print(f"  Type: {details.get('drug_type')}")

    print("\nComparable Drugs:")
    for comp in result['comparable_drugs']:
        spend = comp.get('medicare_spending')
        spend_str = f"${spend:,.0f}" if spend else "N/A"
        print(f"  • {comp['name']} - Medicare Spending: {spend_str}")

    landscape = result['competitive_landscape']
    if landscape:
        print("\nCompetitive Landscape:")
        print(f"  Active Trials: {landscape.get('total_active_trials', 0)}")
        print(f"  Phase Distribution: {landscape.get('phase_distribution', {})}")
