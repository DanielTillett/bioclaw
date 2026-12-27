"""
Output formatting functions for company US earnings reports.

This module provides functions for:
- Formatting segment revenue time series tables
- Formatting geographic revenue tables
- Formatting consolidated revenue tables
- Formatting capital allocation tables
- Formatting stock valuation metrics
- Formatting analyst estimates
- Formatting peer comparison tables
- Formatting summary sections
"""



def format_consolidated_revenue_table(
    periods_to_display: list[str],
    segment_totals_by_period: dict[str, float],
    quarter_label_to_period: dict[str, str],
    fiscal_year_end: str,
    get_quarter_label_func,
    get_prior_year_quarter_label_func
) -> tuple[str, list[dict]]:
    """Compute growth oldest first, then display newest first."""
    rows = []
    for period in reversed(periods_to_display):
        revenue = segment_totals_by_period.get(period, 0)
        if revenue <= 0:
            continue
        quarter = get_quarter_label_func(period, fiscal_year_end)
        prior = quarter_label_to_period.get(get_prior_year_quarter_label_func(quarter))
        year_ago = segment_totals_by_period.get(prior, 0) if prior else 0
        previous = rows[-1]['revenue'] if rows else 0
        rows.append({
            'quarter': quarter, 'period': period, 'revenue': revenue,
            'yoy_growth': _growth(revenue, year_ago), 'qoq_growth': _growth(revenue, previous),
        })
    rows.reverse()
    lines = [
        "=" * 120, "QUARTERLY CONSOLIDATED REVENUE", "=" * 120, "",
        f"| {'Quarter':<10} | {'Revenue':>12} | {'YoY %':>8} | {'QoQ %':>8} |",
        f"|{'-'*12}|{'-'*14}|{'-'*10}|{'-'*10}|",
    ]
    for row in rows:
        yoy = _growth_text(row['yoy_growth'])
        qoq = _growth_text(row['qoq_growth'])
        lines.append(f"| {row['quarter']:<10} | {_billions(row['revenue']):>12} | {yoy:>8} | {qoq:>8} |")
    return "\n".join(lines), rows


def _growth(current, previous):
    return (current - previous) / previous * 100 if previous > 0 else None


def _growth_text(value, confidence='high'):
    if value is None:
        return '-'
    if confidence == 'anomaly':
        return f"*{value:+.0f}%"
    prefix = {'high': '', 'medium': '~', 'low': '~~'}.get(confidence)
    return f"{prefix}{value:+.1f}%" if prefix is not None else '-'


def _billions(value):
    return f"${value / 1e9:.2f}B" if value else "-"


def _percent(value):
    return f"{value:.1f}%" if value is not None else "-"


def format_capital_allocation_table(
    quarters_data_temp: list[dict],
    cf_quarterly: dict[str, dict[str, float]]
) -> tuple[str, list[dict]]:
    """Format capital allocation table with operating CF, dividends, buybacks, capex.

    Args:
        quarters_data_temp: List of quarter data dicts (from consolidated revenue)
        cf_quarterly: Dict of cash flow metrics by period

    Returns:
        Tuple of (formatted table string, list of capital allocation data dicts)
    """
    lines = []
    lines.append("=" * 120)
    lines.append("QUARTERLY CAPITAL ALLOCATION")
    lines.append("=" * 120)
    lines.append("")
    lines.append(f"| {'Quarter':<10} | {'Op. CF':>12} | {'Dividends':>12} | {'Payout %':>10} | {'Buybacks':>12} | {'CapEx':>12} | {'FCF':>12} |")
    lines.append(f"|{'-'*12}|{'-'*14}|{'-'*14}|{'-'*12}|{'-'*14}|{'-'*14}|{'-'*14}|")

    capital_allocation_quarters = []

    for q_data in quarters_data_temp:
        quarter_label = q_data.get('quarter_label', q_data.get('quarter'))
        period = q_data['period']

        ocf = cf_quarterly['operating_cash_flow'].get(period, 0)
        div = cf_quarterly['dividends'].get(period, 0)
        buybacks = cf_quarterly['share_buybacks'].get(period, 0)
        capex = cf_quarterly['capex'].get(period, 0)

        # Free cash flow = Operating CF - CapEx
        fcf = ocf - capex if ocf and capex else 0

        # Payout ratio = Dividends / Operating CF
        payout_pct = (div / ocf * 100) if ocf > 0 and div > 0 else None

        lines.append(
            f"| {quarter_label:<10} | {_billions(ocf):>12} | {_billions(div):>12} | {_percent(payout_pct):>10} "
            f"| {_billions(buybacks):>12} | {_billions(capex):>12} | {_billions(fcf):>12} |"
        )

        capital_allocation_quarters.append({
            'quarter': quarter_label,
            'period': period,
            'operating_cash_flow': ocf if ocf else None,
            'dividends': div if div else None,
            'payout_ratio': payout_pct,
            'share_buybacks': buybacks if buybacks else None,
            'capex': capex if capex else None,
            'free_cash_flow': fcf if fcf else None
        })

    return "\n".join(lines), capital_allocation_quarters


