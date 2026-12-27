"""Read XBRL dimensions and calculate quarterly values from fiscal periods."""

import re


def parse_xbrl_contexts(xml_root):
    contexts = {}
    priorities = {
        'StatementBusinessSegmentsAxis': 1, 'ProductOrServiceAxis': 2,
        'SubsegmentsAxis': 3, 'SegmentsAxis': 1, 'ProductsAndServicesAxis': 2,
    }
    axes = set()
    instance = '{http://www.xbrl.org/2003/instance}'
    member = '{http://xbrl.org/2006/xbrldi}explicitMember'
    for context in xml_root.iterfind('.//' + instance + 'context'):
        period = instance + 'period/' + instance
        instant = context.find(period + 'instant')
        if instant is None:
            start = context.findtext(period + 'startDate') or None
            end = context.findtext(period + 'endDate') or None
        else:
            start, end = None, instant.text
        segments, regions = {}, {}
        for item in context.iterfind(instance + 'entity/.//' + member):
            dimension = item.get('dimension')
            if not dimension or not item.text:
                continue
            axis = dimension.split(':')[-1]
            axes.add(axis)
            kind = dimension.lower()
            value = item.text.split(':')[-1]
            if any(word in kind for word in ('segment', 'product', 'business')):
                name = normalize_segment_name(value)
                if name:
                    segments[dimension] = {'segment': name, 'priority': priorities.get(axis, 99)}
            elif any(word in kind for word in ('geograph', 'country', 'region', 'areas')):
                name = normalize_geography_name(value)
                if name:
                    regions[dimension] = name
        contexts[context.get('id')] = {
            'start_date': start, 'end_date': end,
            'segments_by_axis': segments, 'geographies_by_axis': regions,
        }
    return contexts, axes


def _fix_camelcase_conjunctions(name):
    """Fix missing spaces around conjunctions in CamelCase-converted names.

    XBRL member names like 'InstrumentsandAccessories' become 'Instrumentsand Accessories'
    after standard CamelCase splitting. This fixes them to 'Instruments and Accessories'.

    Only matches conjunctions that are stuck to adjacent words (no space on at least one side).
    Uses negative lookahead/lookbehind to avoid splitting inside real words like 'Foreign'.
    """
    # Only fix conjunctions that appear stuck between two words separated by a space
    # Pattern: "wordCONJ " -> "word CONJ " (stuck to preceding word)
    # Pattern: " CONJword" -> " CONJ word" (stuck to following word)
    # Must have a space on the other side to confirm it's a word boundary from CamelCase splitting
    for conj in ['and', 'of', 'the']:
        # Conjunction stuck to end of preceding word, space after: "Instrumentsand " -> "Instruments and "
        name = re.sub(rf'([a-z])({conj})\s', rf'\1 {conj} ', name)
        # Conjunction stuck to start of following word, space before: " andAccessories" -> " and Accessories"
        name = re.sub(rf'\s({conj})([A-Z])', rf' {conj} \2', name)
    return name


def _dimension_name(value, suffix):
    if not value:
        return None
    text = value.replace('Member', '').replace(suffix, '')
    text = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1 \2', text)
    text = re.sub(r'([0-9])([A-Z][a-z])', r'\1 \2', text)
    text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text)
    return ' '.join(_fix_camelcase_conjunctions(text).split()) or None


def normalize_segment_name(raw_segment):
    return _dimension_name(raw_segment, 'Segment')


def normalize_geography_name(raw_geography):
    return _dimension_name(raw_geography, 'Countries')


def _duration_share(data, low, high):
    durations = [row['duration'] for row in (data or {}).values()
                 if isinstance(row, dict) and row.get('duration') is not None]
    return sum(low <= days <= high for days in durations) / len(durations) if durations else 0


def extract_values_from_segment_data(segment_data):
    return {period: row.get('value', 0) if isinstance(row, dict) else row
            for period, row in (segment_data or {}).items()}


def is_data_already_quarterly(segment_data):
    return _duration_share(segment_data, 70, 100) >= 0.5


def convert_cumulative_to_quarterly(time_series_data, fiscal_year_end='1231'):
    values = extract_values_from_segment_data(time_series_data)
    if is_data_already_quarterly(time_series_data) or _duration_share(time_series_data, 350, 380) >= 0.7:
        return values

    quarterly = {}
    previous = None
    baseline = 0
    for period, value in sorted(values.items()):
        label = get_quarter_label(period, fiscal_year_end)
        match = re.match(r'FY(\d{4})\s+Q(\d)', label)
        if not match:
            quarterly[period] = value
            continue
        year, quarter = map(int, match.groups())
        if quarter == 1:
            quarterly[period] = value
        elif previous == (year, quarter - 1):
            quarterly[period] = value - baseline
        # After a missing filing, retain the new baseline but withhold the multi-quarter delta.
        previous, baseline = (year, quarter), value
    return quarterly


def get_quarter_label(date_str, fiscal_year_end='1231'):
    year, month, day = map(int, date_str.split('-')[:3])
    end_month, end_day = int(fiscal_year_end[:2]), int(fiscal_year_end[2:4])
    offset = (month - end_month - 1) % 12
    # A 52/53-week quarter can finish in the first ten days of the following month.
    if day <= 10 and offset % 3 == 0:
        if not offset:
            return f"FY{year - 1 if end_month == 12 else year} Q4"
        offset -= 1
    if month > end_month or (month == end_month and end_month != 12 and day > end_day + 10):
        year += 1
    return f"FY{year} Q{offset // 3 + 1}"


