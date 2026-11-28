from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SweepScheduleCapacity:
    total: int
    sweep_schedule_channels: tuple[int, ...]
    area_limit: int

    def __post_init__(self):
        if self.total < 0 or self.area_limit < 1 or any(value < 0 for value in self.sweep_schedule_channels):
            raise ValueError('invalid_capacity')


@dataclass(frozen=True, slots=True)
class SweepScheduleCandidate:
    key: str
    carriageway: str
    road_class: str
    sweep_schedule_resource_units: tuple[int, ...]
    crew_units: int
    sweep_schedule_priority: float
    sweep_schedule_hold_reason: str | None
    rule: str
    sweep_schedule_hours_left: float
    flooding_rank: int

    def __post_init__(self):
        if len(self.sweep_schedule_resource_units) != 3 or self.crew_units < 1 or any(cost < 0 for cost in self.sweep_schedule_resource_units):
            raise ValueError('invalid_work_cost')


@dataclass(frozen=True, slots=True)
class SweepScheduleLine:
    propose_sweep_schedule_line: SweepScheduleCandidate
    status: str
    reason: str

    def gully_inspection_reference(self):
        item = self.propose_sweep_schedule_line
        return {
            'key': item.key, 'area': item.carriageway, 'cohort': item.road_class,
            'costs': item.sweep_schedule_resource_units, 'demand': item.crew_units, 'status': self.status, 'reason': self.reason,
            'priority': round(item.sweep_schedule_priority, 4), 'rule': item.rule, 'remaining_hours': item.sweep_schedule_hours_left,
        }


@dataclass(frozen=True, slots=True)
class SweepSchedule:
    rows: tuple[SweepScheduleLine, ...]
    remaining: int
    sweep_schedule_unused_channels: tuple[int, ...]
    sweep_schedule_protected_units: tuple[int, ...]

    def sweep_schedule_selected(self):
        return tuple(row for row in self.rows if row.status == 'scheduled')
