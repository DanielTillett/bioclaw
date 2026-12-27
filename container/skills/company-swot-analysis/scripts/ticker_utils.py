#!/usr/bin/env python3
"""
Ticker symbol utilities for company SWOT analysis.

This module provides functions for:
- Generating plausible ticker guesses from company names
- Finding tickers using SEC data and MCP APIs
"""

import re
from typing import List, Optional

from swot_constants import COMPANY_SUFFIXES
from sec_lookup import get_sec_company_tickers, normalize_company_name


# ============================================================================
# Ticker Constants
# ============================================================================

VOWELS = 'AEIOU'
CONSONANTS = 'BCDFGHJKLMNPQRSTVWXYZ'
CONSONANTS_NO_Y = 'BCDFGHJKLMNPQRSTVWXZ'  # Y often treated as vowel in tickers


# ============================================================================
# Ticker Generation Functions
# ============================================================================

def generate_ticker_guesses(company_name: str) -> List[str]:
    original = company_name.upper().strip()
    name = original
    for suffix in COMPANY_SUFFIXES:
        name = name.replace(suffix.upper(), '')
    words = name.strip().split()
    if not words:
        return []
    first = words[0]
    guesses = [first, first[:4]]

    def consonants(text, alphabet=CONSONANTS):
        return ''.join(c for c in text if c in alphabet)

    def add(value):
        if len(value) >= 3:
            guesses.append(value[:4])

    for alphabet in (CONSONANTS, CONSONANTS_NO_Y):
        add(first[0] + consonants(first[1:], alphabet))
    middle = consonants(first[1:-1])
    if len(first) >= 4:
        add(first[0] + middle + first[-1])
        if first[0] in VOWELS:
            add(first[1:])
    add(consonants(first))
    add(first[:3])
    guesses.append(''.join(word[0] for word in words))
    parts = original.split()
    if len(parts) >= 2:
        initials = parts[0][0] + parts[1][0]
        guesses.extend(initials + ending for ending in ('IX', 'X', 'I'))
        guesses.append(parts[0][:3] + parts[1][0])
    if len(first) >= 4:
        guesses.append(first[:2] + first[-2:])
    if len(first) >= 5 and middle:
        guesses.append(first[0] + middle[:2] + first[-1])
    return list(dict.fromkeys(symbol for symbol in guesses if len(symbol) >= 2))


def find_ticker(company_name: str,
                lookup_company_in_sec_tickers_fn,
                search_companies_fn,
                get_company_cik_fn) -> Optional[str]:
    """
    Find stock ticker dynamically using SEC company_tickers.json and fallbacks.

    Args:
        company_name: Company name to search for
        lookup_company_in_sec_tickers_fn: Function to lookup in SEC tickers
        search_companies_fn: MCP function to search companies
        get_company_cik_fn: MCP function to get CIK by ticker

    Returns:
        Stock ticker symbol or None
    """
    # PRIMARY METHOD: Use SEC company_tickers.json (most reliable)
    sec_lookup = lookup_company_in_sec_tickers_fn(company_name)
    if sec_lookup:
        cik, ticker = sec_lookup
        return ticker

    # FALLBACK: Try MCP search_companies
    try:
        search_result = search_companies_fn(query=company_name)
        if isinstance(search_result, dict):
            companies = search_result.get('data', [])
            if companies and isinstance(companies, list):
                for company in companies:
                    if company.get('name', '').lower() == company_name.lower():
                        if company.get('ticker'):
                            return company['ticker']
                for company in companies:
                    if company.get('ticker'):
                        return company['ticker']
    except Exception:
        pass

    # LAST RESORT: Try ticker guesses with validation
    # Cross-check guessed tickers against SEC company_tickers.json to ensure
    # the ticker actually belongs to our target company (not a random match
    # like BMI = Badger Meter instead of BPMC = Blueprint Medicines)
    ticker_guesses = generate_ticker_guesses(company_name)
    search_name = normalize_company_name(company_name)
    search_words = [w for w in search_name.split() if len(w) >= 3]
    sec_tickers = get_sec_company_tickers()

    # Build ticker → company name lookup from SEC data
    ticker_to_company = {}
    if sec_tickers:
        for key, company in sec_tickers.items():
            t = company.get('ticker', '')
            if t:
                ticker_to_company[t.upper()] = company.get('title', '')

    for ticker_guess in ticker_guesses:
        try:
            # First validate the ticker exists via CIK
            cik_result = get_company_cik_fn(ticker=ticker_guess)
            ticker_valid = False
            if isinstance(cik_result, dict) and cik_result.get('cik'):
                ticker_valid = True
            elif isinstance(cik_result, str) and re.search(r'CIK:\s*\d{10}', cik_result):
                ticker_valid = True

            if ticker_valid:
                # Cross-check: verify the SEC company name for this ticker
                # shares at least one significant word with our target company
                sec_company_name = ticker_to_company.get(ticker_guess.upper(), '')
                if sec_company_name and search_words:
                    sec_normalized = normalize_company_name(sec_company_name)
                    sec_words = sec_normalized.split()
                    # At least one significant word must match
                    has_match = any(sw in sec_words or any(sw in secw or secw in sw for secw in sec_words)
                                   for sw in search_words)
                    if not has_match:
                        print(f"   Ticker {ticker_guess} maps to '{sec_company_name}', skipping (doesn't match '{company_name}')")
                        continue
                return ticker_guess
        except Exception:
            pass

    # Final fallback: return None (no valid ticker found)
    # Previously returned first word of company name, which caused silent failures downstream
    print(f"   Warning: Could not find ticker for '{company_name}'")
    return None
