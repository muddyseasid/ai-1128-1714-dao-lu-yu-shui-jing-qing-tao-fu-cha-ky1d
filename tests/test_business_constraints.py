from dataclasses import replace
from datetime import timedelta

import pytest

from gullymap.sweep_permits.domain import sweep_schedule_eligibility
from gullymap.sweep_permits.service import propose_sweep_schedule_line
from gullymap.settings import COHORTS


@pytest.mark.parametrize('case', ((2, (70, 49, 45), 5, 'market_loading_hours', (1, 1, 2)), (2, (70, 49, 45), 6, None, (2, 2, 2))))
def test_specific_domain_transition(case, sweep_schedule_desk, sweep_schedule_eligible):
    group, values, remaining, expected_hold, expected_channels = case
    due = sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at + timedelta(hours=remaining)
    row = replace(sweep_schedule_eligible, road_class=COHORTS[group], values=values, crew_units=3,
                  excavation_overlap=False, road_clear=True, lane_access_until=due)
    sweep_schedule_channels, hold, rule, multiplier = sweep_schedule_eligibility(row, remaining)
    assert sweep_schedule_channels == expected_channels
    assert hold == expected_hold
    assert rule.strip()
    assert multiplier > 0
    dispatched = propose_sweep_schedule_line(row, sweep_schedule_desk.forecasts[sweep_schedule_eligible.key], sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at)
    assert dispatched.sweep_schedule_resource_units == expected_channels
    assert dispatched.sweep_schedule_hold_reason == expected_hold
    assert dispatched.rule == rule
    assert dispatched.sweep_schedule_hours_left == remaining


def test_domain_hold_cannot_consume_capacity(sweep_schedule_desk, sweep_schedule_eligible):
    from gullymap.sweep_permits.service import prepare_sweep_schedule
    config = sweep_schedule_desk.sweep_schedule_capacity(80)
    group, values, hours, hold, _ = (2, (70, 49, 45), 5, 'market_loading_hours', (1, 1, 2))
    gully_inspection = replace(sweep_schedule_eligible, road_class=COHORTS[group], values=values, crew_units=3,
                      excavation_overlap=False, road_clear=True,
                      lane_access_until=sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at + timedelta(hours=hours))
    occupancy_review = sweep_schedule_desk.forecasts[sweep_schedule_eligible.key]
    job = propose_sweep_schedule_line(gully_inspection, occupancy_review, sweep_schedule_desk.permit_revision_window.permit_revision_frozen_at)
    decision = prepare_sweep_schedule([job], config)
    assert decision.rows[0].reason == hold
    assert decision.rows[0].status == 'held'
    assert decision.remaining == config.total
    assert tuple(a+b for a,b in zip(decision.sweep_schedule_unused_channels,decision.sweep_schedule_protected_units)) == config.sweep_schedule_channels
