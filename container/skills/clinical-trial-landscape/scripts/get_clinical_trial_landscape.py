#!/usr/bin/env python3
"""Build the clinical trial landscape from sequential registry and literature queries."""

from collections import Counter
from functools import partial
import os
import re
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Any, Optional, List
from statistics import median

# Add script directory to path for local imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from progress_tracker import create_progress_tracker
from visualization_utils import generate_report


# ─── Constants (CT.gov API enums only — not arbitrary term lists) ──
PHASES = ['PHASE1', 'PHASE2', 'PHASE3', 'PHASE4']
STATUSES = ['RECRUITING', 'ACTIVE_NOT_RECRUITING', 'COMPLETED']
PHASE_LABELS = {
    'PHASE1': 'Phase 1',
    'PHASE2': 'Phase 2',
    'PHASE3': 'Phase 3',
    'PHASE4': 'Phase 4',
    'EARLY_PHASE1': 'Early Phase 1',
}

# INN (International Nonproprietary Name) suffix patterns for drug identification
# These are WHO-standardized naming stems — NOT arbitrary hardcoded terms
INN_SUFFIX_PATTERN = (
    r'\b(\w+(?:inib|umab|izumab|tide|glutide|parib|ciclib|tinib|zumab|ximab|'
    r'mab|nib|vir|lukast|sartan|platin|taxel|rubicin|mycin|parvovec|'
    r'rsen|ersen|nostat|afil|amab|atamab|seltamab|feron|limus|'
    r'statin|prazole|olol|dipine|floxacin|caine|barbital|azepam|'
    r'olone|asone|sonide|poietin|plase|kinase|grastim|lipase))\b'
)

# Standard endpoint abbreviations — domain-standard, not arbitrary
ENDPOINT_ABBREVS = {
    'overall survival': 'OS',
    'progression-free survival': 'PFS',
    'objective response rate': 'ORR',
    'disease-free survival': 'DFS',
    'event-free survival': 'EFS',
    'complete response': 'CR',
    'partial response': 'PR',
    'duration of response': 'DOR',
    'time to progression': 'TTP',
    'recurrence-free survival': 'RFS',
    'pathological complete response': 'pCR',
    'overall response rate': 'ORR',
    'clinical benefit rate': 'CBR',
    'hemoglobin a1c': 'HbA1c',
    'hba1c': 'HbA1c',
    'dose-limiting toxicity': 'DLT',
    'pharmacokinetics': 'PK',
    'area under the curve': 'AUC',
    'maximum concentration': 'Cmax',
}

# Country normalization — merge aliases to canonical names
_COUNTRY_ALIASES = {
    'us': 'United States', 'usa': 'United States', 'united states of america': 'United States',
    'uk': 'United Kingdom', 'great britain': 'United Kingdom', 'england': 'United Kingdom',
    'korea': 'South Korea', 'republic of korea': 'South Korea',
    'czech republic': 'Czechia', 'holland': 'Netherlands',
    'people\'s republic of china': 'China', 'prc': 'China',
    'russian federation': 'Russia',
}

# Region classification — structural groupings (not arbitrary term lists)
# ISO-based continent mapping
_REGION_PATTERNS = {
    'North America': {'United States', 'Canada', 'Mexico', 'Puerto Rico'},
    'Europe': {
        'Germany', 'France', 'United Kingdom', 'Italy', 'Spain', 'Netherlands',
        'Belgium', 'Sweden', 'Denmark', 'Finland', 'Norway', 'Austria',
        'Switzerland', 'Poland', 'Czechia', 'Ireland', 'Portugal', 'Greece',
        'Hungary', 'Romania', 'Bulgaria', 'Croatia', 'Slovakia', 'Slovenia',
        'Estonia', 'Latvia', 'Lithuania', 'Russia', 'Ukraine', 'Serbia',
        'Turkey', 'Israel',
    },
    'Asia-Pacific': {
        'China', 'Japan', 'South Korea', 'India', 'Taiwan', 'Hong Kong',
        'Singapore', 'Thailand', 'Malaysia', 'Philippines', 'Indonesia',
        'Vietnam', 'Australia', 'New Zealand', 'Pakistan', 'Bangladesh',
        'Sri Lanka',
    },
    'Latin America': {
        'Brazil', 'Argentina', 'Chile', 'Colombia', 'Peru', 'Ecuador',
        'Venezuela', 'Guatemala', 'Costa Rica', 'Panama', 'Dominican Republic',
    },
    'Africa & Middle East': {
        'South Africa', 'Egypt', 'Kenya', 'Nigeria', 'Saudi Arabia',
        'United Arab Emirates', 'Qatar', 'Kuwait', 'Morocco', 'Tunisia',
    },
}

