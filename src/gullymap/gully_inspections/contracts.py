from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class GullyInspection:
    key: str
    inspection_revision: int
    carriageway: str
    road_class: str
    checked_at: datetime
    permit_received: datetime
    lane_access_until: datetime
    values: tuple[float | None, ...]
    crew_units: int
    flooding_rank: int
    excavation_overlap: bool
    road_clear: bool
    road_shift: str

    @property
    def gully_inspection_identity(self) -> tuple[str, int]:
        return self.key, self.inspection_revision


@dataclass(frozen=True, slots=True)
class SiltMeasurement:
    key: str
    inspection_revision: int
    silt_measurement_confirmed_at: datetime
    permit_received: datetime
    value: float


@dataclass(frozen=True, slots=True)
class GullyInspectionRejection:
    line: int
    key: str
    reason: str


@dataclass(frozen=True, slots=True)
class GullyInspectionIntake:
    records: tuple[GullyInspection, ...]
    gully_inspection_rejections: tuple[GullyInspectionRejection, ...]
    gully_inspection_retries: int = 0
