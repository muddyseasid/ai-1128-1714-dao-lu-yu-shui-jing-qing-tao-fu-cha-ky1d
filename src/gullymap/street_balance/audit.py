from collections import defaultdict
from math import fsum


def sweep_schedule_channel_summary(sweep_schedule):
    opening = sweep_schedule.sweep_schedule_unused_channels
    if len(opening) != 3:
        raise ValueError('unexpected_channel_count')
    accepted = sweep_schedule.sweep_schedule_selected()
    used = [sum(row.propose_sweep_schedule_line.sweep_schedule_resource_units[index] for row in accepted) for index in range(3)]
    result = []
    for index, name in enumerate(('primary', 'secondary', 'transport')):
        left = opening[index]
        result.append({'channel': name, 'used': used[index], 'reserved': sweep_schedule.sweep_schedule_protected_units[index],
                       'remaining': left, 'opening': used[index] + left + sweep_schedule.sweep_schedule_protected_units[index]})
    return result


def order_key(sweep_schedule_priority, hours, key):
    if hours < 0:
        raise ValueError('negative_dispatch_window')
    return (-sweep_schedule_priority, hours, key)


def sediment_estimate_exposure_by_group(rows, silt_measurement_outcomes):
    groups = defaultdict(list)
    for row in rows:
        if row.propose_sweep_schedule_line.key not in silt_measurement_outcomes:
            raise ValueError('outcome_not_matched')
        groups[row.propose_sweep_schedule_line.road_class].append((row.status, silt_measurement_outcomes[row.propose_sweep_schedule_line.key], row.propose_sweep_schedule_line.flooding_rank))
    result = {}
    for name, values in groups.items():
        total = len(values)
        accepted = sum(status == 'scheduled' for status, _, _ in values)
        weighted = fsum(risk * flooding_rank for status, risk, flooding_rank in values if status == 'scheduled')
        result[name] = {'orders': total, 'accepted': accepted,
                        'share': round(accepted / total, 5),
                        'weighted_risk': round(weighted, 3)}
    return result


def decision_lag(first_available, released_at):
    if released_at < first_available:
        raise ValueError('release_before_availability')
    return round((released_at - first_available).total_seconds() / 3600, 4)
