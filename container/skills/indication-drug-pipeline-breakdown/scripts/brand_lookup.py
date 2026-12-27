"""Identify generic names, brands and indication matches across medicine registers."""

import re
import sys
from pathlib import Path
from typing import Optional

sys.path.append(str(Path(__file__).resolve().parents[2]))
from _shared.ema_identity import matches_ema_substance

_pubchem_cache = {}

_SKIP_PATTERNS = (
    # Chemical nomenclature
    'acid', 'amine', 'amide', 'sulfo', 'sulfon', 'indole', 'pyrrol', 'piper',
    'methyl', 'ethyl', 'propyl', 'butyl', 'phenyl', 'benzyl', 'dimethyl',
    'hydroxy', 'chloro', 'fluoro', 'bromo', 'iodo', 'amino', 'nitro', 'oxo',
    # Salt forms
    'hydrochloride', 'malate', 'succinate', 'tartrate', 'citrate', 'fumarate',
    'sulfate', 'phosphate', 'sodium', 'potassium', 'calcium', 'magnesium',
    # Database identifiers
    'chembl', 'chebi', 'pubchem', 'drugbank', 'kegg', 'unii', 'ncgc', 'brd-',
    'dtxsid', 'dtxcid', 'schembl', 'zinc', 'hmdb', 'cas-', 'einecs', 'refchem',
    # Latin/INN forms
    '[inn]', '[usan]', '[ban]', '[mi]', '[vandf]', '[who-dd]', '[orange book]',
    'latin]', 'french]', 'spanish]', 'german]', 'czech]',
    # IUPAC patterns
    'inchi=', 'inchi/', 'smiles',
    # Other non-brand indicators
    'oral pill', 'oral tablet', 'injection', 'solution', 'capsule',
    'reference standard', 'certified', 'pharmacopoeia', 'pharmaceutical',
)

_SALT_PATTERNS = (
    'hydrochloride', 'hcl', 'malate', 'hydrobromide', 'sulfate', 'sulphate',
    'succinate', 'tartrate', 'citrate', 'phosphate', 'maleate', 'tosylate',
    'mesylate', 'besylate', 'fumarate', 'lactate', 'gluconate', 'pamoate',
    'acetate', 'propionate', 'butyrate', 'valerate', 'benzoate', 'salicylate',
    'stearate', 'palmitate', 'oleate', 'laurate', 'myristate',
    # Ionic forms
    'sodium', 'potassium', 'calcium', 'magnesium', 'zinc', 'aluminum',
    'chloride', 'bromide', 'iodide', 'nitrate', 'oxide', 'hydroxide',
)

_DOSAGE_FORM_SUFFIXES = (
    'sublingual', 'buccal', 'transdermal', 'intranasal', 'nasal',
    'extended-release', 'extended release', 'controlled release', 'cr', 'er', 'xr', 'xl', 'sr',
    'sustained release', 'delayed release', 'immediate release', 'ir',
    'injection', 'injectable', 'solution', 'suspension', 'emulsion',
    'tablet', 'tablets', 'capsule', 'capsules', 'oral', 'topical', 'ophthalmic', 'otic',
    'cream', 'ointment', 'gel', 'lotion', 'spray', 'patch', 'patches',
    'suppository', 'enema', 'inhalation', 'nebulizer', 'inhaler',
    'iv', 'im', 'sc', 'subcutaneous', 'intramuscular', 'intravenous',
)

_FORMULATION_SUFFIXES = [
    'subcutaneous injection', 'subcutaneous', 'intramuscular injection',
    'intramuscular', 'intravenous injection', 'intravenous', 'injection',
    'injectable product', 'injectable', 'oral solution', 'oral tablet',
    'oral capsule', 'oral', 'topical', 'ophthalmic', 'nasal', 'transdermal'
]

_SALT_SUFFIXES = [
    'hydrochloride', 'sodium', 'calcium', 'potassium', 'sulfate',
    'acetate', 'maleate', 'tartrate', 'citrate', 'phosphate',
    'carbonate', 'mesylate', 'besylate', 'dihydrochloride', 'fumarate'
]

_INN_SUFFIXES = [
    ' alfa', ' beta', ' gamma', ' delta', ' epsilon', ' zeta', ' eta', ' theta',
    ' pegol', ' vedotin', ' emtansine', ' mertansine', ' ozogamicin',
    ' sudotox', ' tansine',
]

_CAS = re.compile(r'^\d+-\d+-\d+$')
_DESCRIPTION_LABELS = (
    r'brand names?', r'tradenames?', r'marketed (?:under the (?:trade)?name|as)',
    r'sold (?:under the (?:trade)?name|as)', r'commercially available as',
)
_NOISE = {'the', 'a', 'an', 'by', 'in', 'for', 'with', 'and', 'or', 'to', 'is', 'as'}


