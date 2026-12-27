"""Render each report section independently, in display order."""

from datetime import datetime

BORDER = "=" * 80
RULE = "-" * 80


def _truncate(text: str, max_len: int) -> str:
    if not text:
        return ""
    return text if len(text) <= max_len else text[:max_len - 3] + "..."


def _quantity(value, *, currency=None, suffix=""):
    if value is None:
        return "N/A"
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return value
    magnitude = abs(value) if currency is None else value
    for scale, unit in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if magnitude >= scale:
            return f"{currency or ''}{value / scale:.1f}{unit}{suffix}"
    if currency is not None:
        return f"{currency}{value:.2f}"
    return f"{value:.1f}{suffix}" if isinstance(value, float) else f"{value}{suffix}"


def _fmt_number(n, suffix="") -> str:
    return _quantity(n, suffix=suffix)


def _fmt_money(amount, prefix="$") -> str:
    return _quantity(amount, currency=prefix)


def _bar(pct, width=30) -> str:
    try:
        pct = float(pct)
    except (ValueError, TypeError):
        return "[N/A]"
    filled = int(width * min(pct, 100) / 100)
    return f"[{'#' * filled}{'.' * (width - filled)}] {pct:.1f}%"


def _epidemiology(epi):
    if epi.get('error') and not epi.get('prevalence'):
        yield f"  [Data unavailable: {epi['error']}]"
        return
    prevalence = epi.get('prevalence', {})
    incidence = epi.get('incidence', {})
    mortality = epi.get('mortality', {})

    if prevalence:
        val = prevalence.get('value', 'N/A')
        unit = prevalence.get('unit', '')
        source = prevalence.get('source', '')
        year = prevalence.get('year', '')
        year_str = f" ({year})" if year else ''
        yield f"  Prevalence:    {val} {unit}{year_str}"
        if source:
            yield f"                 Source: {source}"
    else:
        yield "  Prevalence:    N/A"

    if incidence:
        val = incidence.get('value', 'N/A')
        unit = incidence.get('unit', '')
        year = incidence.get('year', '')
        year_str = f" ({year})" if year else ''
        yield f"  Incidence:     {val} {unit}{year_str}"
    else:
        yield "  Incidence:     N/A"

    if mortality:
        val = mortality.get('value', 'N/A')
        unit = mortality.get('unit', '')
        year = mortality.get('year', '')
        year_str = f" ({year})" if year else ''
        yield f"  Mortality:     {val} {unit}{year_str}"
    else:
        yield "  Mortality:     N/A"

    dalys = epi.get('dalys', {})
    if dalys:
        val = dalys.get('value', 'N/A')
        unit = dalys.get('unit', '')
        yield f"  DALYs:         {val} {unit}"

    extra_metrics = epi.get('additional_metrics', [])
    if extra_metrics:
        yield ""
        for m in extra_metrics[:5]:
            yield f"  {m.get('label', 'Metric')}: {m.get('value', 'N/A')}"


def _demographics(demo):
    if demo.get('error') and not demo.get('age_distribution') and not demo.get('sex_distribution'):
        yield f"  [Data unavailable: {demo['error']}]"
        return
    age_dist = demo.get('age_distribution', [])
    sex_dist = demo.get('sex_distribution', [])
    race_dist = demo.get('race_distribution', [])
    risk_factors = demo.get('risk_factors', [])

    if age_dist:
        yield "  Age Distribution:"
        for entry in age_dist:
            label = entry.get('group', 'Unknown')
            pct = entry.get('percent')
            if pct is not None:
                yield f"    {label:<25} {_bar(pct)}"
            else:
                val = entry.get('value', 'N/A')
                yield f"    {label:<25} {val}"

    if sex_dist:
        yield ""
        yield "  Sex Distribution:"
        for entry in sex_dist:
            label = entry.get('group', 'Unknown')
            pct = entry.get('percent')
            if pct is not None:
                yield f"    {label:<25} {_bar(pct)}"
            else:
                val = entry.get('value', 'N/A')
                yield f"    {label:<25} {val}"

    if race_dist:
        yield ""
        yield "  Race/Ethnicity Distribution:"
        for entry in race_dist:
            label = entry.get('group', 'Unknown')
            pct = entry.get('percent')
            if pct is not None:
                yield f"    {label:<25} {_bar(pct, width=25)}"
            else:
                val = entry.get('value', 'N/A')
                yield f"    {label:<25} {val}"

    income_dist = demo.get('income_distribution', [])
    if income_dist:
        yield ""
        yield "  Income Distribution:"
        for entry in income_dist:
            label = entry.get('group', 'Unknown')
            pct = entry.get('percent')
            if pct is not None:
                yield f"    {label:<25} {_bar(pct, width=25)}"
            else:
                yield f"    {label:<25} {entry.get('value', 'N/A')}"

    edu_dist = demo.get('education_distribution', [])
    if edu_dist:
        yield ""
        yield "  Education Distribution:"
        for entry in edu_dist:
            label = entry.get('group', 'Unknown')
            pct = entry.get('percent')
            if pct is not None:
                yield f"    {label:<25} {_bar(pct, width=25)}"
            else:
                yield f"    {label:<25} {entry.get('value', 'N/A')}"

    if risk_factors:
        yield ""
        yield "  Key Risk Factors:"
        for rf in risk_factors[:8]:
            if isinstance(rf, str):
                yield f"    - {rf}"
            elif isinstance(rf, dict):
                yield f"    - {rf.get('factor', 'Unknown')}: {rf.get('detail', '')}"


