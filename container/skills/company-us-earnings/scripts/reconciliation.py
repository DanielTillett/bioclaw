"""Reconcile reported revenue across business axes, geographies and fiscal periods."""

import re
from difflib import SequenceMatcher
from typing import Dict, Tuple, Optional, Set
from collections import defaultdict

# Import helper functions from xbrl_parser module
from xbrl_parser import (
    normalize_segment_name,
    convert_cumulative_to_quarterly,
    get_quarter_label
)


def detect_geographic_hierarchy(geographic_data):
    """
    Detect geographic hierarchy and add parent/child relationships.

    Identifies patterns like:
    - US + Non US = Total (top-level split)
    - Europe, Asia Pacific, Western Hemisphere = Non US breakdown (sub-regions)

    Args:
        geographic_data: Dict of {geo_name: {latest_revenue, quarters, ...}}

    Returns:
        Dict with added 'hierarchy' field indicating level and parent
    """
    if not geographic_data or len(geographic_data) <= 2:
        return geographic_data

    # Get latest revenues for hierarchy detection
    geo_revenues = {name: data.get('latest_revenue', 0) for name, data in geographic_data.items()}

    # Common top-level patterns (US vs Non-US, Domestic vs International)
    top_level_patterns = [
        ('US', 'Non Us'),
        ('United States', 'Non United States'),
        ('Domestic', 'International'),
        ('U S', 'Non U S'),
        ('Americas', 'Non Americas'),
    ]

    # Detect if we have a US/Non-US split
    us_region = None
    non_us_region = None
    sub_regions = []

    for geo_name in geo_revenues.keys():
        geo_lower = geo_name.lower().replace('-', ' ').replace('_', ' ')

        # Check for US/Domestic
        if geo_lower in ['us', 'u s', 'united states', 'domestic', 'americas']:
            us_region = geo_name
        # Check for Non-US/International (must contain "non" or be "international")
        elif 'non' in geo_lower or geo_lower == 'international':
            non_us_region = geo_name
        else:
            # Potential sub-region
            sub_regions.append(geo_name)

    # Validate hierarchy: sub-regions should sum to Non-US (within tolerance)
    if us_region and non_us_region and sub_regions:
        non_us_value = geo_revenues.get(non_us_region, 0)
        sub_region_sum = sum(geo_revenues.get(sr, 0) for sr in sub_regions)

        # Check if sub-regions are children of Non-US (within 5% tolerance)
        if non_us_value > 0:
            variance_pct = abs(non_us_value - sub_region_sum) / non_us_value * 100
            is_hierarchy = variance_pct < 5

            if is_hierarchy:
                # Mark hierarchy levels
                for geo_name, data in geographic_data.items():
                    if geo_name == us_region:
                        data['hierarchy'] = {'level': 'top', 'parent': None, 'group': 'primary'}
                    elif geo_name == non_us_region:
                        data['hierarchy'] = {'level': 'top', 'parent': None, 'group': 'primary'}
                    elif geo_name in sub_regions:
                        data['hierarchy'] = {'level': 'sub', 'parent': non_us_region, 'group': 'sub_regions'}

                return geographic_data

    # No clear hierarchy detected - mark all as top-level
    for geo_name, data in geographic_data.items():
        data['hierarchy'] = {'level': 'top', 'parent': None, 'group': 'flat'}

    return geographic_data


def _dedup_similar_segments(segments_dict):
    """Merge near-identical segment names (e.g., 'Service' vs 'Services').

    When both singular and plural forms exist with similar values,
    keep the one with the longer name (more specific) and discard the other.
    """
    if len(segments_dict) <= 1:
        return segments_dict

    names = list(segments_dict.keys())
    to_remove = set()

    for i, name_a in enumerate(names):
        if name_a in to_remove:
            continue
        for name_b in names[i + 1:]:
            if name_b in to_remove:
                continue
            a_lower = name_a.lower().strip()
            b_lower = name_b.lower().strip()
            # Check if one is the plural of the other (or vice versa)
            is_plural_pair = (
                a_lower + 's' == b_lower or
                b_lower + 's' == a_lower or
                a_lower + 'es' == b_lower or
                b_lower + 'es' == a_lower
            )
            if is_plural_pair:
                # Keep the longer name (more specific), remove the shorter
                if len(name_a) >= len(name_b):
                    to_remove.add(name_b)
                else:
                    to_remove.add(name_a)

    if to_remove:
        return {k: v for k, v in segments_dict.items() if k not in to_remove}
    return segments_dict


