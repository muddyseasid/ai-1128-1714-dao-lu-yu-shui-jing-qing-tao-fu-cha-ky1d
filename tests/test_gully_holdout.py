from dataclasses import replace

import pytest

from gullymap.fill_boost.service import estimate_gully_inspection
from gullymap.gully_holdout.service import replay_sweep_schedule, review_sediment_estimate
from gullymap.gully_holdout.validation import sediment_estimate_calibration_bins, sediment_estimate_error_band, loss
from gullymap.settings import CLASSIFIER, QUANTILE, TARGET_MAX


def test_trap_44_empty_reliability_bins_have_no_fake_zero(sweep_schedule_desk):
    # TRAP-44
    calibration = sediment_estimate_calibration_bins([])
    assert len(calibration) == 5
    assert all(item['size'] == 0 for item in calibration)
    assert all(item['predicted'] is None and item['observed'] is None for item in calibration)
    assert sum(item['size'] for item in sweep_schedule_desk.occupancy_review_report.reliability) == len(sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout)


def test_sample_too_small_for_release_quality(sweep_schedule_desk, visible):
    tiny = replay_sweep_schedule(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout[:2])
    assert not tiny.usable
    assert tiny.reason == 'holdout_too_small'
    assert tiny.overall.count == 2
    occupancy_review = review_sediment_estimate(visible, estimate_gully_inspection(sweep_schedule_desk.sediment_estimate_model, visible), tiny)
    assert occupancy_review.fallback
    assert 0 <= occupancy_review.lower <= occupancy_review.chosen <= occupancy_review.upper <= TARGET_MAX


def test_trap_43_unknown_cohort_cannot_be_automatically_dispatched(sweep_schedule_desk, visible):
    # TRAP-43
    unknown = replace(visible, road_class='迁入待验')
    sediment_estimate = estimate_gully_inspection(sweep_schedule_desk.sediment_estimate_model, unknown)
    result = review_sediment_estimate(unknown, sediment_estimate, sweep_schedule_desk.occupancy_review_report)
    assert result.requires_review
    assert result.fallback == 'unknown_or_sparse_cohort'
    assert result.chosen == sediment_estimate.sediment_estimate_baseline


def test_two_missing_signals_route_to_manual_review(sweep_schedule_desk, sweep_schedule_eligible):
    gully_inspection = replace(sweep_schedule_eligible, values=(None, None, sweep_schedule_eligible.values[-1]))
    sediment_estimate = estimate_gully_inspection(sweep_schedule_desk.sediment_estimate_model, gully_inspection)
    evidence = review_sediment_estimate(gully_inspection, sediment_estimate, sweep_schedule_desk.occupancy_review_report)
    assert evidence.fallback == 'insufficient_readings'
    assert evidence.requires_review is True


def test_report_compares_against_the_same_holdout(sweep_schedule_desk):
    backtest = sweep_schedule_desk.occupancy_review_report
    assert sum(group.count for group in backtest.groups.values()) == backtest.overall.count
    assert backtest.overall.sediment_estimate_error >= 0
    assert backtest.overall.sediment_estimate_baseline_error > 0
    assert backtest.usable
    assert backtest.overall.sediment_estimate_error < backtest.overall.sediment_estimate_baseline_error


def test_non_symmetric_quantile_loss_or_symmetric_baseline():
    under, over = loss(1.0, .5), loss(.5, 1.0)
    if QUANTILE is None:
        assert under == over == (.25 if CLASSIFIER else .5)
    else:
        assert under == pytest.approx(.425)
        assert over == pytest.approx(.075)


def test_uncertainty_band_uses_order_statistic():
    assert sediment_estimate_error_band([]) is None
    assert sediment_estimate_error_band([7, 1, 4, 2], .5) == 4
    assert sediment_estimate_error_band([.2], .9) == .2


def test_extreme_probabilities_land_in_last_bin(sweep_schedule_desk, visible):
    predicted = replace(estimate_gully_inspection(sweep_schedule_desk.sediment_estimate_model, visible), value=TARGET_MAX)
    bins = sediment_estimate_calibration_bins([(TARGET_MAX, predicted)])
    assert bins[-1]['size'] == 1
    assert bins[-1]['observed'] == TARGET_MAX
    assert bins[-1]['predicted'] == TARGET_MAX


def test_replace_gate_names_each_blocker_instead_of_boole(sweep_schedule_desk):
    from gullymap.gully_holdout.service import road_permit_book_eligibility
    assert not road_permit_book_eligibility(sweep_schedule_desk.occupancy_review_report)['blocked']
    weak = replace(sweep_schedule_desk.occupancy_review_report, overall=replace(sweep_schedule_desk.occupancy_review_report.overall, sediment_estimate_error=sweep_schedule_desk.occupancy_review_report.overall.sediment_estimate_baseline_error + 1))
    gate = road_permit_book_eligibility(weak)
    assert gate['blocked'] and 'model_worse_than_historical_baseline' in gate['reasons']
    assert gate['count'] == weak.overall.count
    assert gate['model_loss'] == weak.overall.sediment_estimate_error
    assert gate['baseline_loss'] == weak.overall.sediment_estimate_baseline_error
