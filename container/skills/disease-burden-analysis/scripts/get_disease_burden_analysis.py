#!/usr/bin/env python3
"""Report disease burden from registry, population, literature and spending data."""

from collections import Counter, defaultdict
from functools import partial
import sys
import os
import re
from typing import Dict, Any, Optional, List

# Add script directory to path for local imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from progress_tracker import create_progress_tracker
from visualization_utils import generate_report


# ─── Helper: safe text extraction ──────────────────────────────
def _flatten_text(val) -> str:
    """PubMed markup puts the leading text under the underscore key."""
    if isinstance(val, list):
        return ' '.join(map(_flatten_text, val))
    if not isinstance(val, dict):
        return str(val) if val else ''
    parts = [str(val['_'])] if '_' in val else []
    for key, value in val.items():
        if key != '_':
            parts.extend(map(str, value if isinstance(value, list) else [value]))
    return ' '.join(parts)


def _articles(response):
    if isinstance(response, dict):
        response = response.get('articles')
    return response if isinstance(response, list) else []


def _numbers(rows, field):
    for row in rows:
        try:
            yield float(row.get(field))
        except (TypeError, ValueError):
            continue


def _who_keyword(disease: str) -> str:
    """Extract a single meaningful keyword for WHO search_indicators.

    WHO's search_indicators uses OData contains() which fails on multi-word
    phrases. We need the single most informative keyword from the disease name.
    Skips common filler words that would return irrelevant results.
    """
    skip_words = {
        'type', 'stage', 'grade', 'acute', 'chronic', 'major', 'primary',
        'secondary', 'advanced', 'early', 'late', 'mild', 'moderate',
        'severe', 'non', 'small', 'large', 'cell', 'disease', 'disorder',
        'syndrome', 'condition', 'the', 'a', 'an', 'of', 'and', 'or',
    }
    words = disease.lower().strip().split()
    # Return first non-filler word, or the last word as fallback
    for w in words:
        # Strip digits (e.g., "2" in "type 2 diabetes")
        if w.isdigit():
            continue
        if w not in skip_words:
            return w
    return words[-1] if words else disease


def _safe_call(func, timeout_sec=60, **kwargs):
    """Call an MCP function with a timeout wrapper to prevent hangs."""
    if func is None:
        return None
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        future = pool.submit(func, **kwargs)
        return future.result(timeout=timeout_sec)
    except Exception as e:
        print(f"  [debug] _safe_call failed: {type(e).__name__}: {str(e)[:100]}", file=sys.stderr)
        return None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


# ─── CDC measure ID mapping ───────────────────────────────────
# Maps disease keywords to CDC PLACES measure IDs
CDC_MEASURE_MAP = {
    'diabetes': 'DIABETES',
    'obesity': 'OBESITY',
    'overweight': 'OBESITY',
    'asthma': 'CASTHMA',
    'copd': 'COPD',
    'chronic obstructive': 'COPD',
    'heart disease': 'CHD',
    'coronary heart': 'CHD',
    'cardiac': 'CHD',
    'stroke': 'STROKE',
    'cerebrovascular': 'STROKE',
    'cancer': 'CANCER',
    'carcinoma': 'CANCER',
    'kidney': 'KIDNEY',
    'renal': 'KIDNEY',
    'nephro': 'KIDNEY',
    'depression': 'DEPRESSION',
    'depressive': 'DEPRESSION',
    'arthritis': 'ARTHRITIS',
    'rheumatoid': 'ARTHRITIS',
    'high blood pressure': 'BPHIGH',
    'hypertension': 'BPHIGH',
    'high cholesterol': 'HIGHCHOL',
    'hypercholesterol': 'HIGHCHOL',
    'dyslipidemia': 'HIGHCHOL',
    'smoking': 'CSMOKING',
    'tobacco': 'CSMOKING',
    'mental health': 'MHLTH',
    'physical health': 'PHLTH',
}


def _find_cdc_measure(disease: str) -> Optional[str]:
    """Find CDC PLACES measure ID for a disease name."""
    disease_lower = disease.lower()
    for keyword, measure_id in CDC_MEASURE_MAP.items():
        if keyword in disease_lower:
            return measure_id
    return None


# ─── BRFSS topic mapping ──────────────────────────────────────
# Maps disease keywords to BRFSS comprehensive dataset topic names.
# These are distinct from CDC PLACES measure IDs above.
BRFSS_TOPIC_MAP = {
    'diabetes': 'Diabetes',
    'obesity': 'BMI Categories',
    'overweight': 'BMI Categories',
    'asthma': 'Asthma',
    'copd': 'COPD',
    'chronic obstructive': 'COPD',
    'heart disease': 'Cardiovascular Disease',
    'coronary': 'Cardiovascular Disease',
    'cardiac': 'Cardiovascular Disease',
    'stroke': 'Cardiovascular Disease',
    'depression': 'Depression',
    'depressive': 'Depression',
    'arthritis': 'Arthritis',
    'kidney': 'Kidney',
    'renal': 'Kidney',
    'hypertension': 'Cardiovascular Disease',
    'high blood pressure': 'Cardiovascular Disease',
}


def _find_brfss_topic(disease: str) -> Optional[str]:
    """Find BRFSS comprehensive topic name for a disease."""
    disease_lower = disease.lower()
    for keyword, topic in BRFSS_TOPIC_MAP.items():
        if keyword in disease_lower:
            return topic
    return None


def _parse_brfss_demographics(data_rows: list, section: dict) -> None:
    """Average reported state percentages within each demographic group."""
    fields = {
        'Age Group': 'age_distribution', 'Sex': 'sex_distribution',
        'Race/Ethnicity': 'race_distribution', 'Household Income': 'income_distribution',
        'Education Attained': 'education_distribution',
    }
    groups = defaultdict(list)
    for row in data_rows:
        if not row:
            continue
        field = fields.get(row.get('break_out_category'))
        group = row.get('break_out')
        if field and group:
            groups[field, group].append(row)
    for (field, group), rows in sorted(groups.items()):
        values = list(_numbers(rows, 'data_value'))
        if values:
            section[field].append(dict(group=group, percent=round(sum(values) / len(values), 1)))


def _cdc_prevalence(disease, search, section):
    measure = _find_cdc_measure(disease)
    if measure:
        for year in ('2024', '2023', '2022'):
            response = _safe_call(search, method='get_places_data', geography_level='county',
                                  measure_id=measure, year=year, limit=50)
            if isinstance(response, dict) and isinstance(response.get('data'), list) and response['data']:
                break
    else:
        response = _safe_call(search, method='search_dataset', dataset_name=disease, limit=50)
    if not isinstance(response, dict):
        return
    rows = response.get('data')
    if not isinstance(rows, list) or not rows:
        if isinstance(response.get('content'), str):
            section['additional_metrics'].append(dict(label='CDC Data', value=response['content'][:200]))
            section['provenance'].append("CDC: free-text data response")
        return

    values = []
    for row in rows:
        try:
            values.append(float(row.get('Data_Value') or row.get('data_value')))
        except (TypeError, ValueError):
            continue
    if values:
        section['prevalence'] = {
            'value': f"{sum(values) / len(values):.1f}%", 'unit': 'age-adjusted prevalence',
            'source': 'CDC PLACES', 'year': '2024', 'sample_size': len(values),
        }
        section['provenance'].append(f"CDC PLACES: {measure or disease} prevalence ({len(values)} counties)")


