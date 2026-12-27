"""Summarise Medicare prescriber samples separately from annual expenditure."""

from bisect import bisect_right
from collections import defaultdict
from operator import itemgetter

from constants import format_currency, format_number, get_state_name, normalize_specialty

SAMPLE_SCOPE = "Returned prescriber sample, not a national or annual total; suppressed values are not counted"

FIPS_TO_STATE = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA",
    "08": "CO", "09": "CT", "10": "DE", "11": "DC", "12": "FL",
    "13": "GA", "15": "HI", "16": "ID", "17": "IL", "18": "IN",
    "19": "IA", "20": "KS", "21": "KY", "22": "LA", "23": "ME",
    "24": "MD", "25": "MA", "26": "MI", "27": "MN", "28": "MS",
    "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH",
    "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND",
    "39": "OH", "40": "OK", "41": "OR", "42": "PA", "44": "RI",
    "45": "SC", "46": "SD", "47": "TN", "48": "TX", "49": "UT",
    "50": "VT", "51": "VA", "53": "WA", "54": "WV", "55": "WI",
    "56": "WY"
}


def _percentage(part, total):
    return part / total * 100 if total > 0 else 0


def _fetch(search, drug, size):
    response = search(drug_name=drug, size=size)
    if isinstance(response, dict):
        rows = response.get('prescribers', response.get('data'))
        if isinstance(rows, list):
            return rows
    return None


def _claims_and_cost(row):
    claims = row.get('total_claims', row.get('tot_clms'))
    cost = row.get('total_drug_cost', row.get('tot_drug_cst'))
    return int(float(claims or 0)), float(cost or 0)


def _distribution(rows, fields):
    counts = dict.fromkeys(fields, 0)
    for row in rows:
        for key, column in fields.items():
            try:
                counts[key] += int(float(row.get(column) or 0))
            except (ValueError, TypeError, OverflowError):
                continue
    total = sum(counts.values())
    shares = {key + '_pct': _percentage(value, total) for key, value in counts.items()}
    return {**counts, **shares, 'total': total}


def _demographics(search, specialties):
    rows = []
    if specialties:
        print("\n  Fetching patient demographics...")
        groups = [s['specialty'] for s in specialties[:3] if s['total_claims'] > 0]
        try:
            for specialty in groups:
                page = search(prescriber_type=specialty, size=500, include_demographics=True)
                rows.extend((page or {}).get('prescribers') or [])
            print(f"    Collected demographics from {len(groups)} specialty groups")
        except Exception as error:
            print(f"  Warning: Could not fetch demographics: {error}")

    age = _distribution(rows, {
        'under_65': 'bene_age_lt_65_cnt', 'age_65_74': 'bene_age_65_74_cnt',
        'age_75_84': 'bene_age_75_84_cnt', 'age_85_plus': 'bene_age_gt_84_cnt',
    })
    gender = _distribution(rows, {'female': 'bene_feml_cnt', 'male': 'bene_male_cnt'})
    coverage = _distribution(rows, {'dual_eligible': 'bene_dual_cnt', 'non_dual': 'bene_ndual_cnt'})
    coverage.pop('non_dual_pct')
    coverage.update(low_income_subsidy=0, low_income_subsidy_pct=0)
    has_data = age['total'] > 0 or gender['total'] > 0
    if has_data:
        print("\n  Patient Demographics:")
        if gender['total'] > 0:
            print(f"    Gender: {gender['female_pct']:.1f}% Female, {gender['male_pct']:.1f}% Male")
        if age['total'] > 0:
            print(f"    Age: {age['age_65_74_pct']:.1f}% are 65-74, {age['age_75_84_pct']:.1f}% are 75-84")
        if coverage['total'] > 0:
            print(f"    Dual-Eligible (Medicare+Medicaid): {coverage['dual_eligible_pct']:.1f}%")
    else:
        print("\n  Patient Demographics: Not available (API limitation)")
    return dict(age_distribution=age, gender_distribution=gender, coverage_status=coverage, has_data=has_data)


def _concentration(providers, claims):
    if not providers or claims <= 0:
        return dict(top_prescribers=[], top_10_concentration=0, top_20_concentration=0,
                    hhi=0, has_data=False)

    providers.sort(key=itemgetter('claims'), reverse=True)
    top = [dict(row, rank=i, pct_of_total=_percentage(row['claims'], claims))
           for i, row in enumerate(providers[:20], 1)]
    cr10 = _percentage(sum(row['claims'] for row in top[:10]), claims)
    cr20 = _percentage(sum(row['claims'] for row in top), claims)
    hhi = min(sum(_percentage(row['claims'], claims) ** 2 for row in providers), 10000)
    cr_labels = ('Highly distributed', 'Moderately distributed', 'Concentrated', 'Highly concentrated')
    hhi_labels = ('Unconcentrated (competitive)', 'Moderately concentrated', 'Highly concentrated')
    cr_label = cr_labels[bisect_right((5, 15, 30), cr10)]
    hhi_label = hhi_labels[bisect_right((1500, 2500), hhi)]

    print("\n  Prescriber Concentration (prescriber sample):")
    print(f"    CR10 (Top 10): {cr10:.1f}% of sampled claims ({cr_label})")
    print(f"    Top 20 prescribers: {cr20:.1f}% of sampled claims")
    print(f"    HHI: {hhi:.0f} ({hhi_label})")
    return {
        'top_prescribers': top, 'top_10_concentration': cr10, 'top_20_concentration': cr20,
        'cr10': cr10, 'cr10_interpretation': cr_label, 'hhi': hhi, 'hhi_interpretation': hhi_label,
        'has_data': True, 'total_prescribers_analyzed': len(providers),
    }