def _pubchem(query, tools):
    search = (tools or {}).get('pubchem_search')
    synonyms = (tools or {}).get('pubchem_synonyms')
    if not (search and synonyms):
        return []
    try:
        hit = search(query=query, max_records=1)
        table = hit['details']['PropertyTable']['Properties']
        cid = table[0]['CID']
        if cid:
            info = synonyms(cid=cid)['InformationList']['Information']
            return info[0].get('Synonym') or []
    except Exception:
        return []
    return []


def get_drug_synonyms(drug_name: str, mcp_funcs=None) -> list:
    names = [drug_name]
    if not isinstance(drug_name, str):
        return names
    seen = {drug_name.lower()}
    for alias in _pubchem(drug_name, mcp_funcs)[:10]:
        if not isinstance(alias, str):
            break
        if not _CAS.match(alias) and alias.lower().strip() not in seen:
            names.append(alias)
            seen.add(alias.lower())
    return names


def extract_brand_name_from_description(description: str) -> Optional[str]:
    for label in _DESCRIPTION_LABELS:
        match = re.search(label + r'\s+(\w+)', description or '', re.I)
        if match and len(match[1]) > 2 and match[1].lower() not in _NOISE:
            return match[1]
    return None


def get_brand_name_from_pubchem(generic_name: str, mcp_funcs=None) -> Optional[str]:
    if not generic_name or not generic_name.strip():
        return None
    stem = generic_name.lower().split()[0]
    for alias in _pubchem(generic_name, mcp_funcs):
        if not isinstance(alias, str) or not 3 <= len(alias) <= 20:
            continue
        key = alias.lower()
        if stem in key or any(part in key for part in _SKIP_PATTERNS):
            continue
        digits = sum(c.isdigit() for c in alias)
        if digits > len(alias) * 0.3:
            continue
        if digits and alias.count('-') >= 2 and all(c.isdigit() or c == '-' for c in alias):
            continue
        candidate = alias.partition('(')[0].strip() if '(' in alias else alias
        if len(candidate) >= 3:
            return candidate
    return None


def _fda_data(response):
    if not response or not response.get('success'):
        return {}
    data = response.get('data', {})
    return data.get('data', data)


def _labels(lookup, name, limit):
    # Count distinct brands to avoid loading entire labels into the client.
    response = lookup(search_term=name, search_type='general', count='openfda.brand_name.exact', limit=limit)
    return _fda_data(response).get('results', [])


def _strip_forms(term):
    for form in _DOSAGE_FORM_SUFFIXES:
        suffix = ' ' + form.upper()
        upper = term.upper()
        if upper.endswith(suffix):
            term = term[:-len(suffix)].strip()
        else:
            position = upper.find(suffix + ' ')
            if position >= 0:
                term = (term[:position] + term[position + len(suffix) + 1:]).strip()
    return term


def get_brand_name_from_fda(generic_name: str, mcp_funcs=None) -> Optional[str]:
    lookup = (mcp_funcs or {}).get('fda_lookup')
    if not generic_name or not lookup:
        return None
    try:
        rows = _labels(lookup, generic_name, 10)
        excluded = (*_SALT_PATTERNS, ' in ', ' with ', ' and ', generic_name.lower().split()[0])
        for row in rows:
            label = row.get('term')
            if not label:
                continue
            key = label.lower()
            if any(part in key for part in excluded):
                continue
            brand = _strip_forms(label)
            if len(brand) > 1:
                return brand
    except Exception:
        return None
    return None


def _authorised(row):
    return (row.get('medicine_status') or '').lower() == 'authorised' and row.get('category', 'Human') == 'Human'


def _ema_substances(search, name):
    page = search(method='search_medicines', active_substance=name, status='Authorised', limit=10000)
    for row in page.get('results', []):
        if _authorised(row) and matches_ema_substance(row, name):
            yield row


def verify_fda_approval(drug_name: str, mcp_funcs=None) -> bool:
    """Keep US and European evidence separate in the report."""
    lookup = (mcp_funcs or {}).get('fda_lookup')
    if not drug_name or not lookup:
        return False
    try:
        if len(_labels(lookup, drug_name, 1)):
            return True
    except Exception:
        return False

    names = get_drug_synonyms(drug_name, mcp_funcs)[:3]
    for name in names:
        try:
            data = _fda_data(lookup(method='search_purple_book', search_term=name, limit=5))
            if any((r.get('licensureStatus') or '').lower() == 'licensed' for r in data.get('results', [])):
                return True
            if data.get('totalCount', 0) > 0:
                return True
        except Exception:
            continue

    return False


def get_brand_name_from_ema(generic_name: str, mcp_funcs=None) -> Optional[str]:
    search = (mcp_funcs or {}).get('ema_search')
    if not generic_name or not search:
        return None
    try:
        for alias in get_drug_synonyms(generic_name, mcp_funcs)[:5]:
            for row in _ema_substances(search, alias):
                brand = row.get('name_of_medicine')
                if brand and brand.lower() != generic_name.lower():
                    return brand
    except Exception:
        return None
    return None


