"""Dynamic vocabulary builder for drug safety intelligence.

Replaces all hardcoded term lists with data fetched from MCP servers:
- Brand names + manufacturer names from FDA labels (for noise filtering)
- Top adverse event terms from FAERS (for AE extraction and canonical dedup)
- Drug generic names / synonyms from ChEMBL (for noise filtering)

No hardcoded drug names, brand names, company names, or AE terms.
Spelling/typo normalization uses fuzzy matching against FAERS MedDRA PTs
(difflib.get_close_matches), not hardcoded correction tables.
"""

from typing import Dict, List, Set, Optional
from difflib import get_close_matches


def build_noise_set_from_label(label_result: Dict) -> Set[str]:
    results = label_result.get('data', {}).get('results', [])
    if not results:
        return set()
    fields = results[0].get('openfda', {})
    noise = set()
    corporate = {'corp', 'corporation', 'labs', 'laboratories', 'pharma',
                 'pharmaceutical', 'pharmaceuticals', 'company'}
    for name in ('brand_name', 'manufacturer_name', 'generic_name', 'substance_name'):
        for raw in fields.get(name, []):
            if not isinstance(raw, str) or not raw:
                continue
            text = raw.lower().strip()
            noise.add(text)
            if name == 'brand_name':
                noise.update(word for word in text.split() if len(word) > 3)
            elif name == 'manufacturer_name':
                words = text.replace(',', ' ').replace('&', ' ').split()
                words = (word.rstrip('.') for word in words)
                noise.update(word for word in words if len(word) > 3 and word not in corporate)
            elif name == 'generic_name':
                parts = raw.lower().replace(' and ', ',').split(',')
                noise.update(part.strip() for part in parts if len(part.strip()) > 3)
    return noise


def fetch_faers_top_aes(fda_lookup_func, drug_names: List[str], limit: int = 50) -> List[str]:
    if not fda_lookup_func or not drug_names:
        return []
    for drug in drug_names[:3]:
        try:
            result = fda_lookup_func(
                search_term=drug.strip(), search_type='adverse_events',
                count='patient.reaction.reactionmeddrapt.exact', limit=limit,
            )
            rows = (result or {}).get('data', {}).get('results') or []
            terms = [row['term'].lower() for row in rows if row.get('term') and isinstance(row['term'], str)]
            if terms:
                return terms
        except Exception as exc:
            print(f"  Warning: FAERS AE query failed for {drug}: {exc}")
    return []


def _terms(values):
    for value in values:
        term = value.lower().strip()
        if len(term) >= 4:
            yield term


def faers_terms_to_warning_vocabulary(faers_terms: List[str]) -> List[str]:
    stems = {term.split()[0] for term in _terms(faers_terms)}
    return sorted({s for s in stems if len(s) >= 4} | {s[:-1] for s in stems if len(s) > 8})


def faers_terms_to_ar_vocabulary(faers_terms: List[str]) -> List[str]:
    return [term for term in _terms(faers_terms) if len(term) <= 50 and len(term.split()) <= 4]


def build_canonical_map_from_faers(faers_terms: List[str]) -> Dict[str, str]:
    return {term: term for term in _terms(faers_terms)}


def fuzzy_match_to_faers(term: str, faers_terms: List[str], cutoff: float = 0.75) -> Optional[str]:
    text = (term or '').lower().strip()
    if len(text) < 4 or not faers_terms:
        return None
    if text in faers_terms:
        return text
    words = text.split()
    longest = max(words, key=len)
    candidates = [text]
    if len(words) > 1 and len(longest) >= 5:
        candidates.append(longest)
    for candidate in candidates:
        matches = get_close_matches(candidate, faers_terms, n=1, cutoff=cutoff)
        if matches:
            return matches[0]
    return None
