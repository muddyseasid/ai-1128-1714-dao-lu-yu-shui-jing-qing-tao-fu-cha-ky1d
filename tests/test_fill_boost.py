from dataclasses import replace
from math import isfinite

import pytest

from gullymap.fill_boost.service import fit, estimate_gully_inspection, estimate_gully_inspection_batch
from gullymap.settings import CLASSIFIER, SIGNALS, TARGET_MAX


def test_trap_54_batch_order_does_not_change_a_forecast(sweep_schedule_desk):
    # TRAP-54
    live = list(sweep_schedule_desk.active_gully_inspections.values())
    forward = estimate_gully_inspection_batch(sweep_schedule_desk.sediment_estimate_model, live)
    reverse = {p.key: p.value for p in estimate_gully_inspection_batch(sweep_schedule_desk.sediment_estimate_model, reversed(live))}
    for gully_inspection, result in zip(live, forward, strict=True):
        direct = estimate_gully_inspection(sweep_schedule_desk.sediment_estimate_model, gully_inspection)
        assert result.key == gully_inspection.key
        assert result.value == pytest.approx(reverse[gully_inspection.key])
        assert result.value == pytest.approx(direct.value)


def test_effects_are_one_measurement_at_a_time(sweep_schedule_desk, visible):
    result = estimate_gully_inspection(sweep_schedule_desk.sediment_estimate_model, visible, attribution=True)
    assert set(label for label, _ in result.effects) == {row[1] for row in SIGNALS}
    magnitudes = [abs(delta) for _, delta in result.effects]
    assert magnitudes == sorted(magnitudes, reverse=True)
    assert all(isfinite(delta) for delta in magnitudes)


def test_model_outcomes_in_declared_units(sweep_schedule_desk):
    outputs = estimate_gully_inspection_batch(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.active_gully_inspections.values())
    assert all(0 <= item.value <= TARGET_MAX for item in outputs)
    assert len({round(item.value, 5) for item in outputs}) >= 3
    assert all(0 <= item.sediment_estimate_baseline <= TARGET_MAX for item in outputs)


def test_empty_inputs_do_not_pass_to_estimator(sweep_schedule_desk):
    assert estimate_gully_inspection_batch(sweep_schedule_desk.sediment_estimate_model, []) == ()
    with pytest.raises(ValueError, match='insufficient_fit_history'):
        fit(sweep_schedule_desk.gully_inspection_population.sediment_estimate_training[:2])


def test_trap_31_nonfinite_training_target_is_rejected(sweep_schedule_desk):
    # TRAP-31
    gully_inspection_history = list(sweep_schedule_desk.gully_inspection_population.sediment_estimate_training[:80])
    sample = gully_inspection_history[0]
    gully_inspection_history[0] = replace(sample, silt_measurement=replace(sample.silt_measurement, value=float('nan')))
    with pytest.raises(ValueError, match='outcome_outside_target'):
        fit(gully_inspection_history)


def test_unknown_cohort_falls_back_to_pooled_value(sweep_schedule_desk, visible):
    watch = replace(visible, road_class='未纳入校验类别')
    result = estimate_gully_inspection(sweep_schedule_desk.sediment_estimate_model, watch)
    assert result.sediment_estimate_baseline == sweep_schedule_desk.sediment_estimate_model.pooled
    assert not result.feature_evidence.sediment_estimate_known_group


def test_trap_51_retraining_same_frozen_window_is_reproducible(sweep_schedule_desk, visible):
    # TRAP-51
    second = fit(sweep_schedule_desk.gully_inspection_population.sediment_estimate_training)
    first_scored = estimate_gully_inspection(sweep_schedule_desk.sediment_estimate_model, visible, attribution=True)
    second_scored = estimate_gully_inspection(second, visible, attribution=True)
    assert first_scored.value == pytest.approx(second_scored.value)
    assert second.sediment_estimate_training_size == sweep_schedule_desk.sediment_estimate_model.sediment_estimate_training_size
    assert second.gully_inspection_reference.gully_inspection_scales == sweep_schedule_desk.sediment_estimate_model.gully_inspection_reference.gully_inspection_scales


def test_probe_keeps_units_and_respects_contract(sweep_schedule_desk, sweep_schedule_eligible):
    from gullymap.fill_boost.service import sediment_estimate_sensitivity
    result = sediment_estimate_sensitivity(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_eligible)
    assert result['base'] == estimate_gully_inspection(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_eligible).value
    assert result['key'] == sweep_schedule_eligible.key
    for series, (_, name, low, high), measured in zip(result['signals'], SIGNALS, sweep_schedule_eligible.values, strict=True):
        assert series['signal'] == name
        if measured is None:
            assert not series['samples']
            assert series['swing'] is None
            continue
        assert len(series['samples']) == 4
        for sample in series['samples']:
            assert low <= sample['value'] <= high
            assert 0 <= sample['forecast'] <= TARGET_MAX
            assert sample['shift'] == pytest.approx(sample['forecast'] - result['base'], abs=1e-5)


@pytest.mark.parametrize('fraction', [-1, 0, .51, float('nan')])
def test_probe_rejects_out_of_contract_perturbation(sweep_schedule_desk, sweep_schedule_eligible, fraction):
    from gullymap.fill_boost.service import sediment_estimate_sensitivity
    with pytest.raises(ValueError, match='invalid_perturbation_fraction'):
        sediment_estimate_sensitivity(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_eligible, (fraction,))


def test_worst_case_list_never_claims_cases_where_baseline_was_better(sweep_schedule_desk):
    from gullymap.fill_boost.service import worst_cases
    results = worst_cases(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout)
    assert len(results) <= 6
    assert all(row['miss'] > 0 for row in results)
    assert [row['miss'] for row in results] == sorted((row['miss'] for row in results), reverse=True)
    assert all(row['miss'] == round(abs(row['residual']), 3) for row in results)
    with pytest.raises(ValueError, match='invalid_failure_limit'):
        worst_cases(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.gully_inspection_population.occupancy_review_holdout, 0)


def test_no_fabricated_spot_group_is_accepted(sweep_schedule_desk):
    from gullymap.fill_boost.service import spot_effect
    from gullymap.fill_boost.spotcheck import group_effect
    with pytest.raises(ValueError, match='unknown_spot_group'):
        group_effect(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.active_gully_inspections.values(), '不存在的分类')
    occupancy_review_report = spot_effect(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.active_gully_inspections.values(), next(iter(sweep_schedule_desk.active_gully_inspections.values())).road_class)
    assert all(isinstance(item['mean_shift'], float) for item in occupancy_review_report['groups'])
