"""Collect landscape rows from the first source with matching results."""

import re
from typing import Any, Dict, List

try:
    from mechanism_classifier import classify_mechanism
    from modality_classifier import classify_modality
    from target_utils import analyze_selectivity
except ImportError:
    classify_modality = classify_mechanism = analyze_selectivity = None

_STATUSES = ('approved', 'investigational', 'experimental', 'other')
_TRIAL_SOURCE = 'clinicaltrials_gov'
_OT_SOURCE = 'open_targets'


def _result(rows, **fields):
    return dict(drugs=rows, total=len(rows), **fields)


def search_drugs_by_indication(
    search_by_indication_func, indication: str, max_drugs: int = 1000
) -> Dict[str, Any]:
    try:
        response = search_by_indication_func(query=indication, limit=max_drugs)
        return _result(response['results'] if response and 'results' in response else [])
    except Exception as exc:
        return _result([], error=str(exc))


def _terms(name, symbol):
    if name:
        yield name
    if not symbol:
        return
    yield symbol
    if '-' not in symbol and len(symbol) > 3:
        variant = re.sub(r'([0-9])([A-Z])', r'\1-\2', symbol)
        if variant != symbol:
            yield variant
    if 'receptor' not in symbol.lower():
        yield symbol + ' receptor'
        if '-' in symbol:
            yield symbol.replace('-', '-1 ') + ' receptor'


def _validate(search, lookup, indications, keywords, limit):
    checked, matches = set(), []
    for indication in indications:
        rows = search_drugs_by_indication(search, indication, limit)['drugs']
        for row in rows:
            identifier = row.get('drugbank_id')
            if not identifier or identifier in checked:
                continue
            checked.add(identifier)
            try:
                record = lookup(drugbank_id=identifier)
                if not record:
                    continue
                targets = record.get('drug', record).get('targets', [])
                if any(word in t.get('name', '').lower() for t in targets for word in keywords):
                    matches.append(row)
            except Exception:
                continue
    if matches:
        return _result(
            matches[:limit],
            strategy='indication_search_with_target_validation',
            indications_searched=indications,
            validated_from=len(checked),
        )


def search_drugs_by_target(
    search_by_target_func,
    gene_symbol: str,
    target_name: str = None,
    search_by_indication_func=None,
    key_indications: List[str] = None,
    max_drugs: int = 1000,
    get_drug_details_func=None,
) -> Dict[str, Any]:
    try:
        terms = list(_terms(target_name, gene_symbol))
        for term in terms:
            response = search_by_target_func(target=term, limit=max_drugs)
            if response and 'results' in response and response['results']:
                return _result(response['results'], strategy=f'target_search: {term}')
        if search_by_indication_func and key_indications and get_drug_details_func and target_name:
            keywords = {text.lower() for text in (target_name, gene_symbol) if text}
            result = _validate(
                search_by_indication_func,
                get_drug_details_func,
                key_indications[:3],
                keywords,
                max_drugs,
            )
            if result:
                return result
        return _result([], strategy='no_match_found', searches_tried=terms)
    except Exception as exc:
        return _result([], error=str(exc), strategy='error')


def _classify(row, gene, name):
    details = row['_full_details']
    if classify_modality:
        try:
            row.update(classify_modality(details))
        except Exception:
            row.update(
                modality='Unknown', modality_category='unknown', chart_symbol='circle', route='Unknown'
            )
    if classify_mechanism:
        fallback = {
            'mechanism_summary': 'Unknown',
            'mechanism_type': 'other',
            'is_multispecific': False,
            'targets': [gene],
            'target_count': 1,
            'sector': 'Other',
            'mechanism_detail': '',
        }
        try:
            result = classify_mechanism(details, gene, name)
            row.update({k: result[k] for k in fallback})
        except Exception:
            row.update(fallback)
    if analyze_selectivity:
        try:
            info = analyze_selectivity(
                drug_targets=row.get('targets', [gene]), primary_target=gene, drug_name=row['drug_name']
            )
            row.update(
                selectivity=info['selectivity'],
                selectivity_description=info['description'],
                color_code=info['color_code'],
            )
        except Exception:
            row.update(selectivity='Unknown', selectivity_description='', color_code='#888888')


