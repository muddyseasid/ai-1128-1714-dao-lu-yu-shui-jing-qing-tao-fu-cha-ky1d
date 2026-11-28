import pytest
from dataclasses import replace

from gullymap.workflow import SweepScheduleDesk


@pytest.fixture(scope='session')
def sweep_schedule_desk():
    return SweepScheduleDesk()


@pytest.fixture
def visible(sweep_schedule_desk):
    return next(iter(sweep_schedule_desk.active_gully_inspections.values()))


@pytest.fixture
def sweep_schedule_eligible(sweep_schedule_desk):
    return next(sweep_schedule_desk.active_gully_inspections[item['key']] for item in sweep_schedule_desk.sweep_schedule()['rows'] if item['status'] == 'scheduled')
