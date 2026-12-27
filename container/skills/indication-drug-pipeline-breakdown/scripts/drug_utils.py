"""Prepare intervention names for register searches and report display."""

import re
from typing import Optional

from constants import COMBINATION_PATTERNS, DISPLAY_STRIP_TERMS, FORMULATION_TERMS, NON_DRUG_ITEMS

_INDICATION_BASED_NAMES = [
    'nasal allergy', 'allergy relief', 'cold relief', 'pain relief',
    'cough', 'cold', 'flu', 'sinus', 'headache', 'migraine',
    'antacid', 'laxative', 'sleep aid', 'anti-itch', 'first aid',
    'eye drops', 'ear drops', 'nasal spray',
]

_GENERIC_MANUFACTURERS = [
    'accord', 'viatris', 'mylan', 'teva', 'sandoz', 'hospira', 'fresenius',
    'aurobindo', 'apotex', 'dr. reddy', 'dr reddy', 'cipla', 'lupin', 'zydus',
    'hikma', 'amneal', 'alvogen', 'pfizer', 'novartis', 'ratiopharm',
    'stada', 'hexal', 'arrow', 'biogaran', 'zentiva', 'krka', 'actavis',
    'ranbaxy', 'watson', 'wockhardt', 'torrent', 'sun pharma', 'intas',
    'glenmark', 'macleods', 'mankind', 'ipca', 'jubilant', 'alkem',
]

_DESCRIPTIVE_PATTERNS = [
    r'\bif\s+(recurrence|relapse|failure|needed)',
    r'\bas\s+needed\b',
    r'\bwhen\s+',
    r'\bafter\s+\d+',
    r'\bprior\s+to\b',
    r'\bbefore\s+',
]

_NOISE_WORDS = ['users', 'patients', 'need', 'double', 'initial', 'dose',
               'previously', 'formerly', 'also known', 'aka']


def _strip_doses(name, display):
    if display:
        name = re.sub(r'\d+\.?\d*\s*%', '', name)
    units = r'mg|mcg|ug|µg|g|ml|l|iu|units?' + ('' if display else '|%')
    name = re.sub(rf'\d+\.?\d*\s*({units})\b', '', name, flags=re.I)
    name = re.sub(r'\d+\.?\d*\s*/\s*\d*\.?\d*\s*(mg|mcg|ml|l)\b', '', name, flags=re.I)
    terms = map(re.escape, DISPLAY_STRIP_TERMS) if display else FORMULATION_TERMS
    for term in terms:
        name = re.sub(rf'\b{term}\b', '', name, flags=re.I)
    return name


def normalize_drug_name(drug_name: str) -> str:
    name = _strip_doses((drug_name or '').lower().strip(), display=False)
    for pattern in (r'\([^)]*\)', r'\s+\d+$', r'\s+[a-z]$'):
        name = re.sub(pattern, '', name)
    return re.sub(r'[\s\-_/,]+', ' ', name).strip()


def _components(name):
    labelled = re.match(r'^([A-Za-z][\w-]*)\s*\((.+)\)$', name)
    if labelled:
        yield labelled[1]
        name = labelled[2].strip()
    parts = [name]
    for separator in COMBINATION_PATTERNS:
        parts = [
            item.strip() for part in parts
            for item in re.split(separator, part, flags=re.I) if item.strip()
        ]
    yield from parts


def clean_drug_name_for_display(drug_name: str) -> list:
    name = (drug_name or '').strip()
    key = name.lower()
    if not name or re.match(r'^(?:placebo\s+(?:for|of)\s+|\d+\.?\d*\s*%)', key):
        return []
    if any(key == item or key.startswith(item + ' ') or key.endswith(' ' + item) for item in NON_DRUG_ITEMS):
        return []

    added = re.match(r'addition\s+of\s+(\w+)', key)
    if added and ' if ' in key:
        return [added[1].capitalize()]
    if any(re.search(pattern, key) for pattern in _DESCRIPTIVE_PATTERNS):
        first = re.match(r'(?:addition\s+of\s+)?(\w+[-\w]*)', name)
        return [first[1]] if first and len(first[1]) > 2 and first[1].lower() not in NON_DRUG_ITEMS else []

    unique = {}
    for component in _components(name):
        label = _clean_single_drug_for_display(component)
        if label:
            unique.setdefault(label.lower(), label)
    return list(unique.values())


def _annotation(match):
    content = match[1].strip()
    if re.fullmatch('[A-Za-z]{2,5}', content) or any(word in content.lower() for word in _NOISE_WORDS):
        return ''
    return match[0]


def _clean_single_drug_for_display(drug_name: str) -> Optional[str]:
    name = (drug_name or '').strip()
    key = name.lower()
    if not name or key in NON_DRUG_ITEMS:
        return None
    if 'placebo' in key or key.startswith('control') or key.endswith('control'):
        if any(item in key for item in NON_DRUG_ITEMS):
            return None
    if key.startswith('injection,'):
        name = name.split(',')[1].strip()

    name = _strip_doses(name, display=True)
    name = re.sub(r'\(([^)]+)\)', _annotation, name)
    name = re.sub(r'\s*\([^)]*(?:viatris|mylan|teva|sandoz|accord)[^)]*\)', '', name, flags=re.I)
    name = re.sub(r'\s*\(\s*\)', '', name)
    name = re.sub(r'\s+combination\s*$', '', name, flags=re.I)

    # Only remove trial version letters from recognised drug stems and codes.
    version = re.match(r'^(.+?)\s+([A-Z]|I{1,3}|IV|V|VI{0,3})$', name)
    stem = r'(mab|nib|tide|zumab|tinib|ciclib|parin|statin|olol|pril|sartan|glitide|glutide|semide|lukast|\d{3,})$'
    if version and re.search(stem, version[1], re.I):
        name = version[1]
    name = re.sub(r'\s+-\s+\w+\s*$', '', name)
    name = re.sub(r'\s+', ' ', name).strip(' ,;:-')
    if len(name) < 2 or name.lower() in NON_DRUG_ITEMS or re.fullmatch(r'[\d\s.\-+%/]+', name):
        return None
    if name.isupper() and len(name) <= 10:
        return name
    if '-' in name:
        return '-'.join(part if part.isupper() else part.capitalize() for part in name.split('-'))
    return name[0].upper() + name[1:]


def clean_brand_name(brand_name: str, generic_name: str = '') -> Optional[str]:
    if not brand_name:
        return None
    brand = brand_name.strip()
    key = brand.lower()
    generic = (generic_name or '').lower()
    if re.fullmatch(r'[A-Za-z]{2,4}-[A-Za-z0-9]+-?[A-Za-z0-9]*', brand):
        return None
    if any(term in key for term in _INDICATION_BASED_NAMES):
        return None
    if generic and key.startswith(generic) and any(m in key for m in _GENERIC_MANUFACTURERS):
        return None
    former = re.search(r'\((previously|formerly)', brand, re.I)
    if former:
        return clean_brand_name(brand[:former.start()].strip(), generic_name)
    if generic and key.replace(' ', '') == generic.replace(' ', ''):
        return None
    words = key.split()
    if len(words) > 1 and words[-1] in _GENERIC_MANUFACTURERS and generic.startswith(' '.join(words[:-1])):
        return None
    base, separator, _ = brand.partition(' (')
    if len(brand) > 30 and separator and len(base.strip()) >= 3:
        return clean_brand_name(base.strip(), generic_name)
    return brand
