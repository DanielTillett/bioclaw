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
    clean = ' '.join(name.upper().translate(str.maketrans('-.,', '   ')).split())
    for suffix in sorted(COMPANY_SUFFIXES, key=len, reverse=True):
        if clean.endswith(suffix.upper()):
            return clean[:-len(suffix)].strip()
    return clean


def lookup_company_in_sec_tickers(company_name: str) -> tuple[str, str] | None:
    query = company_name.strip().upper()
    key = normalize_company_name(query)
    if not key:
        return None

    # Match by ticker first. Accept a name only if one issuer has the best score.
    exact, normalised, prefix = {}, {}, {}
    for row in get_sec_company_tickers().values():
        if not isinstance(row, dict) or not row.get('ticker') or not row.get('cik_str'):
            continue
        cik, ticker = str(row['cik_str']).zfill(10), row['ticker']
        if query == ticker.upper():
            return cik, ticker
        title = str(row.get('title') or '').strip().upper()
        name = normalize_company_name(title)
        if title == query:
            exact.setdefault(cik, ticker)
        elif name == key:
            normalised.setdefault(cik, ticker)
        elif name.startswith(key + ' '):
            prefix.setdefault(cik, ticker)
    best = exact or normalised or prefix
    return next(iter(best.items())) if len(best) == 1 else None
