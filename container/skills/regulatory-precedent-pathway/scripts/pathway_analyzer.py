#!/usr/bin/env python3
"""
Pathway Analyzer - Determines optimal submission pathways by region.

Analyzes precedent data to recommend:
- US: NDA vs BLA vs 505(b)(2)
- EU: Centralized vs Decentralized vs National vs Conditional MA

All recommendations grounded in precedent evidence.
"""

from collections import Counter
from typing import Dict, Any, List, Callable

from regulatory_constants import US_PATHWAYS, EU_PATHWAYS, MODALITY_KEYWORDS


def classify_modality(modality: str) -> str:
    """Normalize user modality input to canonical category."""
    if not modality:
        return "small molecule"

    modality_lower = modality.lower().strip()
    for canonical, keywords in MODALITY_KEYWORDS.items():
        if any(kw in modality_lower for kw in keywords):
            return canonical
    return modality_lower


def analyze_pathways(
    indication: str,
    modality: str = None,
    target_regions: List[str] = None,
    precedents: List[Dict[str, Any]] = None,
    mcp_funcs: Dict[str, Callable] = None,
) -> Dict[str, Any]:
    regions = ['US', 'EU'] if target_regions is None else target_regions
    records = precedents or []
    counts = _count_precedent_pathways(records)
    kind = classify_modality(modality)
    result = {}
    if 'US' in regions:
        result['us_pathways'] = _analyze_us_pathways(kind, counts, records)
    if 'EU' in regions:
        result['eu_pathways'] = _analyze_eu_pathways(kind, indication, counts, records)
    return {**result, 'modality': kind, 'precedent_pathway_distribution': counts}


def _count_precedent_pathways(precedents: List[Dict[str, Any]]) -> Dict[str, int]:
    return dict(Counter(row.get('approval_pathway', 'Unknown') for row in precedents))


def _analyze_us_pathways(
    modality: str,
    precedent_pathways: Dict[str, int],
    precedents: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    biologics = {'biologic', 'antibody', 'gene therapy', 'cell therapy', 'vaccine', 'peptide', 'oligonucleotide'}
    route = 'BLA' if modality in biologics else 'NDA'
    count = precedent_pathways.get(route, 0)
    primary = dict(US_PATHWAYS[route])
    if route == 'NDA' or count:
        primary['precedent_support'] = f"{count} precedent(s) used {route} pathway"
        primary['precedent_drugs'] = [p['brand_name'] for p in precedents if p.get('approval_pathway') == route][:3]
    else:
        primary['precedent_support'] = "No BLA precedents found (may be first biologic in this indication)"

    if route == 'BLA':
        return [{**primary, 'recommended': True, 'rationale': f"BLA required for {modality} products."}]

    alternative = precedent_pathways.get('505(b)(2)', 0)
    primary.update(
        recommended=count >= alternative,
        rationale=("Standard pathway with strongest precedent support." if count >= alternative
                   else "Standard pathway, requires full data package."),
        pros=["Well-established pathway", "Clear regulatory expectations", "Full data ownership"],
        cons=["Requires complete clinical data package", "Longer development timeline"],
    )
    if not alternative and count >= 10:
        return [primary]
    return [primary, {
        **US_PATHWAYS['505(b)(2)'],
        'precedent_support': f"{alternative} precedent(s) used 505(b)(2) pathway",
        'recommended': alternative > count,
        'rationale': ("More precedent support than standard NDA in this indication." if alternative > count
                      else "Consider if leveraging existing FDA findings for a previously approved drug."),
        'pros': ["Can leverage prior FDA findings", "Potentially reduced clinical program", "Faster path if referencing approved drug"],
        'cons': ["Must establish bridge to reference drug", "May face additional requirements", "More complex regulatory strategy"],
    }]


def _analyze_eu_pathways(
    modality: str,
    indication: str,
    precedent_pathways: Dict[str, int],
    precedents: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    centralized = dict(EU_PATHWAYS['Centralized'])
    centralized_count = precedent_pathways.get('Centralized MAA', 0)
    eu_precedents = [p for p in precedents if p.get('region') == 'EU']
    by_modality = modality in centralized.get('mandatory_for', [])
    centralized.update(
        recommended=True,
        precedent_support=f"{centralized_count} EU precedent(s)",
        cons=["Longer review timeline (~15 months)", "Higher regulatory bar"],
    )
    pathways = [centralized]
    if by_modality or _eu_precedents_all_centralized(precedents):
        centralized['rationale'] = f"Mandatory for {modality} products" if by_modality else "Mandatory for this therapeutic area"
        centralized['pros'] = ["Single application for all EU", "Mandatory pathway (no alternative)", "Largest market access"]
    else:
        centralized['rationale'] = "Recommended for novel drugs seeking broad EU access."
        centralized['pros'] = ["Single application for all EU", "EMA scientific advice available", "Broadest market access"]

        dcp = dict(EU_PATHWAYS["Decentralized"])
        dcp['recommended'] = False
        dcp['rationale'] = "Alternative for well-established drug classes with clear regulatory path."
        dcp['pros'] = ["Faster than centralized", "Reference member state leads", "Can target specific markets"]
        dcp['cons'] = ["Not valid in all EU states simultaneously", "Limited to specific product types"]

        pathways.append(dcp)

    # Add Conditional MA only if there's actual precedent or few EU precedents
    # (in crowded areas with many centralized MAAs and zero conditional, it's noise)
    conditional_count = precedent_pathways.get('Conditional MA', 0)
    conditional_drugs = [p for p in eu_precedents if p.get('approval_pathway') == 'Conditional MA']

    if conditional_count > 0 or centralized_count < 10:
        conditional = dict(EU_PATHWAYS["Conditional"])
        conditional['recommended'] = False
        conditional['rationale'] = "Available for drugs addressing unmet medical need with less comprehensive data."
        conditional['precedent_support'] = f"{conditional_count} conditional MA precedent(s) in indication"
        conditional['pros'] = ["Earlier market access", "Addresses unmet need", "Allows data generation post-approval"]
        conditional['cons'] = ["Annual renewal required", "Obligation to complete confirmatory data", "Uncertainty for commercial planning"]

        if conditional_drugs:
            conditional['precedent_drugs'] = [d['brand_name'] for d in conditional_drugs]

        pathways.append(conditional)

    return pathways


def _eu_precedents_all_centralized(precedents: List[Dict[str, Any]]) -> bool:
    routes = [(p.get('approval_pathway') or '').lower() for p in precedents if p.get('region') == 'EU']
    return bool(routes) and all('centralized' in route or 'centralised' in route for route in routes)
