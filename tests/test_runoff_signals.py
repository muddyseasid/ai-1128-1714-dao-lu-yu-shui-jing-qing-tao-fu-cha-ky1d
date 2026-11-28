from dataclasses import replace

import pytest

from gullymap.runoff_signals.scaling import gully_inspection_percentile, gully_inspection_scale_for
from gullymap.runoff_signals.service import describe_sediment_estimate_inputs, encode_gully_inspection, fit_gully_inspection_reference
from gullymap.settings import COHORTS, SIGNALS


def test_trap_32_constant_signal_keeps_nonzero_scale():
    # TRAP-32
    name, _, minimum, maximum = SIGNALS[1]
    estimate_gully_inspection = gully_inspection_scale_for([minimum] * 10, SIGNALS[1])
    assert estimate_gully_inspection.span > 0
    assert estimate_gully_inspection.position(minimum) == 0
    assert estimate_gully_inspection.position(maximum) > 0
    assert estimate_gully_inspection.lower == minimum == estimate_gully_inspection.upper


def test_trap_37_missing_flag_has_its_own_feature(sweep_schedule_desk, visible):
    # TRAP-37
    ref = sweep_schedule_desk.sediment_estimate_model.gully_inspection_reference
    blank = replace(visible, values=(None, *visible.values[1:]))
    refilled = replace(visible, values=(ref.gully_inspection_scales[0].center, *visible.values[1:]))
    a, b = encode_gully_inspection(ref, blank), encode_gully_inspection(ref, refilled)
    assert a.vector[0] == b.vector[0] == 0
    assert a.vector[3] == 1 and b.vector[3] == 0
    assert SIGNALS[0][0] in a.missing
    assert SIGNALS[0][0] not in b.missing


def test_unknown_group_has_all_zero_one_hot(sweep_schedule_desk, visible):
    ref = sweep_schedule_desk.sediment_estimate_model.gully_inspection_reference
    row = replace(visible, road_class='新工业区')
    gully_inspection_vector = encode_gully_inspection(ref, row)
    assert not gully_inspection_vector.sediment_estimate_known_group
    assert gully_inspection_vector.sediment_estimate_group_support == 0
    assert sum(gully_inspection_vector.vector[-len(COHORTS):]) == 0
    assert len(gully_inspection_vector.vector) == len(ref.names)


def test_fit_requires_training_data_only_and_minimum_size(sweep_schedule_desk):
    with pytest.raises(ValueError, match='too_few_training_tickets'):
        fit_gully_inspection_reference([sweep_schedule_desk.gully_inspection_population.sediment_estimate_training[0].gully_inspection])
    for field in describe_sediment_estimate_inputs(sweep_schedule_desk.sediment_estimate_model.gully_inspection_reference)['training_bounds'].values():
        assert field['nonmissing'] <= len(sweep_schedule_desk.gully_inspection_population.sediment_estimate_training)
        assert field['p05'] <= field['center'] <= field['p95']


def test_scale_detects_all_missing_training_column():
    field = SIGNALS[2]
    with pytest.raises(ValueError, match=f'training_signal_empty:{field[0]}'):
        gully_inspection_scale_for([None, None, None], field)


@pytest.mark.parametrize(('cut', 'expected'), [(0, 2), (.25, 5), (.5, 8), (.75, 10), (1, 12)])
def test_percentile_linear_interpolation(cut, expected):
    assert gully_inspection_percentile([8, 12, 2], cut) == expected


def test_counterfactual_preserves_other_feature_coordinates(sweep_schedule_desk, visible):
    gully_inspection_reference = sweep_schedule_desk.sediment_estimate_model.gully_inspection_reference
    original = encode_gully_inspection(gully_inspection_reference, visible)
    changed = encode_gully_inspection(gully_inspection_reference, visible, (0, gully_inspection_reference.gully_inspection_scales[0].center))
    assert changed.vector[0] == 0.0
    assert changed.vector[1:3] == original.vector[1:3]
    assert changed.vector[-3:] == original.vector[-3:]


def test_outside_reference_is_recorded_before_clipping(sweep_schedule_desk, visible):
    gully_inspection_reference = sweep_schedule_desk.sediment_estimate_model.gully_inspection_reference
    row = replace(visible, values=(1e9, visible.values[1], visible.values[2]))
    result = encode_gully_inspection(gully_inspection_reference, row)
    assert result.vector[0] == 5
    assert SIGNALS[0][0] in result.sediment_estimate_out_of_reference