def _who_reading(search, indicator, *, top, include_year=False, **filters):
    code = indicator.get('code')
    if not code:
        return None
    response = _safe_call(search, method='get_health_data', indicator_code=code, top=top, **filters)
    if not isinstance(response, dict):
        return None
    rows = response.get('data', response.get('value')) or []
    if include_year:
        rows = rows[:5]
    for row in rows:
        value = row.get('numeric_value', row.get('NumericValue'))
        if value is not None:
            metric = dict(value=str(value), unit=indicator.get('name', ''), source='WHO GHO')
            if include_year:
                year = row.get('time_dim', row.get('TimeDim'))
                metric['year'] = str(year) if year else ''
            return metric
    return None


def _who_burden(disease, geography, search, section):
    keyword = _who_keyword(disease)
    response = _safe_call(search, method='search_indicators', keywords=keyword)
    if not isinstance(response, dict) or not response.get('indicators'):
        return
    indicators = response['indicators']

    def matches(indicator, words):
        label = (indicator.get('name') or '').lower()
        return any(word in label for word in words)

    fields = {
        'mortality': ('death', 'mort'), 'prevalence': ('prevalence',),
        'incidence': ('incidence',), 'dalys': ('daly', 'disability', 'burden'),
    }
    candidates = [item for item in indicators if matches(item, fields['mortality'])] or indicators
    first = candidates[0]
    field = next((key for key, words in fields.items() if matches(first, words)), 'prevalence')
    region = "SpatialDim eq 'USA'" if geography.upper() == 'US' else None
    reading = _who_reading(search, first, top=20, include_year=True, filter=region)
    if reading and not section[field].get('value'):
        section[field] = reading
    section['provenance'].append(
        f"WHO GHO: searched '{keyword}' -> {len(indicators)} indicators ({len(candidates)} mortality-related)"
    )

    dalys = [item for item in indicators if matches(item, fields['dalys'])]
    if dalys:
        reading = _who_reading(search, dalys[0], top=10)
        if reading:
            section['dalys'] = reading
        section['provenance'].append(f"WHO GHO: {len(dalys)} DALY-related indicators found")


def _fetch_epidemiology(disease, geography, cdc_search, who_search, datacommons_search, tracker):
    section = dict(prevalence={}, incidence={}, mortality={}, dalys={}, additional_metrics=[], provenance=[])
    tracker.start_step('epidemiology', f"Fetching epidemiology data for {disease}...")
    if cdc_search and geography.upper() in ('US', 'GLOBAL'):
        try:
            tracker.update_step(0.1, "Querying CDC for prevalence...")
            _cdc_prevalence(disease, cdc_search, section)
        except Exception as exc:
            section['additional_metrics'].append(dict(label='CDC Error', value=str(exc)[:100]))

    tracker.update_step(0.4, "Querying WHO for global burden...")
    if who_search:
        try:
            _who_burden(disease, geography, who_search, section)
        except Exception as exc:
            section['error'] = str(exc)

    # --- DataCommons: population-level indicators ---
    tracker.update_step(0.7, "Querying Data Commons for population indicators...")
    if datacommons_search:
        try:
            dc_resp = _safe_call(
                datacommons_search,
                query=f"{disease} prevalence",
                places=["United States"] if geography.upper() == 'US' else None,
            )
            if dc_resp and isinstance(dc_resp, dict):
                variables = dc_resp.get('variables', [])
                name_map = dc_resp.get('dcid_name_mappings', {})
                if variables:
                    for var in variables[:3]:
                        dcid = var.get('dcid', '')
                        name = name_map.get(dcid, dcid)
                        section['additional_metrics'].append({
                            'label': f"DataCommons: {name}",
                            'value': dcid,
                        })
                    section['provenance'].append(
                        f"Data Commons: searched '{disease} prevalence' -> {len(variables)} variables"
                    )
        except Exception:
            pass

    tracker.complete_step("Epidemiology data collected")
    return section


# ─── Section: Demographics ─────────────────────────────────────
def _fetch_demographics(
    disease: str,
    geography: str,
    cdc_search,
    pubmed_search,
    tracker,
) -> Dict[str, Any]:
    """Fetch age/sex/race distribution and risk factors."""
    section = {
        'age_distribution': [],
        'sex_distribution': [],
        'race_distribution': [],
        'income_distribution': [],
        'education_distribution': [],
        'risk_factors': [],
        'provenance': [],
    }

    tracker.start_step('demographics', "Fetching demographic data...")

    # --- CDC BRFSS: demographic breakdown via brfss_comprehensive ---
    # BRFSS comprehensive dataset uses break_out_category / break_out fields
    # for demographic stratification. National-level ('US') has no breakdowns,
    # so we query state-level data and average across states.
    if cdc_search and geography.upper() in ('US', 'GLOBAL'):
        try:
            tracker.update_step(0.2, "Querying CDC BRFSS for demographics...")

            topic = _find_brfss_topic(disease)
            if topic:
                for year in ('2024', '2023'):
                    response = _safe_call(
                        cdc_search, method='search_dataset', dataset_name='brfss_comprehensive',
                        where_clause=f"topic='{topic}' AND response='Yes' AND year='{year}'",
                        limit=1000, timeout_sec=90,
                    )
                    if not response or not isinstance(response, dict):
                        break
                    rows = response.get('data', [])
                    if rows and (any(rows) or year == '2023'):
                        _parse_brfss_demographics(rows, section)
                        section['provenance'].append(
                            f"CDC BRFSS Comprehensive: {topic} demographic data ({len(rows)} records)"
                        )
                        break
        except Exception as e:
            section['error'] = str(e)

    # --- PubMed: risk factors from epidemiology reviews ---
    if pubmed_search:
        try:
            tracker.update_step(0.6, "Searching PubMed for risk factors...")
            # Use focused query to avoid tangential papers
            pm_resp = _safe_call(
                pubmed_search,
                keywords=f'"{disease}" risk factors prevalence epidemiology review',
                num_results=5,
            )
            if pm_resp:
                articles = _articles(pm_resp)

                disease_lower = disease.lower()
                for article in articles[:5]:
                    # Skip articles whose title doesn't mention the disease
                    title = _flatten_text(article.get('title', '')).lower()
                    if not any(w in title for w in disease_lower.split()):
                        continue

                    abstract = _flatten_text(article.get('abstract', ''))
                    if abstract:
                        # Extract risk factors — look for list-like structures
                        risk_patterns = [
                            r'(?:key|major|known|established|modifiable|common)\s+risk\s+factors?\s+(?:include|are|were|for)\s+([^.]+)',
                            r'risk\s+factors?\s+(?:include|are|were|for\s+\w+\s+\w+\s+include)\s+([^.]+)',
                        ]
                        for pattern in risk_patterns:
                            matches = re.findall(pattern, abstract, re.IGNORECASE)
                            for match in matches[:2]:
                                # Split comma-separated list items
                                items = re.split(r',\s*(?:and\s+)?', match.strip())
                                for item in items:
                                    cleaned = item.strip().rstrip('.;')[:80]
                                    # Filter noise: must be short-ish and not contain method words
                                    noise_words = {'regression', 'evaluated', 'adjusted', 'multivariable',
                                                   'confidence', 'interval', 'p-value', 'odds ratio',
                                                   'hazard ratio', 'analyzed', 'significantly', 'logistic'}
                                    if (5 < len(cleaned) < 60
                                            and not any(n in cleaned.lower() for n in noise_words)):
                                        section['risk_factors'].append(cleaned)

                    title_full = _flatten_text(article.get('title', ''))
                    pub_date = article.get('publication_date', '')
                    year = str(pub_date)[:4] if pub_date else ''
                    if title_full:
                        section['provenance'].append(
                            f"PubMed: '{title_full[:60]}...' ({year})"
                        )

        except Exception:
            pass

    # Deduplicate risk factors
    seen = set()
    unique_rf = []
    for rf in section['risk_factors']:
        rf_lower = rf.lower()
        if rf_lower not in seen:
            seen.add(rf_lower)
            unique_rf.append(rf)
    section['risk_factors'] = unique_rf[:8]

    tracker.complete_step("Demographics data collected")
    return section


