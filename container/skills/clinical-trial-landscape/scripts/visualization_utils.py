"""Render each report section independently, in display order."""

from datetime import datetime, timezone

BORDER = "=" * 80
RULE = "-" * 80


def _truncate(text: str, max_len: int) -> str:
    if not text:
        return ""
    return text if len(text) <= max_len else text[:max_len - 3] + "..."


def _fmt_count(count) -> str:
    if count is None:
        return "N/A"
    if isinstance(count, str):
        try:
            count = int(float(count))
        except ValueError:
            return count
    for scale, unit in ((1_000_000, "M"), (1_000, "K")):
        if count >= scale:
            return f"{count / scale:.1f}{unit}"
    return str(count)


def _bar(value: int, max_value: int, width: int = 30) -> str:
    if max_value <= 0:
        return ""
    filled = min(width, int(value / max_value * width))
    return "#" * filled + "." * (width - filled)


def _display_limit(items: list, min_show: int = 5, max_show: int = 25) -> int:
    n = len(items)
    return n if n <= max_show else max(min_show, min(max_show, n * 3 // 10))


def _overview(overview):
    if overview.get('error') and not overview.get('total_trials'):
        yield f"  [Data unavailable: {overview['error']}]"
        return
    total = overview.get('total_trials', 0)
    yield f"  Total Trials Found:  {total}"
    yield ""

    phase_bkdn = overview.get('phase_breakdown', {})
    if phase_bkdn:
        yield f"  Phase Breakdown:"
        for phase, count in sorted(phase_bkdn.items()):
            yield f"    {phase:<12} {count:>5}"

    yield ""
    status_bkdn = overview.get('status_breakdown', {})
    if status_bkdn:
        yield f"  Status Breakdown:"
        for status, count in sorted(status_bkdn.items()):
            yield f"    {status:<30} {count:>5}"


def _phase_distribution(phase_dist):
    if phase_dist.get('error') and not phase_dist.get('phases'):
        yield f"  [Data unavailable: {phase_dist['error']}]"
        return
    phases = phase_dist.get('phases', {})
    if phases:
        max_count = max(phases.values()) if phases else 1
        for phase, count in sorted(phases.items()):
            bar = _bar(count, max_count, 30)
            yield f"  {phase:<12} {count:>5}  {bar}"
    else:
        yield "  No phase data available"

    trends = phase_dist.get('year_trends', {})
    if trends:
        yield ""
        yield "  Year-over-Year Trend:"
        max_year_count = max(trends.values()) if trends else 1
        for year, count in sorted(trends.items()):
            bar = _bar(count, max_year_count, 20)
            yield f"    {year}  {count:>5} trials  {bar}"


def _enrollment(enrollment):
    if enrollment.get('error') and not enrollment.get('total_enrolled'):
        yield f"  [Data unavailable: {enrollment['error']}]"
        return
    total_enrolled = enrollment.get('total_enrolled', 0)
    median_enrolled = enrollment.get('median_per_trial', 0)
    yield f"  Total Enrolled:       {_fmt_count(total_enrolled)}"
    yield f"  Median per Trial:     {_fmt_count(median_enrolled)}"
    yield f"  Trials with Data:     {enrollment.get('trials_with_data', 0)}"

    largest = enrollment.get('largest_trials', [])
    if largest:
        show_count = _display_limit(largest, min_show=5, max_show=15)
        yield ""
        yield f"  Largest Trials (top {show_count}):"
        yield f"  {'NCT ID':<15} {'Enrollment':>10}  {'Title'}"
        yield f"  {'~' * 15} {'~' * 10}  {'~' * 45}"
        for t in largest[:show_count]:
            yield (
                f"  {t.get('nct_id', 'N/A'):<15} "
                f"{t.get('enrollment', 0):>10}  "
                f"{_truncate(t.get('title', ''), 45)}"
            )


def _endpoints(endpoints):
    if endpoints.get('error') and not endpoints.get('primary_endpoints'):
        yield f"  [Data unavailable: {endpoints['error']}]"
        return
    primary = endpoints.get('primary_endpoints', [])
    if primary:
        show_count = _display_limit(primary, min_show=5, max_show=20)
        yield f"  Primary Endpoint Frequency:"
        max_ep = primary[0].get('count', 1) if primary else 1
        for ep in primary[:show_count]:
            bar = _bar(ep.get('count', 0), max_ep, 20)
            yield (
                f"    {_truncate(ep.get('name', ''), 35):<37} "
                f"{ep.get('count', 0):>3}  {bar}"
            )
    else:
        yield "  No endpoint data extracted"

    novel = endpoints.get('novel_endpoints', [])
    if novel:
        show_count = _display_limit(novel, min_show=3, max_show=10)
        yield ""
        yield "  Novel / Emerging Endpoints:"
        for ep in novel[:show_count]:
            yield f"    - {ep}"

    pub_endpoints = endpoints.get('pubmed_endpoint_trends', [])
    if pub_endpoints:
        show_count = _display_limit(pub_endpoints, min_show=3, max_show=10)
        yield ""
        yield "  Recent Publications on Endpoints:"
        for p in pub_endpoints[:show_count]:
            yield f"    - {_truncate(p.get('title', ''), 70)}"
            if p.get('pmid'):
                yield f"      PMID: {p['pmid']}"


def _sponsors(sponsors):
    if sponsors.get('error') and not sponsors.get('top_sponsors'):
        yield f"  [Data unavailable: {sponsors['error']}]"
        return
    top_sponsors = sponsors.get('top_sponsors', [])
    if top_sponsors:
        show_count = _display_limit(top_sponsors, min_show=5, max_show=20)
        yield f"  Top Sponsors by Trial Count (showing {show_count} of {len(top_sponsors)}):"
        yield f"  {'Sponsor':<45} {'Trials':>6}"
        yield f"  {'~' * 45} {'~' * 6}"
        for s in top_sponsors[:show_count]:
            yield (
                f"  {_truncate(s.get('name', ''), 43):<45} "
                f"{s.get('count', 0):>6}"
            )

    sector = sponsors.get('sector_split', {})
    if sector:
        yield ""
        yield "  Sector Split:"
        for sec, count in sector.items():
            yield f"    {sec:<20} {count:>5}"


def _geography(geography):
    if geography.get('error') and not geography.get('top_countries'):
        yield f"  [Data unavailable: {geography['error']}]"
        return
    top_countries = geography.get('top_countries', [])
    if top_countries:
        show_count = _display_limit(top_countries, min_show=5, max_show=20)
        yield f"  Top Countries by Site Count:"
        max_sites = top_countries[0].get('count', 1) if top_countries else 1
        for c in top_countries[:show_count]:
            bar = _bar(c.get('count', 0), max_sites, 20)
            yield (
                f"    {_truncate(c.get('country', ''), 25):<27} "
                f"{c.get('count', 0):>5}  {bar}"
            )

    regional = geography.get('regional_distribution', {})
    if regional:
        yield ""
        yield "  Regional Distribution:"
        for region, count in regional.items():
            yield f"    {region:<20} {count:>5}"


def _competitors(competitors):
    if competitors.get('error') and not competitors.get('items'):
        yield f"  [Data unavailable: {competitors['error']}]"
        return
    items = competitors.get('items', [])
    if items:
        show_count = _display_limit(items, min_show=5, max_show=25)
        comp_type = competitors.get('type', 'drug')
        if comp_type == 'drug':
            yield f"  Drugs in Development ({len(items)} found, showing {show_count}):"
            yield f"  {'Drug':<30} {'Phase':>8}  {'Status'}"
            yield f"  {'~' * 30} {'~' * 8}  {'~' * 20}"
            for item in items[:show_count]:
                yield (
                    f"  {_truncate(item.get('name', ''), 28):<30} "
                    f"{item.get('phase', 'N/A'):>8}  "
                    f"{item.get('status', '')}"
                )
        else:
            yield f"  Indications Being Tested ({len(items)} found, showing {show_count}):"
            for item in items[:show_count]:
                trial_count = item.get('trial_count', '')
                extra = f" ({trial_count} trials)" if trial_count else ''
                yield f"    - {item.get('name', '')}{extra}"
    else:
        yield "  No competitor data available"


SECTIONS = (
    ("overview", "OVERVIEW", _overview),
    ("phase_distribution", "PHASE DISTRIBUTION", _phase_distribution),
    ("enrollment", "ENROLLMENT", _enrollment),
    ("endpoints", "ENDPOINTS", _endpoints),
    ("sponsors", "SPONSORS", _sponsors),
    ("geography", "GEOGRAPHY", _geography),
    ("competitors", "COMPETITORS", _competitors),
)


def generate_report(data: dict) -> str:
    lines = [BORDER, f"  CLINICAL TRIAL LANDSCAPE: {data.get('query', 'Unknown').upper()}",
             f"  Query Type: {data.get('query_type', 'auto')}", BORDER]
    for key, title, render in SECTIONS:
        if key in ("endpoints", "sponsors") and data.get("_skip_" + key):
            continue
        lines.extend(("", title, RULE))
        lines.extend(render(data.get(key, {})))

    lines.extend(("", BORDER, "PROVENANCE", RULE))
    sources = data.get("provenance", [])
    lines.extend(f"  > {source}" for source in sources)
    if errors := data.get("errors"):
        lines.extend(("", "  Sections with errors: " + ", ".join(errors)))
    now = datetime.now(timezone.utc)
    lines.extend(("", f"  Generated: {now:%Y-%m-%d %H:%M UTC}", BORDER))
    return "\n".join(lines)
