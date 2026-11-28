from collections import Counter
from dataclasses import replace

import pytest

from gullymap.sweep_permits.service import prepare_sweep_schedule, propose_sweep_schedule_line
from gullymap.street_balance.accounting import sediment_estimate_observed_risk, balance_sweep_schedule, settle_sweep_schedule
from gullymap.street_balance.service import compare, sweep_schedule_replay_batches
from gullymap.settings import DEFAULT_BUDGET, EXPOSURE_LIMIT, HIGH_FIRST, TARGET_MAX


def actual_plan(sweep_schedule_desk, budget):
    sweep_schedule_capacity = sweep_schedule_desk.sweep_schedule_capacity(budget)
    choices = [propose_sweep_schedule_line(gully_inspection, sweep_schedule_desk.forecasts[key], sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at) for key, gully_inspection in sweep_schedule_desk.active_gully_inspections.items()]
    return prepare_sweep_schedule(choices, sweep_schedule_capacity), sweep_schedule_capacity


@pytest.mark.parametrize('available', [0, 1, 4, DEFAULT_BUDGET, 55, 150])
def test_conservation_and_channel_balances(sweep_schedule_desk, available):
    sheet, budget = actual_plan(sweep_schedule_desk, available)
    audit = balance_sweep_schedule(sheet, budget)
    counts = Counter(item.status for item in sheet.rows)
    assert audit['counts'] == {key: counts[key] for key in ('scheduled', 'held', 'queued')}
    assert audit['spent'] + audit['unused'] == available
    assert all(x + y + z == n for x, y, z, n in zip(audit['channels_used'], audit['channels_remaining'], audit['reserved'], audit['opening']))


def test_manual_overbooking_cannot_reconcile(sweep_schedule_desk):
    schedule, sweep_schedule_capacity = actual_plan(sweep_schedule_desk, DEFAULT_BUDGET)
    bad = replace(schedule, remaining=schedule.remaining + 1)
    with pytest.raises(ValueError, match='dispatch_capacity_mismatch'):
        balance_sweep_schedule(bad, sweep_schedule_capacity)


def test_channel_debit_mismatch_is_identified(sweep_schedule_desk):
    schedule, cap = actual_plan(sweep_schedule_desk, DEFAULT_BUDGET)
    modified = replace(schedule, sweep_schedule_unused_channels=(schedule.sweep_schedule_unused_channels[0] + 1, *schedule.sweep_schedule_unused_channels[1:]))
    with pytest.raises(ValueError, match='channel_balance_mismatch:0'):
        balance_sweep_schedule(modified, cap)


def test_loss_orientation_matches_business_meaning():
    assert sediment_estimate_observed_risk(0) == (0 if HIGH_FIRST else TARGET_MAX)
    assert sediment_estimate_observed_risk(TARGET_MAX) == (TARGET_MAX if HIGH_FIRST else 0)


def test_zero_budget_has_no_realized_priority_value(sweep_schedule_desk):
    sweep_schedule_comparison = compare(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.occupancy_review_report, sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout, sweep_schedule_desk.sweep_schedule_capacity(0))
    assert sweep_schedule_comparison.sediment_estimate_model.value == sweep_schedule_comparison.sediment_estimate_baseline.value == 0
    assert sweep_schedule_comparison.sediment_estimate_model.missed == sweep_schedule_comparison.sediment_estimate_model.exposed
    assert sweep_schedule_comparison.gained == sweep_schedule_comparison.lost == ()


def test_replay_never_compares_different_work_orders(sweep_schedule_desk):
    days = list(sweep_schedule_replay_batches(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.occupancy_review_report, sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout, sweep_schedule_desk.sweep_schedule_capacity(4)))
    assert len(days) > 1
    for sweep_schedule_candidate, prior, outcome in days:
        assert {row.propose_sweep_schedule_line.key for row in sweep_schedule_candidate.rows} == {row.propose_sweep_schedule_line.key for row in prior.rows} == set(outcome)
        assert settle_sweep_schedule(sweep_schedule_candidate, outcome).exposed == settle_sweep_schedule(prior, outcome).exposed


def test_unpaired_actual_does_not_silently_become_zero(sweep_schedule_desk):
    sheet, _ = actual_plan(sweep_schedule_desk, DEFAULT_BUDGET)
    with pytest.raises(ValueError, match='outcome_not_matched'):
        settle_sweep_schedule(sheet, {})