def get_brand_name_from_drugbank(drugbank_id: str, country: str = 'US', mcp_funcs=None) -> Optional[str]:
    products = (mcp_funcs or {}).get('drugbank_get_products')
    if not drugbank_id or not products:
        return None
    try:
        rows = products(drugbank_id=drugbank_id, country=country).get('products', [])
        return next((row['name'] for row in rows if row.get('name')), None)
    except Exception:
        return None


def _search_terms(terms):
    return (term for term in terms[:3] if len(term) >= 4)


def _mentions(text, terms):
    lower = text.lower()
    return any(re.search(rf'\b{re.escape(term.lower())}\b', lower) for term in terms)


def get_all_fda_approved_for_indication(indication_synonyms: list, mcp_funcs=None) -> dict:
    search = (mcp_funcs or {}).get('drugbank_search_indication')
    if not search:
        return {}
    by_name = {}
    try:
        for term in _search_terms(indication_synonyms):
            page = search(query=term, limit=30) or {}
            for row in page.get('results', []):
                name = row.get('name')
                if 'approved' not in row.get('groups', []) or not name or name.lower() in by_name:
                    continue
                description = row.get('description') or ''
                if 'vaccine' in name.lower() or 'vaccine' in description.lower()[:100]:
                    continue
                if not _mentions(description, indication_synonyms) or not verify_fda_approval(name, mcp_funcs):
                    continue
                brand = (
                    get_brand_name_from_drugbank(row.get('drugbank_id'), mcp_funcs=mcp_funcs)
                    or extract_brand_name_from_description(description)
                    or get_brand_name_from_fda(name, mcp_funcs)
                )
                by_name[name.lower()] = (name, brand)
    except Exception:
        # Preserve verified entries if a later DrugBank query fails.
        pass
    return dict(by_name.values())


def get_all_ema_approved_for_indication(indication_synonyms: list, mcp_funcs=None) -> dict:
    search = (mcp_funcs or {}).get('ema_search')
    if not search:
        raise RuntimeError('EMA unavailable')
    by_name = {}
    for term in _search_terms(indication_synonyms):
        page = search(method='search_medicines', therapeutic_area=term, status='Authorised', limit=10000)
        if not isinstance(page, dict) or not isinstance(page.get('results'), list):
            raise RuntimeError('EMA search failed')
        for row in page['results']:
            if not _authorised(row):
                continue
            name = row.get('active_substance') or row.get('international_non_proprietary_name_common_name')
            if name and _mentions(row.get('therapeutic_indication') or '', indication_synonyms):
                by_name.setdefault(name.lower(), (name, row.get('name_of_medicine', '')))
    return dict(by_name.values())


def get_drug_base_name(drug_name: str) -> str:
    name = re.sub(r'\s*\([^)]*\)\s*$', '', drug_name.lower().strip()).strip()
    for group in (_FORMULATION_SUFFIXES, _SALT_SUFFIXES, _INN_SUFFIXES):
        for suffix in group:
            ending = ' ' + suffix.strip()
            if name.endswith(ending):
                name = name[:-len(ending)].strip()
                break
    return name


def _preferred_name(query, original, tools):
    aliases = _pubchem(query, tools)
    if not aliases:
        return None
    try:
        preferred = next((s for s in aliases[:5] if not _CAS.match(s)), aliases[0]).title()
        key, term, source = preferred.lower(), query.lower(), original.lower()
        if (key in source or source in key or key in term or term in key
                or key.split()[0] == term.split()[0]
                or any(word in key for word in source.split() if len(word) > 4)):
            return preferred
    except (TypeError, AttributeError, IndexError):
        return None
    return None


def get_generic_name(drug_name: str, mcp_funcs=None) -> str:
    key = drug_name.lower().strip()
    if key not in _pubchem_cache:
        name = drug_name
        for pattern in (
            r'\s*\([^)]*\)\s*$',
            r'\s+\d+(\.\d+)?\s*(mg|mg/ml|ml|mcg|g|iu|units?|bid|tid|qd)\b.*$',
            r'\s+(Oral\s+)?(Solution|Tablet|Capsule|Injection|Suspension)s?\s*$',
            r'\s+(Extended|Immediate|Delayed)\s+Release\s*$',
        ):
            name = re.sub(pattern, '', name, flags=re.I).strip()
        result = None
        if len(name) >= 3 and mcp_funcs:
            result = _preferred_name(name, name, mcp_funcs)
            if not result:
                salt = r'\s+(Hydrochloride|Sodium|Calcium|Potassium|Sulfate|Acetate|Maleate|Fumarate|Tartrate|Citrate|Phosphate|Carbonate)\s*$'
                base = re.sub(salt, '', name, flags=re.I).strip()
                if base != name and len(base) >= 3:
                    result = _preferred_name(base, name, mcp_funcs)
        _pubchem_cache[key] = result or name
    return _pubchem_cache[key]
