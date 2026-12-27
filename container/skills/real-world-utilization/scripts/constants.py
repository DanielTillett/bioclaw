"""Constants for real-world utilization analysis.

Contains specialty mappings, state codes, and drug name normalization data.
"""
from typing import Optional

# =============================================================================
# US State Codes and Names
# =============================================================================

US_STATES = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "DC": "District of Columbia",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
}

# States with Medicaid formulary data available
MEDICAID_FORMULARY_STATES = ["CA", "NY", "TX", "OH", "IL"]

# Top states by population (for prioritized queries)
TOP_STATES_BY_POPULATION = [
    "CA", "TX", "FL", "NY", "PA", "IL", "OH", "GA", "NC", "MI",
    "NJ", "VA", "WA", "AZ", "MA", "TN", "IN", "MO", "MD", "WI"
]


# =============================================================================
# Prescriber Specialty Mappings
# =============================================================================

# Normalize specialty names from Medicare data
SPECIALTY_NORMALIZATION = {
    # Family Practice variations
    "Family Practice": "Family Practice",
    "Family Medicine": "Family Practice",
    "General Practice": "Family Practice",

    # Internal Medicine variations
    "Internal Medicine": "Internal Medicine",
    "General Internal Medicine": "Internal Medicine",

    # Endocrinology
    "Endocrinology": "Endocrinology",
    "Endocrinology, Diabetes & Metabolism": "Endocrinology",
    "Diabetes & Metabolism": "Endocrinology",

    # Nurse Practitioners
    "Nurse Practitioner": "Nurse Practitioner",
    "Certified Nurse Practitioner": "Nurse Practitioner",
    "Family Nurse Practitioner": "Nurse Practitioner",
    "Adult Nurse Practitioner": "Nurse Practitioner",

    # Physician Assistants
    "Physician Assistant": "Physician Assistant",
    "PA": "Physician Assistant",

    # Obesity Medicine
    "Obesity Medicine": "Obesity Medicine",
    "Bariatric Medicine": "Obesity Medicine",

    # Cardiology
    "Cardiology": "Cardiology",
    "Cardiovascular Disease": "Cardiology",

    # Gastroenterology
    "Gastroenterology": "Gastroenterology",
    "GI": "Gastroenterology",

    # Other common specialties
    "Geriatric Medicine": "Geriatric Medicine",
    "Pediatrics": "Pediatrics",
    "Psychiatry": "Psychiatry",
    "Nephrology": "Nephrology",
    "Rheumatology": "Rheumatology",
    "Pulmonology": "Pulmonology",
    "Pulmonary Disease": "Pulmonology",
}

# Specialties most relevant for obesity/diabetes drugs
RELEVANT_SPECIALTIES = [
    "Family Practice",
    "Internal Medicine",
    "Endocrinology",
    "Nurse Practitioner",
    "Physician Assistant",
    "Obesity Medicine",
    "Cardiology",
    "Gastroenterology",
    "Geriatric Medicine",
]


# =============================================================================
# Drug Name Mappings
# =============================================================================

# Brand to generic mappings for common drugs
BRAND_TO_GENERIC = {
    # GLP-1 agonists
    "ozempic": "semaglutide",
    "wegovy": "semaglutide",
    "rybelsus": "semaglutide",
    "mounjaro": "tirzepatide",
    "zepbound": "tirzepatide",
    "victoza": "liraglutide",
    "saxenda": "liraglutide",
    "trulicity": "dulaglutide",
    "byetta": "exenatide",
    "bydureon": "exenatide",

    # Other common drugs
    "metformin": "metformin",
    "glucophage": "metformin",
    "januvia": "sitagliptin",
    "jardiance": "empagliflozin",
    "farxiga": "dapagliflozin",
    "invokana": "canagliflozin",
}

# Generic to brand mappings (primary brand)
GENERIC_TO_BRAND = {
    "semaglutide": ["Ozempic", "Wegovy", "Rybelsus"],
    "tirzepatide": ["Mounjaro", "Zepbound"],
    "liraglutide": ["Victoza", "Saxenda"],
    "dulaglutide": ["Trulicity"],
    "exenatide": ["Byetta", "Bydureon"],
    "metformin": ["Glucophage"],
    "sitagliptin": ["Januvia"],
    "empagliflozin": ["Jardiance"],
    "dapagliflozin": ["Farxiga"],
    "canagliflozin": ["Invokana"],
}


# =============================================================================
# Competitive Sets for Switching Analysis
# =============================================================================

