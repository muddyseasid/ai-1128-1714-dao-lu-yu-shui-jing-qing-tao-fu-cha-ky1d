from dataclasses import dataclass
from datetime import datetime, timedelta

from ..gully_inspections.contracts import GullyInspection, SiltMeasurement


@dataclass(frozen=True, slots=True)
class PermitRevisionWindow:
    occupancy_review_holdout_start: datetime
    occupancy_review_holdout_end: datetime
    permit_revision_frozen_at: datetime
    embargo_hours: int

    def __post_init__(self):
        dates = (self.occupancy_review_holdout_start, self.occupancy_review_holdout_end, self.permit_revision_frozen_at)
        if any(point.utcoffset() is None for point in dates):
            raise ValueError('window_timezone_required')
        if not self.occupancy_review_holdout_start < self.occupancy_review_holdout_end <= self.permit_revision_frozen_at or self.embargo_hours < 0:
            raise ValueError('window_order')

    @property
    def sediment_estimate_fit_end(self):
        return self.occupancy_review_holdout_start - timedelta(hours=self.embargo_hours)


@dataclass(frozen=True, slots=True)
class GullyInspectionEvidence:
    gully_inspection: GullyInspection
    silt_measurement: SiltMeasurement

    @property
    def target(self):
        return self.silt_measurement.value


@dataclass(frozen=True, slots=True)
class GullyInspectionWindowedPopulation:
    sediment_estimate_training: tuple[GullyInspectionEvidence, ...]
    occupancy_review_holdout: tuple[GullyInspectionEvidence, ...]
    active_gully_inspections: tuple[GullyInspection, ...]
    excluded: dict[str, int]
    permit_revision_window: PermitRevisionWindow

    def counts(self):
        return {
            'training': len(self.sediment_estimate_training), 'holdout': len(self.occupancy_review_holdout),
            'current': len(self.active_gully_inspections), 'excluded': dict(sorted(self.excluded.items())),
        }
