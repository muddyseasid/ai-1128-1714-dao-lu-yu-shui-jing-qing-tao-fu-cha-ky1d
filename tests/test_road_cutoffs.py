from dataclasses import replace
from datetime import timedelta

import pytest

from gullymap.gully_inspections.contracts import SiltMeasurement
from gullymap.gully_inspections.service import load_gully_inspection_packet
from gullymap.road_cutoffs.contracts import PermitRevisionWindow
from gullymap.road_cutoffs.service import reconstruct_gully_inspection_history
from gullymap.workflow import ROOT


def test_trap_41_future_revision_is_not_visible(sweep_schedule_desk, visible):
    # TRAP-41
    later = replace(visible, inspection_revision=visible.inspection_revision + 1, permit_received=sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at + timedelta(seconds=1))
    result = reconstruct_gully_inspection_history([visible, later], [], sweep_schedule_desk.permit_revision_window)
    assert result.active_gully_inspections == (visible,)
    now = replace(later, permit_received=sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at)
    result = reconstruct_gully_inspection_history([visible, now], [], sweep_schedule_desk.permit_revision_window)
    assert result.active_gully_inspections == (now,)


def test_trap_42_training_label_at_cutoff_is_mature(sweep_schedule_desk):
    # TRAP-42
    sample = sweep_schedule_desk.gully_inspection_population.sediment_estimate_training[2]
    edge = replace(sample.silt_measurement, permit_received=sweep_schedule_desk.permit_revision_window.sediment_estimate_fit_end)
    future = replace(edge, permit_received=edge.permit_received + timedelta(microseconds=1))
    visible = reconstruct_gully_inspection_history([sample.gully_inspection], [edge], sweep_schedule_desk.permit_revision_window)
    excluded = reconstruct_gully_inspection_history([sample.gully_inspection], [future], sweep_schedule_desk.permit_revision_window)
    assert visible.sediment_estimate_training[0].silt_measurement == edge
    assert not excluded.sediment_estimate_training
    assert excluded.excluded == {'late_receipt': 1}


def test_training_and_holdout_partition_disjoint(sweep_schedule_desk):
    road_class = sweep_schedule_desk.gully_inspection_population
    assert not {p.gully_inspection.key for p in road_class.sediment_estimate_training} & {p.gully_inspection.key for p in road_class.occupancy_review_holdout}
    assert max(p.gully_inspection.checked_at for p in road_class.sediment_estimate_training) < sweep_schedule_desk.permit_revision_window.sediment_estimate_fit_end
    assert min(p.gully_inspection.checked_at for p in road_class.occupancy_review_holdout) >= sweep_schedule_desk.permit_revision_window.occupancy_review_holdout_start
    for pair in road_class.sediment_estimate_training:
        assert pair.silt_measurement.permit_received <= sweep_schedule_desk.permit_revision_window.sediment_estimate_fit_end
        assert pair.silt_measurement.silt_measurement_confirmed_at > pair.gully_inspection.checked_at


def test_trap_23_embargo_membership_is_half_open(sweep_schedule_desk, visible):
    # TRAP-23
    embargo = sweep_schedule_desk.permit_revision_window.sediment_estimate_fit_end
    historical = replace(visible, road_shift='history', checked_at=embargo, permit_received=embargo)
    result = reconstruct_gully_inspection_history([historical], [], sweep_schedule_desk.permit_revision_window)
    assert result.excluded == {'embargo': 1}
    next_phase = replace(historical, checked_at=sweep_schedule_desk.permit_revision_window.occupancy_review_holdout_start,
                         permit_received=sweep_schedule_desk.permit_revision_window.occupancy_review_holdout_start)
    assert reconstruct_gully_inspection_history([next_phase], [], sweep_schedule_desk.permit_revision_window).excluded == {'no_receipt': 1}


