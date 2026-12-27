"""Apply the report's ordered modality and route rules."""

from typing import Any, Dict


def _category_names(categories):
    for item in categories:
        if isinstance(item, str):
            yield item
        elif isinstance(item, list):
            yield from (part for part in item if isinstance(part, str))
        elif isinstance(item, dict):
            label = item.get('category', item.get('name'))
            if label:
                yield str(label)


def _contains(text, *terms):
    return any(term in text for term in terms)


def _route(description):
    if not description:
        return 'Unknown'
    for route, terms in (
        ('Oral', ('oral', 'tablet', 'capsule')),
        ('Injectable', ('inject', 'intravenous', 'subcutaneous')),
        ('Topical', ('topical', 'cream')),
        ('Inhaled', ('inhal',)),
    ):
        if _contains(description, *terms):
            return route
    return 'Oral'


def _modality(label, category='other_biologic', symbol='square', route='Injectable'):
    return {'modality': label, 'modality_category': category, 'chart_symbol': symbol, 'route': route}


def classify_modality(drug_details: Dict[str, Any]) -> Dict[str, str]:
    name = str(drug_details.get('name', '')).lower()
    text = str(drug_details.get('description', '')).lower()
    categories = ' '.join(_category_names(drug_details.get('categories', []))).lower()
    antibody = _contains(categories, 'antibod', 'monoclonal', 'immunoglobulin')
    if antibody and (
        _contains(name, 'bispecific', 'bsab', 'dual-targeting', 'bite')
        or len(drug_details.get('targets', [])) >= 2
    ):
        return _modality('Bispecific Antibody', 'bispecific', 'double-circle')
    conjugate = _contains(categories, 'antibody-drug conjugate', 'immunoconjugates')
    if conjugate or (antibody and _contains(name, 'vedotin', 'deruxtecan', 'mafodotin', 'emtansine')):
        return _modality('Antibody-Drug Conjugate (ADC)', 'antibody', 'circle')
    if _contains(categories, 'antibod', 'immunoglobulin'):
        return _modality('Monoclonal Antibody', 'antibody', 'circle')
    if _contains(categories, 'oligonucleotide', 'rna', 'antisense', 'nucleic acid') or _contains(
        text, 'oligonucleotide', 'sirna', 'aso', 'antisense', 'interfering rna'
    ):
        return _modality('siRNA' if 'sirna' in text or 'sirna' in categories else 'Oligonucleotide')
    if 'peptide' in categories or _contains(text, 'peptide', 'analog', 'glp-1', 'incretin', 'insulin'):
        return _modality('Peptide', route='Oral' if _contains(text, 'oral', 'tablet') else 'Injectable')
    if _contains(categories, 'enzyme', 'recombinant', 'growth factor', 'cytokine', 'interferon'):
        return _modality('Recombinant Protein')
    if _contains(
        text, 'gene therapy', 'cell therapy', 'car-t', 'car t', 'viral vector', 'aav', 'lentiviral'
    ):
        return _modality('Gene/Cell Therapy', route='Infusion')
    route = _route(text)
    label = 'Small Molecule (Oral)' if route == 'Oral' else 'Small Molecule'
    return _modality(label, 'small_molecule', 'triangle', route)


if __name__ == '__main__':
    # Test with actual DrugBank-like data structures
    test_drugs = [
        {
            'name': 'Semaglutide',
            'categories': [['Amino Acids, Peptides, and Proteins'], ['Blood Glucose Lowering Agents']],
            'description': 'glucagon-like peptide-1 (GLP-1) analog for subcutaneous injection',
            'targets': [{'name': 'Glucagon-like peptide 1 receptor'}]
        },
        {
            'name': 'Pembrolizumab',
            'categories': [['Antibodies'], ['Antibodies, Monoclonal'], ['Antibodies, Monoclonal, Humanized']],
            'description': 'humanized monoclonal antibody',
            'targets': [{'name': 'Programmed cell death protein 1'}]
        },
        {
            'name': 'Orforglipron',
            'categories': [['Blood Glucose Lowering Agents']],
            'description': 'oral GLP-1 receptor agonist small molecule',
            'targets': [{'name': 'Glucagon-like peptide 1 receptor'}]
        },
    ]

    print("Modality Classification Test Results (Data-Driven):")
    print("=" * 80)
    for drug in test_drugs:
        result = classify_modality(drug)
        print(f"\n{drug['name']}:")
        print(f"  Modality: {result['modality']}")
        print(f"  Category: {result['modality_category']}")
        print(f"  Chart Symbol: {result['chart_symbol']}")
        print(f"  Route: {result['route']}")
