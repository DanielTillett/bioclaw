"""Translate target lookup responses into landscape report fields."""

from typing import Any, Dict


def resolve_target_identity(
    search_targets_func, target_name: str = None, gene_symbol: str = None
) -> Dict[str, Any]:
    query = gene_symbol or target_name
    try:
        response = search_targets_func(query=query, size=5)
        hits = response['data'].get('search', {}).get('hits') if response and 'data' in response else []
        if not hits:
            return {'error': f'Target not found: {query}'}
        hit = hits[0]
        return {
            'gene_symbol': hit.get('name', gene_symbol),
            'official_name': hit.get('description', target_name),
            'ensembl_id': hit.get('id'),
            'target_class': 'protein_coding',
            'uniprot_id': None,
        }
    except Exception as exc:
        return {'error': f'Error resolving target: {exc}'}


def get_druggability_assessment(get_target_details_func, ensembl_id: str) -> Dict[str, Any]:
    try:
        response = get_target_details_func(id=ensembl_id)
        if response.get('error') or response.get('errors'):
            raise ValueError('Open Targets detail lookup failed')
        rows = (response.get('data', {}).get('target') or {}).get('tractability')
        modalities, labels = [], []
        missing = 'Open Targets tractability data unavailable'
        if not isinstance(rows, list) or not rows:
            raise ValueError(missing)
        for row in rows:
            if type(row.get('value')) is not bool or not (row.get('modality') and row.get('label')):
                raise ValueError(missing)
            if row['value']:
                modalities.append(row['modality'])
                labels.append(row['label'])
        clinical = {'Approved Drug', 'Advanced Clinical', 'Phase 1 Clinical'}
        flags = {
            'small_molecule': 'SM' in modalities,
            'antibody': 'AB' in modalities,
            'clinical_precedent': any(label in clinical for label in labels),
        }
        score = 0.5
        for key, weight in (('small_molecule', 0.2), ('antibody', 0.15), ('clinical_precedent', 0.25)):
            if flags[key]:
                score += weight
        return {'score': min(1.0, round(score, 2)), 'tractability': flags}
    except Exception as exc:
        return {'score': None, 'tractability': {}, 'error': str(exc)}


def _association(row):
    disease = row.get('disease', {})
    return {
        'disease': disease.get('name', 'Unknown'),
        'disease_id': disease.get('id', 'Unknown'),
        'association_score': round(row.get('score', 0), 2),
        'evidence_sources': [],
    }


def get_genetic_validation(get_associations_func, ensembl_id: str, top_n: int = 5) -> Dict[str, Any]:
    try:
        response = get_associations_func(targetId=ensembl_id, minScore=0.3, size=2 * top_n)
        data = response['data'] if response and 'data' in response else {}
        diseases = data.get('target', {}).get('associatedDiseases', {})
        matches = [_association(row) for row in diseases.get('rows', [])[:top_n]]
        mean = sum(m['association_score'] for m in matches) / len(matches) if matches else 0.0
        strength = 'Strong' if mean > 0.6 else 'Moderate' if mean > 0.3 else 'Weak'
        return {
            'overall_score': round(mean, 2),
            'evidence_strength': strength,
            'key_associations': matches,
        }
    except Exception as exc:
        return {
            'overall_score': 0.0,
            'evidence_strength': 'Unknown',
            'key_associations': [],
            'error': str(exc),
        }


def _family(symbol):
    for prefix in ('TGFB', 'ERBB', 'VEGF', 'FGF', 'PDGF'):
        if symbol.startswith(prefix):
            return prefix
    if symbol.endswith('R') and len(symbol) > 2:
        return symbol[:-1]
    return symbol[:4]


def analyze_selectivity(
    drug_targets: list, primary_target: str, drug_name: str = None
) -> Dict[str, Any]:
    names = sorted({t.upper().strip() for t in (drug_targets or [primary_target]) if t})
    count = len(names)
    families = {_family(t) for t in names}
    if count == 1:
        label, colour = 'Selective', '#5af78e'
        description = f'Selective {names[0]} targeting'
    elif len(families) == 1:
        label, colour = 'Pan-target', '#57c7ff'
        description = f'Pan-{families.pop()} (targets {count} isoforms: {", ".join(names)})'
    else:
        label, colour = 'Multi-specific', '#ff5f56'
        preview = ', '.join(names[:3]) + ('...' if count > 3 else '')
        description = f'Multi-specific ({count} targets: {preview})'
    return {
        'selectivity': label,
        'target_count': count,
        'target_list': names,
        'color_code': colour,
        'description': description,
    }