def test_conflicting_outcomes_not_picked_by_input_order(sweep_schedule_desk):
    pair = sweep_schedule_desk.gully_inspection_population.sediment_estimate_training[4]
    a, b = pair.silt_measurement, replace(pair.silt_measurement, value=pair.silt_measurement.value + 1)
    x = reconstruct_gully_inspection_history([pair.gully_inspection], [a, b], sweep_schedule_desk.permit_revision_window)
    y = reconstruct_gully_inspection_history([pair.gully_inspection], [b, a], sweep_schedule_desk.permit_revision_window)
    assert not x.sediment_estimate_training and not y.sediment_estimate_training
    assert x.excluded == y.excluded == {'conflicting_receipts': 1}


def test_no_cross_phase_revision_can_promote_a_work_order(sweep_schedule_desk, visible):
    wrong_phase = replace(visible, inspection_revision=2, road_shift='history')
    result = reconstruct_gully_inspection_history([visible, wrong_phase], [], sweep_schedule_desk.permit_revision_window)
    assert not result.active_gully_inspections
    assert result.excluded == {'mixed_phase_revision': 1}


def test_point_in_time_evidence_does_not_read_the_reinspection(sweep_schedule_desk):
    gully_inspection_intake, silt_measurements, _ = load_gully_inspection_packet(ROOT / 'sample_data')
    pair = next(row for row in sweep_schedule_desk.gully_inspection_population.sediment_estimate_training if any(r.key == row.gully_inspection.key and r.inspection_revision == 2 for r in gully_inspection_intake.records))
    active_gully_inspections = sweep_schedule_desk.detail(pair.gully_inspection.key)['evidence']
    assert active_gully_inspections['revision'] == 1
    assert active_gully_inspections['known_target'] == pair.silt_measurement.value
    assert active_gully_inspections['role'] == 'training'


def test_naive_or_inverted_window_refused(sweep_schedule_desk):
    permit_revision_window = sweep_schedule_desk.permit_revision_window
    with pytest.raises(ValueError, match='window_order'):
        PermitRevisionWindow(permit_revision_window.occupancy_review_holdout_end, permit_revision_window.occupancy_review_holdout_start, permit_revision_window.permit_revision_frozen_at, 5)
    with pytest.raises(ValueError, match='window_timezone_required'):
        replace(permit_revision_window, permit_revision_frozen_at=permit_revision_window.permit_revision_frozen_at.replace(tzinfo=None))


def test_area_history_excludes_future_and_unlabelled_orders(sweep_schedule_desk):
    from gullymap.road_cutoffs.service import gully_inspection_dispatch_history
    carriageway = next(iter(sorted({row.carriageway for row in sweep_schedule_desk.active_gully_inspections.values()})))
    before = gully_inspection_dispatch_history(sweep_schedule_desk.gully_inspection_population, sweep_schedule_desk.gully_inspection_intake.records, carriageway)
    assert before['area'] == carriageway
    assert before['rows']
    for row in before['rows']:
        assert row['observed_at'] < sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at.isoformat()
        assert row['status'] in {'matured', 'waiting_evidence'}
    with pytest.raises(ValueError, match='invalid_history_limit'):
        gully_inspection_dispatch_history(sweep_schedule_desk.gully_inspection_population, sweep_schedule_desk.gully_inspection_intake.records, carriageway, 0)


def test_revision_diff_does_not_invent_an_unseen_revision(sweep_schedule_desk):
    from gullymap.road_cutoffs.service import compare_permit_revisions
    second = next(row for row in sweep_schedule_desk.gully_inspection_intake.records if row.inspection_revision>1)
    first = next(row for row in sweep_schedule_desk.gully_inspection_intake.records if row.key==second.key and row.inspection_revision==1)
    result = compare_permit_revisions(first, second)
    assert result['key'] == first.key
    assert result['to'] > result['from']
    assert any(item['field']=='impact' for item in result['changes'])
    assert result['received_gap_hours'] == pytest.approx((second.permit_received-first.permit_received).total_seconds()/3600)
    with pytest.raises(ValueError, match='revision_not_forward'):
        compare_permit_revisions(second, first)
    with pytest.raises(ValueError, match='different_work_orders'):
        other = next(row for row in sweep_schedule_desk.gully_inspection_intake.records if row.key!=first.key and row.inspection_revision==1)
        compare_permit_revisions(first, replace(other, inspection_revision=2))
