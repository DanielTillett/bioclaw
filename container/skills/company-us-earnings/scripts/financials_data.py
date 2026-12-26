"""Map Financials MCP results to the US earnings report."""


def valuation(row):
    if not row.get('symbol') or row.get('error'):
        return {}
    fields = {
        'current_price': 'price',
        'previous_close': 'previousClose',
        'day_change': 'change',
        'day_change_pct': 'changePct',
        'fifty_two_week_low': 'fiftyTwoWeekLow',
        'fifty_two_week_high': 'fiftyTwoWeekHigh',
        'fifty_day_avg': 'fiftyDayAverage',
        'two_hundred_day_avg': 'twoHundredDayAverage',
        'market_cap': 'marketCap',
        'enterprise_value': 'enterpriseValue',
        'shares_outstanding': 'sharesOutstanding',
        'trailing_pe': 'trailingPE',
        'forward_pe': 'forwardPE',
        'peg_ratio': 'pegRatio',
        'ev_ebitda': 'enterpriseToEbitda',
        'ev_revenue': 'enterpriseToRevenue',
        'trailing_eps': 'trailingEPS',
        'forward_eps': 'forwardEPS',
        'beta': 'beta',
        'dividend_rate': 'dividendRate',
        'payout_ratio': 'payoutPct',
        'ex_dividend_date': 'exDividendDate',
        'currency': 'currency',
    }
    result = {name: row.get(field) for name, field in fields.items()}
    if row.get('dividendYieldPct') is not None:
        result['dividend_yield'] = row['dividendYieldPct'] / 100
    if (
        result['market_cap'] is None
        and row.get('price') is not None
        and row.get('sharesOutstanding')
    ):
        result['market_cap'] = row['price'] * row['sharesOutstanding']
        result['market_cap_calculated'] = True
    return result


def estimates(data):
    if data.get('error'):
        return {}
    # The report displays next quarter, not the current quarter or the next year.
    quarter = next(
        (row for row in data.get('estimates', []) if row.get('period') == '+1q'), {}
    )
    eps = quarter.get('earningsEstimate') or {}
    revenue = quarter.get('revenueEstimate') or {}
    return {
        'consensus_eps': eps.get('avg'),
        'eps_high': eps.get('high'),
        'eps_low': eps.get('low'),
        'consensus_revenue': revenue.get('avg'),
        'revenue_high': revenue.get('high'),
        'revenue_low': revenue.get('low'),
        'target_mean': data.get('targetMeanPrice'),
        'target_high': data.get('targetHighPrice'),
        'target_low': data.get('targetLowPrice'),
        'num_analysts': data.get('numberOfAnalysts'),
        'recommendation': data.get('recommendationKey'),
        'recommendation_score': data.get('recommendationMean'),
        'price_currency': data.get('priceCurrency'),
        'eps_currency': eps.get('earningsCurrency') or data.get('financialCurrency'),
        'revenue_currency': revenue.get('revenueCurrency')
        or data.get('financialCurrency'),
    }


def peer_value(row):
    cap = valuation(row).get('market_cap')
    currency = row.get('currency')
    return {
        'ticker': row['symbol'],
        'market_cap': f'{currency or ""} {cap / 1e9:.2f}B'.strip()
        if cap is not None
        else None,
        'pe_ratio': row.get('trailingPE'),
        'forward_pe': row.get('forwardPE'),
        'peg_ratio': row.get('pegRatio'),
        'pb_ratio': row.get('priceToBook'),
    }


def peers(data):
    target = data.get('target') or {}
    rows = data.get('rows', [])

    def percent(value):
        return f'{value:.2f}%' if value is not None else None

    return {
        'industry': target.get('industry'),
        'sector': target.get('sector'),
        'peer_tickers': [row['symbol'] for row in rows],
        'valuation': [peer_value(row) for row in ([target] if target else []) + rows],
        'growth': [
            {
                'ticker': row['symbol'],
                'revenue_growth': percent(row.get('revenueGrowthPct')),
                'earnings_growth': percent(row.get('earningsGrowthPct')),
            }
            for row in rows
        ],
    }
