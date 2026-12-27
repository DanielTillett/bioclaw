"""
Market data collection for company SWOT analysis.

This module provides functions for:
- Getting market performance data (market cap, P/E, stock price)
- Peer comparison analysis
"""

from typing import Any

# All MCP functions are now accessed via mcp_funcs parameter
# No direct imports from mcp.servers.* allowed
from sec_lookup import lookup_company_in_sec_tickers
from ticker_utils import find_ticker


def _find_ticker_for_market(company_name: str, mcp_funcs: dict[str, Any] | None = None) -> str | None:
    """Find stock ticker using available lookup methods."""
    if not mcp_funcs:
        return None

    search_companies = mcp_funcs.get('sec_search_companies')
    get_company_cik = mcp_funcs.get('sec_get_cik')

    return find_ticker(
        company_name,
        lookup_company_in_sec_tickers_fn=lookup_company_in_sec_tickers,
        search_companies_fn=search_companies,
        get_company_cik_fn=get_company_cik
    )



_LOOKUP_ERRORS = (OSError, RuntimeError, ValueError, TypeError, LookupError, AttributeError)


def _lookup(company, funcs, method):
    if not funcs:
        raise ValueError('No MCP functions provided')
    lookup = funcs.get('financials_lookup')
    if not lookup:
        raise ValueError('Financial intelligence function not available')
    symbol = _find_ticker_for_market(company, mcp_funcs=funcs)
    if not symbol:
        raise ValueError(f'Could not find ticker for {company}')
    print(f"   Using ticker: {symbol}")
    return symbol, lookup(method=method, symbol=symbol)


def get_market_performance(company_name: str, mcp_funcs: dict[str, Any] | None = None) -> dict[str, Any]:
    print(f"\n📈 Collecting market data for {company_name}...")
    try:
        _, quote = _lookup(company_name, mcp_funcs, 'stock_summary')
        if quote.get('price') is None or quote.get('currency') != 'USD':
            raise ValueError(quote.get('error') or 'No USD quote available')
        pe = quote.get('trailingPE')
        return {
            'market_cap': quote.get('marketCap'), 'stock_price': quote['price'],
            'pe_ratio': quote.get('forwardPE') if pe is None else pe, 'success': True,
        }
    except _LOOKUP_ERRORS as error:
        return dict(market_cap=None, stock_price=None, pe_ratio=None, success=False, error=str(error))


def get_peer_comparison(company_name: str, mcp_funcs: dict[str, Any] | None = None) -> dict[str, Any]:
    print(f"\n👥 Getting peer comparison for {company_name}...")
    try:
        symbol, data = _lookup(company_name, mcp_funcs, 'stock_peers')
        target = data.get('target') or {}
        sector = target.get('sector')
        peers = [
            dict(ticker=row['symbol'], name=row.get('name'), market_cap=row.get('marketCap'),
                 pe_ratio=row.get('trailingPE'))
            for row in data.get('rows', [])
            if row.get('symbol') != symbol and row.get('currency') == 'USD'
            and (not sector or row.get('sector') == sector)
        ]
        if not peers:
            raise ValueError(data.get('error') or 'No comparable USD peers available')
        return {
            'peers': peers, 'peer_count': len(peers), 'target_pe': target.get('trailingPE'),
            'target_market_cap': target.get('marketCap') if target.get('currency') == 'USD' else None,
            'success': True,
        }
    except _LOOKUP_ERRORS as error:
        print(f"   Error getting peers: {error}")
        return dict(peers=[], peer_count=0, success=False, error=str(error))
