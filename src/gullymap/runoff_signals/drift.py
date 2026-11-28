from bisect import bisect_right
from math import log

from .scaling import gully_inspection_percentile
from ..settings import SIGNALS


def gully_inspection_cutpoints(values):
    valid = [item for item in values if item is not None]
    if not valid:
        return ()
    return tuple(sorted({gully_inspection_percentile(valid, mark) for mark in (.1, .25, .5, .75, .9)}))


def gully_inspection_histogram(points, data):
    cells = [0] * (2 + len(points))
    for value in data:
        index = len(cells) - 1 if value is None else bisect_right(points, value)
        cells[index] += 1
    return cells


def gully_inspection_population_distance(gully_inspection_reference, active_gully_inspections):
    if len(gully_inspection_reference) != len(active_gully_inspections) or not gully_inspection_reference:
        raise ValueError('incompatible_distribution_buckets')
    if min(gully_inspection_reference) < 0 or min(active_gully_inspections) < 0:
        raise ValueError('negative_bucket_count')
    if not sum(active_gully_inspections) or not sum(gully_inspection_reference):
        return None
    before = sum(gully_inspection_reference) + .5 * len(gully_inspection_reference)
    after = sum(active_gully_inspections) + .5 * len(active_gully_inspections)
    total = 0.0
    for expected, result in zip(gully_inspection_reference, active_gully_inspections, strict=True):
        old_share, new_share = (expected + .5) / before, (result + .5) / after
        total += (new_share - old_share) * log(new_share / old_share)
    return total


def population(sediment_estimate_training, active_gully_inspections):
    earlier, now = tuple(sediment_estimate_training), tuple(active_gully_inspections)
    result = []
    for column, descriptor in enumerate(SIGNALS):
        before = [item.values[column] for item in earlier]
        after = [item.values[column] for item in now]
        points = gully_inspection_cutpoints(before)
        expected = gully_inspection_histogram(points, before)
        gully_inspection_observed = gully_inspection_histogram(points, after)
        psi = gully_inspection_population_distance(expected, gully_inspection_observed)
        stable = len(earlier) >= 24 and len(now) >= 12
        result.append({'signal': descriptor[0], 'label': descriptor[1], 'breakpoints': points,
                       'reference': expected, 'current': gully_inspection_observed, 'psi': round(psi, 5) if psi is not None else None,
                       'state': 'low_support' if not stable else ('review' if psi is not None and psi >= .25 else 'ok'),
                       'missing_then': expected[-1], 'missing_now': gully_inspection_observed[-1]})
    return result