def detect_rollup_segments(segments_dict, consolidated_revenue, tolerance_pct=5):
    """
    Detect and filter out rollup/aggregate segments that create double-counting.

    A segment is identified as a rollup if:
    1. Its name contains rollup keywords (Total, Gross, Net Product, etc.)
    2. Its value approximately equals the sum of other segments (hierarchical parent)
    3. Removing it improves reconciliation with consolidated revenue (greedy elimination)

    Args:
        segments_dict: Dictionary of {segment_name: revenue_value}
        consolidated_revenue: Total consolidated revenue for validation
        tolerance_pct: Tolerance percentage for sum-equals detection

    Returns:
        dict: Filtered segments with rollups removed
    """
    if not segments_dict or len(segments_dict) <= 1:
        return segments_dict

    # Step 0: Deduplicate near-identical segment names (e.g., "Service" vs "Services")
    segments_dict = _dedup_similar_segments(segments_dict)

    # Step 1: Identify potential rollups by keyword
    rollup_keywords = ['total', 'reportables', 'gross', 'net product', 'net sales', 'consolidated',
                       'sales revenue', 'all other', 'combined', 'brands', ' other']

    potential_rollups = {}
    potential_components = {}

    for seg_name, value in segments_dict.items():
        seg_lower = seg_name.lower()
        if any(keyword in seg_lower for keyword in rollup_keywords):
            potential_rollups[seg_name] = value
        else:
            potential_components[seg_name] = value

    # Step 2: Simple strategy - if variance with components-only is better, use it
    result = segments_dict
    if potential_components:
        component_sum = sum(potential_components.values())
        component_variance_pct = abs(consolidated_revenue - component_sum) / max(consolidated_revenue, 1) * 100

        original_sum = sum(segments_dict.values())
        original_variance_pct = abs(consolidated_revenue - original_sum) / max(consolidated_revenue, 1) * 100

        # If removing rollups significantly improves variance, use components only
        if component_variance_pct < original_variance_pct * 0.5:  # At least 50% improvement
            result = potential_components

    # Step 3: Greedy elimination of hierarchical parents
    # If segment total significantly exceeds consolidated revenue (>30% over),
    # iteratively remove whichever segment's removal most improves reconciliation.
    # This catches parent categories (e.g., "Cardiometabolic Health" parent of
    # "Mounjaro", "Jardiance", etc.) that aren't caught by keyword filtering.
    total = sum(result.values())
    if consolidated_revenue > 0:
        variance = abs(total - consolidated_revenue) / consolidated_revenue * 100
    else:
        return result

    if variance > 30 and total > consolidated_revenue * 1.3 and len(result) > 2:
        filtered = dict(result)
        removed = []

        while len(filtered) > 2:
            best_removal = None
            best_new_variance = variance

            for seg_name, seg_value in filtered.items():
                new_total = total - seg_value
                new_variance = abs(new_total - consolidated_revenue) / consolidated_revenue * 100
                if new_variance < best_new_variance:
                    best_new_variance = new_variance
                    best_removal = seg_name

            # Only remove if it gives at least 20% improvement in variance
            if best_removal and best_new_variance < variance * 0.8:
                removed.append(best_removal)
                total -= filtered[best_removal]
                del filtered[best_removal]
                variance = best_new_variance

                # Stop if we've reached acceptable variance
                if variance <= tolerance_pct:
                    break
            else:
                break

        # Only use filtered result if it's meaningfully better
        final_variance = abs(sum(filtered.values()) - consolidated_revenue) / consolidated_revenue * 100
        original_variance = abs(sum(result.values()) - consolidated_revenue) / consolidated_revenue * 100
        if final_variance < original_variance * 0.5 and len(filtered) >= 2:
            result = filtered

    # Step 4: Single-segment overlap detection for small overages
    # When the segment total slightly exceeds consolidated revenue (e.g., 2-30% over),
    # check if removing a single small segment brings variance very close to zero.
    # This catches legacy/parent segments that overlap with renamed successors
    # (e.g., JNJ "Pharmaceutical" overlapping with "Innovative Medicine").
    total = sum(result.values())
    if consolidated_revenue > 0 and len(result) > 2:
        variance = abs(total - consolidated_revenue) / consolidated_revenue * 100
        # Only apply when total overshoots (segments sum to MORE than consolidated)
        # and variance is non-trivial but below the greedy threshold
        if 1.0 < variance <= 30.0 and total > consolidated_revenue:
            best_removal = None
            best_new_variance = variance

            for seg_name, seg_value in result.items():
                new_total = total - seg_value
                new_variance = abs(new_total - consolidated_revenue) / consolidated_revenue * 100
                if new_variance < best_new_variance:
                    best_new_variance = new_variance
                    best_removal = seg_name

            # Remove only if:
            # 1. New variance is under 1% (near-perfect reconciliation)
            # 2. The removed segment is small relative to total (<15% of total)
            #    This prevents removing a legitimate large segment
            # 3. Improvement is at least 60% better
            if (best_removal and
                    best_new_variance < 1.0 and
                    result[best_removal] / total < 0.15 and
                    best_new_variance < variance * 0.4):
                filtered = {k: v for k, v in result.items() if k != best_removal}
                if len(filtered) >= 2:
                    result = filtered

    return result