def _trends(trends):
    if trends.get('error') and not trends.get('prevalence_trend') and not trends.get('mortality_trend'):
        yield f"  [Data unavailable: {trends['error']}]"
        return
    prev_trend = trends.get('prevalence_trend', [])
    mort_trend = trends.get('mortality_trend', [])
    summary = trends.get('summary', '')

    if prev_trend:
        yield "  Prevalence Trend:"
        yield f"    {'Year':<8} {'Value':<15} {'Change'}"
        yield f"    {'----':<8} {'-----':<15} {'------'}"
        for entry in prev_trend:
            year = entry.get('year', '?')
            val = entry.get('value', 'N/A')
            change = entry.get('change', '')
            change_str = f"  {change}" if change else ''
            yield f"    {year:<8} {str(val):<15}{change_str}"

    if mort_trend:
        yield ""
        yield "  Mortality Trend:"
        yield f"    {'Year':<8} {'Value':<15} {'Change'}"
        yield f"    {'----':<8} {'-----':<15} {'------'}"
        for entry in mort_trend:
            year = entry.get('year', '?')
            val = entry.get('value', 'N/A')
            change = entry.get('change', '')
            change_str = f"  {change}" if change else ''
            yield f"    {year:<8} {str(val):<15}{change_str}"

    if summary:
        yield ""
        yield f"  Summary: {summary}"

    if not prev_trend and not mort_trend and not summary:
        yield "  No trend data available"


def _treatment_landscape(treatment):
    if treatment.get('error') and not treatment.get('drugs') and not treatment.get('guidelines'):
        yield f"  [Data unavailable: {treatment['error']}]"
        return
    if not treatment:
        yield "  [Section skipped]"
        return
    soc = treatment.get('standard_of_care', '')
    if soc:
        yield f"  Standard of Care: {_truncate(soc, 70)}"
        yield ""

    drugs = treatment.get('drugs', [])
    if drugs:
        yield f"  Approved Drugs ({len(drugs)}):"
        yield f"    {'Drug':<30} {'Status':<15} {'Notes'}"
        yield f"    {'----':<30} {'------':<15} {'-----'}"
        for d in drugs[:15]:
            name = _truncate(d.get('name', 'Unknown'), 28)
            status = d.get('status', 'N/A')
            notes = _truncate(d.get('notes', ''), 30)
            yield f"    {name:<30} {status:<15} {notes}"

    guidelines = treatment.get('guidelines', [])
    if guidelines:
        yield ""
        yield "  Treatment Guidelines:"
        for g in guidelines[:5]:
            if isinstance(g, str):
                yield f"    - {_truncate(g, 70)}"
            elif isinstance(g, dict):
                yield f"    - {_truncate(g.get('title', ''), 70)}"
                if g.get('source'):
                    yield f"      Source: {g['source']}"


def _unmet_need(unmet):
    if unmet.get('error') and not unmet.get('trial_activity'):
        yield f"  [Data unavailable: {unmet['error']}]"
        return
    trial_activity = unmet.get('trial_activity', {})
    if trial_activity:
        total = trial_activity.get('total_recruiting', 0)
        by_phase = trial_activity.get('by_phase', {})
        phase_str = ', '.join(f"{k}: {v}" for k, v in sorted(by_phase.items())) if by_phase else 'N/A'
        yield f"  Active Recruiting Trials: {total}"
        yield f"  By Phase: {phase_str}"

    score = unmet.get('unmet_need_score')
    if score is not None:
        # Visual score bar
        score_bar = '#' * int(score) + '.' * (10 - int(score))
        yield f""
        yield f"  Unmet Need Score: [{score_bar}] {score}/10"

    justification = unmet.get('justification', [])
    if justification:
        yield ""
        yield "  Justification:"
        for j in justification[:5]:
            yield f"    - {_truncate(j, 70)}"

    gaps = unmet.get('treatment_gaps', [])
    if gaps:
        yield ""
        yield "  Identified Treatment Gaps:"
        for g in gaps[:5]:
            yield f"    - {_truncate(g, 70)}"


