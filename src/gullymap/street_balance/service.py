from collections import defaultdict

from ..sweep_permits.contracts import SweepScheduleCapacity
from ..sweep_permits.service import prepare_sweep_schedule, propose_sweep_schedule_line
from ..gully_holdout.service import review_sediment_estimate as make_decision
from ..fill_boost.service import estimate_gully_inspection_batch
from .accounting import sediment_estimate_observed_risk, balance_sweep_schedule, settle_sweep_schedule
from .contracts import Comparison, Readout


def sweep_schedule_replay_shift(gully_inspection_observed):
    """市场许可班和巡检日。"""
    permit_revision_stamp = gully_inspection_observed.checked_at
    return (permit_revision_stamp.date(), gully_inspection_observed.road_class.startswith('集市'))


def sweep_schedule_replay_batches(sediment_estimate_fit, occupancy_review_report, gully_inspection_history, sweep_schedule_capacity):
    batch = tuple(gully_inspection_history)
    scores = estimate_gully_inspection_batch(sediment_estimate_fit, [entry.gully_inspection for entry in batch])
    route_books = {}
    for example, estimate in zip(batch, scores, strict=True):
        route_key = sweep_schedule_replay_shift(example.gully_inspection)
        route_books.setdefault(route_key, []).append((example, estimate))
    for route in sorted(route_books):
        claims = route_books[route]
        anchor = max(example.gully_inspection.permit_received for example, _ in claims)
        labels = {example.gully_inspection.key: example.target for example, _ in claims}
        decisions = [(example.gully_inspection, estimate, make_decision(example.gully_inspection, estimate, occupancy_review_report))
                     for example, estimate in claims]
        predicted = prepare_sweep_schedule((propose_sweep_schedule_line(entry, decision, anchor) for entry, _, decision in decisions), sweep_schedule_capacity)
        gully_inspection_reference = prepare_sweep_schedule((propose_sweep_schedule_line(entry, decision, anchor, sediment_estimate_observed_risk(estimate.sediment_estimate_baseline))
                              for entry, estimate, decision in decisions), sweep_schedule_capacity)
        for schedule in (predicted, gully_inspection_reference):
            balance_sweep_schedule(schedule, sweep_schedule_capacity)
        yield predicted, gully_inspection_reference, labels


def _aggregate(readouts):
    gully_inspection_population = defaultdict(lambda: defaultdict(int))
    for sheet in readouts:
        for group, counters in sheet.per_group.items():
            for name, delta in counters.items():
                gully_inspection_population[group][name] += delta
    return Readout(sum(sheet.sweep_schedule_selected for sheet in readouts), sum(sheet.exposed for sheet in readouts),
                   sum(sheet.missed for sheet in readouts), sum(sheet.held_exposure for sheet in readouts),
                   round(sum(sheet.value for sheet in readouts), 4), {key: dict(value) for key, value in gully_inspection_population.items()})


def compare(sediment_estimate_fit, occupancy_review_report, gully_inspection_history, sweep_schedule_capacity):
    sediment_estimate_model, sediment_estimate_baseline, gained, lost = [], [], set(), set()
    for sediment_estimate, prior, outcome in sweep_schedule_replay_batches(sediment_estimate_fit, occupancy_review_report, gully_inspection_history, sweep_schedule_capacity):
        sediment_estimate_model.append(settle_sweep_schedule(sediment_estimate, outcome))
        sediment_estimate_baseline.append(settle_sweep_schedule(prior, outcome))
        a = {row.propose_sweep_schedule_line.key for row in sediment_estimate.sweep_schedule_selected()}
        b = {row.propose_sweep_schedule_line.key for row in prior.sweep_schedule_selected()}
        gained.update(a - b)
        lost.update(b - a)
    return Comparison(_aggregate(sediment_estimate_model), _aggregate(sediment_estimate_baseline), tuple(sorted(lost)), tuple(sorted(gained)))


def districts(sweep_schedule):
    from .accounting import sweep_schedule_totals
    return sweep_schedule_totals(sweep_schedule)


def sweep_schedule_budget_curve(sediment_estimate_fit, occupancy_review_report, gully_inspection_history, maximum=30, step=5):
    if not 0 < maximum <= 150 or step < 1:
        raise ValueError('invalid_curve_range')
    curve = []
    for amount in range(0, maximum + 1, step):
        result = compare(sediment_estimate_fit, occupancy_review_report, gully_inspection_history, SweepScheduleCapacity(amount, tuple([amount * 3] * 3), 6)).json()
        curve.append({'budget': amount, 'selected': result['model']['selected'], 'exposed': result['model']['exposed'],
                      'missed': result['model']['missed'], 'value': result['model']['value'],
                      'delta': result['delta']})
    return curve


def operations_readout(sweep_schedule, silt_measurement_outcomes):
    from .audit import sweep_schedule_channel_summary, sediment_estimate_exposure_by_group, order_key
    accepted = sweep_schedule.sweep_schedule_selected()
    ordered = sorted(
        (order_key(row.propose_sweep_schedule_line.sweep_schedule_priority, row.propose_sweep_schedule_line.sweep_schedule_hours_left, row.propose_sweep_schedule_line.key) for row in accepted)
    )
    return {'channels': sweep_schedule_channel_summary(sweep_schedule), 'groups': sediment_estimate_exposure_by_group(sweep_schedule.rows, silt_measurement_outcomes),
            'first_scheduled': ordered[0][2] if ordered else None,
            'last_scheduled': ordered[-1][2] if ordered else None}


def sweep_schedule_physical_readout(gully_inspection, estimate, assignment, gully_inspection_reference):
    from .physical_cost import sweep_schedule_dispatch_evidence
    centers = tuple(scale.center for scale in gully_inspection_reference.gully_inspection_scales)
    return sweep_schedule_dispatch_evidence(gully_inspection, estimate, assignment.propose_sweep_schedule_line.sweep_schedule_resource_units, centers, assignment.status != 'held')
