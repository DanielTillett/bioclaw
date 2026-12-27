"""Render landscape summaries and Plotly polar chart records."""

from collections import Counter, defaultdict
from typing import Any, Dict

_RULE = '=' * 80
_PHASES = ('Phase 1', 'Phase 2', 'Phase 3', 'Phase 4')
_RINGS = {1.0: 'Approved', 1.5: 'Phase 4', 2.0: 'Phase 3', 2.5: 'Phase 2', 3.0: 'Phase 1'}
_SYMBOLS = {'triangle': 'triangle-up', 'square': 'square', 'double-circle': 'circle-open'}


def _score(target):
    value = target['druggability_assessment']['score']
    return 'Unavailable' if value is None else f'{value}/1.0'


def _section(title, rows):
    return ['', title, '-' * 80, *rows]


def _bars(counts):
    peak = max(counts.values())
    for phase in (*_PHASES, 'Not Applicable'):
        count = counts.get(phase, 0)
        if count > 0:
            filled = int(count / peak * 40)
            yield f'{phase:<20} {count:>4}  ' + '█' * filled + '░' * (40 - filled)


def _companies(report):
    from company_utils import get_top_companies

    stats = report['summary']
    yield f'Total Companies: {stats["total_companies"]}'
    yield f'Companies with Approved Drugs: {stats["companies_with_approved"]}'
    leaders = get_top_companies(report, top_n=5)
    if leaders:
        yield ''
        yield 'TOP 5 COMPANIES BY PIPELINE DEPTH:'
        for index, row in enumerate(leaders, 1):
            yield (
                f'  {index}. {row["company"]:<25} Drugs: {row["total_drugs"]:<2} '
                f'Approved: {row["approved"]:<2} Trials: {row["total_trials"]:<3}'
            )


def _safety(report):
    from safety_utils import classify_by_safety_risk

    stats = report['summary']
    yield f'Drugs Analyzed: {stats["total_drugs_analyzed"]}'
    yield f'With Adverse Event Data: {stats["drugs_with_adverse_event_data"]}'
    yield f'With Boxed Warnings: {stats["drugs_with_boxed_warnings"]}'
    yield ''
    yield 'RISK CLASSIFICATION:'
    for key, records in classify_by_safety_risk(report).items():
        yield f'  {key.replace("_", " ").title()}: {len(records)} drugs'


def generate_ascii_visualization(
    target_summary: Dict,
    genetic_validation: Dict,
    competitive_landscape: Dict,
    company_analysis: Dict = None,
    safety_analysis: Dict = None,
) -> str:
    target = target_summary
    lines = [
        _RULE,
        f'TARGET LANDSCAPE: {target["official_name"].upper()} ({target["gene_symbol"]})',
        _RULE,
        f'Target Class: {target["target_class"]}',
        f'Druggability Score: {_score(target)}',
    ]
    if genetic_validation:
        lines.append(
            'Genetic Validation: {overall_score}/1.0 ({evidence_strength} evidence)'.format(
                **genetic_validation
            )
        )
    stats = competitive_landscape['summary']
    lines += _section(
        'COMPETITIVE LANDSCAPE',
        [
            'Total Drugs: {total_drugs:<15} Approved: {approved:<15}'.format(**stats),
            'Investigational: {investigational:<10} Experimental: {experimental:<10}'.format(**stats),
            'Total Trials: {total_trials:<15} Drugs with Trials: {drugs_with_trials:<15}'.format(
                **stats
            ),
        ],
    )
    phases = competitive_landscape['phase_distribution']
    if phases:
        lines += _section('PHASE DISTRIBUTION (by trial count)', _bars(phases))
    drugs = competitive_landscape['drugs']
    if drugs:
        lines += _section(
            'TOP DRUGS (sample)',
            (f'  • {d["drug_name"]} - {", ".join(d.get("groups", ["Unknown"]))}' for d in drugs[:10]),
        )
    if genetic_validation and genetic_validation['key_associations']:
        lines += _section(
            'KEY DISEASE ASSOCIATIONS',
            (
                '  • {disease} (score: {association_score})'.format(**row)
                for row in genetic_validation['key_associations'][:5]
            ),
        )
    status = 'Phase 1 Implementation Complete'
    upcoming = 'Phase 2 (Regulatory status + Company analysis)'
    if company_analysis:
        lines += _section('COMPANY COMPETITIVE POSITIONING (Phase 2)', _companies(company_analysis))
        status, upcoming = 'Phase 2 Implementation Complete', 'Phase 3 (Safety profiling)'
    if safety_analysis:
        lines += _section('SAFETY ANALYSIS (Phase 3)', _safety(safety_analysis))
        status, upcoming = 'ALL PHASES COMPLETE (1-3)', 'Ready for competitive intelligence!'
    return '\n'.join([*lines, '', _RULE, status, 'Next: ' + upcoming, _RULE])


