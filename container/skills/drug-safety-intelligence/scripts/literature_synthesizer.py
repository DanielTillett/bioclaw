"""Literature synthesis for drug safety intelligence.

Searches PubMed for safety-related publications and bioRxiv for recent preprints.
Classifies publications by type (case report, meta-analysis, review, etc.).
"""

from collections import Counter
from typing import Dict, Any, List
import re
from datetime import datetime, timedelta


# Publication type classification keywords
PUB_TYPE_PATTERNS = {
    'case_report': ['case report', 'case series', 'case-report'],
    'meta_analysis': ['meta-analysis', 'meta analysis', 'systematic review and meta'],
    'systematic_review': ['systematic review', 'systematic literature review'],
    'rct': ['randomized', 'randomised', 'controlled trial', 'phase 3', 'phase 2'],
    'cohort_study': ['cohort', 'longitudinal', 'prospective study', 'retrospective study'],
    'review': ['review', 'narrative review', 'mini-review'],
    'pharmacovigilance': ['pharmacovigilance', 'post-marketing', 'faers', 'signal detection',
                          'disproportionality', 'adverse event report'],
}


def _classify_publication_type(title: str, abstract: str = '') -> str:
    text = f'{title} {abstract}'.lower()
    for category, phrases in PUB_TYPE_PATTERNS.items():
        if any(phrase in text for phrase in phrases):
            return category
    return 'other'


def _markdown_records(text, preprint=False):
    line = r'(.+?)(?:\n|$)'
    fields = {'title': ('Title', line), 'authors': ('Authors?', line)}
    if preprint:
        fields.update(doi=('DOI', line), date=('Date', r'(\d{4}-\d{2}-\d{2})'), category=('Category', line))
    else:
        fields.update(journal=('Journal', line), year=('(?:Year|Date|Published?)', r'(\d{4})'))
    for section in re.split(r'\n### \d+\.', text)[1:]:
        record = {}
        for key, (heading, pattern) in fields.items():
            match = re.search(rf'\*\*{heading}:\*\*\s*{pattern}', section)
            if match:
                record[key] = int(match[1]) if key == 'year' else match[1].strip()
        if not record.get('title'):
            continue
        if not preprint:
            pmid = re.search(r'(?:PMID|PubMed ID)[:\s]*(\d+)', section)
            if pmid:
                record['pmid'] = pmid[1]
        abstract = re.search(r'\*\*Abstract:\*\*\s*(.+?)(?:\n\n|\n\*\*|$)', section, re.DOTALL)
        if abstract:
            record['abstract'] = abstract[1].strip()[:500]
        yield record


def _rows(response, key):
    if isinstance(response, dict):
        response = response.get('results', response.get(key))
    if isinstance(response, list):
        yield from (item for item in response if isinstance(item, dict))


def _article(item):
    authors = item.get('authors', '')
    if isinstance(authors, list):
        authors = ', '.join(author.get('name', str(author)) if isinstance(author, dict) else str(author)
                            for author in authors[:5])
    year = item.get('year', '')
    date = item.get('publication_date', item.get('pubdate', ''))
    if not year and isinstance(date, str) and len(date) >= 4:
        year = date[:4]
    return {
        'title': item.get('title', ''), 'pmid': str(item.get('pmid', item.get('uid', ''))),
        'authors': authors, 'journal': item.get('journal', item.get('source', '')),
        'year': year, 'abstract': (item.get('abstract') or '')[:500],
        'doi': item.get('doi', ''), 'url': item.get('url', ''),
    }


def _parse_pubmed_results(pubmed_response) -> List[Dict[str, Any]]:
    if isinstance(pubmed_response, str):
        articles = list(_markdown_records(pubmed_response))
    else:
        articles = [_article(item) for item in _rows(pubmed_response, 'articles')]
    for article in articles:
        article['pub_type'] = _classify_publication_type(article['title'], article.get('abstract', ''))
    return articles


def _parse_biorxiv_results(biorxiv_response) -> List[Dict[str, Any]]:
    preprints = []
    if isinstance(biorxiv_response, str):
        preprints.extend(_markdown_records(biorxiv_response, preprint=True))
    elif isinstance(biorxiv_response, dict):
        for item in _rows(biorxiv_response, 'preprints'):
            record = {key: item.get(key, '') for key in ('title', 'doi', 'authors', 'date', 'category')}
            record['abstract'] = (item.get('abstract') or '')[:500]
            preprints.append(record)
    return [dict(row, source='bioRxiv/medRxiv', is_preprint=True) for row in preprints]