def _economic_burden(econ):
    if econ.get('error') and not econ.get('direct_costs') and not econ.get('total_cost'):
        yield f"  [Data unavailable: {econ['error']}]"
        return
    if not econ:
        yield "  [Section skipped]"
        return
    total = econ.get('total_cost')
    if total:
        yield f"  Total Economic Burden: {_fmt_money(total.get('value'))} ({total.get('year', '')})"

    direct = econ.get('direct_costs')
    if direct:
        yield f"  Direct Healthcare Costs: {_fmt_money(direct.get('value'))}"
        if direct.get('detail'):
            yield f"    {direct['detail']}"

    indirect = econ.get('indirect_costs')
    if indirect:
        yield f"  Indirect Costs (productivity): {_fmt_money(indirect.get('value'))}"
        if indirect.get('detail'):
            yield f"    {indirect['detail']}"

    per_patient = econ.get('per_patient_cost')
    if per_patient:
        source = per_patient.get('source', '')
        label = "Per-Prescription Cost" if 'per prescription' in source.lower() else "Per-Patient Annual Cost"
        yield f"  {label}: {_fmt_money(per_patient.get('value'))}"

    medicaid = econ.get('medicaid_spending', {})
    if medicaid:
        yield ""
        yield "  Medicaid Drug Utilization:"
        total_spend = medicaid.get('total_spending')
        if total_spend is not None:
            yield f"    Total Reimbursed: {_fmt_money(total_spend)}"
        total_rxs = medicaid.get('total_prescriptions')
        if total_rxs is not None:
            yield f"    Prescriptions: {_fmt_number(total_rxs)}"
        top_drugs = medicaid.get('top_drugs', [])
        if top_drugs:
            yield "    Top drugs by spending:"
            for td in top_drugs[:5]:
                rxs = td.get('prescriptions')
                rxs_str = f" ({_fmt_number(rxs)} Rx)" if rxs else ""
                yield f"      {td.get('drug', '?')}: {_fmt_money(td.get('spending'))}{rxs_str}"

    nadac = econ.get('nadac_pricing', [])
    if nadac:
        yield ""
        yield "  NADAC Acquisition Pricing:"
        for np in nadac[:5]:
            drug = _truncate(np.get('drug', '?'), 40)
            price = np.get('price_per_unit')
            unit = np.get('unit', '')
            if price is not None:
                yield f"    {drug:<42} ${price:.4f}/{unit}"


def _global_comparison(global_comp):
    if global_comp.get('error') and not global_comp.get('regions'):
        yield f"  [Data unavailable: {global_comp['error']}]"
        return
    if not global_comp.get('regions'):
        yield "  No global comparison data available"
        return
    regions = global_comp.get('regions', [])
    if regions:
        yield f"  {'Region':<20} {'Prevalence':<15} {'Mortality':<15} {'DALYs'}"
        yield f"  {'------':<20} {'----------':<15} {'---------':<15} {'-----'}"
        for r in regions:
            name = r.get('name', 'Unknown')
            prev = str(r.get('prevalence', 'N/A'))
            mort = str(r.get('mortality', 'N/A'))
            dalys = str(r.get('dalys', 'N/A'))
            yield f"  {name:<20} {prev:<15} {mort:<15} {dalys}"

    notes = global_comp.get('notes', [])
    if notes:
        yield ""
        for n in notes[:3]:
            yield f"  Note: {n}"


SECTIONS = (
    ("epidemiology", "EPIDEMIOLOGY", _epidemiology),
    ("demographics", "DEMOGRAPHICS", _demographics),
    ("trends", "TRENDS (5-10 Year)", _trends),
    ("treatment_landscape", "TREATMENT LANDSCAPE", _treatment_landscape),
    ("unmet_need", "UNMET NEED ASSESSMENT", _unmet_need),
    ("economic_burden", "ECONOMIC BURDEN", _economic_burden),
    ("global_comparison", "GLOBAL COMPARISON", _global_comparison),
)


def generate_report(data: dict) -> str:
    lines = [BORDER, f"  DISEASE BURDEN ANALYSIS: {data.get('disease', 'Unknown Disease').upper()}",
             f"  Geography: {data.get('geography', 'US').upper()}", BORDER]
    for key, title, render in SECTIONS:
        lines.extend(("", title, RULE))
        lines.extend(render(data.get(key, {})))

    lines.extend(("", BORDER, "PROVENANCE", RULE))
    sources = data.get("provenance", [])
    lines.extend(f"  > {source}" for source in sources)
    if not sources:
        lines.append("  No provenance data recorded")
    if errors := data.get("errors"):
        lines.extend(("", "  Sections with errors: " + ", ".join(errors)))
    now = datetime.now()
    lines.extend(("", f"  Generated: {now:%Y-%m-%d %H:%M UTC}", BORDER))
    return "\n".join(lines)