def test_population_counts_reconcile_to_training_and_live(sweep_schedule_desk):
    occupancy_review_report = sweep_schedule_desk.occupancy_review_signal_summary()
    populations = occupancy_review_report['population']
    assert {row['signal'] for row in populations} == {field[0] for field in SIGNALS}
    for row in populations:
        assert sum(row['reference']) == len(sweep_schedule_desk.gully_inspection_population.sediment_estimate_training)
        assert sum(row['current']) == len(sweep_schedule_desk.active_gully_inspections)
        assert row['missing_now'] == row['current'][-1]
        assert row['psi'] >= 0
        assert row['missing_then'] == row['reference'][-1]
    groups = occupancy_review_report['cohorts']
    assert sum(row['tickets'] for row in groups.values()) == len(sweep_schedule_desk.active_gully_inspections)
    assert any(row['manual'] for row in groups.values())


def test_population_index_uses_one_frozen_bin_definition():
    from gullymap.runoff_signals.drift import gully_inspection_cutpoints, gully_inspection_histogram, gully_inspection_population_distance
    sediment_estimate_training = [0, 0, 1, 2, None, 1, 3]
    bins = gully_inspection_cutpoints(sediment_estimate_training)
    clean = gully_inspection_histogram(bins, sediment_estimate_training)
    drifted = gully_inspection_histogram(bins, [None] * len(sediment_estimate_training))
    assert len(clean) == len(drifted)
    assert clean[-1] == 1
    assert drifted[-1] == len(sediment_estimate_training)
    assert gully_inspection_population_distance(clean, clean) == 0
    assert gully_inspection_population_distance(clean, drifted) > .25
    assert gully_inspection_population_distance(clean, [0] * len(clean)) is None
    with pytest.raises(ValueError, match='incompatible'):
        gully_inspection_population_distance(clean, [1])


def test_group_dispersion_uses_shrinkage_and_names_supported_groups(sweep_schedule_desk):
    occupancy_review_report = sweep_schedule_desk.occupancy_review_signal_summary()
    spread = occupancy_review_report['cohorts']
    dispersion = __import__(f'gullymap.runoff_signals.service', fromlist=['dispersion_report']).dispersion_report(sweep_schedule_desk.gully_inspection_population)
    assert dispersion['support'] == len(sweep_schedule_desk.gully_inspection_population.sediment_estimate_training)
    assert set(dispersion['groups']) == set(sweep_schedule_desk.sediment_estimate_model.gully_inspection_reference.support)
    assert all(0 <= value['value'] < 4 for value in dispersion['groups'].values())
    assert all(value['supported'] for value in dispersion['groups'].values())
    assert dispersion['total_groups'] == len({pair.gully_inspection.road_class for pair in sweep_schedule_desk.gully_inspection_population.sediment_estimate_training})


def test_dispersion_refuses_single_row_or_negative_support(sweep_schedule_desk):
    from gullymap.runoff_signals.dispersion import target_spread
    with pytest.raises(ValueError, match='invalid_spread_support'):
        target_spread(sweep_schedule_desk.gully_inspection_population.sediment_estimate_training, 0)
    with pytest.raises(ValueError, match='insufficient_target_rows'):
        target_spread(sweep_schedule_desk.gully_inspection_population.sediment_estimate_training[:1])


def test_group_effect_reports_counts_and_requires_live_rows(sweep_schedule_desk):
    from gullymap.fill_boost.service import spot_effect
    chosen = next(iter(sweep_schedule_desk.active_gully_inspections.values())).road_class
    occupancy_review_report = spot_effect(sweep_schedule_desk.sediment_estimate_model, sweep_schedule_desk.active_gully_inspections.values(), chosen)
    assert occupancy_review_report['chosen'] == chosen
    assert sum(item['rows'] for item in occupancy_review_report['groups']) == len(sweep_schedule_desk.active_gully_inspections)
    assert all(item['rows'] > 0 for item in occupancy_review_report['groups'])
    with pytest.raises(ValueError, match='too_few_spot_rows'):
        spot_effect(sweep_schedule_desk.sediment_estimate_model, list(sweep_schedule_desk.active_gully_inspections.values())[:2], chosen)