def get_prior_year_quarter_label(quarter_label):
    """Get the prior year's quarter label.

    Args:
        quarter_label: Quarter label like 'FY2024 Q1'

    Returns:
        Prior year quarter label like 'FY2023 Q1'
    """
    # Parse the quarter label (format: FY2024 Q1)
    match = re.match(r'FY(\d{4})\s+(Q\d)', quarter_label)
    if match:
        year = int(match.group(1))
        quarter = match.group(2)
        return f"FY{year - 1} {quarter}"
    return None


def _overlaps(name, value, existing):
    aliases = [('pharmaceutical', 'innovative medicine'), ('medical devices', 'med tech'), ('medtech', 'med tech')]
    for other, amount in existing.items():
        if abs(value - amount) / amount * 100 < 5:
            return True
        for old, new in aliases:
            if ((old in other.lower() and new in name.lower()) or
                    (new in other.lower() and old in name.lower())):
                return True
    return False


def get_best_axis_for_period(all_segment_data, period, consolidated_revenue, axis_priority_map, fiscal_year_end, use_subsegments=False):
    if consolidated_revenue <= 0:
        return None, {}, 100.0

    groups = defaultdict(dict)
    for key, series in all_segment_data.items():
        if key.endswith('|OI'):
            continue
        value = convert_cumulative_to_quarterly(series, fiscal_year_end).get(period, 0)
        if value > 0:
            name, axis = key.rsplit('|', 1) if '|' in key else (key, '')
            groups[axis][name] = value
    if not groups:
        return None, {}, 100.0

    def variance(total):
        return abs(total - consolidated_revenue) / consolidated_revenue * 100

    def rank(axis):
        priority = axis_priority_map.get(axis.split(':')[-1], 99)
        return priority, -len(groups[axis])

    totals = {axis: sum(items.values()) for axis, items in groups.items()}
    errors = {axis: variance(value) for axis, value in totals.items()}
    eligible = [axis for axis, items in groups.items() if len(items) >= 2]
    best = None
    if use_subsegments:
        best = min((axis for axis in eligible if errors[axis] < 50), key=rank, default=None)
    else:
        for axis in eligible:
            gap = errors[axis] - errors[best] if best is not None else float('-inf')
            if gap < -1 or (abs(gap) < 1 and rank(axis)[0] < rank(best)[0]):
                best = axis
        if best is None or errors[best] > 30:
            best = next((axis for axis, items in groups.items()
                         if 'StatementBusinessSegmentsAxis' in axis.split(':')[-1]
                         and len(items) <= 4 and totals[axis] > 1_000_000_000), best)
        if best is not None and len(groups[best]) > 20:
            best = next((axis for axis, items in groups.items()
                         if axis.split(':')[-1] in ('StatementBusinessSegmentsAxis', 'SegmentsAxis')
                         and len(items) == 1), best)
    if best is None:
        best = min(groups, key=rank)
    selected, total, error = groups[best], totals[best], errors[best]
    if error <= 10 or len(groups) == 1:
        return best, selected, error

    # A restructuring can spread complementary segments over several axes.
    combined = selected.copy()
    for axis, items in groups.items():
        if axis == best:
            continue
        for name, value in items.items():
            if _overlaps(name, value, combined):
                continue
            candidate = variance(total + value)
            if candidate < error:
                combined[name] = value
                total += value
                error = candidate
    if len(combined) > len(selected):
        return 'COMBINED', combined, error
    return best, selected, error


