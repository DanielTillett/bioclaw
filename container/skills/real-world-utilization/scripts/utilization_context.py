"""Optional drug, pricing and safety context for a utilisation report."""

from collections import Counter
from operator import itemgetter

from constants import format_number


def _query(fetch, label, **params):
    if fetch:
        try:
            response = fetch(**params)
            if isinstance(response, dict):
                return response
        except Exception as error:
            print(f"  Warning: {label}: {error}")
    return {}


def _rows(data, key):
    rows = data.get(key) if isinstance(data, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def drug_details(search, drug, generic, *, exact):
    response = _query(search, 'DrugBank search', method='search_by_name',
                      query=drug, limit=3 if exact else 5)
    rows = _rows(response, 'results')
    names = {drug.lower(), generic.lower()}
    match = next((row for row in rows if (row.get('name') or '').lower() in names), {})
    identifier = match.get('drugbank_id')
    if not exact and rows and not identifier:
        identifier = rows[0].get('drugbank_id')
    if not identifier:
        return None, {}
    details = _query(search, 'DrugBank details', method='get_drug_details', drugbank_id=identifier)
    record = details.get('drug')
    return identifier, record if isinstance(record, dict) else {}


def characteristics(search, drug, generic, caveats):
    _, details = drug_details(search, drug, generic, exact=True)
    routes = [route for route in details.get('routes') or [] if isinstance(route, str)]
    keywords = ('intravenous', 'iv', 'infusion', 'injection', 'parenteral')
    iv = any(word in route.lower() for route in routes for word in keywords)
    warning = None
    if iv:
        warning = (
            f"⚠️ {drug.upper()} is primarily administered via IV/infusion. "
            "Most utilization is captured in Medicare Part B (physician-administered), "
            "NOT Part D (retail pharmacy). Part D figures may represent <10% of actual Medicare spending."
        )
        caveats.append(warning)
        print(f"\n  {warning}")
    if routes:
        print(f"  Administration routes: {', '.join(routes)}")
    return dict(administration_routes=routes, is_iv_infusion=iv, part_b_relevant=iv, route_warning=warning)


def nadac_prices(fetch, names):
    formulations = {}
    for name in names:
        response = _query(fetch, f"Error for '{name}'", method='get_nadac_pricing', drug_name=name, limit=20)
        rows = _rows(response, 'data')
        if rows:
            print(f"  Found {len(rows)} NADAC records for '{name}'")
        for row in rows:
            ndc = row.get('ndc', '')
            if ndc in formulations or row.get('nadac_per_unit') is None:
                continue
            try:
                price = float(row['nadac_per_unit'])
            except (TypeError, ValueError):
                continue
            formulations[ndc] = {
                'ndc': ndc, 'description': row.get('description', row.get('ndc_description', name)),
                'nadac_per_unit': price, 'pricing_unit': row.get('pricing_unit', 'EA'),
                'effective_date': (row.get('effective_date') or '')[:10],
            }

    prices = sorted(formulations.values(), key=itemgetter('nadac_per_unit'), reverse=True)
    if prices:
        print(f"\n  NADAC Pricing ({len(prices)} formulations):")
        for item in prices[:3]:
            print(f"    {item['description'][:40]}: ${item['nadac_per_unit']:.2f}/{item['pricing_unit']}")
    else:
        print("  No NADAC pricing data found")
    return prices


def asp_prices(search, fetch, names):
    codes = {}
    for name in names:
        response = _query(search, f"HCPCS search error for '{name}'", method='hcpcs-LII',
                          terms=name, maxList=20, extraFields='short_desc,long_desc')
        for row in _rows(response, 'results'):
            code = row.get('code') or ''
            if code.startswith('J'):
                codes.setdefault(code, row.get('display') or row.get('shortDescription', ''))
    if not codes:
        print("  No HCPCS J-codes found for this drug")
        return []
    print(f"  Found {len(codes)} HCPCS J-codes")
    prices = []
    for code, description in codes.items():
        response = _query(fetch, f"ASP lookup error for {code}", hcpcs_code_asp=code)
        row = response.get('data', response)
        if not isinstance(row, dict) or row.get('payment_limit') is None:
            continue
        try:
            float(row['payment_limit'])
        except (TypeError, ValueError):
            continue
        prices.append({
            'hcpcs_code': code, 'description': description, 'asp_price': row.get('asp_price'),
            'payment_limit': row['payment_limit'], 'dosage_descriptor': row.get('dosage', row.get('dosage_descriptor', '')),
            'effective_date': row.get('effective_date', row.get('quarter', '')),
        })
    if prices:
        print(f"\n  CMS payment limits ({len(prices)} codes):")
        for row in prices[:3]:
            print(f"    {row['hcpcs_code']}: ${float(row['payment_limit']):.2f} - {row['description'][:40]}")
    return prices


def _severity(description):
    major = ('fatal', 'death', 'life-threatening', 'serious', 'severe', 'contraindicated', 'avoid',
             'do not', 'dangerous', 'cardiotoxic', 'arrhythm', 'qt prolong', 'torsade',
             'serotonin syndrome', 'neuroleptic malignant')
    minor = ('may decrease', 'slightly', 'minor', 'minimal', 'unlikely', 'theoretical')
    text = description.lower()
    if any(term in text for term in major):
        return 'major'
    return 'minor' if any(term in text for term in minor) else 'moderate'


def interactions(drug, identifier, details):
    rows = []
    for row in _rows(details, 'drug_interactions'):
        description = row.get('description') or ''
        ids = row.get('drugbank_id') or ['']
        rows.append(dict(drug=row.get('name', 'Unknown'), drugbank_id=ids[0],
                         description=description[:200], severity=_severity(description)))
    order = {'major': 0, 'moderate': 1, 'minor': 2}
    rows.sort(key=lambda row: (order[row['severity']], row['drug']))
    food = details.get('food_interactions') or []
    if identifier:
        print(f"  Found DrugBank ID: {identifier}")
        print(f"  Found {len(rows)} drug interactions")
        print(f"  Found {len(food)} food interactions")
    if rows:
        print(f"  Severity breakdown: {dict(Counter(row['severity'] for row in rows))}")
        print("\n  Top Drug Interactions:")
        for row in rows[:3]:
            print(f"    - [{row['severity']}] {row['drug']}: {row['description'][:50]}...")
    return dict(drug_name=drug, drugbank_id=identifier, total_count=len(rows), interactions=rows,
                food_interactions=food, food_interactions_count=len(food))


def fda_safety(drug, lookup):
    def collect(kind, limit=100, **opts):
        response = _query(lookup, f"Error checking {kind}", search_term=drug,
                          search_type=kind, limit=limit, **opts)
        data = response.get('data') or {}
        return _rows(data, 'results')

    recalls = []
    for row in collect('recalls'):
        recalls.append({
            'recall_number': row.get('recall_number', ''),
            'product_description': (row.get('product_description') or '')[:100],
            'reason_for_recall': (row.get('reason_for_recall') or '')[:150],
            'classification': row.get('classification', ''), 'status': row.get('status', ''),
            'recall_initiation_date': row.get('recall_initiation_date', ''),
        })
    priority = {'Class I': 0, 'Class II': 1, 'Class III': 2}
    recalls.sort(key=lambda row: priority.get(row['classification'], 3))
    recalls.sort(key=lambda row: str(row['recall_initiation_date'] or ''), reverse=True)
    shortages = [{
        'generic_name': row.get('generic_name', ''), 'proprietary_name': row.get('proprietary_name', ''),
        'status': row.get('status', ''), 'reason': (row.get('reason') or '')[:150],
        'company_name': row.get('company_name', ''), 'updated_date': row.get('updated_date', ''),
    } for row in collect('shortages')]
    events = collect('adverse_events', 15, count='patient.reaction.reactionmeddrapt.exact')
    reactions = [dict(reaction=row.get('term', ''), count=row.get('count', 0)) for row in events[:15]]
    if lookup:
        print(f"  Found {len(recalls)} recalls" if recalls else "  No recalls found")
        print(f"  Found {len(shortages)} shortage records" if shortages else "  No shortages found")
        if reactions:
            print(f"  Found {len(reactions)} adverse event types (FAERS)")
            count = reactions[0]['count']
            display = f"{count:,}" if isinstance(count, (int, float)) else str(count)
            print(f"    Top: {reactions[0]['reaction']} ({display} reports)")
        else:
            print("  No adverse events found")
    return dict(drug_name=drug, recalls=recalls, recalls_count=len(recalls),
                shortages=shortages, shortages_count=len(shortages), adverse_events=reactions,
                adverse_events_count=len(reactions), has_safety_concerns=bool(recalls or shortages))


def switching(drug, functions):
    empty = dict(has_data=False, competitive_set=None, market_share={}, switching_estimates={}, summary={})
    if functions is None:
        return empty
    try:
        from switching_analysis import get_full_switching_analysis
        data = get_full_switching_analysis(drug, verbose=True, mcp_funcs=functions)
        if not data.get('has_data'):
            return empty
        summary = data.get('summary', {})
        print(f"\n  Competitive Position: {summary.get('competitive_position', 'Unknown')}")
        print(f"  Market Share Trend: {summary.get('market_share_trend', 'Unknown')}")
        net = summary.get('estimated_net_switch', 0)
        if net:
            direction = "gained" if net > 0 else "lost"
            print(f"  Estimated Net Switch: {format_number(abs(net))} patients {direction}")
        for insight in summary.get('key_insights', [])[:3]:
            print(f"    • {insight}")
        keys = ('market_share', 'switching_estimates', 'geographic_analysis', 'published_studies', 'summary')
        return dict({key: data.get(key, {}) for key in keys}, has_data=True,
                    competitive_set=data.get('market_share', {}).get('competitive_set'))
    except Exception as error:
        print(f"  Warning: Error in switching analysis: {error}")
        return empty