def format_summary_stats(result: Dict) -> str:
    target = result['target_summary']
    return (
        '\nKEY STATISTICS:\n'
        '  Target: {official_name} ({gene_symbol})\n'
        '  Druggability: {score}\n'
        '  Genetic Validation: {validation[overall_score]}/1.0 ({validation[evidence_strength]})\n'
        '  Total Drugs Found: {stats[total_drugs]}\n'
        '  Approved Drugs: {stats[approved]}\n'
        '  Total Clinical Trials: {stats[total_trials]}'
    ).format(
        official_name=target['official_name'],
        gene_symbol=target['gene_symbol'],
        score=_score(target),
        validation=result['genetic_validation'],
        stats=result['competitive_landscape']['summary'],
    )


def create_progress_printer():
    def progress(percent, message):
        print(f'[{percent:3d}%] {message}')

    return progress


def _radius(row, studies):
    groups = {g.lower() for g in row.get('groups', [])}
    if 'approved' in groups:
        return 1.0
    name = row['drug_name']
    if not studies or name not in studies:
        return 2.5 if 'investigational' in groups else 3.0
    phases = [t.get('phase', '') for t in studies[name].get('trials', [])]
    for radius, label in _RINGS.items():
        if radius > 1 and any(label in p or label.replace(' ', '') in p for p in phases):
            return radius
    return 3.0


def _hover(row):
    return (
        f'<b>{row["drug_name"]}</b><br>Mechanism: {row.get("mechanism_summary", "Unknown")}'
        f'<br>Selectivity: {row.get("selectivity", "Unknown")}<br>Phase: {_RINGS[row["_phase_radius"]]}'
    )


def _trace(category, rows):
    first = rows[0]
    marker = {
        'size': 12,
        'color': [r['color_code'] for r in rows],
        'symbol': _SYMBOLS.get(first['chart_symbol'], 'circle'),
        'line': {'width': 1, 'color': '#0d0d0d'},
    }
    return {
        'type': 'scatterpolar',
        'r': [r['_phase_radius'] for r in rows],
        'theta': [r['_angle'] for r in rows],
        'mode': 'markers',
        'name': first.get('modality', category.replace('_', ' ').title()),
        'marker': marker,
        'text': [r['drug_name'] for r in rows],
        'hovertext': [_hover(r) for r in rows],
        'hoverinfo': 'text',
    }


def _layout(names, centres):
    grid = {'showline': True, 'linecolor': '#333', 'gridcolor': '#2a2a2a'}
    radial = dict(
        visible=True,
        range=[0, 3.5],
        tickmode='array',
        tickvals=list(_RINGS),
        ticktext=list(_RINGS.values()),
        **grid,
    )
    angular = dict(
        visible=True,
        tickmode='array',
        tickvals=centres,
        ticktext=list(names),
        direction='clockwise',
        rotation=90,
        **grid,
    )
    polar = {'radialaxis': radial, 'angularaxis': angular, 'bgcolor': '#0d0d0d'}
    legend = {
        'bgcolor': '#1a1a1a',
        'bordercolor': '#333',
        'borderwidth': 1,
        'font': {'color': '#e0e0e0', 'size': 11},
    }
    return {
        'polar': polar,
        'showlegend': True,
        'legend': legend,
        'paper_bgcolor': '#0d0d0d',
        'plot_bgcolor': '#0d0d0d',
        'font': {'color': '#e0e0e0', 'family': 'monospace'},
        'height': 700,
        'margin': dict.fromkeys('tblr', 80),
    }


def generate_radial_chart_data(drugs: list, trials_by_drug: dict = None) -> Dict[str, Any]:
    sectors, modalities = defaultdict(list), defaultdict(list)
    phases, selectivity = Counter(), Counter()
    for row in drugs:
        if not all(row.get(key) for key in ('sector', 'chart_symbol', 'color_code')):
            continue
        row['_phase_radius'] = _radius(row, trials_by_drug)
        sectors[row['sector']].append(row)
        modalities[row.get('modality_category', 'unknown')].append(row)
        phases[_RINGS[row['_phase_radius']]] += 1
        selectivity[row.get('selectivity', 'Unknown')] += 1
    if not sectors:
        return {'data': [], 'layout': {}, 'metadata': {'error': 'No classified drugs found'}}

    names = sorted(sectors)
    step = 360.0 / len(names)
    centres = [i * step for i in range(len(names))]
    width = step * 0.8
    for name, centre in zip(names, centres):
        rows = sectors[name]
        gaps = len(rows) - 1
        for i, row in enumerate(rows):
            row['_angle'] = centre - width / 2 + i / gaps * width if gaps else centre

    traces = [_trace(key, rows) for key, rows in modalities.items()]
    metadata = {
        'total_drugs': sum(phases.values()),
        'num_sectors': len(names),
        'sectors': names,
        'sector_counts': {k: len(v) for k, v in sectors.items()},
        'modality_distribution': {k: len(v) for k, v in modalities.items()},
        'phase_distribution': dict(phases),
        'selectivity_distribution': dict(selectivity),
    }
    return {'data': traces, 'layout': _layout(names, centres), 'metadata': metadata}
