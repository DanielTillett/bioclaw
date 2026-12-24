"""Regulatory approval checking utilities for FDA and EMA."""
import sys
from pathlib import Path
import re
import json
import urllib.request
import urllib.parse
import urllib.error
from typing import Dict, Any

sys.path.append(str(Path(__file__).resolve().parents[2]))
from _shared.ema_identity import matches_ema_substance

# All MCP functions are now accessed via mcp_funcs parameter
# No direct imports from mcp.servers.* allowed


def _fetch_fda_label_direct(drug_name: str, limit: int = 3) -> list:
    """
    Fetch FDA label data directly using urllib (no external dependencies).

    Returns list of label results with indications_and_usage field.
    """
    try:
        base_url = "https://api.fda.gov/drug/label.json"
        search_query = f'openfda.brand_name:"{drug_name}" OR openfda.generic_name:"{drug_name}"'

        params = urllib.parse.urlencode({
            'search': search_query,
            'limit': limit
        })

        url = f"{base_url}?{params}"

        req = urllib.request.Request(url, headers={'User-Agent': 'Python/urllib'})
        with urllib.request.urlopen(req, timeout=15) as response:
            data = json.loads(response.read().decode('utf-8'))
            return data.get('results', [])
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError):
        return []
    except Exception:
        return []


def check_fda_approval_for_indication(normalized_name: str, indication_synonyms: list) -> dict:
    """
    Check if a drug is FDA approved for a SPECIFIC indication.

    Uses direct FDA API with urllib to get indications_and_usage,
    then performs client-side matching (same pattern as EMA check).

    Args:
        normalized_name: Drug name to check
        indication_synonyms: List of indication terms to match (e.g., ['als', 'amyotrophic lateral sclerosis'])

    Returns:
        dict with drug name, approved status, and matched indication (if any)
    """
    try:
        # Use just the normalized name directly - FDA API handles variations
        # Skip PubChem synonym expansion to avoid slow MCP calls
        results = _fetch_fda_label_direct(normalized_name, limit=3)

        if not results:
            return {'name': normalized_name, 'approved': False, 'indication_match': None}

        # Check each label's indications for our indication (client-side matching)
        for result in results:
            indications = result.get('indications_and_usage', [])
            if isinstance(indications, list):
                indications_text = ' '.join(indications).lower()
            else:
                indications_text = str(indications).lower()

            if not indications_text:
                continue

            # Check if any synonym appears in the indications text
            for synonym in indication_synonyms:
                # Use word boundary matching to avoid partial matches
                pattern = r'\b' + re.escape(synonym.lower()) + r'\b'
                if re.search(pattern, indications_text):
                    return {
                        'name': normalized_name,
                        'approved': True,
                        'indication_match': synonym
                    }

        return {'name': normalized_name, 'approved': False, 'indication_match': None}

    except Exception:
        return {'name': normalized_name, 'approved': False, 'indication_match': None}


def check_fda_approval(normalized_name: str, mcp_funcs: Dict[str, Any] = None) -> dict:
    """
    Check FDA approval for a drug name (any indication). Used for parallel processing.
    DEPRECATED: Use check_fda_approval_for_indication for indication-specific checks.

    Returns:
        dict with drug name and approval status
    """
    if not mcp_funcs:
        return {'name': normalized_name, 'approved': False}

    try:
        fda_lookup = mcp_funcs.get('fda_lookup')
        if not fda_lookup:
            return {'name': normalized_name, 'approved': False}

        # Strategy 1: Search by generic name
        fda_result = fda_lookup(search_term=normalized_name, search_type='general', count='openfda.generic_name.exact', limit=1)
        data = fda_result.get('data', {})
        if data.get('results') and len(data.get('results', [])) > 0:
            return {'name': normalized_name, 'approved': True}

        # Strategy 2: Search by brand name
        fda_result = fda_lookup(search_term=normalized_name, search_type='general', count='openfda.brand_name.exact', limit=1)
        data = fda_result.get('data', {})
        if data.get('results') and len(data.get('results', [])) > 0:
            return {'name': normalized_name, 'approved': True}

        # Strategy 3: General label search (using count pattern to avoid token overflow)
        fda_result = fda_lookup(
            search_term=normalized_name,
            search_type='label',
            count='openfda.brand_name.exact',
            limit=1
        )
        data = fda_result.get('data', {})
        if data.get('results') and len(data.get('results', [])) > 0:
            return {'name': normalized_name, 'approved': True}

        return {'name': normalized_name, 'approved': False}
    except Exception:
        return {'name': normalized_name, 'approved': False}


def check_ema_approval(normalized_name: str, mcp_funcs: Dict[str, Any] = None) -> dict:
    return check_ema_approval_for_indication(normalized_name, None, mcp_funcs)


def check_ema_approval_for_indication(normalized_name: str, indication_synonyms: list, mcp_funcs: Dict[str, Any] = None) -> dict:
    """Return None for unavailable evidence, distinct from a completed negative search."""
    outcome = {'name': normalized_name, 'approved': None, 'indication_match': None}
    try:
        search = (mcp_funcs or {}).get('ema_search')
        if not search:
            raise RuntimeError('EMA unavailable')
        response = search(method='search_medicines', active_substance=normalized_name,
                          status='Authorised', limit=10000)
        if not isinstance(response, dict) or not isinstance(response.get('results'), list):
            raise RuntimeError('EMA lookup failed')
        for medicine in response['results']:
            if medicine.get('medicine_status') != 'Authorised' or medicine.get('category', 'Human') != 'Human':
                continue
            if not matches_ema_substance(medicine, normalized_name):
                continue
            if indication_synonyms is None:
                return dict(outcome, approved=True)
            text = medicine.get('therapeutic_indication') or ''
            for term in indication_synonyms:
                if term and re.search(r'\b' + re.escape(term) + r'\b', text, re.I):
                    return dict(outcome, approved=True, indication_match=term)
        if response.get('total_count', 0) > len(response['results']):
            raise RuntimeError('EMA results truncated')
        return dict(outcome, approved=False)
    except Exception as exc:
        return dict(outcome, error=str(exc))