def _trend_rows(periods, revenue, income, consolidated, fiscal_end, label):
    for period in periods:
        amount = revenue.get(period, 0)
        if amount <= 0:
            continue
        oi = income.get(period, 0)
        total = consolidated.get(period, 0)
        yield {
            'quarter': label(period, fiscal_end), 'period': period, 'revenue': amount,
            'operating_income': oi or None, 'margin': oi / amount * 100 if oi else None,
            'pct_of_total': amount / total * 100 if total > 0 else None,
        }


def _trend_table(name, periods, revenue, rows, anomalies, *, show_rd=False, shares=None):
    columns = [('Quarter', 10), ('Revenue', 12), ('YoY %', 8)]
    if show_rd:
        columns += [('Op. Income', 12), ('Margin', 8), ('R&D', 10), ('R&D %', 6), ('% Total', 8)]
    else:
        columns += [('Operating Income', 18), ('Margin', 8), ('% of Total', 11)]

    def line(cells):
        return "| " + " | ".join(
            cell.ljust(width) if i == 0 else cell.rjust(width)
            for i, (cell, (_, width)) in enumerate(zip(cells, columns))
        ) + " |"

    lines = [
        f"\n{name} Trends:", line([title for title, _ in columns]),
        "|" + "|".join("-" * (width + 2) for _, width in columns) + "|",
    ]
    for row in rows:
        yoy, confidence = row['yoy_growth'], row['yoy_confidence']
        if yoy is not None and confidence == 'anomaly':
            anomalies.append({'segment': name, 'quarter': row['quarter'], 'yoy': yoy})
        cells = [
            row['quarter'], _billions(row['revenue']), _growth_text(yoy, confidence),
            _billions(row['operating_income']), _percent(row['margin']),
        ]
        if show_rd:
            cells.extend([_billions(row['rd_expense']), _percent(row['rd_intensity'])])
        cells.append(_percent(shares[row['period']] if shares is not None else row['pct_of_total']))
        lines.append(line(cells))
    return "\n".join(lines), {
        'latest_period': periods[0] if periods else None,
        'latest_revenue': revenue.get(periods[0], 0) if periods else 0,
        'quarters': rows,
    }