# ─── Section: Trends ───────────────────────────────────────────
def _observations(response):
    places = response.get('place_observations') if isinstance(response, dict) else None
    if not isinstance(places, list) or not places:
        return []
    series = places[0].get('time_series')
    if not isinstance(series, list):
        return []
    points = [
        dict(year=str(item[0])[:4], value=item[1])
        for item in series if isinstance(item, (list, tuple)) and len(item) >= 2
    ]
    return sorted(points, key=lambda point: point['year'])[-10:]


def _prevalence_series(disease, geography, search, observations, tracker):
    tracker.update_step(0.2, "Searching Data Commons for trend indicators...")
    us = geography.upper() == 'US'
    response = _safe_call(search, query=f"{disease} prevalence",
                          places=["United States"] if us else None, include_topics=False)
    if not isinstance(response, dict):
        return [], []
    names = response.get('dcid_name_mappings', {})
    for row in response.get('variables', [])[:3]:
        variable = row.get('dcid')
        places = row.get('places_with_data')
        if not variable or not places:
            continue
        place = next((p for p in places if us and 'country/USA' in str(p)), places[0])
        if not place:
            continue
        tracker.update_step(0.5, "Fetching time series from Data Commons...")
        for date in ('all', 'latest'):
            series = _observations(_safe_call(observations, variable_dcid=variable, place_dcid=place, date=date))
            if series:
                source = f"Data Commons: {names.get(variable, variable)} time series for {names.get(place, place)}"
                return series, [source]
    return [], []


def _change(start, end):
    try:
        first, last = float(start['value']), float(end['value'])
    except (ValueError, TypeError):
        return None
    if first:
        return (last - first) / first * 100
    return None


def _fetch_trends(disease, geography, datacommons_search, datacommons_observations, cdc_search, tracker):
    tracker.start_step('trends', "Fetching trend data...")
    section = dict(prevalence_trend=[], mortality_trend=[], summary='', provenance=[])
    if datacommons_search and datacommons_observations:
        try:
            series, sources = _prevalence_series(
                disease, geography, datacommons_search, datacommons_observations, tracker,
            )
            section.update(prevalence_trend=series, provenance=sources)
            for previous, current in zip(series, series[1:]):
                change = _change(previous, current)
                if change is not None:
                    sign = '+' if change > 0 else ''
                    current['change'] = f"{sign}{change:.1f}%"
            total = _change(series[0], series[-1]) if series else None
            if total is not None:
                direction = 'increased' if total > 0 else 'decreased'
                first, last = float(series[0]['value']), float(series[-1]['value'])
                section['summary'] = (
                    f"Over {len(series)} data points, prevalence {direction} by "
                    f"{abs(total):.1f}% (from {first} to {last})"
                )
        except Exception as exc:
            section['error'] = str(exc)
    tracker.complete_step("Trend data collected")
    return section


# ─── Drug name extraction helpers ─────────────────────────────
# Expanded INN-stem regex covering major drug classes:
# -mab (antibodies), -nib (kinase inhibitors), -tide (peptides),
# -gliptin (DPP-4), -flozin (SGLT2), -sartan (ARBs), -pril (ACE-i),
# -olol (beta blockers), -statin (HMG-CoA), -prazole (PPIs),
# -cycline (tetracyclines), -cillin (penicillins), -mycin (macrolides),
# -vir (antivirals), -ium (respiratory/anesthesia), -terol (bronchodilators),
# -sonide (corticosteroids), -ast (leukotriene), -ifen (SERMs),
# -azole (antifungals), -oxetine (SSRIs), -dipine (CCBs),
# -formin (biguanides), -semide (loop diuretics)
_DRUG_STEM_RE = re.compile(
    r'\b(\w+(?:mab|nib|lib|tide|gliptin|flozin|sartan|pril|olol'
    r'|statin|prazole|cycline|cillin|mycin|vir|ximab|zumab'
    r'|tinib|lisib|rafenib|ciclib|parin|glutide|reotide'
    r'|ium|terol|sonide|ifen|azole|oxetine|dipine'
    r'|formin|semide|lukast|tadine|setron|vaptan|rizine))\b',
    re.IGNORECASE,
)
# Words that match INN stems but are NOT drug names
_DRUG_FALSE_POSITIVES = {
    'april', 'contrast', 'forum', 'medium', 'premium', 'stadium', 'calcium',
    'sodium', 'potassium', 'magnesium', 'aluminum', 'lithium', 'helium',
    'podium', 'radium', 'barium', 'opium', 'consortium', 'symposium',
    'compendium', 'petroleum', 'equilibrium', 'criterion', 'bacterium',
    'fast', 'last', 'past', 'vast', 'cast', 'mast', 'blast', 'forecast',
    'contrast', 'breakfast',
    # Non-drug nouns that match INN stems
    'peptide', 'polypeptide', 'protein', 'bastide', 'belgium', 'delirium',
    'selenium', 'cystatin', 'gelatin', 'keratin', 'chitin', 'satin',
    'bulletin',
}