def extract_dimensional_revenue(xml_root, contexts, revenue_concepts, form):
    """Extract revenue facts with dimensional context information.

    Args:
        xml_root: XML root element
        contexts: Parsed context dictionary
        revenue_concepts: List of revenue concept names to search for
        form: Filing form type (10-Q, 10-K, or 20-F)

    Returns:
        list: Revenue facts with dimensions
    """
    facts = []

    # Discover us-gaap, ifrs-full, and company-specific namespaces (support all XBRL formats)
    namespaces_found = {}
    all_namespaces_seen = set()

    # CRITICAL FIX: Scan entire document for accounting namespace elements
    # XBRL files have thousands of <context> elements before financial facts
    # We need to find actual revenue/financial elements, not just contexts
    print("    XBRL namespace discovery: scanning for us-gaap, ifrs-full elements...")

    elem_count = 0
    for elem in xml_root.iter():
        tag = elem.tag
        if '}' in tag:
            ns = tag.split('}')[0].strip('{')
            all_namespaces_seen.add(ns)
            ns_lower = ns.lower()

            # Standard accounting namespaces
            if 'us-gaap' in ns_lower and 'us-gaap' not in namespaces_found:
                namespaces_found['us-gaap'] = ns
                print(f"    ✓ Found us-gaap namespace: {ns[:65]}...")
            elif ('ifrs-full' in ns_lower or 'ifrs.org' in ns_lower) and 'ifrs-full' not in namespaces_found:
                namespaces_found['ifrs-full'] = ns
                print(f"    ✓ Found IFRS namespace: {ns[:65]}...")
            # Company-specific taxonomy
            elif 'company' not in namespaces_found and not any(std in ns_lower for std in ['xbrl.org', 'sec.gov', 'fasb.org', 'w3.org', 'iso4217']):
                # Only consider non-standard namespaces as company namespaces
                if any(indicator in ns_lower for indicator in ['/20', 'company', 'corp', ns.split('/')[-2] if '/' in ns else '']):
                    namespaces_found['company'] = ns
                    print(f"    ✓ Found company namespace: {ns[:65]}...")

        elem_count += 1
        # Don't stop early - keep searching until we find all accounting namespaces
        # But limit to reasonable size to avoid hanging
        if len(namespaces_found) >= 2 or elem_count > 100000:
            break

    # Log discovered namespaces
    print(f"    XBRL namespace discovery: scanned {elem_count} elements")
    if not namespaces_found:
        print("    ⚠ No us-gaap, ifrs-full, or company namespace found!")
        # Show sample of actual namespaces to help diagnose
        sample_ns = [ns.split('/')[-1] for ns in list(all_namespaces_seen)[:5]]
        if sample_ns:
            print(f"      Namespaces seen: {', '.join(sample_ns)}")

    # Must have at least one accounting standard namespace (or company-specific)
    if not namespaces_found:
        return facts

    # Search for revenue concepts in US GAAP, IFRS, and company-specific namespaces
    facts_before = len(facts)
    concepts_found = []

    for concept_name in revenue_concepts:
        concept_facts_count = 0
        for taxonomy in ('us-gaap', 'ifrs-full', 'company'):
            if taxonomy not in namespaces_found:
                continue
            for elem in xml_root.iterfind(f".//{{{namespaces_found[taxonomy]}}}{concept_name}"):
                _process_revenue_element(elem, facts, contexts, concept_name, form)
                concept_facts_count += 1

        if concept_facts_count > 0:
            concepts_found.append(f"{concept_name}({concept_facts_count})")

    facts_added = len(facts) - facts_before
    if concepts_found:
        print(f"    ✓ Found {facts_added} facts from concepts: {', '.join(concepts_found[:3])}")
        if len(concepts_found) > 3:
            print(f"      ...and {len(concepts_found) - 3} more")
    else:
        print(f"    ⚠ No matching revenue concepts found in {form}")
        print(f"      Searched {len(revenue_concepts)} concepts: {', '.join(revenue_concepts[:5])}...")

    return facts


def _process_revenue_element(elem, facts, contexts, concept_name, form):
    ref = elem.get('contextRef')
    context = contexts.get(ref)
    if not ref or not context or not context['end_date']:
        return
    try:
        amount = float(elem.text)
    except (ValueError, TypeError):
        return

    base = dict(concept=concept_name, value=amount, form=form, start_date=context['start_date'],
                end_date=context['end_date'], segment=None, geography=None, segment_axis=None, geography_axis=None)
    segments = context.get('segments_by_axis', {})
    regions = context.get('geographies_by_axis', {})
    if not segments and not regions:
        facts.append(base)
    geo_axis, geo = next(iter(regions.items()), (None, None))
    for axis, segment in segments.items():
        facts.append(dict(base, segment=segment['segment'], segment_axis=axis, context_id=ref,
                          geography=geo, geography_axis=geo_axis))
    # Crosscuts contribute both segment and geography facts.
    for axis, name in regions.items():
        facts.append(dict(base, geography=name, geography_axis=axis))
