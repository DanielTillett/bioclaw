"""Expand an indication using NLM condition records."""

import re

STOPWORD_SYNONYMS = {
    'adult', 'adults', 'child', 'children', 'pediatric', 'juvenile',
    'infantile', 'infant', 'elderly', 'geriatric', 'adolescent',
    'young', 'old', 'age', 'onset', 'early', 'late', 'chronic',
    'acute', 'severe', 'mild', 'moderate', 'primary', 'secondary',
    'familial', 'hereditary', 'congenital', 'acquired', 'idiopathic',
    'type', 'form', 'variant', 'subtype', 'stage', 'grade',
}


def _conditions(search, indication):
    def query(term):
        response = search(method='conditions', terms=term, maxList=5)
        if isinstance(response, dict):
            return response.get('results', [])
        return response if isinstance(response, list) else []

    direct = query(indication)
    if direct:
        return direct

    # Retry the longest words first, removing one character per attempt.
    for word in sorted(indication.split(), key=len, reverse=True):
        while len(word) >= 4:
            print(f"  Trying: '{word}'")
            matches = [row for row in query(word) if word.lower() in (row.get('display') or '').lower()]
            if matches:
                return matches
            word = word[:-1]
    return []


def _names(row):
    label = row.get('display') or row.get('consumer_name') or ''
    main = label.partition('(')[0].strip()
    if main:
        yield main.lower()
    group = re.search(r'\(([^)]+)\)', label)
    if group:
        for alias in re.split('[;,]', group[1]):
            alias = alias.strip()
            if len(alias) > 1 and alias.lower() not in STOPWORD_SYNONYMS:
                yield alias.lower()
    if row.get('primary_name'):
        yield row['primary_name'].lower()


def resolve_indication_synonyms(indication: str, mcp_funcs=None) -> list:
    search = (mcp_funcs or {}).get('nlm_search_codes')
    if not search:
        return [indication]
    try:
        rows = _conditions(search, indication)
        word = re.compile(rf'\b{re.escape(indication.lower())}\b', re.I)
        matches = [row for row in rows if word.search(row.get('display') or '')]
        # Acronyms need a whole-word match even when a prefix search succeeds.
        if not matches and len(indication) > 4:
            matches = rows[:1]
        terms = {indication.lower()}
        for row in matches:
            terms.update(_names(row))
        return [indication, *(term for term in terms if term != indication.lower())]
    except Exception as exc:
        print(f'  Warning: NLM synonym lookup failed: {exc}')
        return [indication]
