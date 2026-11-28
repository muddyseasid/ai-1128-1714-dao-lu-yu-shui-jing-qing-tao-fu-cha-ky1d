import csv
from datetime import datetime, timezone
from math import isfinite
from unicodedata import normalize

from .contracts import GullyInspection, SiltMeasurement
from ..settings import SIGNALS, COHORTS, CLASSIFIER

FIELDS = tuple(field[0] for field in SIGNALS)
BASE_FIELDS = (
    'key', 'revision', 'area', 'cohort', 'observed_at', 'received_at', 'due_at',
    'demand', 'impact', 'locked', 'clearance', 'phase',
)
READING_FIELDS = (*BASE_FIELDS, *FIELDS)
RECEIPT_FIELDS = ('key', 'revision', 'confirmed_at', 'received_at', 'value')


NATIVE_READING_COLUMNS = ('drain_sheet', 'inspection_revision', 'carriageway', 'road_class', 'checked_at', 'permit_received', 'lane_access_until', 'crew_units', 'flooding_rank', 'excavation_overlap', 'road_clear', 'road_shift') + FIELDS
NATIVE_RECEIPT_COLUMNS = ('drain_sheet', 'inspection_revision', 'silt_measured_at', 'foreman_received', 'sediment_cm')


def instant(text: str) -> datetime:
    value = datetime.fromisoformat(text.strip())
    if value.utcoffset() is None:
        raise ValueError('timezone_required')
    return value.astimezone(timezone.utc)


def unsigned(text: str, low: int, high: int, label: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise ValueError(label) from exc
    if not low <= value <= high:
        raise ValueError(label)
    return value


def flag(token: str) -> bool:
    value = token.strip().lower()
    if value not in {'yes', 'no'}:
        raise ValueError('invalid_flag')
    return value == 'yes'


def number(raw: str) -> float:
    value = float(normalize('NFKC', raw.strip()))
    if not isfinite(value):
        raise ValueError('nonfinite_measurement')
    return value


def _reading_cells(row):
    mapped = {}
    for input_name, native_name in zip(READING_FIELDS, NATIVE_READING_COLUMNS, strict=True):
        mapped[native_name] = row[input_name]
    return mapped


def _result_cells(row):
    return {
        'drain_sheet': row['key'],
        'inspection_revision': row['revision'],
        'silt_measured_at': row['confirmed_at'],
        'foreman_received': row['received_at'],
        'sediment_cm': row['value'],
    }


def _signal(token, label, low, high):
    text = token.strip()
    if text in ('', 'NA', 'NULL'):
        return None
    measured = number(text)
    if low <= measured <= high:
        return measured
    raise ValueError(f'outside_range:{label}')


def parse_gully_inspection(row: dict[str, str]) -> GullyInspection:
    cells = row if 'drain_sheet' in row else _reading_cells(row)
    key, carriageway = cells['drain_sheet'].strip(), cells['carriageway'].strip()
    if not key or not carriageway or len(key) > 48 or any(c in key for c in '\r\n\t'):
        raise ValueError('invalid_ticket_key')
    road_shift = cells['road_shift']
    if road_shift not in {'history', 'current'}:
        raise ValueError('invalid_phase')
    gully_inspection_observed, gully_inspection_received, due = (instant(cells[name]) for name in ('checked_at', 'permit_received', 'lane_access_until'))
    if gully_inspection_received < gully_inspection_observed or due <= gully_inspection_observed:
        raise ValueError('invalid_date_order')
    leaves = _signal(row['leaves'], 'leaves', 0.0, 95.0)
    age_days = _signal(row['age_days'], 'age_days', 1.0, 80.0)
    storm_mm = _signal(row['storm_mm'], 'storm_mm', 0.0, 67.0)
    road_class = cells['road_class'].strip()
    if not road_class:
        raise ValueError('missing_cohort')
    if road_shift == 'history' and road_class not in COHORTS:
        raise ValueError('unknown_training_cohort')
    return GullyInspection(
        key=key, inspection_revision=unsigned(cells['inspection_revision'], 1, 999, 'invalid_revision'),
        carriageway=carriageway, road_class=road_class, checked_at=gully_inspection_observed, permit_received=gully_inspection_received, lane_access_until=due,
        values=(leaves, age_days, storm_mm), crew_units=unsigned(cells['crew_units'], 1, 24, 'invalid_demand'),
        flooding_rank=unsigned(cells['flooding_rank'], 1, 9, 'invalid_impact'), excavation_overlap=flag(cells['excavation_overlap']),
        road_clear=flag(cells['road_clear']), road_shift=road_shift,
    )


def parse_silt_measurement(row: dict[str, str]) -> SiltMeasurement:
    cells = row if 'drain_sheet' in row else _result_cells(row)
    key = cells['drain_sheet'].strip()
    confirmed, gully_inspection_received = (instant(cells[field]) for field in ('silt_measured_at', 'foreman_received'))
    value = number(cells['sediment_cm'])
    if not key or gully_inspection_received < confirmed or value < 0 or (CLASSIFIER and value not in (0, 1)):
        raise ValueError('invalid_receipt')
    return SiltMeasurement(key, unsigned(cells['inspection_revision'], 1, 999, 'invalid_revision'), confirmed, gully_inspection_received, value)


def gully_inspection_csv_stream(lines, gully_inspection_columns):
    reader = csv.DictReader(lines, strict=True)
    if not reader.fieldnames:
        raise ValueError('empty_file')
    reader.fieldnames[0] = reader.fieldnames[0].lstrip('\ufeff')
    fields = reader.fieldnames
    if len(fields) != len(set(fields)):
        raise ValueError('invalid_header')
    native = NATIVE_READING_COLUMNS if gully_inspection_columns == READING_FIELDS else NATIVE_RECEIPT_COLUMNS
    if set(fields) not in (set(native), set(gully_inspection_columns)):
        raise ValueError('invalid_header')
    return reader


def gully_inspection_layout_matches(row):
    return None not in row and all(value is not None for value in row.values())


def inbound_key(row):
    return row.get('drain_sheet') or row.get('key') or ''
