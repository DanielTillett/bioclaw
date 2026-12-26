"""Indication/disease synonym resolution utilities using NLM API."""
import re
from typing import Dict, Any

# All MCP functions are now accessed via mcp_funcs parameter
# No direct imports from mcp.servers.* allowed

# Common words that should NOT be treated as disease synonyms
# These appear in disease descriptions but are not conditions themselves
STOPWORD_SYNONYMS = {
    'adult', 'adults', 'child', 'children', 'pediatric', 'juvenile',
    'infantile', 'infant', 'elderly', 'geriatric', 'adolescent',
    'young', 'old', 'age', 'onset', 'early', 'late', 'chronic',
    'acute', 'severe', 'mild', 'moderate', 'primary', 'secondary',
    'familial', 'hereditary', 'congenital', 'acquired', 'idiopathic',
    'type', 'form', 'variant', 'subtype', 'stage', 'grade',
}

def resolve_indication_synonyms(indication: str, mcp_funcs: Dict[str, Any] = None) -> list:
    """
    Resolve an indication to all its synonyms using NLM Conditions API.

    Parses the NLM response to extract synonyms from entries like:
    "Lou Gehrig's disease (amyotrophic lateral sclerosis; ALS)"

    Uses progressive word-based fallback with relevance filtering.

    Args:
        indication: User-provided indication (e.g., "ALS", "Lou Gehrig's disease")

    Returns:
        list: Deduplicated list of synonyms including original term
    """
    synonyms = {indication.lower()}  # Always include original

    if not mcp_funcs:
        return [indication]

    search_conditions = mcp_funcs.get('nlm_search_codes')
    if not search_conditions:
        return [indication]

    def query_nlm(terms: str) -> list:
        """Query NLM and normalize response to list."""
        results = search_conditions(method='conditions', terms=terms, maxList=5)
        if isinstance(results, dict):
            return results.get('results', [])
        return results if isinstance(results, list) else []

    try:
        # Try 1: Full query as-is
        results = query_nlm(indication)

        # Try 2: If no results, try individual words with progressive truncation
        if not results:
            words = [w for w in indication.split() if len(w) > 3]
            # Sort by length descending - longer words are more specific
            words.sort(key=len, reverse=True)

            for word in words:
                # Try the word, then progressively shorter versions (remove trailing chars)
                # This handles suffixes like 's, 'es, 'ing without hardcoding rules
                for end in range(len(word), 3, -1):  # Min 4 chars
                    truncated = word[:end]
                    print(f"  Trying: '{truncated}'")
                    candidate_results = query_nlm(truncated)
                    # Filter to results containing truncated term (case-insensitive)
                    relevant = [r for r in candidate_results if truncated.lower() in (r.get('display', '') or '').lower()]
                    if relevant:
                        results = relevant
                        break
                if results:
                    break

        if not results or len(results) == 0:
            return [indication]

        # Filter results to only those containing the search term as a whole word (handles ambiguous acronyms)
        # Use word boundary matching to avoid "HIV" matching "Hives" or "MS" matching "MSUD"
        indication_lower = indication.lower()
        word_pattern = re.compile(r'\b' + re.escape(indication_lower) + r'\b', re.IGNORECASE)
        relevant_results = [r for r in results if word_pattern.search(r.get('display', '') or '')]
        # A partial match such as MSUD is not a synonym for MS.
        if not relevant_results and len(indication) <= 4:
            return [indication]
        if not relevant_results:
            relevant_results = results[:1]

        for entry in relevant_results:
            # Get display/consumer_name which contains synonyms
            display = entry.get('display', '') or entry.get('consumer_name', '')

            if display:
                # Parse format: "Lou Gehrig's disease (amyotrophic lateral sclerosis; ALS)"
                # Extract main term
                main_match = re.match(r'^([^(]+)', display)
                if main_match:
                    main_term = main_match.group(1).strip()
                    if main_term:
                        synonyms.add(main_term.lower())

                # Extract parenthetical terms (separated by ; or ,)
                paren_match = re.search(r'\(([^)]+)\)', display)
                if paren_match:
                    paren_content = paren_match.group(1)
                    # Split by ; or ,
                    for term in re.split(r'[;,]', paren_content):
                        term = term.strip()
                        # Skip stopwords and short terms
                        if term and len(term) > 1 and term.lower() not in STOPWORD_SYNONYMS:
                            synonyms.add(term.lower())

            # Also check primary_name if available
            primary = entry.get('primary_name', '')
            if primary:
                synonyms.add(primary.lower())

    except Exception as e:
        print(f"  Warning: NLM synonym lookup failed: {e}")
        return [indication]

    # Convert back to list, preserving original casing for first term
    result_list = list(synonyms)

    # Put original term first
    if indication.lower() in result_list:
        result_list.remove(indication.lower())
        result_list.insert(0, indication)

    return result_list
