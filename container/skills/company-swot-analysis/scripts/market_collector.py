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


def get_market_performance(company_name: str, mcp_funcs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Collect market data from Yahoo Finance.

    Returns:
        dict: market_cap, stock_price, pe_ratio, success, error (if any)
    """
    print(f"\n📈 Collecting market data for {company_name}...")

    if not mcp_funcs:
        return {'market_cap': None, 'stock_price': None, 'pe_ratio': None, 'success': False, 'error': 'No MCP functions provided'}

    financial_intelligence = mcp_funcs.get('financials_lookup')
    if not financial_intelligence:
        return {'market_cap': None, 'stock_price': None, 'pe_ratio': None, 'success': False, 'error': 'Financial intelligence function not available'}

    try:
        # Find ticker dynamically - no hardcoded map!
        symbol = _find_ticker_for_market(company_name, mcp_funcs=mcp_funcs)
        if not symbol:
            return {'market_cap': None, 'stock_price': None, 'pe_ratio': None, 'success': False, 'error': f'Could not find ticker for {company_name}'}
        print(f"   Using ticker: {symbol}")
        result = financial_intelligence(method='stock_summary', symbol=symbol)

        if result.get('price') is None or result.get('currency') != 'USD':
            raise ValueError(result.get('error') or 'No USD quote available')
        pe = result.get('trailingPE')
        return {
            'market_cap': result.get('marketCap'), 'stock_price': result['price'],
            'pe_ratio': pe if pe is not None else result.get('forwardPE'), 'success': True,
        }
    except (OSError, RuntimeError, ValueError, TypeError, LookupError, AttributeError) as e:
        return {'market_cap': None, 'stock_price': None, 'pe_ratio': None, 'success': False, 'error': str(e)}


def get_peer_comparison(company_name: str, mcp_funcs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Get peer comparison data from Yahoo Finance.

    Returns:
        dict: peers (list), peer_count, success, error (if any)
    """
    print(f"\n👥 Getting peer comparison for {company_name}...")

    if not mcp_funcs:
        return {'peers': [], 'peer_count': 0, 'success': False, 'error': 'No MCP functions provided'}

    financial_intelligence = mcp_funcs.get('financials_lookup')
    if not financial_intelligence:
        return {'peers': [], 'peer_count': 0, 'success': False, 'error': 'Financial intelligence function not available'}

    try:
        # Find ticker using imported function from ticker_utils
        symbol = _find_ticker_for_market(company_name, mcp_funcs=mcp_funcs)
        if not symbol:
            return {'peers': [], 'peer_count': 0, 'success': False, 'error': f'Could not find ticker for {company_name}'}
        print(f"   Using ticker: {symbol}")

        result = financial_intelligence(method='stock_peers', symbol=symbol)

        target = result.get('target') or {}
        peers = []
        for row in result.get('rows', []):
            if row.get('symbol') == symbol or row.get('currency') != 'USD':
                continue
            if target.get('sector') and row.get('sector') != target['sector']:
                continue
            peers.append({
                'ticker': row['symbol'], 'name': row.get('name'),
                'market_cap': row.get('marketCap'), 'pe_ratio': row.get('trailingPE'),
            })
        if not peers:
            raise ValueError(result.get('error') or 'No comparable USD peers available')
        return {
            'peers': peers, 'peer_count': len(peers), 'target_pe': target.get('trailingPE'),
            'target_market_cap': target.get('marketCap') if target.get('currency') == 'USD' else None,
            'success': True,
        }
    except (OSError, RuntimeError, ValueError, TypeError, LookupError, AttributeError) as e:
        print(f"   Error getting peers: {e}")
        return {'peers': [], 'peer_count': 0, 'success': False, 'error': str(e)}