def _detail_row(drug, details):
    groups = details.get('groups', [])
    if groups and isinstance(groups[0], dict):
        groups = [item.get('name', str(item)) for item in groups]
    text = details.get('description')
    return {
        'drug_name': details.get('name', drug.get('name', 'Unknown')),
        'drugbank_id': drug['drugbank_id'],
        'type': details.get('type', drug.get('type', 'Unknown')),
        'groups': groups,
        'indication': details.get('indication', 'Not specified'),
        'mechanism': details.get('mechanism_of_action', 'Not specified'),
        'categories': details.get('categories', [])[:3],
        'cas_number': details.get('cas_number', drug.get('cas_number')),
        'description': text[:200] + '...' if text else '',
        '_full_details': details,
    }


def get_drug_details_batch(
    get_drug_details_func,
    drugs: List[Dict],
    max_details: int = 1000,
    target_gene: str = None,
    target_name: str = None,
    classify: bool = True,
) -> List[Dict[str, Any]]:
    rows = []
    for drug in drugs[:max_details]:
        if not drug.get('drugbank_id'):
            continue
        try:
            response = get_drug_details_func(drugbank_id=drug['drugbank_id'])
            if response:
                row = _detail_row(drug, response.get('drug', response))
                if classify and target_gene:
                    _classify(row, target_gene, target_name)
                rows.append(row)
        except Exception as exc:
            print(f'Warning: Could not fetch details for {drug.get("name")}: {exc}')
    return rows


def classify_drugs_by_status(drugs: List[Dict]) -> Dict[str, List[Dict]]:
    grouped = {key: [] for key in _STATUSES}
    for drug in drugs:
        labels = {g.lower() for g in drug.get('groups', [])}
        key = next((k for k in _STATUSES if k in labels), 'other')
        grouped[key].append(drug)
    return grouped


def filter_active_drugs(drugs: List[Dict]) -> Dict[str, Any]:
    active = []
    reasons = ('withdrawn', 'illicit', 'nutraceutical')
    counts = dict.fromkeys((*reasons, 'vet_only'), 0)
    for drug in drugs:
        groups = {g.lower() for g in drug.get('groups', [])}
        reason = next((r for r in reasons if r in groups), None)
        if reason:
            counts[reason] += 1
        elif 'vet_approved' in groups and 'approved' not in groups:
            counts['vet_only'] += 1
        else:
            active.append(drug)
    return {'active_drugs': active, 'excluded_counts': counts, 'total_excluded': sum(counts.values())}


def summarize_drug_discovery(classified_drugs: Dict, total_drugs: int) -> Dict[str, Any]:
    return {
        'total_drugs_found': total_drugs,
        'with_details': sum(map(len, classified_drugs.values())),
        'by_status': {key: len(classified_drugs[key]) for key in _STATUSES},
    }


def _group(phase, source):
    if phase == 4:
        return 'approved'
    if phase == 3:
        return 'investigational'
    if phase in (1, 2) or (phase == 0 and source == _OT_SOURCE):
        return 'experimental'
    return 'other'


def _external_row(name, kind, source, mechanism, *, gene=None, record=None):
    trial = source == _TRIAL_SOURCE
    record = record or {}
    phase = 0 if trial else record.get('phase')
    biologic = kind == 'Biological' if trial else kind in ('Antibody', 'Protein')
    label = 'ClinicalTrials.gov' if trial else 'Open Targets'
    return {
        'drug_name': name,
        'drugbank_id': record.get('drugId'),
        'type': kind,
        'groups': [] if trial else [_group(phase, source)],
        'phase': phase,
        'mechanism': mechanism if trial else record.get('mechanismOfAction', 'Not specified'),
        'indication': 'See clinical trials' if trial else 'Multiple indications',
        'source': source,
        'modality': kind,
        'modality_category': 'biologic' if biologic else 'small_molecule',
        'chart_symbol': 'circle',
        'route': 'Unknown',
        'mechanism_summary': mechanism if trial else record.get('mechanismOfAction', 'Unknown')[:50],
        'mechanism_type': 'inhibitor' if not trial and 'inhibitor' in mechanism.lower() else 'other',
        'is_multispecific': False,
        'targets': [gene] if gene else [],
        'target_count': 1,
        'sector': 'Unknown',
        'mechanism_detail': mechanism,
        'selectivity': 'Unknown',
        'selectivity_description': 'Data from ' + label,
        'color_code': '#888888',
    }