def format_segment_revenue_table(
    segment: str,
    periods_to_display: list[str],
    revenue_series: dict[str, float],
    oi_series: dict[str, float],
    rd_series: dict[str, float],
    segment_totals_by_period: dict[str, float],
    consolidated_revenue_quarterly: dict[str, float],
    quarter_label_to_period: dict[str, str],
    segment_fingerprints: dict,
    segment_match_cache: dict,
    quarters_with_bad_data: set,
    fiscal_year_end: str,
    get_quarter_label_func,
    calculate_yoy_func,
    smart_matches_used: list[dict],
    anomalies_detected: list[dict]
) -> tuple[str, dict]:
    rows = list(_trend_rows(periods_to_display, revenue_series, oi_series,
                            consolidated_revenue_quarterly, fiscal_year_end, get_quarter_label_func))
    # The display and matching use segment totals. JSON retains the consolidated share.
    shares = {}
    for row in rows:
        period, label, revenue = row['period'], row['quarter'], row['revenue']
        total = segment_totals_by_period.get(period, 0)
        shares[period] = revenue / total * 100 if total > 0 else row['pct_of_total']
        growth, confidence, match = calculate_yoy_func(
            segment, revenue, shares[period] or 0, label, segment_fingerprints,
            revenue_series, quarter_label_to_period, segment_match_cache,
        )
        if growth is not None and label in quarters_with_bad_data:
            confidence = 'anomaly'
        if growth is not None and confidence in ('medium', 'low') and match and match != segment:
            smart_matches_used.append({'current': segment, 'matched': match, 'quarter': label})
        rd = rd_series.get(period, 0)
        row.update(rd_expense=rd if rd > 0 else None, rd_intensity=rd / revenue * 100 if rd > 0 else None,
                   yoy_growth=growth, yoy_confidence=confidence,
                   yoy_matched_segment=match if match != segment else None)
    return _trend_table(segment, periods_to_display, revenue_series, rows, anomalies_detected,
                        show_rd=any(rd_series.get(p, 0) > 0 for p in periods_to_display), shares=shares)


def format_geographic_revenue_table(
    geography: str,
    periods_to_display: list[str],
    revenue_series: dict[str, float],
    oi_series: dict[str, float],
    consolidated_revenue_quarterly: dict[str, float],
    quarter_label_to_period: dict[str, str],
    fiscal_year_end: str,
    get_quarter_label_func,
    get_prior_year_quarter_label_func,
    anomalies_detected: list[dict]
) -> tuple[str, dict]:
    rows = list(_trend_rows(periods_to_display, revenue_series, oi_series,
                            consolidated_revenue_quarterly, fiscal_year_end, get_quarter_label_func))
    for row in rows:
        prior = get_prior_year_quarter_label_func(row['quarter'])
        previous = revenue_series.get(quarter_label_to_period[prior], 0) if prior and prior in quarter_label_to_period else 0
        growth = _growth(row['revenue'], previous)
        confidence = None
        if growth is not None:
            confidence = 'high' if -60 <= growth <= 200 else 'anomaly'
        row.update(yoy_growth=growth, yoy_confidence=confidence)
    return _trend_table(geography, periods_to_display, revenue_series, rows, anomalies_detected)


def format_smart_match_footnote(smart_matches_used: list[dict]) -> str:
    """Format footnote for smart matching usage.

    Args:
        smart_matches_used: List of smart match info dicts

    Returns:
        Formatted footnote string
    """
    if not smart_matches_used:
        return ""

    lines = []

    # Deduplicate matches (same current->matched pair)
    unique_matches = {}
    for match in smart_matches_used:
        key = (match['current'], match['matched'])
        if key not in unique_matches:
            unique_matches[key] = match

    lines.append("-" * 80)
    lines.append("Note: ~ indicates YoY calculated using revenue fingerprint matching")
    lines.append("      (segment names changed due to corporate restructuring)")
    for (current, matched) in unique_matches:
        lines.append(f"      • {current} matched to prior-year '{matched}'")

    return "\n".join(lines)


def format_anomaly_footnote(anomalies_detected: list[dict], smart_matches_used: list[dict]) -> str:
    """Format footnote for anomaly detection.

    Args:
        anomalies_detected: List of anomaly info dicts
        smart_matches_used: List of smart match info (to determine if separator needed)

    Returns:
        Formatted footnote string
    """
    if not anomalies_detected:
        return ""

    lines = []

    if not smart_matches_used:
        lines.append("-" * 80)

    lines.append("Note: * indicates unreliable YoY (segments don't sum to 100% in current or prior year)")
    lines.append("      Caused by corporate restructuring (spin-off/segment redefinition)")

    return "\n".join(lines)


