"""Derive report labels from the mechanism text and listed targets."""

from typing import Any, Dict, List

_GENES = {
    'glucagon-like peptide 1 receptor': 'GLP1R',
    'glucose-dependent insulinotropic receptor': 'GIPR',
    'glucagon receptor': 'GCGR',
    'programmed cell death protein 1': 'PDCD1',
    'programmed cell death 1 ligand 1': 'CD274',
    'cytotoxic t-lymphocyte protein 4': 'CTLA4',
    'epidermal growth factor receptor': 'EGFR',
    'human epidermal growth factor receptor 2': 'ERBB2',
    'vascular endothelial growth factor a': 'VEGFA',
    'transforming growth factor beta-1': 'TGFB1',
    'transforming growth factor beta-2': 'TGFB2',
    'transforming growth factor beta-3': 'TGFB3',
    'proprotein convertase subtilisin/kexin type 9': 'PCSK9',
}


def _parse_mechanism_type(text: str) -> str:
    value = text.lower()
    if 'antagonist' in value:
        return 'antagonist'
    if 'agonist' in value:
        return 'partial-agonist' if 'partial agonist' in value else 'agonist'
    if 'blocker' in value:
        return 'antagonist'
    if 'inhibit' in value:
        for qualifier in ('allosteric', 'competitive', 'irreversible'):
            if qualifier in value:
                return qualifier + '-inhibitor'
        return 'inhibitor'
    if 'modulator' in value:
        for qualifier, short in (('positive', 'pam'), ('negative', 'nam')):
            if short in value or qualifier + ' allosteric' in value:
                return qualifier + '-modulator'
        return 'modulator'
    if 'activat' in value:
        return 'activator'
    return 'degrader' if 'degrader' in value or 'protac' in value else 'other'


def _symbol(name):
    if name.isupper() and name.isalnum():
        return name
    key = name.lower()
    if key in _GENES:
        return _GENES[key]
    for label, gene in _GENES.items():
        if key in label or label in key:
            return gene
    words = key.split()
    return ''.join(word[0].upper() for word in words) if len(words) <= 3 else name[:10]


def _extract_target_genes(target_names: List[str], primary_gene: str) -> List[str]:
    symbols = [_symbol(name) for name in target_names]
    primary = primary_gene.upper()
    others = [s for s in symbols if s.upper() != primary]
    return [primary, *others] if not symbols or len(others) < len(symbols) else symbols


def _determine_sector(
    target_genes: List[str], mechanism_type: str, is_multispecific: bool, primary_target: str
) -> str:
    if not is_multispecific:
        return f'{primary_target} {mechanism_type.capitalize()}'
    if len(target_genes) == 2:
        return '/'.join(target_genes) + ' Dual'
    return 'Multi-' + mechanism_type.capitalize()


def _labels(kind, count, genes, primary):
    if count == 1:
        return f'{primary} {kind}', f'{kind.capitalize()} of {primary}'
    if count > 2:
        return f'Multi-target {kind}', f'{kind.capitalize()} targeting {count} proteins'
    pair = ' and '.join(genes[:2])
    prefix = '/'.join(genes[:2]) + ' dual '
    if kind in ('agonist', 'partial-agonist'):
        return prefix + 'agonist', f'Activates {pair} receptors'
    return prefix + kind, f'{kind.capitalize()} targeting {pair}'


def classify_mechanism(
    drug_details: Dict[str, Any], target_gene: str, target_name: str = None
) -> Dict[str, Any]:
    fields = ('mechanism_of_action', 'pharmacodynamics', 'description')
    kind = _parse_mechanism_type(' '.join(str(drug_details.get(k, '')) for k in fields))
    names = []
    for target in drug_details.get('targets', []):
        if isinstance(target, str):
            names.append(target)
        elif isinstance(target, dict) and target.get('name'):
            names.append(target['name'])
    count = max(1, len(names))
    genes = _extract_target_genes(names, target_gene)
    summary, detail = _labels(kind, count, genes, target_gene)
    sector = _determine_sector(genes, kind, count > 1, target_gene.upper())
    return {
        'mechanism_summary': summary,
        'mechanism_type': kind,
        'is_multispecific': count > 1,
        'targets': genes,
        'target_count': count,
        'sector': sector,
        'mechanism_detail': detail,
    }


if __name__ == '__main__':
    test_cases = [
        {
            'drug': {
                'name': 'Semaglutide',
                'mechanism_of_action': 'Semaglutide is a glucagon-like peptide-1 (GLP-1) receptor agonist',
                'targets': [{'name': 'Glucagon-like peptide 1 receptor'}]
            },
            'gene': 'GLP1R',
            'expected_type': 'agonist',
            'expected_multi': False
        },
        {
            'drug': {
                'name': 'Tirzepatide',
                'mechanism_of_action': 'dual glucose-dependent insulinotropic polypeptide (GIP) and GLP-1 receptor agonist',
                'targets': [
                    {'name': 'Glucagon-like peptide 1 receptor'},
                    {'name': 'Glucose-dependent insulinotropic receptor'}
                ]
            },
            'gene': 'GLP1R',
            'expected_type': 'agonist',
            'expected_multi': True
        },
        {
            'drug': {
                'name': 'Pembrolizumab',
                'mechanism_of_action': 'Pembrolizumab is a PD-1 blocking antibody',
                'targets': [{'name': 'Programmed cell death protein 1'}]
            },
            'gene': 'PDCD1',
            'expected_type': 'antagonist',
            'expected_multi': False
        },
    ]

    print("Mechanism Classification Test Results (Data-Driven):")
    print("=" * 80)
    for case in test_cases:
        result = classify_mechanism(case['drug'], case['gene'])
        print(f"\n{case['drug']['name']} ({case['gene']}):")
        print(f"  Summary: {result['mechanism_summary']}")
        print(f"  Type: {result['mechanism_type']} (expected: {case['expected_type']})")
        print(f"  Multi-specific: {result['is_multispecific']} (expected: {case['expected_multi']})")
        print(f"  Targets: {result['targets']}")
        print(f"  Sector: {result['sector']}")