# Common drugs not caught by INN stems (established generics)
_COMMON_DISEASE_DRUGS = {
    'diabetes': ['metformin', 'insulin', 'glipizide', 'glyburide', 'pioglitazone'],
    'breast cancer': ['tamoxifen', 'letrozole', 'anastrozole', 'paclitaxel', 'trastuzumab', 'palbociclib'],
    'lung cancer': ['pembrolizumab', 'nivolumab', 'osimertinib', 'carboplatin', 'pemetrexed'],
    'colorectal cancer': ['fluorouracil', 'oxaliplatin', 'bevacizumab', 'cetuximab', 'irinotecan'],
    'prostate cancer': ['enzalutamide', 'abiraterone', 'leuprolide', 'docetaxel', 'apalutamide'],
    'copd': ['tiotropium', 'albuterol', 'ipratropium', 'roflumilast', 'theophylline'],
    'asthma': ['albuterol', 'montelukast', 'theophylline', 'ipratropium', 'fluticasone'],
    'hypertension': ['amlodipine', 'lisinopril', 'losartan', 'metoprolol', 'hydrochlorothiazide'],
    'heart disease': ['aspirin', 'clopidogrel', 'warfarin', 'nitroglycerin', 'metoprolol'],
    'heart failure': ['sacubitril', 'enalapril', 'carvedilol', 'spironolactone', 'furosemide'],
    'depression': ['sertraline', 'fluoxetine', 'escitalopram', 'venlafaxine', 'bupropion'],
    'anxiety': ['sertraline', 'escitalopram', 'buspirone', 'duloxetine', 'venlafaxine'],
    'schizophrenia': ['risperidone', 'olanzapine', 'aripiprazole', 'clozapine', 'quetiapine'],
    'epilepsy': ['levetiracetam', 'lamotrigine', 'valproate', 'carbamazepine', 'phenytoin'],
    'parkinson': ['levodopa', 'carbidopa', 'pramipexole', 'ropinirole', 'rasagiline'],
    'hiv': ['tenofovir', 'emtricitabine', 'dolutegravir', 'lamivudine', 'efavirenz'],
    'alzheimer': ['donepezil', 'memantine', 'rivastigmine', 'galantamine', 'lecanemab'],
    'obesity': ['phentermine', 'orlistat', 'naltrexone', 'semaglutide', 'tirzepatide'],
    'rheumatoid arthritis': ['methotrexate', 'adalimumab', 'etanercept', 'tofacitinib', 'hydroxychloroquine'],
    'multiple sclerosis': ['ocrelizumab', 'dimethyl fumarate', 'fingolimod', 'natalizumab', 'glatiramer'],
    'crohn': ['infliximab', 'adalimumab', 'vedolizumab', 'ustekinumab', 'azathioprine'],
    'ulcerative colitis': ['mesalamine', 'infliximab', 'adalimumab', 'vedolizumab', 'tofacitinib'],
    'psoriasis': ['adalimumab', 'secukinumab', 'ustekinumab', 'apremilast', 'methotrexate'],
    'lupus': ['hydroxychloroquine', 'belimumab', 'mycophenolate', 'azathioprine', 'prednisone'],
    'gout': ['allopurinol', 'febuxostat', 'colchicine', 'probenecid'],
    'osteoporosis': ['alendronate', 'denosumab', 'zoledronic acid', 'teriparatide', 'raloxifene'],
    'migraine': ['sumatriptan', 'erenumab', 'fremanezumab', 'topiramate', 'propranolol'],
    # Rare diseases
    'huntington': ['tetrabenazine', 'deutetrabenazine', 'valbenazine'],
    'amyotrophic lateral sclerosis': ['riluzole', 'edaravone', 'tofersen'],
    'als': ['riluzole', 'edaravone', 'tofersen'],
    'sickle cell': ['hydroxyurea', 'voxelotor', 'crizanlizumab', 'l-glutamine'],
    'cystic fibrosis': ['ivacaftor', 'lumacaftor', 'tezacaftor', 'elexacaftor'],
    'hemophilia': ['emicizumab', 'fitusiran', 'valoctocogene'],
    'spinal muscular atrophy': ['nusinersen', 'onasemnogene', 'risdiplam'],
    # Infectious diseases
    'tuberculosis': ['isoniazid', 'rifampicin', 'pyrazinamide', 'ethambutol', 'bedaquiline'],
    'malaria': ['artemisinin', 'chloroquine', 'atovaquone', 'mefloquine', 'primaquine'],
    'hepatitis c': ['sofosbuvir', 'ledipasvir', 'velpatasvir', 'glecaprevir', 'pibrentasvir'],
    'hepatitis b': ['tenofovir', 'entecavir', 'lamivudine'],
    'influenza': ['oseltamivir', 'baloxavir', 'zanamivir', 'peramivir'],
}


def _extract_drugs_from_text(text: str, section: dict):
    """Extract drug names from text using INN-stem regex."""
    found_drugs = set()
    for m in _DRUG_STEM_RE.finditer(text):
        name = m.group(1).strip().title()
        name_lower = name.lower()
        if (len(name) > 4 and name_lower not in found_drugs
                and name_lower not in _DRUG_FALSE_POSITIVES):
            found_drugs.add(name_lower)
            existing = {d['name'].lower() for d in section['drugs']}
            if name_lower not in existing:
                section['drugs'].append({
                    'name': name,
                    'status': 'Approved',
                    'notes': '',
                })
    if found_drugs:
        section['provenance'].append(
            f"Text extraction: {len(found_drugs)} drugs via INN stem matching"
        )


def _add_common_drugs_fallback(disease: str, section: dict):
    """Add well-known drugs for common diseases when other sources return empty."""
    disease_lower = disease.lower()
    existing = {d['name'].lower() for d in section['drugs']}
    added = 0
    for key, drugs in _COMMON_DISEASE_DRUGS.items():
        if key in disease_lower:
            for drug in drugs:
                if drug not in existing:
                    existing.add(drug)
                    section['drugs'].append({
                        'name': drug.title(),
                        'status': 'Approved',
                        'notes': 'Common treatment',
                    })
                    added += 1
            break
    if added:
        section['provenance'].append(f"Known drugs fallback: {added} common treatments added")