def format_stock_valuation_section(stock_valuation: dict) -> str:
    """Format stock valuation metrics section.

    Args:
        stock_valuation: Dict of stock valuation data

    Returns:
        Formatted section string
    """
    if not stock_valuation or not stock_valuation.get('current_price'):
        return ""

    lines = []
    lines.append("=" * 80)
    lines.append("STOCK VALUATION")
    lines.append("=" * 80)

    price = stock_valuation.get('current_price')
    change = stock_valuation.get('day_change')
    change_pct = stock_valuation.get('day_change_pct')
    low_52w = stock_valuation.get('fifty_two_week_low')
    high_52w = stock_valuation.get('fifty_two_week_high')

    price_line = f"\nPrice: ${price:.2f}"
    if change is not None and change_pct is not None:
        price_line += f" ({change:+.2f}, {change_pct:+.2f}%)"
    lines.append(price_line)

    if low_52w and high_52w:
        # Calculate position within 52-week range
        range_pct = ((price - low_52w) / (high_52w - low_52w) * 100) if high_52w > low_52w else 0
        lines.append(f"52-Week Range: ${low_52w:.2f} - ${high_52w:.2f} (currently at {range_pct:.0f}%)")

    lines.append("")
    lines.append(f"| {'Metric':<20} | {'Value':>15} |")
    lines.append(f"|{'-'*22}|{'-'*17}|")

    for key, title in [('market_cap', 'Market Cap'), ('enterprise_value', 'Enterprise Value')]:
        value = stock_valuation.get(key)
        if value:
            amount = f"${value/1e9:.1f}B" if value >= 1e9 else f"${value/1e6:.1f}M"
            lines.append(f"| {title:<20} | {amount:>15} |")

    for key, title in [
        ('trailing_pe', 'Trailing P/E'), ('forward_pe', 'Forward P/E'),
        ('ev_ebitda', 'EV/EBITDA'), ('ev_revenue', 'EV/Revenue'),
        ('peg_ratio', 'PEG Ratio'), ('beta', 'Beta'),
    ]:
        value = stock_valuation.get(key)
        if value:
            lines.append(f"| {title:<20} | {value:>15.2f} |")

    # Dividend info
    div_yield = stock_valuation.get('dividend_yield')
    div_rate = stock_valuation.get('dividend_rate')
    if div_yield:
        div_yield_pct = div_yield * 100 if div_yield < 1 else div_yield
        lines.append(f"| {'Dividend Yield':<20} | {div_yield_pct:>14.2f}% |")
    if div_rate:
        lines.append(f"| {'Annual Dividend':<20} | ${div_rate:>14.2f} |")

    # Moving averages context
    ma_50 = stock_valuation.get('fifty_day_avg')
    ma_200 = stock_valuation.get('two_hundred_day_avg')
    if ma_50 and ma_200 and price:
        lines.append("")
        above_50 = "above" if price > ma_50 else "below"
        above_200 = "above" if price > ma_200 else "below"
        lines.append(f"Price is {above_50} 50-day MA (${ma_50:.2f}) and {above_200} 200-day MA (${ma_200:.2f})")

    return "\n".join(lines)


