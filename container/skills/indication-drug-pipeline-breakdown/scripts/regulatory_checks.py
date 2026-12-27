"""Match trial indications against FDA labels and EMA medicine records."""

import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))
from _shared.ema_identity import matches_ema_substance


def _fetch_fda_label_direct(drug_name: str, limit: int = 3) -> list:
    try:
        fields = ('brand_name', 'generic_name')
        search = ' OR '.join(f'openfda.{field}:"{drug_name}"' for field in fields)
        query = urllib.parse.urlencode(dict(search=search, limit=limit))
        request = urllib.request.Request(
            f'https://api.fda.gov/drug/label.json?{query}', headers={'User-Agent': 'Python/urllib'},
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode('utf-8')).get('results', [])
    except Exception:
        return []


def check_fda_approval_for_indication(normalized_name: str, indication_synonyms: list) -> dict:
    result = dict(name=normalized_name, approved=False, indication_match=None)
    try:
        for label in _fetch_fda_label_direct(normalized_name, limit=3):
            usage = label.get('indications_and_usage', [])
            text = (' '.join(usage) if isinstance(usage, list) else str(usage)).lower()
            for term in indication_synonyms:
                if text and re.search(rf'\b{re.escape(term.lower())}\b', text):
                    return dict(result, approved=True, indication_match=term)
    except Exception:
        return result
    return result


def _ema_records(name, tools):
    search = (tools or {}).get('ema_search')
    if not search:
        raise RuntimeError('EMA unavailable')
    page = search(method='search_medicines', active_substance=name, status='Authorised', limit=10000)
    rows = page.get('results') if isinstance(page, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError('EMA lookup failed')
    for row in rows:
        if (row.get('medicine_status') == 'Authorised' and row.get('category', 'Human') == 'Human'
                and matches_ema_substance(row, name)):
            yield row
    # A partial page can prove a match, but cannot rule one out.
    if page.get('total_count', 0) > len(rows):
        raise RuntimeError('EMA results truncated')


def check_ema_approval_for_indication(normalized_name: str, indication_synonyms: list, mcp_funcs=None) -> dict:
    result = dict(name=normalized_name, approved=None, indication_match=None)
    try:
        for row in _ema_records(normalized_name, mcp_funcs):
            if indication_synonyms is None:
                return dict(result, approved=True)
            usage = row.get('therapeutic_indication') or ''
            for term in indication_synonyms:
                if term and re.search(rf'\b{re.escape(term)}\b', usage, re.I):
                    return dict(result, approved=True, indication_match=term)
    except Exception as exc:
        return dict(result, error=str(exc))
    return dict(result, approved=False)