COMPETITIVE_SETS = {
    "glp1_agonists": {
        "name": "GLP-1 Receptor Agonists",
        "therapeutic_class": "Incretin Mimetics",
        "indications": ["Type 2 Diabetes", "Obesity", "Weight Management"],
        "drugs": [
            # Brand name is key for Medicare spending API
            {"brand": "Ozempic", "generic": "semaglutide", "form": "injectable", "frequency": "weekly"},
            {"brand": "Wegovy", "generic": "semaglutide", "form": "injectable", "frequency": "weekly", "indication": "obesity"},
            {"brand": "Rybelsus", "generic": "semaglutide", "form": "oral", "frequency": "daily"},
            {"brand": "Mounjaro", "generic": "tirzepatide", "form": "injectable", "frequency": "weekly"},
            {"brand": "Zepbound", "generic": "tirzepatide", "form": "injectable", "frequency": "weekly", "indication": "obesity"},
            {"brand": "Trulicity", "generic": "dulaglutide", "form": "injectable", "frequency": "weekly"},
            {"brand": "Victoza", "generic": "liraglutide", "form": "injectable", "frequency": "daily"},
            {"brand": "Saxenda", "generic": "liraglutide", "form": "injectable", "frequency": "daily", "indication": "obesity"},
            {"brand": "Byetta", "generic": "exenatide", "form": "injectable", "frequency": "twice daily"},
            {"brand": "Bydureon", "generic": "exenatide", "form": "injectable", "frequency": "weekly"},
        ],
        "market_entry_years": {
            "Byetta": 2005,
            "Victoza": 2010,
            "Bydureon": 2012,
            "Trulicity": 2014,
            "Saxenda": 2014,
            "Ozempic": 2017,
            "Rybelsus": 2019,
            "Wegovy": 2021,
            "Mounjaro": 2022,
            "Zepbound": 2023,
        },
    },
    "sglt2_inhibitors": {
        "name": "SGLT2 Inhibitors",
        "therapeutic_class": "Sodium-Glucose Co-Transporter 2 Inhibitors",
        "indications": ["Type 2 Diabetes", "Heart Failure", "Chronic Kidney Disease"],
        "drugs": [
            {"brand": "Jardiance", "generic": "empagliflozin", "form": "oral", "frequency": "daily"},
            {"brand": "Farxiga", "generic": "dapagliflozin", "form": "oral", "frequency": "daily"},
            {"brand": "Invokana", "generic": "canagliflozin", "form": "oral", "frequency": "daily"},
            {"brand": "Steglatro", "generic": "ertugliflozin", "form": "oral", "frequency": "daily"},
        ],
        "market_entry_years": {
            "Invokana": 2013,
            "Farxiga": 2014,
            "Jardiance": 2014,
            "Steglatro": 2017,
        },
    },
    "dpp4_inhibitors": {
        "name": "DPP-4 Inhibitors",
        "therapeutic_class": "Dipeptidyl Peptidase-4 Inhibitors",
        "indications": ["Type 2 Diabetes"],
        "drugs": [
            {"brand": "Januvia", "generic": "sitagliptin", "form": "oral", "frequency": "daily"},
            {"brand": "Tradjenta", "generic": "linagliptin", "form": "oral", "frequency": "daily"},
            {"brand": "Onglyza", "generic": "saxagliptin", "form": "oral", "frequency": "daily"},
            {"brand": "Nesina", "generic": "alogliptin", "form": "oral", "frequency": "daily"},
        ],
        "market_entry_years": {
            "Januvia": 2006,
            "Onglyza": 2009,
            "Tradjenta": 2011,
            "Nesina": 2013,
        },
    },
    "obesity_drugs": {
        "name": "Anti-Obesity Medications",
        "therapeutic_class": "Weight Management Agents",
        "indications": ["Obesity", "Weight Management"],
        "drugs": [
            {"brand": "Wegovy", "generic": "semaglutide", "form": "injectable", "frequency": "weekly"},
            {"brand": "Zepbound", "generic": "tirzepatide", "form": "injectable", "frequency": "weekly"},
            {"brand": "Saxenda", "generic": "liraglutide", "form": "injectable", "frequency": "daily"},
            {"brand": "Qsymia", "generic": "phentermine/topiramate", "form": "oral", "frequency": "daily"},
            {"brand": "Contrave", "generic": "naltrexone/bupropion", "form": "oral", "frequency": "twice daily"},
            {"brand": "Xenical", "generic": "orlistat", "form": "oral", "frequency": "with meals"},
        ],
        "market_entry_years": {
            "Xenical": 1999,
            "Qsymia": 2012,
            "Contrave": 2014,
            "Saxenda": 2014,
            "Wegovy": 2021,
            "Zepbound": 2023,
        },
    },
}

# Each brand maps directly. Shared generics use their first competitive set.
DRUG_TO_COMPETITIVE_SET = {}
for set_id, group in COMPETITIVE_SETS.items():
    for drug in group["drugs"]:
        DRUG_TO_COMPETITIVE_SET[drug["brand"].lower()] = set_id
        DRUG_TO_COMPETITIVE_SET.setdefault(drug["generic"].lower(), set_id)


def get_competitive_set(drug_name: str) -> Optional[dict]:
    name = drug_name.strip().lower()
    key = DRUG_TO_COMPETITIVE_SET.get(name) or DRUG_TO_COMPETITIVE_SET.get(normalize_drug_name(name))
    return {"set_id": key, **COMPETITIVE_SETS[key]} if key else None


BILLION_THRESHOLD = 1_000_000_000
MILLION_THRESHOLD = 1_000_000
THOUSAND_THRESHOLD = 1_000


def format_currency(value: float) -> str:
    for scale, suffix in ((BILLION_THRESHOLD, "B"), (MILLION_THRESHOLD, "M"), (THOUSAND_THRESHOLD, "K")):
        if value >= scale:
            return f"${value / scale:.1f}{suffix}"
    return f"${value:,.0f}"


def format_number(value: int) -> str:
    return f"{value:,}"


def normalize_drug_name(drug_name: str) -> str:
    name = (drug_name or "").strip().lower()
    return BRAND_TO_GENERIC.get(name, name)


def get_brand_names(generic_name: str) -> list:
    return GENERIC_TO_BRAND.get(generic_name.strip().lower(), [])


def normalize_specialty(specialty: str) -> str:
    if not specialty:
        return "Other"
    if specialty in SPECIALTY_NORMALIZATION:
        return SPECIALTY_NORMALIZATION[specialty]
    name = specialty.lower()
    return next((v for k, v in SPECIALTY_NORMALIZATION.items() if k.lower() == name), specialty)


def get_state_name(state_code: str) -> str:
    return US_STATES.get(state_code.upper(), state_code)