def test_held_high_value_is_visible_and_never_counted_as_caught(sweep_schedule_desk):
    sheet, _ = actual_plan(sweep_schedule_desk, 0)
    silt_measurement_outcomes = {row.propose_sweep_schedule_line.key: (TARGET_MAX if HIGH_FIRST else 0) for row in sheet.rows}
    audit = settle_sweep_schedule(sheet, silt_measurement_outcomes)
    assert audit.held_exposure > 0
    assert audit.exposed == len(sheet.rows) == audit.missed
    assert audit.value == audit.sweep_schedule_selected == 0


def test_district_spend_reconciles_with_the_total_and_separates_waiting_exposure(sweep_schedule_desk):
    sweep_schedule = sweep_schedule_desk.sweep_schedule(4)
    totals = sweep_schedule['districts']
    assert sum(value['spent'] for value in totals.values()) == sweep_schedule['audit']['spent']
    assert sum(value['held'] for value in totals.values()) == sweep_schedule['audit']['counts']['held']
    assert sum(value['queued'] for value in totals.values()) == sweep_schedule['audit']['counts']['queued']
    assert any(value['unserved_priority'] > 0 for value in totals.values())
    for channel, sweep_schedule_consumed in enumerate(sweep_schedule['audit']['channels_used']):
        assert sum(value['channel_use'][channel] for value in totals.values()) == sweep_schedule_consumed


def test_budget_curve_is_monotonic_in_capacity_and_uses_same_order_population(sweep_schedule_desk):
    from gullymap.street_balance.service import sweep_schedule_budget_curve
    curve = sweep_schedule_budget_curve(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.occupancy_review_report, sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout, 25, 5)
    assert [row['budget'] for row in curve] == [0, 5, 10, 15, 20, 25]
    assert all(row['selected'] >= row['exposed'] - row['missed'] >= 0 for row in curve)
    with pytest.raises(ValueError, match='invalid_curve_range'):
        sweep_schedule_budget_curve(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.occupancy_review_report, sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout, 0, 5)


def test_channel_accounting_has_three_independent_ledgers(sweep_schedule_desk):
    from gullymap.street_balance.audit import sweep_schedule_channel_summary
    sweep_schedule = sweep_schedule_desk.sweep_schedule()
    occupancy_review_report = sweep_schedule_desk.sweep_schedule_channel_audit()
    total = sweep_schedule_desk.sweep_schedule_capacity(sweep_schedule['budget'])
    assert {item['channel'] for item in occupancy_review_report['channels']} == {'primary','secondary','transport'}
    assert all(item['used'] + item['remaining'] + item['reserved'] == item['opening'] for item in occupancy_review_report['channels'])
    assert [item['opening'] for item in occupancy_review_report['channels']] == list(total.sweep_schedule_channels)


def test_exposure_per_group_does_not_mix_observed_groups(sweep_schedule_desk):
    from gullymap.street_balance.audit import sediment_estimate_exposure_by_group
    from gullymap.sweep_permits.service import prepare_sweep_schedule, propose_sweep_schedule_line
    choices = [propose_sweep_schedule_line(row, sweep_schedule_desk.forecasts[key], sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at) for key,row in list(sweep_schedule_desk.active_gully_inspections.items())[:18]]
    sheet = prepare_sweep_schedule(choices, sweep_schedule_desk.sweep_schedule_capacity(12))
    silt_measurement_outcomes = {row.propose_sweep_schedule_line.key: 1.0 for row in sheet.rows}
    occupancy_review_report = sediment_estimate_exposure_by_group(sheet.rows, silt_measurement_outcomes)
    assert sum(item['orders'] for item in occupancy_review_report.values()) == 18
    assert all(item['accepted'] <= item['orders'] for item in occupancy_review_report.values())
    assert all(-1e-6 <= item['share'] <= 1 for item in occupancy_review_report.values())
    assert sum(item['accepted'] for item in occupancy_review_report.values()) == len(sheet.sweep_schedule_selected())


def test_negative_wait_window_or_release_before_availability_is_refused():
    from gullymap.street_balance.audit import decision_lag, order_key
    from datetime import datetime, timezone
    with pytest.raises(ValueError, match='negative_dispatch_window'):
        order_key(1, -1, 'bad')
    with pytest.raises(ValueError, match='release_before_availability'):
        decision_lag(datetime(2026,10,1,tzinfo=timezone.utc), datetime(2026,9,30,tzinfo=timezone.utc))
    assert order_key(2, 4, 'b') < order_key(1, 1, 'a')
