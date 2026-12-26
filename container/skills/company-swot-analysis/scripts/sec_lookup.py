"""
SEC company lookup utilities for SWOT analysis.

This module provides functions for:
- Fetching and caching SEC company_tickers.json
- Company name normalization for matching
- Looking up CIK and ticker by company name
"""

import gzip
import http.client
import json
import os
import time
import urllib.request
import zlib
from typing import Any

from swot_constants import COMPANY_SUFFIXES

# ============================================================================
# SEC Company Tickers Cache
# ============================================================================

_SEC_TICKERS_CACHE: dict[str, Any] | None = None
_SEC_TICKERS_CACHE_TIME: float | None = None
_SEC_TICKERS_CACHE_TTL = 3600  # Cache for 1 hour


def get_sec_company_tickers() -> dict[str, Any]:
    """Fetch and cache SEC company_tickers.json for CIK/ticker lookup.

    Returns:
        dict: SEC company tickers data keyed by index
    """
    global _SEC_TICKERS_CACHE, _SEC_TICKERS_CACHE_TIME

    # Check cache validity
    if _SEC_TICKERS_CACHE and time.time() - _SEC_TICKERS_CACHE_TIME < _SEC_TICKERS_CACHE_TTL:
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
            raw_data = response.read()
            # Handle gzip-compressed response
            if raw_data[:2] == b'\x1f\x8b':  # gzip magic number
                raw_data = gzip.decompress(raw_data)
            data = json.loads(raw_data.decode('utf-8'))
            if not isinstance(data, dict):
                return {}
            _SEC_TICKERS_CACHE = data
            _SEC_TICKERS_CACHE_TIME = time.time()
            return data
    except (OSError, http.client.HTTPException, EOFError, ValueError, zlib.error) as e:
        print(f"   Warning: Failed to fetch SEC tickers: {e}")
        return {}


def normalize_company_name(name: str) -> str:
    """Normalize company name for matching: uppercase, remove suffixes, normalize hyphens.

    Args:
        name: Raw company name

    Returns:
        str: Normalized company name (uppercase, no suffixes)
    """
    normalized = name.upper().strip()

    # Normalize hyphens, commas, periods to spaces for consistent matching
    # SEC entries like "BEIGENE, LTD." need comma/period removal to match "BeiGene"
    normalized = normalized.replace('-', ' ')
    normalized = normalized.replace(',', ' ')
    normalized = ' '.join(normalized.replace('.', ' ').split())

    # Remove common suffixes for matching (word-boundary safe)
    # Sort by length descending so longer suffixes match first
    # (e.g., ' BIOSCIENCES' before ' SCIENCES')
    sorted_suffixes = sorted(COMPANY_SUFFIXES, key=len, reverse=True)
    for suffix in sorted_suffixes:
        upper_suffix = suffix.upper()
        if normalized.endswith(upper_suffix):
            normalized = normalized[:-len(upper_suffix)]
            break  # Only remove one suffix to avoid over-stripping

    # Collapse multiple spaces and strip
    normalized = ' '.join(normalized.split())
    return normalized


def lookup_company_in_sec_tickers(company_name: str) -> tuple[str, str] | None:
    """
    Look up company in SEC tickers JSON by name.

    Uses fuzzy matching with scoring to find the best match:
    - Exact normalized name match (highest priority)
    - All words match (high priority)
    - First word exact match (medium priority)
    - Unique whole-word prefix match (low priority)

    Args:
        company_name: Company name to search for

    Returns:
        Tuple of (cik, ticker) or None if not found
    """
    tickers_data = get_sec_company_tickers()
    if not tickers_data:
        return None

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