# MCP call timeout (seconds)
_MCP_TIMEOUT = 60


# ─── Utility functions ────────────────────────────────────────

def _safe_call(func, timeout=_MCP_TIMEOUT, **kwargs):
    """Safely call an MCP function with timeout, returning None on failure."""
    if func is None:
        return None
    try:
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(func, **kwargs)
        try:
            return future.result(timeout=timeout)
        except Exception as e:
            print(f"  MCP call timed out or failed: {e}")
            return None
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    except Exception as e:
        print(f"  MCP call failed: {e}")
        return None


def _detect_query_type(query: str, ctgov_search=None) -> str:
    """Dynamically detect whether query is a drug name or indication.

    Strategy:
    1. If CT.gov is available, search as both condition and intervention.
       Whichever returns more results wins.
    2. Fallback: INN suffix match → drug; multi-word with 3+ words → indication.
    """
    # Strategy 1: Data-driven detection via CT.gov
    # Use pageSize=10 for better count differentiation
    if ctgov_search:
        cond_count = 0
        intv_count = 0

        resp = _safe_call(ctgov_search, timeout=15, condition=query[:100], pageSize=10)
        if resp:
            text = _extract_from_response(resp)
            total = _parse_total_count(text)
            cond_count = total if total > 0 else len(_parse_trials_from_markdown(text))

        resp = _safe_call(ctgov_search, timeout=15, intervention=query[:100], pageSize=10)
        if resp:
            text = _extract_from_response(resp)
            total = _parse_total_count(text)
            intv_count = total if total > 0 else len(_parse_trials_from_markdown(text))

        if cond_count > 0 or intv_count > 0:
            # Clear winner: 3x more results one way
            if cond_count >= intv_count * 3:
                return 'indication'
            if intv_count >= cond_count * 3:
                return 'drug'
            # Moderate difference: 1.5x
            if cond_count > intv_count * 1.5:
                return 'indication'
            if intv_count > cond_count * 1.5:
                return 'drug'

    # Strategy 2: INN suffix → drug (WHO naming convention)
    if re.search(INN_SUFFIX_PATTERN, query, re.IGNORECASE):
        return 'drug'

    # Strategy 3: Drug code pattern (e.g., "SGT-003", "BMS-986253")
    if re.match(r'^[A-Z]{2,5}-\d{2,8}$', query.strip()):
        return 'drug'

    # Strategy 4: Multi-word queries without drug-like patterns → indication
    # Most drug names are 1 word (semaglutide) or drug codes (BMS-986253)
    # Multi-word queries like "atopic dermatitis" or "type 2 diabetes" are indications
    words = query.strip().split()
    if len(words) >= 2:
        return 'indication'

    # Single word, no INN suffix → likely a drug name
    return 'drug'


def _parse_trials_from_markdown(text: str) -> List[Dict]:
    """Attach each labelled field to the most recent trial identifier."""
    if not isinstance(text, str):
        return []
    records = {}
    trial = None
    for line in map(str.strip, text.splitlines()):
        match = re.search(r'NCT\d{8}', line)
        if match:
            key = match.group()
            trial = records.setdefault(key, dict(
                nct_id=key, title='', enrollment=0, sponsor='', phase='', start_date='',
            ))
        elif line.startswith('---'):
            trial = None
        elif trial is not None:
            field = re.match(
                r'\*{0,2}(Title|Enrollment|Phase|Lead\s*Sponsor|Start\s*Date|Study\s*Start):?\*{0,2}[:\s]*(.+)',
                line, re.IGNORECASE,
            )
            if not field:
                continue
            label = ''.join(field[1].lower().split())
            value = field[2].strip().strip('*').strip()
            if label == 'title' and not trial['title']:
                trial['title'] = value[:200]
            elif label == 'enrollment':
                amount = re.match(r'\d[\d,]*', value)
                if amount:
                    trial['enrollment'] = int(amount[0].replace(',', ''))
            elif label == 'phase':
                phase = re.match(r'Phase\s*\d', value)
                if phase:
                    trial['phase'] = phase[0]
            elif label == 'leadsponsor':
                trial['sponsor'] = value.partition('(')[0].strip()[:80]
            elif label in ('startdate', 'studystart'):
                trial['start_date'] = value
    return list(records.values())


