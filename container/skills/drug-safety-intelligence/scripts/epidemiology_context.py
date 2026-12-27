"""Epidemiology context for drug safety intelligence.

Provides background rates for adverse events using CDC and WHO data
to contextualize drug safety signals against population baselines.

All topic mapping is body-system-level (not per-AE hardcoding).
"""

from typing import Dict, Any, List, Optional


# Body-system → CDC/WHO topic mapping (organ systems, NOT specific AEs)
# These are medical constants — the same 11 organ systems as in risk_matrix_builder.
_BODY_SYSTEM_TOPICS = {
    'cardiac': {'cdc': 'heart disease', 'who': 'cardiovascular diseases'},
    'vascular': {'cdc': 'heart disease', 'who': 'cardiovascular diseases'},
    'hepat': {'cdc': 'liver disease', 'who': 'liver diseases'},
    'liver': {'cdc': 'liver disease', 'who': 'liver diseases'},
    'renal': {'cdc': 'kidney disease', 'who': 'kidney diseases'},
    'kidney': {'cdc': 'kidney disease', 'who': 'kidney diseases'},
    'pulmon': {'cdc': 'respiratory disease', 'who': 'respiratory diseases'},
    'pneumon': {'cdc': 'pneumonia', 'who': 'lower respiratory infections'},
    'nervous': {'cdc': 'neurological', 'who': 'neurological conditions'},
    'stroke': {'cdc': 'stroke', 'who': 'cerebrovascular diseases'},
    'haem': {'cdc': 'blood disorders', 'who': 'blood diseases'},
    'hem': {'cdc': 'blood disorders', 'who': 'blood diseases'},
    'blood': {'cdc': 'blood disorders', 'who': 'blood diseases'},
    'immun': {'cdc': 'autoimmune', 'who': 'immune disorders'},
    'infect': {'cdc': 'infections', 'who': 'infectious diseases'},
    'neoplas': {'cdc': 'cancer', 'who': 'malignant neoplasms'},
    'malignan': {'cdc': 'cancer', 'who': 'malignant neoplasms'},
    'tumor': {'cdc': 'cancer', 'who': 'malignant neoplasms'},
    'endocri': {'cdc': 'diabetes', 'who': 'endocrine disorders'},
    'thyroid': {'cdc': 'thyroid', 'who': 'thyroid disorders'},
    'diabet': {'cdc': 'diabetes', 'who': 'raised fasting blood glucose'},
    'pancrea': {'cdc': 'pancreatitis', 'who': 'diseases of the digestive system'},
    'gastro': {'cdc': 'digestive diseases', 'who': 'diseases of the digestive system'},
    'hypertens': {'cdc': 'high blood pressure', 'who': 'raised blood pressure'},
}


def _derive_topics(ae_name: str) -> Dict[str, str]:
    """Derive CDC/WHO topics from adverse event name using body-system matching.

    No hardcoded AE→topic mapping. Uses body-system stems instead.
    """
    ae_lower = ae_name.lower()
    for stem, topics in _BODY_SYSTEM_TOPICS.items():
        if stem in ae_lower:
            return topics
    return {}


def get_epidemiology_context(
    cdc_health_data_func=None,
    who_health_data_func=None,
    adverse_events: List[str] = None,
    tracker=None,
) -> Dict[str, Any]:
    if tracker:
        tracker.start_step('epidemiology', 'Getting epidemiology context...')
    if not adverse_events:
        if tracker:
            tracker.complete_step('No adverse events to contextualize')
        return {'background_rates': [], 'cdc_data': [], 'who_data': [], 'summary': {'events_contextualized': 0}}

    events = []
    for event in adverse_events[:10]:
        topics = _derive_topics(event)
        if topics:
            events.append({'adverse_event': event, 'cdc_topic': topics.get('cdc'), 'who_indicator': topics.get('who')})
    if tracker:
        tracker.update_step(0.2, f"Matched {len(events)} events to body systems")

    def collect(source, key, lookup, start):
        queried = set()
        rows = []
        for index, event in enumerate(events, 1):
            term = event[f"{source.lower()}_{key}"]
            if not lookup or not term or term in queried:
                continue
            queried.add(term)
            if tracker:
                tracker.update_step(start + 0.3 * index / len(events), f"Querying {source} for {term}...")
            try:
                response = lookup(**{key: term}, limit=5)
                if response:
                    rows.append({key: term, 'data': str(response)[:500]})
            except Exception as exc:
                print(f"  Warning: {source} query failed for {term}: {exc}")
        return queried, rows

    cdc_topics, cdc = collect('CDC', 'topic', cdc_health_data_func, 0.2)
    indicators, who = collect('WHO', 'indicator', who_health_data_func, 0.5)
    available = {row['topic'] for row in cdc if row['data']}
    for event in events:
        topic = event['cdc_topic']
        event['cdc_available'] = topic in cdc_topics
        event['who_available'] = event['who_indicator'] in indicators
        event['background_note'] = f"CDC ({topic}): data available" if topic in available else f"Body system: {topic}"
    if tracker:
        tracker.complete_step(f"Epidemiology: {len(events)} events contextualized, "
                              f"{len(cdc)} CDC queries, {len(who)} WHO queries")
    return {
        'background_rates': events, 'cdc_data': cdc, 'who_data': who,
        'summary': {'events_contextualized': len(events), 'cdc_queries': len(cdc), 'who_queries': len(who)},
    }