def _aggregate(records):
    fields = ('total_claims', 'total_beneficiaries', 'total_drug_cost')
    totals = dict.fromkeys(fields, 0)
    groups = defaultdict(lambda: dict.fromkeys(fields, 0))
    identifiers = defaultdict(set)
    providers = []
    for row in records:
        specialty = normalize_specialty(row.get('prescriber_type', row.get('prscrbr_type', 'Unknown')))
        claims, cost = _claims_and_cost(row)
        beneficiaries = int(float(row.get('total_beneficiaries', row.get('tot_benes')) or 0))
        for key, value in zip(fields, (claims, beneficiaries, cost)):
            groups[specialty][key] += value
            totals[key] += value
        if row.get('npi'):
            identifiers[specialty].add(row['npi'])
        if claims > 0:
            providers.append(dict(specialty=specialty, claims=claims, beneficiaries=beneficiaries,
                                  state=row.get('state', row.get('prscrbr_state_abrvtn', ''))))

    specialties = [
        dict(values, specialty=name, provider_count=len(identifiers[name]),
             pct_of_claims=_percentage(values['total_claims'], totals['total_claims']))
        for name, values in groups.items()
    ]
    specialties.sort(key=itemgetter('total_claims'), reverse=True)
    return totals, specialties, providers, len(set().union(*identifiers.values()))


def prescriber_sample(search, drug, enabled, progress):
    status = 'disabled'
    records = []
    if enabled:
        message = "Collecting Medicare Part D prescriber data..."
        progress.start_step('prescriber_search', message)
        print(f"\n{'─' * 60}\n{message}")
        status = 'unavailable'
        try:
            records = _fetch(search, drug, 1000)
            print(f"  Found {len(records or [])} prescriber records")
            if records is not None:
                status = 'available'
        except Exception as error:
            print(f"  Warning: Error collecting prescriber data: {error}")
    try:
        totals, groups, providers, count = _aggregate(records or [])
    except (AttributeError, TypeError, ValueError, OverflowError) as error:
        print(f"  Warning: Error collecting prescriber data: {error}")
        status = 'unavailable'
        totals, groups, providers, count = _aggregate([])

    if groups:
        print("\n  Top Prescribing Specialties (prescriber sample):")
        for i, item in enumerate(groups[:5], 1):
            print(f"    {i}. {item['specialty']}: {item['pct_of_claims']:.1f}% ({format_number(item['total_claims'])} claims)")
        print(f"\n  Spending in Prescriber Sample: {format_currency(totals['total_drug_cost'])}")
    demographics = _demographics(search, groups if count else [])
    if enabled:
        progress.complete_step("Prescriber analysis complete")
    analysis = {
        'by_specialty': groups,
        'total_prescribers': count,
        'avg_beneficiaries_per_prescriber': totals['total_beneficiaries'] / count if count else 0,
        'concentration': _concentration(providers, totals['total_claims']),
        'sample': dict(totals if status == 'available' else dict.fromkeys(totals),
                       status=status, scope=SAMPLE_SCOPE),
    }
    return analysis, demographics


def _populations(fetch):
    populations = {}
    if fetch:
        try:
            response = fetch(variable_dcid="Count_Person", place_dcid="country/USA",
                             child_place_type="State", date="latest")
            for row in (response or {}).get('place_observations', []):
                place = row.get('place', {}).get('dcid', '')
                series = row.get('time_series')
                if place.startswith('geoId/') and series:
                    state = FIPS_TO_STATE.get(place[6:])
                    if state and series[0][1]:
                        populations[state] = int(series[0][1])
        except Exception as error:
            print(f"\n  Warning: Could not fetch population data from DataCommons: {error}")
    return populations


def geographic_sample(functions, drug, caveats):
    print(f"\n{'─' * 60}\nAnalyzing geographic distribution...")
    states = defaultdict(lambda: dict(total_spending=0, total_claims=0))
    try:
        for row in _fetch(functions.get('medicare_prescribers'), drug, 2000) or []:
            state = row.get('state')
            if state and len(state) == 2:
                claims, cost = _claims_and_cost(row)
                states[state]['total_claims'] += claims
                states[state]['total_spending'] += cost
    except Exception as error:
        print(f"  Warning: Error in geographic analysis: {error}")

    populations = _populations(functions.get('datacommons_observations'))
    if populations:
        print(f"\n  Retrieved population data for {len(populations)} states from DataCommons")
    else:
        print("\n  Note: Population data unavailable, per-capita calculation will use spending ratios")
        caveats.append(
            "⚠️ Per-capita index calculated using simple state average (not population-adjusted). "
            "Large states may appear disproportionately high."
        )
        print(f"\n  {caveats[-1]}")
    total = sum(row['total_spending'] for row in states.values())
    population = sum(populations.values())
    national_rate = total / population if population > 0 else 0
    average = total / len(states) if states else 0
    rows = []
    for state, values in states.items():
        spending = values['total_spending']
        residents = populations.get(state, 0)
        rate = spending / residents if residents > 0 else None
        if rate is not None and national_rate > 0:
            index = rate / national_rate
        else:
            index = spending / average if average > 0 else 1.0
        rows.append(dict(values, state=state, state_name=get_state_name(state), population=residents,
                         pct_of_total=_percentage(spending, total), per_capita_index=index,
                         spending_per_capita=rate))
    rows.sort(key=itemgetter('total_spending'), reverse=True)
    if rows:
        print("\n  Top States in Prescriber Sample:")
        for row in rows[:5]:
            print(f"    {row['state']}: {format_currency(row['total_spending'])} ({row['pct_of_total']:.1f}%)")
    else:
        print("  No geographic data available")
    return rows
