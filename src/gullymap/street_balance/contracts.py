from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Readout:
    sweep_schedule_selected: int
    exposed: int
    missed: int
    held_exposure: int
    value: float
    per_group: dict

    def json(self):
        return {'selected': self.sweep_schedule_selected, 'exposed': self.exposed, 'missed': self.missed,
                'held_exposure': self.held_exposure, 'value': self.value, 'cohorts': self.per_group}


@dataclass(frozen=True, slots=True)
class Comparison:
    sediment_estimate_model: Readout
    sediment_estimate_baseline: Readout
    lost: tuple[str, ...]
    gained: tuple[str, ...]

    def json(self):
        return {'model': self.sediment_estimate_model.json(), 'baseline': self.sediment_estimate_baseline.json(), 'lost': self.lost,
                'gained': self.gained, 'delta': round(self.sediment_estimate_model.value - self.sediment_estimate_baseline.value, 4)}