def build_segment_fingerprints(all_segment_data, consolidated_revenue_quarterly, periods, fiscal_year_end):
    """Build fingerprints for each segment in each period for smart matching.

    A fingerprint contains: revenue, % of total, segment name
    This allows matching segments across restructurings when names change.

    Args:
        all_segment_data: Dict of segment_key -> {period -> revenue}
        consolidated_revenue_quarterly: Dict of period -> consolidated revenue
        periods: List of period dates
        fiscal_year_end: Fiscal year end in MMDD format

    Returns:
        Dict of quarter_label -> {segment_name -> {'revenue': float, 'pct_of_total': float}}
    """
    fingerprints = defaultdict(dict)

    for segment_key, period_data in all_segment_data.items():
        # Skip operating income entries
        if segment_key.endswith('|OI'):
            continue

        # Extract segment name from key (format: "SegmentName|Axis")
        segment_name = segment_key.split('|')[0] if '|' in segment_key else segment_key

        for period, revenue in period_data.items():
            if revenue <= 0:
                continue

            quarter_label = get_quarter_label(period, fiscal_year_end)
            consolidated_rev = consolidated_revenue_quarterly.get(period, 0)

            pct_of_total = (revenue / consolidated_rev * 100) if consolidated_rev > 0 else 0

            fingerprints[quarter_label][segment_name] = {
                'revenue': revenue,
                'pct_of_total': pct_of_total,
                'period': period
            }

    return fingerprints


def _name_similarity(name_a: str, name_b: str) -> float:
    """Calculate name similarity between two segment names.

    Uses SequenceMatcher ratio on lowercased names. Also checks for
    substring containment (one name contained in the other) which handles
    cases like 'Oncology' -> 'Oncology Products'.

    Returns:
        Float between 0.0 and 1.0 indicating similarity.
    """
    a_lower = name_a.strip().lower()
    b_lower = name_b.strip().lower()

    # Exact match (case-insensitive)
    if a_lower == b_lower:
        return 1.0

    # Substring containment: "Oncology" in "Oncology Products" => high similarity
    if a_lower in b_lower or b_lower in a_lower:
        # Scale by length ratio so very short substrings don't over-match
        shorter = min(len(a_lower), len(b_lower))
        longer = max(len(a_lower), len(b_lower))
        if shorter >= 3 and shorter / longer >= 0.4:
            return 0.85

    return SequenceMatcher(None, a_lower, b_lower).ratio()


def find_matching_segment(current_segment, current_fingerprint, prior_quarter_fingerprints,
                          already_matched_segments, tolerance_pct=15.0, tolerance_revenue_ratio=0.35,
                          min_name_similarity=0.55):
    missing = (None, None, None)
    revenue = (current_fingerprint or {}).get('revenue', 0)
    if not prior_quarter_fingerprints or revenue <= 0:
        return missing
    if current_segment in prior_quarter_fingerprints:
        return current_segment, 'high', {'match_type': 'exact_name'}

    best, best_score = missing, float('inf')
    for name, prior in prior_quarter_fingerprints.items():
        if name in already_matched_segments or prior.get('revenue', 0) <= 0:
            continue
        similarity = _name_similarity(current_segment, name)
        if similarity < min_name_similarity:
            continue
        share = abs(current_fingerprint.get('pct_of_total', 0) - prior.get('pct_of_total', 0))
        ratio = revenue / prior['revenue']
        change = abs(1 - ratio)
        if share > tolerance_pct or change > tolerance_revenue_ratio:
            continue
        score = share * 2 + change * 100 + (1 - similarity) * 50
        if score < best_score:
            best_score = score
            confidence = 'medium' if share <= 5 and change <= 0.15 and similarity >= 0.7 else 'low'
            best = name, confidence, {
                'match_type': 'fingerprint', 'pct_diff': share, 'revenue_ratio': ratio,
                'name_similarity': similarity, 'score': score,
            }
    return best


def calculate_yoy_with_smart_matching(current_segment, current_revenue, current_pct_of_total,
                                       current_quarter_label, segment_fingerprints,
                                       revenue_series, quarter_label_to_period,
                                       segment_match_cache,
                                       anomaly_threshold_high=200, anomaly_threshold_low=-60):
    label = get_prior_year_quarter_label(current_quarter_label)
    period = quarter_label_to_period.get(label) if label else None
    if not period:
        return None, None, None

    def growth(prior):
        return (current_revenue - prior) / prior * 100

    previous = revenue_series.get(period, 0)
    if previous > 0:
        change = growth(previous)
        unusual = change > anomaly_threshold_high or change < anomaly_threshold_low
        return change, 'anomaly' if unusual else 'high', current_segment

    prior = segment_fingerprints.get(label, {})
    if not prior:
        return None, None, None
    name = segment_match_cache.get(current_segment)
    confidence = 'medium'
    if not name or prior.get(name, {}).get('revenue', 0) <= 0:
        fingerprint = {'revenue': current_revenue, 'pct_of_total': current_pct_of_total}
        name, confidence, _ = find_matching_segment(
            current_segment, fingerprint, prior, set(segment_match_cache.values()))
        if not name or not confidence:
            return None, None, None
        segment_match_cache[current_segment] = name
    previous = prior[name].get('revenue', 0)
    return (growth(previous), confidence, name) if previous > 0 else (None, None, None)