# ─── Section: Treatment Landscape ──────────────────────────────
def _fetch_treatment_landscape(
    disease: str,
    pubmed_search,
    fda_search,
    opentargets_search,
    tracker,
) -> Dict[str, Any]:
    """Fetch current standard of care, approved drugs, treatment guidelines."""
    section = {
        'standard_of_care': '',
        'drugs': [],
        'guidelines': [],
        'provenance': [],
    }

    tracker.start_step('treatment_landscape', "Fetching treatment landscape...")

    # --- Common drugs: seed with well-known treatments first ---
    # Run early so these anchor the list; OpenTargets/PubMed supplement rather than dominate
    _add_common_drugs_fallback(disease, section)

    # --- FDA: Approved drugs for this indication ---
    # FDA lookup_drug takes search_term (not query), search_type, and count.
    # For 'general' search, count is MANDATORY or response exceeds token limit.
    if fda_search:
        try:
            tracker.update_step(0.2, "Querying FDA for approved drugs...")
            fda_resp = _safe_call(
                fda_search,
                search_term=disease,
                search_type='general',
                count='openfda.brand_name.exact',
                limit=25,
            )
            if fda_resp and isinstance(fda_resp, dict):
                results = fda_resp.get('results', [])
                if isinstance(results, list):
                    for item in results[:15]:
                        # Count-mode returns {term: "DRUGNAME", count: N}
                        drug_name = item.get('term', '')
                        if not drug_name or len(drug_name) < 3 or len(drug_name) > 60:
                            continue
                        drug_name = drug_name.strip().title()
                        existing = {d['name'].lower() for d in section['drugs']}
                        if drug_name.lower() not in existing:
                            section['drugs'].append({
                                'name': drug_name,
                                'status': 'FDA Approved',
                                'notes': '',
                            })
                    section['provenance'].append(
                        f"FDA openFDA: {len(results)} brand names for '{disease}'"
                    )
            elif fda_resp and isinstance(fda_resp, str):
                # FDA MCP may return markdown text — extract drug names
                _extract_drugs_from_text(fda_resp, section)
        except Exception:
            pass

    # --- PubMed: Treatment guidelines and drug mentions ---
    if pubmed_search:
        try:
            tracker.update_step(0.5, "Searching PubMed for treatment guidelines...")
            pm_resp = _safe_call(
                pubmed_search,
                keywords=f"{disease} treatment guidelines standard of care review",
                num_results=5,
            )

            articles = _articles(pm_resp)

            # Build disease keywords for title relevance check
            disease_keywords = [w.lower() for w in disease.lower().split() if len(w) > 3]

            for article in articles:
                title = _flatten_text(article.get('title', ''))
                abstract = _flatten_text(article.get('abstract', ''))
                pub_date = article.get('publication_date', '')
                year = str(pub_date)[:4] if pub_date else ''
                journal = article.get('journal', '')
                pmid = article.get('pmid', '')

                # Check title relevance — skip off-topic articles entirely
                title_lower = title.lower() if title else ''
                title_relevant = any(kw in title_lower for kw in disease_keywords) if disease_keywords else True

                if title and title_relevant:
                    section['guidelines'].append({
                        'title': title,
                        'source': f"{journal} ({year})" if journal else year,
                        'pmid': pmid,
                    })
                if abstract and title_relevant:
                    existing = {d['name'].lower() for d in section['drugs']}
                    for m in _DRUG_STEM_RE.finditer(abstract):
                        drug_name = m.group(1).strip().title()
                        dn_lower = drug_name.lower()
                        if (len(drug_name) > 4 and dn_lower not in existing
                                and dn_lower not in _DRUG_FALSE_POSITIVES):
                            existing.add(dn_lower)
                            section['drugs'].append({
                                'name': drug_name,
                                'status': 'Approved',
                                'notes': f'From PubMed ({year})',
                            })

                if title and title_relevant:
                    section['provenance'].append(
                        f"PubMed PMID:{pmid}: '{title[:50]}...' ({year})"
                    )

            # Extract standard of care from first relevant article abstract
            relevant_articles = [a for a in articles if any(
                kw in _flatten_text(a.get('title', '')).lower()
                for kw in disease_keywords
            )] if disease_keywords else articles
            if relevant_articles:
                first_abstract = _flatten_text(relevant_articles[0].get('abstract', ''))
                if first_abstract:
                    soc_patterns = [
                        r'standard of care\s+(?:is|includes|remains)\s+([^.]+)',
                        r'first[- ]line\s+(?:treatment|therapy)\s+(?:is|includes|involves)\s+([^.]+)',
                        r'(?:current|recommended|guideline)\s+(?:treatment|therapy)\s+(?:is|includes|involves|recommends?)\s+([^.]+)',
                        r'(?:mainstay|cornerstone)\s+of\s+(?:treatment|therapy)\s+(?:is|includes|remains)\s+([^.]+)',
                    ]
                    for pattern in soc_patterns:
                        soc_match = re.search(pattern, first_abstract, re.IGNORECASE)
                        if soc_match:
                            section['standard_of_care'] = soc_match.group(1).strip()[:200]
                            break

        except Exception as e:
            section['error'] = str(e)

    # --- OpenTargets: known drugs via disease→targets→knownDrugs chain ---
    if opentargets_search and len(section['drugs']) < 5:
        try:
            tracker.update_step(0.7, "Querying OpenTargets for known drugs...")

            # Step 1: Search for disease ID
            # Response format: {data: {search: {hits: [{id, name, ...}]}}}
            disease_resp = _safe_call(
                opentargets_search,
                method='search_diseases',
                query=disease,
                size=3,
            )
            disease_id = None
            if disease_resp and isinstance(disease_resp, dict):
                # Navigate nested structure: data.search.hits[]
                hits = disease_resp.get('data', {})
                if isinstance(hits, dict):
                    hits = hits.get('search', {}).get('hits', [])
                if isinstance(hits, list) and hits:
                    disease_id = hits[0].get('id')

            if disease_id:
                # Step 2: Get top associated targets
                # Response format: {targets: [{targetId, targetSymbol, ...}]}
                targets_resp = _safe_call(
                    opentargets_search,
                    method='get_disease_targets_summary',
                    diseaseId=disease_id,
                    minScore=0.5,
                    size=5,
                )
                target_ids = []
                if targets_resp and isinstance(targets_resp, dict):
                    targets_list = targets_resp.get('targets', targets_resp.get('data', []))
                    if isinstance(targets_list, list):
                        for assoc in targets_list[:5]:
                            tid = assoc.get('targetId') or assoc.get('target', {}).get('id')
                            if tid:
                                target_ids.append(tid)

                # Step 3: Get knownDrugs from each target (sequentially — MCP not thread-safe)
                # Response format: {data: {target: {knownDrugs: {rows: [...]}}}}
                all_drugs = {}  # drugId -> {name, phase, moa}
                for tid in target_ids[:3]:  # Limit to 3 targets to avoid slow calls
                    target_resp = _safe_call(
                        opentargets_search,
                        method='get_target_details',
                        id=tid,
                        timeout_sec=45,
                    )
                    if not target_resp or not isinstance(target_resp, dict):
                        continue

                    # Navigate: data.target.knownDrugs (or top-level knownDrugs)
                    known_drugs = target_resp.get('knownDrugs', {})
                    if not known_drugs:
                        nested = target_resp.get('data', {})
                        if isinstance(nested, dict):
                            nested = nested.get('target', nested)
                            if isinstance(nested, dict):
                                known_drugs = nested.get('knownDrugs', {})
                    rows = known_drugs.get('rows', []) if isinstance(known_drugs, dict) else []
                    for row in rows:
                        drug_id = row.get('drugId', '')
                        pref_name = row.get('prefName', '')
                        phase = row.get('phase', 0)
                        moa = row.get('mechanismOfAction', '')
                        if not pref_name or len(pref_name) < 3:
                            continue
                        # Keep highest phase per drug
                        if drug_id not in all_drugs or phase > all_drugs[drug_id].get('phase', 0):
                            all_drugs[drug_id] = {
                                'name': pref_name.strip().title(),
                                'phase': phase,
                                'moa': moa,
                            }

                # Add to section (dedup against existing)
                existing = {d['name'].lower() for d in section['drugs']}
                common_count = len([d for d in section['drugs'] if d.get('notes') == 'Common treatment'])
                # If common drugs already anchored the list, only add approved (phase 4) drugs
                # and cap supplemental additions to avoid off-target noise
                only_approved = common_count >= 3
                max_ot_additions = 3 if common_count >= 3 else 7
                ot_added = 0
                # Sort by phase descending (approved drugs first)
                for drug_info in sorted(all_drugs.values(), key=lambda x: x['phase'], reverse=True):
                    if ot_added >= max_ot_additions:
                        break
                    name = drug_info['name']
                    if name.lower() in existing:
                        continue
                    # Skip non-approved drugs when common drugs already provide a solid base
                    if only_approved and drug_info['phase'] < 4:
                        continue
                    # Skip obviously irrelevant multi-word salt forms (e.g., "Benzphetamine Hydrochloride")
                    if len(name.split()) > 2:
                        continue
                    status = 'Approved' if drug_info['phase'] >= 4 else f"Phase {drug_info['phase']}"
                    notes = drug_info['moa'][:80] if drug_info['moa'] else 'From OpenTargets'
                    section['drugs'].append({
                        'name': name,
                        'status': status,
                        'notes': notes,
                    })
                    existing.add(name.lower())
                    ot_added += 1
                    if len(section['drugs']) >= 10:
                        break

                if ot_added:
                    section['provenance'].append(
                        f"OpenTargets: {ot_added} drugs via disease '{disease_id}' → {len(target_ids)} targets"
                    )
        except Exception:
            pass

    tracker.complete_step("Treatment landscape collected")
    return section


