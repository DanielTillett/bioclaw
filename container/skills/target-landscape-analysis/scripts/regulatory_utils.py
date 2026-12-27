"""Assemble FDA and EMA status records and market totals."""

import sys
from pathlib import Path
from typing import Any, Dict, List

from brand_name_utils import get_brand_or_generic

sys.path.append(str(Path(__file__).resolve().parents[2]))
from _shared.ema_identity import matches_ema_substance


def get_fda_approval_status(fda_lookup_func, drug_name: str) -> Dict[str, Any]:
    missing = {
        'approved': False,
        'approval_date': None,
        'indications': [],
        'warnings': [],
        'source': 'FDA',
    }
    try:
        name = get_brand_or_generic(fda_lookup_func, drug_name)
        response = fda_lookup_func(
            method='lookup_drug', search_term=name, search_type='general', limit=5
        )
        if not response:
            return dict(missing, error='No response from FDA')
        data = response.get('data') or {}
        if 'results' not in data:
            return dict(missing, error='Not found in FDA database')
        if not data['results'] or not data['results'][0]:
            return missing
        record = data['results'][0]
        fields = record.get('openfda', {})
        date = next(
            (
                s.get('submission_status_date')
                for s in record.get('submissions', [])
                if s.get('submission_type') == 'ORIG'
            ),
            None,
        )
        names = fields.get('manufacturer_name')
        manufacturer = names[0] if names else record.get('sponsor_name')
        application = record.get('application_number')
        if not fields.get('brand_name') and not (manufacturer and application):
            try:
                label = fda_lookup_func(
                    method='lookup_drug', search_term=name, search_type='label', limit=1
                )
                rows = (label or {}).get('data', {}).get('results')
                if rows:
                    label_fields = rows[0].get('openfda', {})
                    if not manufacturer and label_fields.get('manufacturer_name'):
                        manufacturer = label_fields['manufacturer_name'][0]
                    if not application and rows[0].get('application_number'):
                        application = rows[0]['application_number']
            except Exception:
                pass
        return {
            'approved': True,
            'approval_date': date,
            'brand_names': fields.get('brand_name', []),
            'generic_names': fields.get('generic_name', []),
            'application_number': application,
            'manufacturer': manufacturer or 'Unknown',
            'source': 'FDA',
        }
    except Exception as exc:
        return dict(missing, error=str(exc))


def get_ema_approval_status(ema_search_func, drug_name: str) -> Dict[str, Any]:
    missing = {
        'approved': False,
        'approval_date': None,
        'therapeutic_area': None,
        'company': None,
        'source': 'EMA',
    }
    try:
        response = ema_search_func(active_substance=drug_name, status='Authorised', limit=10000)
        rows = response.get('results') if isinstance(response, dict) else None
        if not isinstance(rows, list):
            raise RuntimeError('EMA lookup unavailable')
        for row in rows:
            if row.get('medicine_status') != 'Authorised' or row.get('category', 'Human') != 'Human':
                continue
            if matches_ema_substance(row, drug_name):
                return {
                    'approved': True,
                    'approval_date': row.get('marketing_authorisation_date'),
                    'status': row['medicine_status'],
                    'therapeutic_area': row.get('therapeutic_area_mesh', 'Not specified'),
                    'company': row.get('marketing_authorisation_developer_applicant_holder', 'Unknown'),
                    'active_substance': row.get('active_substance', drug_name),
                    'product_name': row.get('name_of_medicine', drug_name),
                    'source': 'EMA',
                }
        return missing
    except Exception as exc:
        return dict(missing, approved=None, error=str(exc))


def get_regulatory_status_batch(
    fda_lookup_func,
    ema_search_func,
    drugs: List[Dict],
    max_drugs: int = 1000,
    include_fda: bool = True,
    include_ema: bool = True,
) -> Dict[str, Any]:
    rows = []
    summary = {
        'total_drugs_checked': 0,
        'fda_approved': 0,
        'ema_approved': 0,
        'both_markets': 0,
        'ema_unavailable': 0,
        'us_only': 0,
        'eu_only': 0,
    }
    for drug in drugs[:max_drugs]:
        name = drug.get('drug_name')
        if not name:
            continue
        fda = get_fda_approval_status(fda_lookup_func, name) if include_fda else {'approved': None}
        ema = get_ema_approval_status(ema_search_func, name) if include_ema else {'approved': None}
        rows.append(
            {
                'drug_name': name,
                'drugbank_id': drug.get('drugbank_id'),
                'fda_status': fda,
                'ema_status': ema,
            }
        )
        us, eu = bool(fda['approved']), ema['approved']
        summary['total_drugs_checked'] += 1
        summary['fda_approved'] += us
        summary['ema_approved'] += bool(eu)
        summary['both_markets'] += us and bool(eu)
        summary['ema_unavailable'] += eu is None
        summary['us_only'] += us and eu is False
        summary['eu_only'] += bool(eu) and not us
    return {'regulatory_data': rows, 'summary': summary}
