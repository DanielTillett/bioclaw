"""Resolve trial sponsors to parent companies and reporting categories."""

from constants import (
    ACADEMIC_KEYWORDS, COMPANY_HIERARCHY, GOVERNMENT_KEYWORDS, INDUSTRY_KEYWORDS,
    MAJOR_PHARMA,
)


def attribute_company(sponsor_name: str) -> str:
    if sponsor_name in COMPANY_HIERARCHY:
        return COMPANY_HIERARCHY[sponsor_name]
    name = sponsor_name.lower()
    return next(
        (parent for alias, parent in COMPANY_HIERARCHY.items() if alias.lower() in name),
        sponsor_name,
    )


def classify_sponsor_type(sponsor_name: str) -> str:
    if not sponsor_name:
        return 'Unknown'
    name = sponsor_name.lower()
    for category, terms in (
        ('Industry', MAJOR_PHARMA),
        ('Government', GOVERNMENT_KEYWORDS),
        ('Academic', ACADEMIC_KEYWORDS),
        ('Industry', INDUSTRY_KEYWORDS),
    ):
        if any(term in name for term in terms):
            return category
    return 'Academic'
