from collections import Counter

from .contracts import SweepSchedule, SweepScheduleCapacity, SweepScheduleLine, SweepScheduleCandidate
from .domain import sweep_schedule_eligibility, prioritize, sweep_schedule_protected_units
from ..settings import MAX_AREA_SHARES


def propose_sweep_schedule_line(gully_inspection, occupancy_review, permit_revision_frozen_at, sediment_estimate_baseline=None):
    remaining = (gully_inspection.lane_access_until - permit_revision_frozen_at).total_seconds() / 3600
    sweep_schedule_resource_units, local_hold, rule, multiplier = sweep_schedule_eligibility(gully_inspection, remaining)
    sweep_schedule_protective_hold = ('custody_locked' if gully_inspection.excavation_overlap else 'missing_clearance' if not gully_inspection.road_clear
                       else 'missed_window' if remaining <= 0 else 'requires_evidence' if occupancy_review.requires_review
                       else local_hold)
    effect = occupancy_review.action_risk if sediment_estimate_baseline is None else sediment_estimate_baseline
    sweep_schedule_priority = prioritize(gully_inspection, remaining, sweep_schedule_resource_units, effect, multiplier)
    return SweepScheduleCandidate(gully_inspection.key, gully_inspection.carriageway, gully_inspection.road_class, sweep_schedule_resource_units, gully_inspection.crew_units, sweep_schedule_priority,
                  sweep_schedule_protective_hold, rule, round(remaining, 2), gully_inspection.flooding_rank)


class _ShiftLedger:
    def __init__(self, opening):
        self.protected = sweep_schedule_protected_units(opening)
        self.balances = [limit - hold for limit, hold in zip(opening.sweep_schedule_channels, self.protected, strict=True)]
        self.ticket_budget = opening.total
        self.max_area = opening.area_limit
        self.area_slots = Counter()
        self.group_slots = Counter()

    def try_assign(self, ticket):
        if ticket.crew_units > self.ticket_budget:
            return 'budget_exhausted'
        if ticket.road_class in MAX_AREA_SHARES and self.group_slots[ticket.road_class] >= MAX_AREA_SHARES[ticket.road_class]:
            return 'cohort_limit'
        if self.area_slots[ticket.carriageway] == self.max_area:
            return 'area_limit'
        bundle = tuple(balance - cost for balance, cost in zip(self.balances, ticket.sweep_schedule_resource_units, strict=True))
        for channel, residual in enumerate(bundle):
            if residual < 0:
                return f'channel_exhausted:{channel}'
        self.balances[:] = bundle
        self.ticket_budget -= ticket.crew_units
        self.area_slots[ticket.carriageway] += 1
        self.group_slots[ticket.road_class] += 1
        return 'assigned'


def prepare_sweep_schedule(sweep_schedule_candidates, sweep_schedule_capacity):
    sweep_schedule_candidates = tuple(sweep_schedule_candidates)
    candidates = {ticket.key: ticket for ticket in sweep_schedule_candidates}
    if len(sweep_schedule_candidates) != len(candidates):
        raise ValueError('duplicate_dispatch_key')
    ledger = _ShiftLedger(sweep_schedule_capacity)
    queue = sorted(candidates.values(), key=lambda ticket: (-ticket.sweep_schedule_priority, ticket.sweep_schedule_hours_left, ticket.key))
    sweep_schedule_items = []
    for ticket in queue:
        if ticket.sweep_schedule_hold_reason:
            sweep_schedule_items.append(SweepScheduleLine(ticket, 'held', ticket.sweep_schedule_hold_reason))
            continue
        ruling = ledger.try_assign(ticket)
        sweep_schedule_items.append(SweepScheduleLine(ticket, 'scheduled' if ruling == 'assigned' else 'queued', ruling))
    return SweepSchedule(tuple(sweep_schedule_items), ledger.ticket_budget, tuple(ledger.balances), ledger.protected)


def scenario(sweep_schedule_candidates, regular: SweepScheduleCapacity, amended: SweepScheduleCapacity):
    original, proposed = prepare_sweep_schedule(sweep_schedule_candidates, regular), prepare_sweep_schedule(sweep_schedule_candidates, amended)
    sediment_estimate_baseline = {row.propose_sweep_schedule_line.key: row for row in original.rows}
    moved = []
    for row in proposed.rows:
        before = sediment_estimate_baseline[row.propose_sweep_schedule_line.key]
        if (before.status, before.reason) == (row.status, row.reason):
            continue
        moved.append({'key': row.propose_sweep_schedule_line.key, 'area': row.propose_sweep_schedule_line.carriageway,
                      'was': before.status, 'now': row.status, 'before_reason': before.reason,
                      'new_reason': row.reason, 'demand': row.propose_sweep_schedule_line.crew_units})
    return {
        'initial': regular.total, 'proposed': amended.total, 'changes': moved,
        'before_scheduled': len(original.sweep_schedule_selected()), 'after_scheduled': len(proposed.sweep_schedule_selected()),
        'in': [row['key'] for row in moved if row['now'] == 'scheduled' and row['was'] != 'scheduled'],
        'out': [row['key'] for row in moved if row['now'] != 'scheduled' and row['was'] == 'scheduled'],
    }


def sweep_schedule_unmet(sweep_schedule_candidates, sweep_schedule):
    accepted = {row.propose_sweep_schedule_line.key: row for row in sweep_schedule.rows}
    findings = []
    for item in sorted(sweep_schedule_candidates, key=lambda ticket: (-ticket.sweep_schedule_priority, ticket.key)):
        if accepted[item.key].status == 'scheduled':
            continue
        for nearby in sweep_schedule_candidates:
            if nearby.key == item.key or nearby.carriageway != item.carriageway or accepted[nearby.key].status != 'scheduled':
                continue
            if nearby.sweep_schedule_priority > item.sweep_schedule_priority and item.sweep_schedule_resource_units[2] < nearby.sweep_schedule_resource_units[2]:
                findings.append({'blocked': item.key, 'used': nearby.key, 'area': nearby.carriageway,
                                 'priority_gap': round(nearby.sweep_schedule_priority - item.sweep_schedule_priority, 4),
                                 'channel_gap': [used - blocked for used, blocked in zip(nearby.sweep_schedule_resource_units, item.sweep_schedule_resource_units)]})
                break
    return findings[:20]