def extract_drugs_from_opentargets(get_target_details_func, target_id: str) -> Dict[str, Any]:
    try:
        response = get_target_details_func(id=target_id)
        known = response.get('data', {}).get('target', {}).get('knownDrugs', {})
        if not known.get('rows'):
            return _result([], source=_OT_SOURCE, strategy='no_drugs_found')
        unique = {}
        for row in known['rows']:
            identifier = row.get('drugId')
            if identifier and identifier not in unique:
                entry = _external_row(
                    row.get('prefName', 'Unknown'),
                    row.get('drugType', 'Unknown'),
                    _OT_SOURCE,
                    row.get('mechanismOfAction', ''),
                    record=row,
                )
                entry['_opentargets_data'] = row
                unique[identifier] = entry
        return _result(
            list(unique.values()),
            source=_OT_SOURCE,
            strategy='opentargets_known_drugs',
            unique_drugs=known.get('uniqueDrugs', 0),
            total_disease_drug_pairs=known.get('count', 0),
        )
    except Exception as exc:
        return _result([], source=_OT_SOURCE, error=str(exc), strategy='error')


def _collect_study(rows, study, identifier, gene):
    stage = re.search(r'\*\*Phase:\*\*\s+(\w+)', study)
    phase = {f'Phase{i}': i for i in range(1, 5)}.get(stage[1], 0) if stage else 0
    status = re.search(r'\*\*Status:\*\*\s+([^\n]+)', study)
    for kind, text in re.findall(r'###\s+(Drug|Biological):\s+([^\n]+)', study):
        original = text.strip()
        if 'placebo' in original.lower():
            continue
        name = re.sub(r'\s+\d+\s*mg.*$', '', original)
        name = re.sub(r'^(Induction|Chronic|IV|SC|Oral)[-\s]+', '', name)
        if name not in rows:
            rows[name] = _external_row(name, kind, _TRIAL_SOURCE, f'Targets {gene}', gene=gene)
            rows[name].update(trials=[], phases=set(), statuses=set(), _trial_names=[])
        row = rows[name]
        row['trials'].append(identifier)
        row['phases'].add(phase)
        row['statuses'].add(status[1] if status else 'Unknown')
        row['_trial_names'].append(original)


def extract_drugs_from_clinical_trials(
    search_func, get_study_func, gene_symbol: str, target_name: str = None, max_trials: int = 50
) -> Dict[str, Any]:
    try:
        terms = [gene_symbol, 'TL1A'] if target_name and 'TNF' in target_name else [gene_symbol]
        response = search_func(term=' OR '.join(terms), limit=max_trials)
        identifiers = list(set(re.findall(r'NCT\d{8}', response)))
        if not identifiers:
            return _result([], source=_TRIAL_SOURCE, strategy='no_trials_found', search_terms=terms)
        rows = {}
        for identifier in identifiers[:max_trials]:
            try:
                _collect_study(rows, get_study_func(nctId=identifier), identifier, gene_symbol)
            except Exception:
                continue
        for row in rows.values():
            row['phases'] = sorted(row['phases'], reverse=True)
            row['phase'] = row['phases'][0]
            row['groups'] = [_group(row['phase'], _TRIAL_SOURCE)]
            row['statuses'] = list(row['statuses'])
        return _result(
            list(rows.values()),
            source=_TRIAL_SOURCE,
            strategy='trial_intervention_extraction',
            trials_found=len(identifiers),
            trials_processed=min(len(identifiers), max_trials),
            search_terms=terms,
        )
    except Exception as exc:
        return _result([], source=_TRIAL_SOURCE, error=str(exc), strategy='error')


def search_drugs_hybrid(
    # DrugBank functions
    drugbank_search_by_target,
    drugbank_get_drug_details,
    drugbank_search_by_indication,
    # Open Targets functions
    opentargets_get_target_details,
    # ClinicalTrials.gov functions
    ctgov_search,
    ctgov_get_study,
    # Target info
    gene_symbol: str,
    target_name: str = None,
    target_id: str = None,  # Ensembl ID for Open Targets
    key_indications: List[str] = None,
    max_drugs: int = 1000,
) -> Dict[str, Any]:
    result = search_drugs_by_target(
        drugbank_search_by_target,
        gene_symbol,
        target_name,
        drugbank_search_by_indication,
        key_indications,
        max_drugs,
        drugbank_get_drug_details,
    )
    if result['total']:
        return dict(result, tier=1, source='drugbank')
    if target_id:
        result = extract_drugs_from_opentargets(opentargets_get_target_details, target_id)
        if result['total']:
            return dict(result, tier=2)
    result = extract_drugs_from_clinical_trials(
        ctgov_search, ctgov_get_study, gene_symbol, target_name, 50
    )
    if result['total']:
        return dict(result, tier=3)
    return _result(
        [],
        tier=None,
        source='none',
        strategy='no_drugs_found_in_any_source',
        sources_tried=['drugbank', _OT_SOURCE if target_id else None, _TRIAL_SOURCE],
    )