def format_analyst_estimates_section(analyst_estimates: dict, stock_valuation: dict | None = None) -> str:
    """Format analyst estimates section.

    Args:
        analyst_estimates: Dict of analyst estimate data
        stock_valuation: Optional dict of stock valuation (for current price)

    Returns:
        Formatted section string
    """
    if not any(analyst_estimates.get(key) is not None for key in ('consensus_eps', 'consensus_revenue', 'target_mean', 'target_low', 'target_high', 'recommendation', 'recommendation_score')):
        return ""

    lines = []
    lines.append("=" * 80)
    lines.append("ANALYST ESTIMATES")
    lines.append("=" * 80)

    num_analysts = analyst_estimates.get('num_analysts')
    rec = analyst_estimates.get('recommendation')
    rec_score = analyst_estimates.get('recommendation_score')

    if num_analysts or rec or rec_score is not None:
        consensus_line = f"\nConsensus: {rec if rec else 'N/A'}"
        if rec_score:
            consensus_line += f" (Score: {rec_score:.2f}/5)"
        if num_analysts:
            consensus_line += f" from {int(num_analysts)} analysts"
        lines.append(consensus_line)

    # Price targets
    currency = analyst_estimates.get('price_currency')
    prefix = '$' if currency == 'USD' else f'{currency} ' if currency else ''
    target_mean = analyst_estimates.get('target_mean')
    target_low = analyst_estimates.get('target_low')
    target_high = analyst_estimates.get('target_high')

    if target_mean is not None:
        price = stock_valuation.get('current_price') if stock_valuation else None
        upside = ((target_mean / price - 1) * 100) if price else None

        lines.append("\nPrice Targets:")
        target_str = f"{prefix}{target_mean:.2f}"
        if upside is not None:
            target_str += f" ({upside:+.1f}% vs current)"
        lines.append(f"  Mean Target: {target_str}")
        if target_low is not None and target_high is not None:
            lines.append(f"  Range: {prefix}{target_low:.2f} - {prefix}{target_high:.2f}")

    # EPS Estimates (consensus-based)
    currency = analyst_estimates.get('eps_currency')
    prefix = '$' if currency == 'USD' else f'{currency} ' if currency else ''
    consensus_eps = analyst_estimates.get('consensus_eps')
    eps_low = analyst_estimates.get('eps_low')
    eps_high = analyst_estimates.get('eps_high')

    if consensus_eps is not None:
        lines.append("\nEPS Estimate (Next Quarter):")
        lines.append(f"  Consensus: {prefix}{consensus_eps:.2f}")
        if eps_low is not None and eps_high is not None:
            lines.append(f"  Range: {prefix}{eps_low:.2f} - {prefix}{eps_high:.2f}")

    # Revenue Estimates (consensus-based)
    currency = analyst_estimates.get('revenue_currency')
    prefix = '$' if currency == 'USD' else f'{currency} ' if currency else ''
    consensus_rev = analyst_estimates.get('consensus_revenue')
    rev_low = analyst_estimates.get('revenue_low')
    rev_high = analyst_estimates.get('revenue_high')

    if consensus_rev is not None:
        lines.append("\nRevenue Estimate (Next Quarter):")
        rev_str = f"{prefix}{consensus_rev/1e9:.2f}B" if consensus_rev >= 1e9 else f"{prefix}{consensus_rev/1e6:.1f}M"
        lines.append(f"  Consensus: {rev_str}")
        if rev_low is not None and rev_high is not None:
            low_str = f"{prefix}{rev_low/1e9:.2f}B" if rev_low >= 1e9 else f"{prefix}{rev_low/1e6:.1f}M"
            high_str = f"{prefix}{rev_high/1e9:.2f}B" if rev_high >= 1e9 else f"{prefix}{rev_high/1e6:.1f}M"
            lines.append(f"  Range: {low_str} - {high_str}")

    return "\n".join(lines)


def format_peer_comparison_section(peer_comparison: dict) -> str:
    """Format peer comparison section.

    Args:
        peer_comparison: Dict of peer comparison data

    Returns:
        Formatted section string
    """
    if not peer_comparison or not (peer_comparison.get('valuation') or peer_comparison.get('peer_tickers')):
        return ""

    lines = []
    lines.append("=" * 80)
    lines.append("PEER COMPARISON")
    lines.append("=" * 80)

    industry = peer_comparison.get('industry')
    sector = peer_comparison.get('sector')
    peers = peer_comparison.get('peer_tickers', [])
    peer_source = peer_comparison.get('peer_source', 'unknown')

    if industry or sector:
        lines.append(f"\nIndustry: {industry or 'N/A'}")
        if sector:
            lines.append(f"Sector: {sector}")

    if peers:
        source_label = ''
        if peer_source == 'sec_sic_search':
            source_label = ' (via SEC SIC search)'
        elif peer_source == 'yahoo_validated':
            source_label = ' (Yahoo, validated)'
        elif peer_source == 'yahoo_filtered':
            source_label = ' (Yahoo, filtered)'
        lines.append(f"Peers{source_label}: {', '.join(peers)}")

    valuation = peer_comparison.get('valuation', [])
    if valuation:
        lines.append(f"\n| {'Company':<8} | {'Market Cap':>12} | {'Fwd P/E':>8} |")
        lines.append(f"|{'-'*10}|{'-'*14}|{'-'*10}|")

        for v in valuation:
            ticker_str = (v.get('ticker') or 'N/A')[:8]
            mkt_cap = v.get('market_cap') or '-'
            fwd_pe = v.get('forward_pe') or '-'
            lines.append(f"| {ticker_str:<8} | {mkt_cap!s:>12} | {fwd_pe!s:>8} |")

    growth = peer_comparison.get('growth', [])
    if growth:
        lines.append(f"\n| {'Company':<8} | {'Rev Growth':>12} | {'Earn Growth':>12} |")
        lines.append(f"|{'-'*10}|{'-'*14}|{'-'*14}|")

        for g in growth:
            ticker_str = (g.get('ticker') or 'N/A')[:8]
            rev_growth = g.get('revenue_growth') or '-'
            earn_growth = g.get('earnings_growth') or '-'
            lines.append(f"| {ticker_str:<8} | {rev_growth!s:>12} | {earn_growth!s:>12} |")

    return "\n".join(lines)