# ─── Section: Unmet Need ───────────────────────────────────────
def _fetch_unmet_need(
    disease: str,
    ctgov_search,
    pubmed_search,
    tracker,
) -> Dict[str, Any]:
    """Assess unmet need via trial activity and literature."""
    section = {
        'trial_activity': {},
        'unmet_need_score': None,
        'justification': [],
        'treatment_gaps': [],
        'provenance': [],
    }

    tracker.start_step('unmet_need', "Assessing unmet need...")

    # --- CT.gov: Active trial count as proxy for unmet need ---
    total_recruiting = 0
    by_phase = {}

    if ctgov_search:
        try:
            tracker.update_step(0.3, "Querying ClinicalTrials.gov...")
            ct_resp = _safe_call(
                ctgov_search,
                condition=disease,
                status='RECRUITING',
            )
            if ct_resp:
                text = ct_resp if isinstance(ct_resp, str) else ''
                if isinstance(ct_resp, dict):
                    text = ct_resp.get('content') or str(ct_resp)
                match = re.search(r'of\s+([\d,]+)\s+studies?\s+found', text, re.I)
                total_recruiting = int(match[1].replace(',', '')) if match else len(set(re.findall(r'NCT\d{8}', text)))
                counts = Counter(re.findall(r'phase\s*([1-4])', text, re.I))
                by_phase = {f'Phase {phase}': counts[phase] for phase in sorted(counts)}
                section['trial_activity'] = {
                    'total_recruiting': total_recruiting,
                    'by_phase': by_phase,
                }
                section['provenance'].append(
                    f"ClinicalTrials.gov: {total_recruiting} recruiting trials for '{disease}'"
                )

        except Exception as e:
            section['error'] = str(e)

    # --- PubMed: unmet need literature ---
    if pubmed_search:
        try:
            tracker.update_step(0.6, "Searching PubMed for unmet need literature...")
            pm_resp = _safe_call(
                pubmed_search,
                keywords=f"{disease} unmet need treatment gap 2024 2025",
                num_results=3,
            )

            articles = _articles(pm_resp)

            for article in articles:
                abstract = _flatten_text(article.get('abstract', ''))
                if abstract:
                    # Extract unmet need statements
                    gap_patterns = [
                        r'unmet\s+(?:medical\s+)?need[s]?\s+(?:include|are|remain)\s+([^.]+)',
                        r'treatment\s+gap[s]?\s+(?:include|are|remain)\s+([^.]+)',
                        r'(?:lack|absence)\s+of\s+(?:effective\s+)?([^.]+)',
                        r'(?:no|limited)\s+(?:effective\s+)?(?:treatment|therapy)\s+(?:for|exists)\s*([^.]*)',
                    ]
                    for pattern in gap_patterns:
                        matches = re.findall(pattern, abstract, re.IGNORECASE)
                        for match in matches[:2]:
                            cleaned = match.strip()[:150]
                            if len(cleaned) > 15:
                                section['treatment_gaps'].append(cleaned)

                title = _flatten_text(article.get('title', ''))
                pmid = article.get('pmid', '')
                if title:
                    section['provenance'].append(
                        f"PubMed PMID:{pmid}: '{title[:50]}...'"
                    )

        except Exception:
            pass

    # --- Calculate unmet need score (1-10) ---
    score = 5  # Base score
    justification = []

    if total_recruiting > 100:
        score += 2
        justification.append(f"High trial activity ({total_recruiting} recruiting trials)")
    elif total_recruiting > 50:
        score += 1
        justification.append(f"Moderate trial activity ({total_recruiting} recruiting trials)")
    elif total_recruiting < 10:
        score -= 1
        justification.append(f"Low trial activity ({total_recruiting} recruiting trials)")

    phase3_count = by_phase.get('Phase 3', 0)
    if phase3_count > 10:
        score += 1
        justification.append(f"Many Phase 3 trials ({phase3_count}) suggest active competition")

    if section['treatment_gaps']:
        score += 1
        justification.append(f"Literature identifies {len(section['treatment_gaps'])} treatment gaps")

    section['unmet_need_score'] = max(1, min(10, score))
    section['justification'] = justification

    tracker.complete_step("Unmet need assessment complete")
    return section