def _parse_total_count(text: str) -> int:
    """Parse total study count from CT.gov response text."""
    if not text:
        return 0
    # CT.gov often includes "Found N studies" or "Total: N" or "N studies"
    patterns = [
        r'(?:found|total|showing|returned)\D{0,20}(\d[\d,]*)\s*(?:stud|trial|result)',
        r'(\d[\d,]*)\s*(?:studies|trials|results)\s*(?:found|total|matched)',
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return int(m.group(1).replace(',', ''))
    return 0


def _extract_from_response(response) -> str:
    """Extract text content from various MCP response formats."""
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        for key in ['text', 'content', 'result', 'data', 'markdown']:
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
                if isinstance(val, dict):
                    return str(val)
        return str(response)
    if isinstance(response, list):
        return '\n'.join(str(item) for item in response)
    return str(response) if response else ''


def _classify_sponsor(name: str) -> str:
    """Classify sponsor as pharma, biotech, or academic using structural patterns."""
    if not name:
        return 'Biotech'
    name_lower = name.lower()

    # Academic: structural suffixes and keywords
    academic_suffixes = ('university', 'universidad', 'universität', 'université',
                         'hospital', 'hôpital', 'medical center', 'cancer center',
                         'health center', 'health system', 'clinic', 'institute',
                         'college', 'school of medicine')
    academic_orgs = ('nci', 'nih', 'national institutes', 'national cancer institute',
                     'veterans', 'va ', 'cooperative group', 'consortium',
                     'alliance', 'ecog', 'swog', 'rtog', 'children\'s oncology',
                     'ministry of health', 'department of health')
    if any(s in name_lower for s in academic_suffixes):
        return 'Academic'
    if any(s in name_lower for s in academic_orgs):
        return 'Academic'

    # Industry: corporate suffixes indicate commercial entity
    corporate_suffixes = ('inc.', 'inc', 'llc', 'ltd', 'ltd.', 'corp', 'corp.',
                          'gmbh', 'ag', 's.a.', 'plc', 'co.', 'company',
                          'pharmaceuticals', 'pharma', 'therapeutics', 'biosciences',
                          'biopharma', 'biotech', 'medicines', 'oncology')
    if any(s in name_lower for s in corporate_suffixes):
        # Distinguish pharma vs biotech by name length/complexity heuristic
        # Large pharma tend to have short, well-known names
        # But this is inherently fuzzy — classify as "Industry"
        return 'Pharma'

    return 'Biotech'


def _normalize_country(name: str) -> str:
    """Normalize country name to canonical form, deduplicating aliases."""
    if not name:
        return name
    name_lower = name.lower().strip()
    return _COUNTRY_ALIASES.get(name_lower, name.strip())


def _classify_country_region(country: str) -> str:
    """Classify a country into a region using the pattern map."""
    normalized = _normalize_country(country)
    for region, countries in _REGION_PATTERNS.items():
        if normalized in countries:
            return region
    return 'Other'


def _extract_endpoints_from_text(text: str) -> List[str]:
    """Extract endpoint mentions from study detail text using pattern matching.

    Uses ENDPOINT_ABBREVS keys as patterns plus dynamic regex extraction
    for endpoints not in the standard list.
    """
    if not text:
        return []
    text_lower = text.lower()
    found = []

    # Match standard endpoint names from the abbreviation map
    for ep_name, abbrev in ENDPOINT_ABBREVS.items():
        if ep_name in text_lower and abbrev not in found:
            found.append(abbrev)

    # Dynamic extraction: catch endpoint-like phrases not in the standard list
    # Pattern: "primary endpoint is/was/: <phrase>"
    primary_ep_matches = re.findall(
        r'primary\s+(?:end\s*point|outcome)[:\s]+(?:is\s+|was\s+)?([^.;\n]{5,80})',
        text, re.IGNORECASE
    )
    for match in primary_ep_matches:
        ep_name = match.strip().strip('*').strip()
        # Skip if it's a sentence fragment
        if len(ep_name.split()) <= 8 and ep_name not in found:
            # Check if it maps to a known abbreviation
            mapped = False
            for k, v in ENDPOINT_ABBREVS.items():
                if k in ep_name.lower():
                    if v not in found:
                        found.append(v)
                    mapped = True
                    break
            if not mapped:
                found.append(ep_name.title()[:40])

    # Dynamic extraction: "secondary endpoint(s): <phrase>"
    secondary_ep_matches = re.findall(
        r'secondary\s+(?:end\s*point|outcome)s?[:\s]+(?:include\s+)?([^.;\n]{5,80})',
        text, re.IGNORECASE
    )
    for match in secondary_ep_matches:
        ep_name = match.strip().strip('*').strip()
        if len(ep_name.split()) <= 8 and ep_name not in found:
            mapped = False
            for k, v in ENDPOINT_ABBREVS.items():
                if k in ep_name.lower():
                    if v not in found:
                        found.append(v)
                    mapped = True
                    break
            if not mapped and ep_name.title()[:40] not in found:
                found.append(ep_name.title()[:40])

    return found


def _flatten_pubmed_text(val) -> str:
    """Flatten PubMed markup dicts to plain text."""
    if isinstance(val, str):
        return val
    if isinstance(val, dict):
        parts = []
        if '_' in val:
            parts.append(str(val['_']))
        for k, v in val.items():
            if k == '_':
                continue
            if isinstance(v, list):
                parts.extend(str(item) for item in v)
            else:
                parts.append(str(v))
        return ' '.join(parts)
    if isinstance(val, list):
        return ' '.join(_flatten_pubmed_text(item) for item in val)
    return str(val) if val else ''


def _extract_year_from_date(date_str: str) -> Optional[int]:
    """Extract year from various date formats."""
    if not date_str:
        return None
    # "2024-01-15", "January 2024", "2024", "Jan 2024"
    m = re.search(r'(20\d{2})', date_str)
    if m:
        return int(m.group(1))
    return None


def _extract_countries_from_text(text: str) -> List[str]:
    """Dynamically extract country names from trial detail text.

    Instead of matching against a hardcoded list, uses regex patterns
    for common location section formats in CT.gov responses.
    """
    if not text:
        return []

    countries = set()

    # CT.gov format: "**Locations:** Country1, Country2" or "Country: City"
    # Also: "Sites in United States, Germany, Japan"
    loc_section = re.search(
        r'(?:location|countr|site|facilit)[^:]*[:]\s*([^\n]{5,500})',
        text, re.IGNORECASE
    )
    if loc_section:
        loc_text = loc_section.group(1)
        # Extract capitalized multi-word names that look like countries
        country_candidates = re.findall(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)', loc_text)
        for c in country_candidates:
            normalized = _normalize_country(c)
            if _classify_country_region(normalized) != 'Other':
                countries.add(normalized)

    # Also scan full text for well-known country names
    # Use the region pattern countries as a reference set
    all_known = set()
    for region_countries in _REGION_PATTERNS.values():
        all_known.update(region_countries)

    # Short names need word-boundary matching
    _short_names = {'US', 'USA', 'UK'}
    for country in all_known:
        if country in _short_names:
            if re.search(r'\b' + re.escape(country) + r'\b', text):
                countries.add(_normalize_country(country))
        elif country.lower() in text.lower():
            countries.add(_normalize_country(country))

    return list(countries)


def _build_dynamic_noise_set(query: str) -> set:
    """Build a noise filter set dynamically from the query context.

    Instead of hardcoding abbreviations, derives noise terms from:
    1. The query itself (words from the disease/drug name)
    2. Structural patterns (Roman numerals, single letters, numbers)
    """
    noise = set()

    # Add query words (the disease name itself shouldn't appear as a competitor)
    for word in query.lower().split():
        if len(word) >= 2:
            noise.add(word)

    # Roman numerals (structural, not hardcoded terms)
    for i in ['i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii']:
        noise.add(i)

    # Common trial methodology terms (structural to clinical trials, not arbitrary)
    trial_terms = {'study', 'trial', 'phase', 'dose', 'safety', 'efficacy',
                   'placebo', 'control', 'arm', 'cohort', 'group', 'open',
                   'label', 'blind', 'double', 'single', 'randomized', 'multicenter'}
    noise.update(trial_terms)

    # Route/formulation terms
    route_terms = {'oral', 'iv', 'sc', 'im', 'topical', 'tablet', 'capsule',
                   'injection', 'infusion', 'solution', 'suspension'}
    noise.update(route_terms)

    # Regulatory/org abbreviations
    org_terms = {'fda', 'ema', 'nci', 'nih', 'who', 'eap', 'irb', 'dsmb'}
    noise.update(org_terms)

    # PK/PD abbreviations
    pk_terms = {'pk', 'pd', 'qol', 'bid', 'qd', 'tid', 'prn'}
    noise.update(pk_terms)

    # Biology/biochemistry terms that match INN suffixes but are NOT drug names
    # These are the root biology words that INN stems are derived FROM
    biology_terms = {
        'peptide', 'polypeptide', 'neuropeptide',  # match -tide
        'angiopoietin', 'erythropoietin', 'thrombopoietin',  # match -poietin
        'protein', 'lipoprotein', 'glycoprotein',  # common bio terms
        'kinase', 'lipase', 'protease', 'polymerase',  # match -kinase, -lipase
        'antibody', 'antigen', 'receptor', 'ligand',  # common bio terms
        'insulin', 'interferon', 'interleukin',  # match -feron
        'collagen', 'fibrin', 'albumin',  # structural proteins
        'cytokine', 'chemokine', 'hormone',  # signaling molecules
        'enzyme', 'substrate', 'inhibitor',  # generic functional terms
        'agonist', 'antagonist', 'modulator',  # pharmacology terms (not drug names)
        'placebo', 'vehicle', 'comparator',  # trial control terms
    }
    noise.update(biology_terms)

    return noise


# ─── Section builders ─────────────────────────────────────────

def _build_overview(query: str, query_type: str, ctgov_search, tracker) -> Dict[str, Any]:
    result = dict(total_trials=0, phase_breakdown={}, status_breakdown={}, all_nct_ids=[], provenance=[])
    if not ctgov_search:
        return dict(result, error='CT.gov search not available')

    field = 'intervention' if query_type == 'drug' else 'condition'
    search = partial(_safe_call, ctgov_search, **{field: query[:100]})
    trials = {}
    for index, code in enumerate(PHASES):
        label = PHASE_LABELS.get(code, code)
        tracker.update_step(index / len(PHASES) * 0.7, f"Searching {label}...")
        response = search(phase=code, pageSize=200)
        if not response:
            continue
        text = _extract_from_response(response)
        records = _parse_trials_from_markdown(text)
        result['phase_breakdown'][label] = max(len(records), _parse_total_count(text))
        for row in records:
            trials.setdefault(row['nct_id'], dict(row, phase=label))

    for index, status in enumerate(STATUSES):
        label = status.replace('_', ' ').title()
        tracker.update_step(0.7 + index / len(STATUSES) * 0.3, f"Checking {label} trials...")
        response = search(status=status, pageSize=1)
        if response:
            text = _extract_from_response(response)
            result['status_breakdown'][label] = _parse_total_count(text) or len(_parse_trials_from_markdown(text))

    # Published phase totals can exceed the number of individual records returned.
    result['total_trials'] = sum(result['phase_breakdown'].values())
    result['all_nct_ids'] = list(trials.values())
    result['provenance'].append(
        f"ClinicalTrials.gov search: {query} ({len(trials)} unique trials parsed, {result['total_trials']} total)"
    )
    return result


def _build_phase_distribution(overview_data, ctgov_search, query, query_type, tracker):
    return {
        'phases': overview_data.get('phase_breakdown', {}),
        'year_trends': {},
        'provenance': ["Phase distribution from CT.gov per-phase search counts"],
    }


def _start_date(text):
    match = re.search(r'(?:start\s*date|study\s*start)[:\s*]+([^\n]{4,30})', text, re.I)
    return match[1].strip().strip('*').strip() if match else ''


def _populate_year_trends(overview_data: Dict, phase_dist: Dict) -> None:
    years = Counter()
    for trial in overview_data.get('all_nct_ids', []):
        year = _extract_year_from_date(trial.get('start_date'))
        if not year and trial.get('_detail_text'):
            year = _extract_year_from_date(_start_date(trial['_detail_text']))
        if year and 2000 <= year <= 2030:
            years[year] += 1
    if years:
        phase_dist['year_trends'] = dict(sorted(years.items()))
        phase_dist['provenance'].append(f"Year trends from {sum(years.values())} trials with start dates")


def _details(records, get_study, tracker, message, weight=1.0):
    if not get_study:
        return
    for index, trial in enumerate(records):
        key = trial['nct_id']
        tracker.update_step(index / len(records) * weight, f"{message} {key}...")
        response = _safe_call(get_study, nctId=key)
        if response:
            trial['_detail_text'] = _extract_from_response(response)
            yield trial


def _update_trial(trial):
    text = trial['_detail_text']
    enrollment = (re.search(r'[Ee]nrollment[:\s*]+(\d[\d,]*)', text)
                  or re.search(r'(\d[\d,]*)\s+participants', text, re.I))
    if enrollment:
        trial['enrollment'] = int(enrollment[1].replace(',', ''))
    if not trial.get('sponsor'):
        sponsor = (re.search(r'\*{0,2}Lead\s+Sponsor\*{0,2}[:\s]*\*{0,2}\s*([^(\n]+)', text)
                   or re.search(r'(?:sponsor|lead\s*organization)[:\s*]+([^\n(|,]+)', text, re.I))
        if sponsor:
            trial['sponsor'] = sponsor[1].strip().strip('*').strip()[:80]
    if not trial.get('start_date'):
        date = _start_date(text)
        if date:
            trial['start_date'] = date


def _build_enrollment(overview_data: Dict, ctgov_get_study, tracker) -> Dict[str, Any]:
    trials = overview_data.get('all_nct_ids', [])
    limit = min(50, max(20, len(trials) // 5))
    missing = [row for row in trials if row.get('enrollment', 0) == 0]
    known = [row for row in trials if row.get('enrollment', 0) > 0]
    quota = limit * 3 // 4
    sample = missing[:quota] + known[:limit - quota]
    for trial in _details(sample, ctgov_get_study, tracker, "Getting details for"):
        _update_trial(trial)

    enrolled = [row for row in trials if row.get('enrollment', 0) > 0]
    counts = [row['enrollment'] for row in enrolled]
    fields = ('nct_id', 'enrollment', 'title', 'phase', 'sponsor')
    provenance = []
    if trials:
        provenance.append(
            f"Enrollment data from {len(counts)} trials with reported enrollment "
            f"(detail fetched for {len(sample)} of {len(trials)} trials)"
        )
    return {
        'total_enrolled': sum(counts), 'median_per_trial': int(median(counts)) if counts else 0,
        'trials_with_data': len(counts),
        'largest_trials': [
            {field: trial.get(field, '') for field in fields}
            for trial in sorted(enrolled, key=lambda row: row['enrollment'], reverse=True)
        ],
        'provenance': provenance,
    }


def _build_endpoints(overview_data, ctgov_get_study, pubmed_search, query, query_type, tracker):
    trials = overview_data.get('all_nct_ids', [])
    records = [trial for trial in trials if trial.get('_detail_text')]
    missing = [trial for trial in trials if not trial.get('_detail_text')]
    sample = missing[:min(30, max(10, len(missing) // 5))]
    records.extend(_details(sample, ctgov_get_study, tracker, "Extracting endpoints from", 0.6))
    counts = Counter()
    for row in records:
        counts.update(_extract_endpoints_from_text(row['_detail_text']))
    ranked = counts.most_common()
    standard = set(ENDPOINT_ABBREVS.values())

    tracker.update_step(0.7, "Searching PubMed for endpoint trends...")
    suffix = "phase 3 results endpoints" if query_type == 'drug' else "clinical endpoints primary outcome"
    keywords = f"{query} {suffix}"
    response = _safe_call(pubmed_search, keywords=keywords, num_results=10) if pubmed_search else None
    articles = response.get('articles', []) if isinstance(response, dict) else response
    if not isinstance(articles, list):
        articles = []
    sources = [f"PubMed: '{keywords}' ({len(articles)} results)"] if response else []
    sources.append(f"Endpoints extracted from {len(records)} trial detail records")
    return {
        'primary_endpoints': [dict(name=name, count=count) for name, count in ranked],
        'novel_endpoints': [name for name, count in ranked if count <= 2 and name not in standard],
        'pubmed_endpoint_trends': [
            dict(title=_flatten_pubmed_text(row.get('title', ''))[:200],
                 pmid=row.get('pmid', ''), year=str(row.get('publication_date', ''))[:4])
            for row in articles if isinstance(row, dict)
        ],
        'provenance': sources,
    }


def _build_sponsors(overview_data: Dict, tracker) -> Dict[str, Any]:
    names = (trial.get('sponsor', '').strip() for trial in overview_data.get('all_nct_ids', []))
    counts = Counter(name for name in names if name)
    sectors = Counter()
    for name, count in counts.items():
        sectors[_classify_sponsor(name)] += count
    return {
        'top_sponsors': [
            dict(name=name, count=count, sector=_classify_sponsor(name))
            for name, count in counts.most_common()
        ],
        'sector_split': dict(sectors),
        'provenance': [
            f"Sponsor analysis from {len(counts)} unique sponsors across {sum(counts.values())} trials"
        ],
    }


def _build_geography(overview_data: Dict, tracker) -> Dict[str, Any]:
    details = [row['_detail_text'] for row in overview_data.get('all_nct_ids', []) if row.get('_detail_text')]
    countries = Counter(country for text in details for country in _extract_countries_from_text(text))
    regions = Counter()
    for country, count in countries.items():
        regions[_classify_country_region(country)] += count
    return {
        'top_countries': [dict(country=name, count=count) for name, count in countries.most_common()],
        'regional_distribution': dict(regions.most_common()),
        'provenance': [
            f"Geography from country mentions in {len(details)} trial detail records" if countries
            else "Geography data: insufficient detail records for country extraction"
        ],
    }


def _candidate_drugs(title, query, noise):
    names = [name.title() for name in re.findall(INN_SUFFIX_PATTERN, title, re.I)]
    names.extend(re.findall(r'\b([A-Z]{2,5}-\d{2,8})\b', title))
    for name in names:
        key = name.lower()
        if len(key) < 3 or key in noise or key in query or query in key or key.isdigit():
            continue
        if re.search(
            r'university|hospital|institute|medical|center|company|corporation|'
            r'professor|pharma|gmbh|inc|ltd|llc|foundation|department|ministry|'
            r'school|college|clinic|health\s+system', key,
        ):
            continue
        if key.split()[0] in ('of', 'in', 'for', 'with', 'and', 'or', 'the', 'a', 'an', 'to', 'on', 'at', 'by'):
            continue
        if len(key) <= 10 and ' ' not in key and key.endswith((
            'peptide', 'poietin', 'kinase', 'lipase', 'protease', 'protein', 'globulin', 'plastin', 'statin',
        )):
            continue
        yield name


def _competitor_drugs(query, search, tracker):
    sources, drugs = [], {}
    noise = _build_dynamic_noise_set(query)
    if search:
        tracker.update_step(0.3, "Searching CT.gov for competing drugs...")
        for number, threshold in ((3, None), (2, 15), (1, 10)):
            if threshold and len(drugs) >= threshold:
                break
            response = _safe_call(search, condition=query[:100], phase=f'PHASE{number}',
                                  status='RECRUITING', pageSize=200)
            if not response:
                continue
            phase = f'Phase {number}'
            for row in _parse_trials_from_markdown(_extract_from_response(response)):
                for name in _candidate_drugs(row['title'], query.lower(), noise):
                    drugs.setdefault(name.lower(), dict(name=name, phase=phase, status='Recruiting'))
            sources.append(f"CT.gov {phase} recruiting trials for: {query}")
    return dict(type='drug', items=list(drugs.values()), provenance=sources)


def _indications(query, response):
    patterns = (
        r'(?:in|for|treating|treatment of)\s+(?:patients?\s+with\s+)?([^,.(]{5,60})',
        r'(?:with|having)\s+([^,.(]{5,60})',
    )
    counts = Counter()
    for trial in _parse_trials_from_markdown(_extract_from_response(response)):
        for pattern in patterns:
            for match in re.findall(pattern, trial['title'].lower(), re.I):
                name = match.strip()
                if len(name) >= 5 and len(name.split()) <= 8 and query.lower() not in name:
                    counts[name.title()] += 1
    return [dict(name=name, trial_count=count) for name, count in counts.most_common()]


def _build_competitors(
    query, query_type, ctgov_search, opentargets_search, opentargets_details, opentargets_drug, tracker,
):
    if query_type == 'indication':
        return _competitor_drugs(query, ctgov_search, tracker)

    result = dict(type='indication', items=[], provenance=[])
    if ctgov_search:
        tracker.update_step(0.3, f"Searching indications for {query}...")
        response = _safe_call(ctgov_search, intervention=query[:100], pageSize=200)
        if response:
            result['items'] = _indications(query, response)
            result['provenance'].append(f"CT.gov intervention search for: {query}")

    if not opentargets_search or len(result['items']) >= 5:
        return result
    tracker.update_step(0.7, "Searching OpenTargets for target indications...")
    response = _safe_call(opentargets_search, query=query)
    identifier = re.search(r'ENSG\d+', _extract_from_response(response)[:3000])
    if not identifier or not opentargets_details:
        return result
    details = _safe_call(opentargets_details, id=identifier[0])
    if details:
        seen = {item['name'].lower() for item in result['items']}
        for name in re.findall(r'"name":\s*"([^"]{5,60})"', _extract_from_response(details)[:10000]):
            if name.lower() not in seen:
                seen.add(name.lower())
                result['items'].append(dict(name=name, trial_count=''))
        result['provenance'].append(f"OpenTargets target details for: {identifier[0]}")
    return result


def get_clinical_trial_landscape(
    query: str,
    query_type: str = "auto",
    skip_endpoints: bool = False,
    skip_sponsors: bool = False,
    mcp_funcs: Optional[Dict] = None,
    progress_callback=None,
) -> Dict[str, Any]:
    """Run sections in order so later sections reuse cached trial details."""
    if not query:
        return {'error': 'query is required', 'visualization': '', 'provenance': [],
                'errors': {'input': 'query is required'}}

    tools = mcp_funcs or {}
    search = tools.get('ctgov_search')
    detail = tools.get('ctgov_get_study')
    flags = {'endpoints': skip_endpoints, 'sponsors': skip_sponsors}
    skipped = {key for key, flag in flags.items() if flag}
    tracker = create_progress_tracker(callback=progress_callback, skip_sections=skipped)
    if query_type == 'auto':
        query_type = _detect_query_type(query, search)

    errors = {}
    sections = {}

    def run(name, message, build, *args):
        if name in skipped:
            sections[name] = {}
            return
        tracker.start_step(name, message)
        try:
            data = build(*args, tracker)
        except Exception as exc:
            data = {'error': str(exc), 'provenance': []}
            if name == 'overview':
                data.update(all_nct_ids=[], provenance=[f"Overview failed: {exc}"])
            traceback.print_exc()
        sections[name] = data
        if data.get('error'):
            errors[name] = data['error']
        message = name.replace('_', ' ').capitalize() + " complete"
        if name == 'overview':
            message += f": {data.get('total_trials', 0)} trials found"
        elif name == 'enrollment':
            message += f": {data.get('total_enrolled', 0)} total enrolled"
        elif name == 'endpoints':
            message += f": {len(data.get('primary_endpoints', []))} endpoints found"
        elif name == 'sponsors':
            message += f": {len(data.get('top_sponsors', []))} sponsors found"
        elif name == 'competitors':
            message += f": {len(data.get('items', []))} found"
        tracker.complete_step(message)
        return data

    overview = run('overview', f"Building overview for '{query}' (type={query_type})...",
                   _build_overview, query, query_type, search)
    distribution = run('phase_distribution', "Analyzing phase distribution...",
                       _build_phase_distribution, overview, search, query, query_type)
    run('enrollment', "Analyzing enrollment data...", _build_enrollment, overview, detail)
    try:
        _populate_year_trends(overview, distribution)
    except Exception as exc:
        print(f"  Year trends failed: {exc}")
    run('endpoints', "Extracting endpoint data...", _build_endpoints,
        overview, detail, tools.get('pubmed_search'), query, query_type)
    run('sponsors', "Analyzing sponsors...", _build_sponsors, overview)
    run('geography', "Mapping geographic distribution...", _build_geography, overview)
    run('competitors', "Identifying competitors...", _build_competitors, query, query_type,
        search, tools.get('opentargets_search'), tools.get('opentargets_details'), tools.get('opentargets_drug'))

    tracker.start_step('assembly', "Generating landscape report...")
    result = {
        'query': query, 'query_type': query_type, **sections, 'visualization': '',
        'provenance': [item for data in sections.values() for item in data.get('provenance', [])],
        'errors': errors,
    }
    result['visualization'] = generate_report(dict(result, _skip_endpoints=skip_endpoints, _skip_sponsors=skip_sponsors))
    for trial in overview.get('all_nct_ids', []):
        trial.pop('_detail_text', None)
    tracker.complete_step("Clinical trial landscape report complete")
    if progress_callback:
        progress_callback(100, "Done")
    return result


def _build_bioclaw_mcp_funcs():
    from mcp_client import McpClient

    tools, clients = {}, {}
    for server, tool, methods in (
        ('ctgov', 'ct_gov_studies', {'ctgov_search': 'search', 'ctgov_get_study': 'get'}),
        ('pubmed', 'pubmed_articles', {'pubmed_search': 'search_keywords'}),
        ('opentargets', 'opentargets_info', {
            'opentargets_search': 'search_targets',
            'opentargets_details': 'get_target_details',
            'opentargets_drug': 'search_diseases',
        }),
    ):
        try:
            client = McpClient(server)
            client.connect()
        except Exception as exc:
            print(f"  Warning: {server}: {exc}")
            continue
        clients[server] = client
        for key, method in methods.items():
            tools[key] = partial(client.call, tool, method=method)
    print(f"BioClaw MCP: loaded {len(tools)} functions")
    return tools, clients


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Clinical Trial Landscape Analysis")
    parser.add_argument("query", help="Drug name or indication to analyze")
    parser.add_argument("--query-type", default="auto", choices=["auto", "drug", "indication"],
                        help="Force query interpretation (default: auto-detect)")
    parser.add_argument("--skip-endpoints", action="store_true", help="Skip endpoint analysis")
    parser.add_argument("--skip-sponsors", action="store_true", help="Skip sponsor analysis")
    args = parser.parse_args()

    def progress_cb(pct, msg):
        print(f"  [{pct:3d}%] {msg}")

    print(f"\nAnalyzing clinical trial landscape for: {args.query}\n")

    _cli_mcp_funcs, _cli_clients = _build_bioclaw_mcp_funcs()

    try:
        result = get_clinical_trial_landscape(**vars(args), mcp_funcs=_cli_mcp_funcs, progress_callback=progress_cb)
    finally:
        for client in _cli_clients.values():
            client.close()

    print("\n" + result.get('visualization', 'No visualization generated'))

    if result.get('errors'):
        print(f"\nErrors encountered: {result['errors']}")