def format_summary_section(
    company_name: str,
    ticker: str,
    cik: str,
    latest_period: str,
    filtered_segments: dict,
    filtered_geographies: dict,
    periods_to_display: list,
    all_periods_sorted: list,
    dimensional_facts_count: int
) -> str:
    """Format summary section.

    Args:
        company_name: Company name
        ticker: Stock ticker
        cik: CIK number
        latest_period: Latest period date
        filtered_segments: Dict of filtered segments
        filtered_geographies: Dict of filtered geographies
        periods_to_display: List of periods displayed
        all_periods_sorted: List of all periods fetched
        dimensional_facts_count: Count of XBRL dimensional facts

    Returns:
        Formatted section string
    """
    lines = []
    lines.append("=" * 80)
    lines.append("SUMMARY")
    lines.append("=" * 80)
    lines.append(f"\nCompany: {company_name} ({ticker})")
    lines.append(f"CIK: {cik}")
    lines.append(f"Latest Period: {latest_period}")
    lines.append(f"\nSegments analyzed: {len(filtered_segments)}")
    lines.append(f"Geographies analyzed: {len(filtered_geographies)}")
    lines.append(f"Quarters displayed: {len(periods_to_display)}")
    lines.append(f"Quarters fetched (for YoY): {len(all_periods_sorted)}")
    lines.append(f"XBRL dimensional facts: {dimensional_facts_count}")

    return "\n".join(lines)


def format_main_output_key_metrics(result: dict) -> str:
    """Format key metrics for main script output (after main function returns).

    Args:
        result: Result dict from get_company_us_earnings()

    Returns:
        Formatted key metrics string
    """
    lines = []
    lines.append("=" * 80)
    lines.append("KEY METRICS")
    lines.append("=" * 80)

    if result.get('segment_revenue'):
        lines.append("\nSegments by Revenue:")
        segments_sorted = sorted(
            result['segment_revenue'].items(),
            key=lambda x: x[1]['latest_revenue'],
            reverse=True
        )
        for i, (segment, data) in enumerate(segments_sorted, 1):
            revenue = data['latest_revenue']
            total_segment = sum(s['latest_revenue'] for s in result['segment_revenue'].values())
            pct = (revenue / total_segment * 100) if total_segment > 0 else 0
            lines.append(f"{i}. {segment}: ${revenue:,.0f} ({pct:.1f}%)")

    if result.get('geographic_revenue') and len(result['geographic_revenue']) > 0:
        lines.append("\nGeographies by Revenue:")
        geographies_sorted = sorted(
            result['geographic_revenue'].items(),
            key=lambda x: x[1]['latest_revenue'],
            reverse=True
        )
        for i, (geography, data) in enumerate(geographies_sorted, 1):
            revenue = data['latest_revenue']
            total_geo = sum(g['latest_revenue'] for g in result['geographic_revenue'].values())
            pct = (revenue / total_geo * 100) if total_geo > 0 else 0
            lines.append(f"{i}. {geography}: ${revenue:,.0f} ({pct:.1f}%)")

    return "\n".join(lines)