# ─── Section: Economic Burden ──────────────────────────────────
def _fetch_economic_burden(
    disease: str,
    geography: str,
    medicaid_info,
    pubmed_search,
    tracker,
    treatment_drugs: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Fetch economic burden: direct/indirect costs, Medicaid utilization spending.

    Args:
        medicaid_info: Medicaid MCP function (get_drug_utilization for spending).
        treatment_drugs: Drug names from treatment landscape.
    """
    section = {
        'total_cost': {},
        'direct_costs': {},
        'indirect_costs': {},
        'per_patient_cost': {},
        'medicaid_spending': {},
        'provenance': [],
    }

    tracker.start_step('economic_burden', "Fetching economic burden data...")

    # --- Medicaid: drug utilization spending ---
    # Medicaid get_drug_utilization returns per-state, per-NDC spending data
    # with total_amount_reimbursed, number_of_prescriptions fields.
    if medicaid_info and geography.upper() in ('US', 'GLOBAL'):
        try:
            tracker.update_step(0.2, "Querying Medicaid drug utilization...")

            spending = []
            for drug in (treatment_drugs or [])[:5]:
                response = _safe_call(medicaid_info, method='get_drug_utilization',
                                      drug_name=drug, limit=200, timeout_sec=90)
                rows = response.get('data') if isinstance(response, dict) else None
                if not isinstance(rows, list):
                    continue
                amount = sum(_numbers(rows, 'total_amount_reimbursed'))
                if amount > 0:
                    prescriptions = sum(map(int, _numbers(rows, 'number_of_prescriptions')))
                    spending.append(dict(drug=drug.title(), spending=amount, prescriptions=prescriptions))
            if spending:
                total = sum(row['spending'] for row in spending)
                prescriptions = sum(row['prescriptions'] for row in spending)
                section['medicaid_spending'] = {
                    'total_spending': total, 'total_prescriptions': prescriptions or None,
                    'top_drugs': sorted(spending, key=lambda row: row['spending'], reverse=True),
                }
                if prescriptions > 0:
                    section['per_patient_cost'] = {
                        'value': total / prescriptions, 'source': 'Medicaid (per prescription, estimated)',
                    }
                section['provenance'].append(
                    f"Medicaid Drug Utilization: spending for {len(spending)} drugs related to {disease}"
                )
        except Exception as e:
            section['error'] = str(e)

    # --- Medicaid NADAC: acquisition pricing for treatment drugs ---
    if medicaid_info and treatment_drugs and geography.upper() in ('US', 'GLOBAL'):
        try:
            tracker.update_step(0.4, "Querying NADAC acquisition pricing...")
            nadac_prices = []
            for drug_name in treatment_drugs[:3]:
                nadac_resp = _safe_call(
                    medicaid_info,
                    method='get_nadac_pricing',
                    drug_name=drug_name,
                    limit=5,
                    timeout_sec=60,
                )
                if nadac_resp and isinstance(nadac_resp, dict):
                    records = nadac_resp.get('data', [])
                    if isinstance(records, list) and records:
                        seen_descs = {p['drug'] for p in nadac_prices}
                        for rec in records[:2]:
                            desc = rec.get('description', drug_name)[:50]
                            price = rec.get('nadac_per_unit')
                            unit = rec.get('pricing_unit', '')
                            if price is not None and desc not in seen_descs:
                                seen_descs.add(desc)
                                nadac_prices.append({
                                    'drug': desc,
                                    'price_per_unit': float(price),
                                    'unit': unit,
                                })
            if nadac_prices:
                section['nadac_pricing'] = nadac_prices
                section['provenance'].append(
                    f"Medicaid NADAC: acquisition pricing for {len(nadac_prices)} formulations"
                )
        except Exception:
            pass

    # --- PubMed: economic burden literature ---
    if pubmed_search:
        try:
            tracker.update_step(0.6, "Searching PubMed for economic burden...")
            pm_resp = _safe_call(
                pubmed_search,
                keywords=f'"{disease}" economic burden cost United States',
                num_results=5,
            )

            articles = _articles(pm_resp)

            for article in articles:
                abstract = _flatten_text(article.get('abstract', ''))
                if abstract:
                    # Extract cost figures from abstracts — multiple patterns
                    cost_patterns = [
                        # "$327 billion", "$1.2 trillion"
                        r'\$\s*([\d,.]+)\s*(billion|million|trillion)',
                        # "327 billion dollars"
                        r'([\d,.]+)\s*(billion|million|trillion)\s*(?:dollars|\$|USD)',
                        # "cost of $12,345 per patient"
                        r'(?:cost|expenditure|spending)\s+(?:of\s+)?\$\s*([\d,.]+)\s*(?:per|/)\s*(?:patient|person|capita|year|annum)',
                        # "$12,345 per patient per year"
                        r'\$\s*([\d,.]+)\s*(?:per|/)\s*(?:patient|person|capita)',
                    ]
                    for pattern in cost_patterns:
                        matches = re.findall(pattern, abstract, re.IGNORECASE)
                        for match in matches:
                            try:
                                if isinstance(match, tuple):
                                    amount_str = match[0]
                                    unit = match[1] if len(match) > 1 else ''
                                else:
                                    amount_str = match
                                    unit = ''
                                amount = float(amount_str.replace(',', ''))
                                unit_lower = unit.lower() if unit else ''
                                if unit_lower == 'trillion':
                                    amount *= 1_000_000_000_000
                                elif unit_lower == 'billion':
                                    amount *= 1_000_000_000
                                elif unit_lower == 'million':
                                    amount *= 1_000_000

                                # Assign to most appropriate bucket
                                idx = abstract.find(amount_str)
                                context = abstract[max(0, idx - 80):idx + 80].lower()

                                # Per-patient costs (no multiplier applied)
                                if 'per patient' in context or 'per person' in context or 'per capita' in context:
                                    if not section['per_patient_cost'].get('value'):
                                        section['per_patient_cost'] = {
                                            'value': amount,
                                            'source': 'PubMed literature',
                                        }
                                elif 'direct' in context:
                                    if not section['direct_costs'].get('value'):
                                        section['direct_costs'] = {'value': amount, 'source': 'PubMed literature'}
                                elif 'indirect' in context or 'productivity' in context:
                                    if not section['indirect_costs'].get('value'):
                                        section['indirect_costs'] = {'value': amount, 'source': 'PubMed literature'}
                                else:
                                    if not section['total_cost'].get('value'):
                                        pub_date = article.get('publication_date', '')
                                        year = str(pub_date)[:4] if pub_date else ''
                                        section['total_cost'] = {
                                            'value': amount,
                                            'year': year,
                                            'source': 'PubMed literature',
                                        }
                            except (ValueError, TypeError):
                                pass

                title = _flatten_text(article.get('title', ''))
                pmid = article.get('pmid', '')
                if title:
                    section['provenance'].append(
                        f"PubMed PMID:{pmid}: '{title[:50]}...'"
                    )

        except Exception:
            pass

    tracker.complete_step("Economic burden data collected")
    return section


# ─── Section: Global Comparison ────────────────────────────────
# ─── Curated WHO indicator codes ──────────────────────────────
# Maps disease keywords to known WHO GHO indicator codes.
# Bypasses unreliable keyword search for top diseases.
# Format: {keyword: [(indicator_code, indicator_name, column_key), ...]}
WHO_INDICATOR_MAP = {
    'diabetes': [
        ('NCD_GLUC_04', 'Age-standardized prevalence of raised fasting blood glucose among adults', 'prevalence'),
        ('NCDMORT3070', 'Probability of dying from NCDs between 30-70', 'mortality'),
        ('WHS2_131', 'Age-standardized DALYs, diabetes mellitus, per 100,000', 'dalys'),
    ],
    'cancer': [
        ('WHS2_131', 'Age-standardized DALYs, malignant neoplasms, per 100,000', 'dalys'),
        ('NCDMORT3070', 'Probability of dying from NCDs between 30-70', 'mortality'),
    ],
    'breast cancer': [
        ('WHS2_131', 'Age-standardized DALYs, malignant neoplasms, per 100,000', 'dalys'),
    ],
    'copd': [
        ('WHS2_131', 'Age-standardized DALYs, chronic respiratory diseases, per 100,000', 'dalys'),
        ('NCDMORT3070', 'Probability of dying from NCDs between 30-70', 'mortality'),
    ],
    'asthma': [
        ('WHS2_131', 'Age-standardized DALYs, chronic respiratory diseases, per 100,000', 'dalys'),
    ],
    'heart disease': [
        ('WHS2_131', 'Age-standardized DALYs, cardiovascular diseases, per 100,000', 'dalys'),
        ('NCDMORT3070', 'Probability of dying from NCDs between 30-70', 'mortality'),
    ],
    'hypertension': [
        ('BP_04', 'Age-standardized prevalence of raised blood pressure', 'prevalence'),
        ('WHS2_131', 'Age-standardized DALYs, cardiovascular diseases, per 100,000', 'dalys'),
    ],
    'hiv': [
        ('MDG_0000000001', 'HIV prevalence among adults (15-49)', 'prevalence'),
        ('WHS2_131', 'Age-standardized DALYs, HIV/AIDS, per 100,000', 'dalys'),
    ],
    'malaria': [
        ('MALARIA_EST_INCIDENCE', 'Estimated malaria incidence per 1000', 'prevalence'),
        ('MALARIA_EST_DEATHS', 'Estimated malaria deaths', 'mortality'),
    ],
    'tuberculosis': [
        ('MDG_0000000020', 'Tuberculosis incidence per 100,000', 'prevalence'),
        ('MDG_0000000021', 'Tuberculosis death rate per 100,000', 'mortality'),
    ],
    'depression': [
        ('WHS2_131', 'Age-standardized DALYs, mental disorders, per 100,000', 'dalys'),
    ],
    'obesity': [
        ('NCD_BMI_30A', 'Age-standardized prevalence of obesity among adults', 'prevalence'),
    ],
    'kidney': [
        ('WHS2_131', 'Age-standardized DALYs, kidney diseases, per 100,000', 'dalys'),
    ],
    'stroke': [
        ('WHS2_131', 'Age-standardized DALYs, cardiovascular diseases, per 100,000', 'dalys'),
    ],
    'alzheimer': [
        ('WHS2_131', 'Age-standardized DALYs, neurological conditions, per 100,000', 'dalys'),
    ],
    'influenza': [
        ('WHS3_49', 'Influenza - number of laboratory-confirmed cases', 'prevalence'),
    ],
}


def _find_who_indicators(disease: str) -> list:
    """Find curated WHO indicator codes for a disease.

    Returns list of (code, name, column_key) tuples, or empty list if no match.
    """
    disease_lower = disease.lower()
    for keyword, indicators in WHO_INDICATOR_MAP.items():
        if keyword in disease_lower:
            return indicators
    return []


def _fetch_global_comparison(
    disease: str,
    geography: str,
    who_search,
    tracker,
) -> Dict[str, Any]:
    """Fetch global comparison metrics across regions."""
    section = {
        'regions': [],
        'notes': [],
        'provenance': [],
    }

    tracker.report("Fetching global comparison...")

    if not who_search:
        section['error'] = 'WHO MCP not available'
        return section

    try:
        # Step 1: Try curated indicator codes first (fast, reliable)
        curated = _find_who_indicators(disease)
        indicator_code = None
        indicator_name = None
        col_key = None

        if curated:
            # Use first curated indicator
            indicator_code, indicator_name, col_key = curated[0]
        else:
            # Step 2: Fall back to keyword search
            disease_keyword = _who_keyword(disease)
            who_indicators = _safe_call(
                who_search,
                method='search_indicators',
                keywords=disease_keyword,
            )

            if who_indicators and isinstance(who_indicators, dict):
                indicators = who_indicators.get('indicators', [])
                # Filter for numeric rate indicators (exclude policy/plan/existence indicators)
                policy_words = ('policy', 'plan', 'strategy', 'existence', 'operational',
                                'programme', 'guideline', 'legislation', 'survey', 'registry')
                rate_indicators = [
                    ind for ind in indicators
                    if any(w in (ind.get('name', '') or '').lower()
                           for w in ('rate', 'prevalence', 'incidence', 'per 100', 'mortality',
                                     'death', 'daly', 'burden', 'per 100 000', 'age-standardized'))
                    and not any(p in (ind.get('name', '') or '').lower() for p in policy_words)
                ]
                if not rate_indicators:
                    rate_indicators = [
                        ind for ind in indicators
                        if not any(p in (ind.get('name', '') or '').lower() for p in policy_words)
                    ]
                if not rate_indicators:
                    rate_indicators = indicators
                if rate_indicators:
                    indicator_code = rate_indicators[0].get('code', '')
                    indicator_name = rate_indicators[0].get('name', '')
                    # Detect column from indicator name
                    ind_name_lower = indicator_name.lower()
                    if 'daly' in ind_name_lower or 'disability' in ind_name_lower or 'burden' in ind_name_lower:
                        col_key = 'dalys'
                    elif 'death' in ind_name_lower or 'mortality' in ind_name_lower or 'mort' in ind_name_lower:
                        col_key = 'mortality'
                    else:
                        col_key = 'prevalence'

        if indicator_code:
            # Get data for key regions
            region_codes = {
                'US': 'USA',
                'UK': 'GBR',
                'Germany': 'DEU',
                'Japan': 'JPN',
                'Global': None,
            }

            for region_name, country_code in region_codes.items():
                filter_str = f"SpatialDim eq '{country_code}'" if country_code else None
                region_data = _safe_call(
                    who_search,
                    method='get_health_data',
                    indicator_code=indicator_code,
                    top=5,
                    filter=filter_str,
                )

                if region_data and isinstance(region_data, dict):
                    values = region_data.get('data', region_data.get('value', []))
                    if values:
                        # Take most recent value
                        latest = values[0]
                        for v in values:
                            v_time = v.get('time_dim', v.get('TimeDim')) or 0
                            l_time = latest.get('time_dim', latest.get('TimeDim')) or 0
                            if str(v_time) > str(l_time):
                                latest = v
                        num_val = latest.get('numeric_value', latest.get('NumericValue'))
                        if num_val is not None:
                            region_entry = {
                                'name': region_name,
                                'prevalence': 'N/A',
                                'mortality': 'N/A',
                                'dalys': 'N/A',
                            }
                            region_entry[col_key] = str(num_val)
                            section['regions'].append(region_entry)

            section['provenance'].append(
                f"WHO GHO: {indicator_name} ({indicator_code}) across regions"
            )
            section['notes'].append(
                f"Indicator: {indicator_name}"
            )

    except Exception as e:
        section['error'] = str(e)

    return section


# ─── Main Orchestrator ─────────────────────────────────────────
def get_disease_burden_analysis(
    disease: str,
    geography: str = "US",
    skip_treatments: bool = False,
    skip_economics: bool = False,
    mcp_funcs: Optional[Dict] = None,
    progress_callback=None,
) -> Dict[str, Any]:
    """Build independent sections in order, using treatment names for cost lookups."""
    if not disease:
        return {'error': 'disease is required'}
    tools = mcp_funcs or {}
    cdc = tools.get('cdc_search') or tools.get('cdc_health_data')
    who, pubmed = tools.get('who_search'), tools.get('pubmed_search')
    commons = tools.get('datacommons_search')
    skipped = set()
    if skip_treatments:
        skipped.add('treatment_landscape')
    if skip_economics:
        skipped.add('economic_burden')
    tracker = create_progress_tracker(callback=progress_callback, skip_sections=skipped)
    sections, errors = {}, {}

    def economics():
        drugs = sections['treatment_landscape'].get('drugs', [])
        return _fetch_economic_burden(
            disease, geography, tools.get('medicaid_info'), pubmed, tracker,
            treatment_drugs=[drug['name'] for drug in drugs[:5]],
        )

    steps = {
        'epidemiology': partial(_fetch_epidemiology, disease, geography, cdc, who, commons, tracker),
        'demographics': partial(_fetch_demographics, disease, geography, cdc, pubmed, tracker),
        'trends': partial(_fetch_trends, disease, geography, commons, tools.get('datacommons_observations'),
                          cdc, tracker),
        'treatment_landscape': partial(_fetch_treatment_landscape, disease, pubmed, tools.get('fda_search'),
                                       tools.get('opentargets_search'), tracker),
        'unmet_need': partial(_fetch_unmet_need, disease, tools.get('ctgov_search'), pubmed, tracker),
        'economic_burden': economics,
        'global_comparison': partial(_fetch_global_comparison, disease, geography, who, tracker),
    }
    for name, fetch in steps.items():
        sections[name] = {}
        if name in skipped:
            continue
        try:
            data = fetch()
            if data.get('error'):
                errors[name] = data['error']
            sections[name] = data
        except Exception as exc:
            errors[name] = str(exc)
            print(f"  Warning: {name} failed: {exc}")

    tracker.start_step('assembly', "Generating report...")
    result = {
        'disease': disease, 'geography': geography, **sections, 'visualization': '',
        'provenance': [item for data in sections.values() for item in data.get('provenance', [])],
        'errors': errors,
    }
    result['visualization'] = generate_report(result)
    tracker.complete_step("Disease burden analysis complete")
    if progress_callback:
        progress_callback(100, "Done")
    return result


def _build_bioclaw_mcp_funcs():
    from mcp_client import McpClient

    tools, clients = {}, {}
    for server, tool, key, method in (
        ('cdc', 'cdc_health_data', 'cdc_health_data', None),
        ('pubmed', 'pubmed_articles', 'pubmed_search', 'search_keywords'),
        ('ctgov', 'ct_gov_studies', 'ctgov_search', 'search'),
        ('medicaid', 'medicaid_info', 'medicaid_info', None),
        ('fda', 'fda_info', 'fda_search', 'lookup_drug'),
        ('opentargets', 'opentargets_info', 'opentargets_search', 'search_diseases'),
    ):
        try:
            client = McpClient(server)
            client.connect()
        except Exception as exc:
            print(f"  Warning: {server}: {exc}")
            continue
        clients[server] = client
        defaults = {'method': method} if method else {}
        tools[key] = partial(client.call, tool, **defaults)
    print(f"BioClaw MCP: {len(tools)} functions")
    return tools, clients


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Disease Burden Analysis")
    parser.add_argument("disease", help="Disease name to analyze")
    parser.add_argument("--geography", default="US", help="Focus region: US, EU, global")
    parser.add_argument("--skip-treatments", action="store_true")
    parser.add_argument("--skip-economics", action="store_true")
    args = parser.parse_args()

    def progress_cb(pct, msg):
        print(f"  [{pct:3d}%] {msg}")

    print(f"\nAnalyzing disease burden for: {args.disease}\n")

    _mcp, _clients = _build_bioclaw_mcp_funcs()

    try:
        result = get_disease_burden_analysis(**vars(args), mcp_funcs=_mcp, progress_callback=progress_cb)
    finally:
        for client in _clients.values():
            client.close()

    print("\n" + result.get('visualization', 'No visualization generated'))

    if result.get('errors'):
        print(f"\nErrors encountered: {result['errors']}")
