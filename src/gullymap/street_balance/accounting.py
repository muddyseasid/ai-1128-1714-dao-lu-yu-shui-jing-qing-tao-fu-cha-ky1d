from collections import Counter, defaultdict
from math import fsum

from ..settings import HIGH_FIRST, TARGET_MAX, EXPOSURE_LIMIT
from .contracts import Readout


def sediment_estimate_observed_risk(value):
    return value if HIGH_FIRST else TARGET_MAX - value


def balance_sweep_schedule(sweep_schedule, sweep_schedule_capacity):
    statuses = [row.status for row in sweep_schedule.rows]
    admitted = tuple(row.propose_sweep_schedule_line for row in sweep_schedule.sweep_schedule_selected())
    if any(state not in ('held', 'scheduled', 'queued') for state in statuses):
        raise ValueError('invalid_decision_status')
    spent = sweep_schedule_capacity.total - sweep_schedule.remaining
    if spent != sum(job.crew_units for job in admitted) or not 0 <= spent <= sweep_schedule_capacity.total:
        raise ValueError('dispatch_capacity_mismatch')
    zone = Counter(job.carriageway for job in admitted)
    sweep_schedule_consumed = []
    for index, opening in enumerate(sweep_schedule_capacity.sweep_schedule_channels):
        ending = sweep_schedule.sweep_schedule_unused_channels[index]
        expected = opening - ending - sweep_schedule.sweep_schedule_protected_units[index]
        debit = sum(job.sweep_schedule_resource_units[index] for job in admitted)
        if ending < 0 or debit != expected:
            raise ValueError(f'channel_balance_mismatch:{index}')
        sweep_schedule_consumed.append(debit)
    if zone and zone.most_common(1)[0][1] > sweep_schedule_capacity.area_limit:
        raise ValueError('area_cap_mismatch')
    return {'counts': dict(scheduled=statuses.count('scheduled'), held=statuses.count('held'), queued=statuses.count('queued')),
            'capacity': sweep_schedule_capacity.total, 'spent': spent, 'unused': sweep_schedule.remaining,
            'channels_used': tuple(sweep_schedule_consumed), 'channels_remaining': sweep_schedule.sweep_schedule_unused_channels,
            'reserved': sweep_schedule.sweep_schedule_protected_units, 'opening': sweep_schedule_capacity.sweep_schedule_channels}


def settle_sweep_schedule(schedule, silt_measurement_outcomes):
    by_cohort = defaultdict(list)
    for issued in schedule.rows:
        request = issued.propose_sweep_schedule_line
        try:
            adverse_outcome = sediment_estimate_observed_risk(silt_measurement_outcomes[request.key])
        except KeyError as missing:
            raise ValueError('outcome_not_matched') from missing
        by_cohort[request.road_class].append((issued.status, adverse_outcome, request.flooding_rank))
    stats = {}
    uncovered = Counter()
    captured = []
    for category, items in by_cohort.items():
        high = [(state, value * weight) for state, value, weight in items if value >= EXPOSURE_LIMIT]
        served = [weighted for state, weighted in high if state == 'scheduled']
        uncovered.update(state for state, _ in high if state != 'scheduled')
        captured.extend(served)
        stats[category] = {'observed': len(items), 'high_risk': len(high), 'caught': len(served)}
    exposure_count = sum(rollup['high_risk'] for rollup in stats.values())
    return Readout(len(schedule.sweep_schedule_selected()), exposure_count, uncovered.total(), uncovered['held'],
                   round(fsum(captured), 4), stats)


def sweep_schedule_totals(sweep_schedule):
    districts = {}
    for row in sweep_schedule.rows:
        ticket = row.propose_sweep_schedule_line
        item = districts.setdefault(ticket.carriageway, {'scheduled': 0, 'held': 0, 'queued': 0, 'unserved_priority': 0.0,
                                                 'spent': 0, 'channel_use': [0] * len(ticket.sweep_schedule_resource_units)})
        item[row.status] += 1
        if row.status == 'scheduled':
            item['spent'] += ticket.crew_units
            for index, cost in enumerate(ticket.sweep_schedule_resource_units):
                item['channel_use'][index] += cost
        elif row.status == 'queued':
            item['unserved_priority'] += ticket.sweep_schedule_priority
    for item in districts.values():
        item['unserved_priority'] = round(item['unserved_priority'], 4)
    return dict(sorted(districts.items()))
