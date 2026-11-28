from collections import Counter
from datetime import timedelta

from .contracts import GullyInspectionWindowedPopulation, GullyInspectionEvidence, PermitRevisionWindow
from .vintages import index_gully_inspections, gully_inspection_first_arrival, match_silt_measurement, silt_measurement_index, gully_inspection_available_at
from ..settings import HISTORIC_SNAPSHOT_HOURS


def _phase_slot(gully_inspection_original, permit_revision_window):
    if gully_inspection_original.road_shift == 'current':
        return 'current', permit_revision_window.permit_revision_frozen_at
    inspected = gully_inspection_original.checked_at
    for start, stop, slot in (
        (None, permit_revision_window.sediment_estimate_fit_end, 'training'),
        (permit_revision_window.sediment_estimate_fit_end, permit_revision_window.occupancy_review_holdout_start, 'embargo'),
        (permit_revision_window.occupancy_review_holdout_start, permit_revision_window.occupancy_review_holdout_end, 'holdout'),
    ):
        if (start is None or start <= inspected) and inspected < stop:
            return slot, stop
    return 'outside_backcheck', None


def _resolve(ledger, permit_revision_window, evidence):
    signed = gully_inspection_first_arrival(ledger)
    if len({edition.road_shift for edition in ledger}) != 1:
        return 'mixed_phase_revision', None
    gully_inspection_partition, end_of_window = _phase_slot(signed, permit_revision_window)
    if gully_inspection_partition in ('embargo', 'outside_backcheck'):
        return gully_inspection_partition, None
    if gully_inspection_partition == 'current':
        latest = gully_inspection_available_at(ledger, end_of_window)
        return ('current', latest) if latest is not None else ('future_ticket', None)
    seal = signed.checked_at + timedelta(hours=HISTORIC_SNAPSHOT_HOURS)
    original = gully_inspection_available_at(ledger, min(seal, end_of_window))
    if original is None:
        return 'snapshot_absent', None
    silt_measurement, reason = match_silt_measurement(original, evidence, end_of_window)
    return (reason, None) if reason else (gully_inspection_partition, GullyInspectionEvidence(original, silt_measurement))


def reconstruct_gully_inspection_history(gully_inspections, silt_measurements, permit_revision_window: PermitRevisionWindow):
    cutoff_books = index_gully_inspections(gully_inspections)
    completed = silt_measurement_index(silt_measurements)
    counters = Counter()
    bindings = {stage: [] for stage in ('training', 'holdout', 'current')}
    for gully_inspection_identity in sorted(cutoff_books):
        section, silt_measurement_evidence = _resolve(cutoff_books[gully_inspection_identity], permit_revision_window, completed)
        if silt_measurement_evidence is None:
            counters[section] += 1
        else:
            bindings[section].append(silt_measurement_evidence)
    for side in ('training', 'holdout'):
        bindings[side].sort(key=lambda pair: (pair.gully_inspection.checked_at, pair.gully_inspection.key))
    return GullyInspectionWindowedPopulation(*(tuple(bindings[role]) for role in ('training', 'holdout', 'current')), dict(counters), permit_revision_window)


def trace_permit_revision(gully_inspection_population: GullyInspectionWindowedPopulation, key: str):
    for role, items in [('training', gully_inspection_population.sediment_estimate_training), ('holdout', gully_inspection_population.occupancy_review_holdout)]:
        for pair in items:
            if pair.gully_inspection.key == key:
                return {
                    'role': role, 'revision': pair.gully_inspection.inspection_revision,
                    'snapshot_received': pair.gully_inspection.permit_received.isoformat(),
                    'receipt_received': pair.silt_measurement.permit_received.isoformat(),
                    'known_target': pair.target,
                }
    for item in gully_inspection_population.active_gully_inspections:
        if item.key == key:
            return {'role': 'current', 'revision': item.inspection_revision, 'snapshot_received': item.permit_received.isoformat()}
    return None


def gully_inspection_offered_versions(gully_inspection_population, gully_inspections, key):
    sweep_schedule_selected = trace_permit_revision(gully_inspection_population, key)
    events = []
    for row in sorted((r for r in gully_inspections if r.key == key), key=lambda item: (item.permit_received, item.inspection_revision)):
        if row.permit_received > gully_inspection_population.permit_revision_window.permit_revision_frozen_at:
            continue
        events.append({'revision': row.inspection_revision, 'received_at': row.permit_received.isoformat(),
                       'observed_at': row.checked_at.isoformat(), 'locked': row.excavation_overlap,
                       'selected': sweep_schedule_selected is not None and sweep_schedule_selected['revision'] == row.inspection_revision})
    return events


def gully_inspection_dispatch_history(gully_inspection_population, gully_inspections, carriageway, limit=18):
    if limit < 1 or limit > 50:
        raise ValueError('invalid_history_limit')
    candidates = sorted((row for row in gully_inspections if row.road_shift == 'history' and row.carriageway == carriageway),
                        key=lambda row: row.checked_at, reverse=True)
    rows = []
    for row in candidates[:limit]:
        known = next((pair for pair in (*gully_inspection_population.sediment_estimate_training, *gully_inspection_population.occupancy_review_holdout) if pair.gully_inspection.key == row.key), None)
        rows.append({'key': row.key, 'observed_at': row.checked_at.isoformat(),
                     'revision': row.inspection_revision, 'status': 'matured' if known else 'waiting_evidence',
                     'cohort': row.road_class, 'impact': row.flooding_rank})
    return {'area': carriageway, 'rows': rows}


def compare_permit_revisions(first, second):
    if first.key != second.key:
        raise ValueError('different_work_orders')
    if second.inspection_revision <= first.inspection_revision:
        raise ValueError('revision_not_forward')
    def tracked(ticket):
        return {'area': ticket.carriageway, 'cohort': ticket.road_class, 'demand': ticket.crew_units, 'impact': ticket.flooding_rank,
                'locked': ticket.excavation_overlap, 'clearance': ticket.road_clear, 'phase': ticket.road_shift}
    prior, later = tracked(first), tracked(second)
    differences = [{'field': field, 'before': initial, 'after': later[field]}
                   for field, initial in prior.items() if initial != later[field]]
    if first.values != second.values:
        differences.append({'field': 'readings', 'before': len(first.values), 'after': len(second.values)})
    created, gully_inspection_received = second.checked_at - first.checked_at, second.permit_received - first.permit_received
    return {'key': first.key, 'from': first.inspection_revision, 'to': second.inspection_revision, 'changes': differences,
            'observed_gap_hours': round(created.total_seconds() / 3600, 6),
            'received_gap_hours': round(gully_inspection_received.total_seconds() / 3600, 6),
            'corrects_after_entry': gully_inspection_received > created}