def synthesize_literature(
    pubmed_search_func,
    biorxiv_search_func=None,
    drug_names: List[str] = None,
    target_name: str = None,
    tracker=None,
) -> Dict[str, Any]:
    """
    Search and synthesize safety literature.

    Args:
        pubmed_search_func: PubMed search wrapper
        biorxiv_search_func: bioRxiv search function (optional)
        drug_names: List of drug names
        target_name: Target name
        tracker: ProgressTracker instance

    Returns:
        dict with articles, preprints, pub_type_breakdown, summary
    """
    if tracker:
        tracker.start_step('literature', "Searching safety literature...")

    articles = []
    preprints = []

    # Build PubMed search query
    drug_terms = []
    for drug in (drug_names or [])[:5]:
        drug_terms.append(f'"{drug}"')

    if target_name:
        drug_terms.append(f'"{target_name}"')

    if not drug_terms:
        if tracker:
            tracker.complete_step("No search terms for literature")
        return {
            'articles': [], 'preprints': [], 'pub_type_breakdown': {},
            'summary': {'total_articles': 0, 'total_preprints': 0},
        }

    drug_query = ' OR '.join(drug_terms)
    safety_query = f'({drug_query}) AND (safety OR "adverse event" OR toxicity OR "side effect" OR pharmacovigilance)'

    # PubMed search
    if tracker:
        tracker.update_step(0.2, "Searching PubMed for safety publications...")

    try:
        pubmed_result = pubmed_search_func(
            method='search_keywords',
            keywords=safety_query,
            num_results=20,
        )
        articles = _parse_pubmed_results(pubmed_result)
    except Exception as e:
        print(f"  Warning: PubMed search failed: {e}")

    if tracker:
        tracker.update_step(0.5, f"Found {len(articles)} PubMed articles. Searching bioRxiv...")

    # bioRxiv + medRxiv search (last 2 years)
    if biorxiv_search_func:
        two_years_ago = (datetime.now() - timedelta(days=730)).strftime('%Y-%m-%d')
        today = datetime.now().strftime('%Y-%m-%d')

        # Try multiple search strategies — bioRxiv client-side filtering is strict
        search_queries = []
        if drug_names:
            # Strategy 1: First drug name (most specific)
            search_queries.append(drug_names[0])
            # Strategy 2: Drug + safety
            search_queries.append(f"{drug_names[0]} safety")
        if target_name:
            # Strategy 3: Target name
            search_queries.append(target_name)

        for server in ['medrxiv', 'biorxiv']:
            for query in search_queries:
                try:
                    biorxiv_result = biorxiv_search_func(
                        query=query,
                        date_from=two_years_ago,
                        date_to=today,
                        server=server,
                        limit=10,
                    )
                    matches = _parse_biorxiv_results(biorxiv_result)
                    if matches:
                        for match in matches:
                            match['source'] = 'medRxiv' if server == 'medrxiv' else 'bioRxiv'
                        preprints.extend(matches)
                        break
                except Exception as e:
                    print(f"  Warning: {server} search failed for '{query}': {e}")

    if tracker:
        tracker.update_step(0.8, f"Found {len(preprints)} preprints. Classifying...")

    pub_type_counts = dict(Counter(article.get('pub_type', 'other') for article in articles))

    if tracker:
        tracker.complete_step(
            f"Literature: {len(articles)} PubMed articles, "
            f"{len(preprints)} preprints"
        )

    return {
        'articles': articles,
        'preprints': preprints,
        'pub_type_breakdown': pub_type_counts,
        'summary': {
            'total_articles': len(articles),
            'total_preprints': len(preprints),
            'case_reports': pub_type_counts.get('case_report', 0),
            'meta_analyses': pub_type_counts.get('meta_analysis', 0),
            'systematic_reviews': pub_type_counts.get('systematic_review', 0),
            'pharmacovigilance': pub_type_counts.get('pharmacovigilance', 0),
        },
    }
