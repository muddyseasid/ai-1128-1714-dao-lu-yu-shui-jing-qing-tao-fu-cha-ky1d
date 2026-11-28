from collections import defaultdict
from math import fsum

from .service import estimate_gully_inspection_batch


def group_effect(sediment_estimate_fit, gully_inspections, chosen):
    rows = tuple(gully_inspections)
    if len(rows) < 4:
        raise ValueError('too_few_spot_rows')
    estimates = estimate_gully_inspection_batch(sediment_estimate_fit, (row for row in rows))
    buckets = defaultdict(list)
    for row, estimate in zip(rows, estimates, strict=True):
        buckets[row.road_class].append(estimate.value - estimate.sediment_estimate_baseline)
    result = []
    for road_class in sorted(buckets):
        values = buckets[road_class]
        result.append({'cohort': road_class, 'rows': len(values), 'mean_shift': round(fsum(values) / len(values), 5)})
    ordered = {entry['cohort']: entry for entry in result}
    if chosen not in ordered:
        raise ValueError('unknown_spot_group')
    return {'chosen': chosen, 'groups': result, 'completed': ordered[chosen]['rows'] >= 2}
