import csv
import io
from pathlib import Path

from .contracts import GullyInspectionIntake, GullyInspectionRejection
from .csvio import READING_FIELDS, RECEIPT_FIELDS, gully_inspection_csv_stream, inbound_key, parse_silt_measurement, parse_gully_inspection, gully_inspection_layout_matches


def import_gully_inspections(text: str) -> GullyInspectionIntake:
    reader = gully_inspection_csv_stream(io.StringIO(text), READING_FIELDS)
    accepted = {}
    banned = set()
    gully_inspection_rejections = []
    duplicates = 0
    try:
        for row in reader:
            line = reader.line_num
            key = inbound_key(row)
            if not gully_inspection_layout_matches(row):
                gully_inspection_rejections.append(GullyInspectionRejection(line, key, 'invalid_columns'))
                continue
            try:
                record = parse_gully_inspection(row)
            except ValueError as exc:
                gully_inspection_rejections.append(GullyInspectionRejection(line, key, str(exc)))
                continue
            gully_inspection_identity = record.gully_inspection_identity
            if gully_inspection_identity in banned:
                gully_inspection_rejections.append(GullyInspectionRejection(line, key, 'conflicting_revision'))
                continue
            previous = accepted.get(gully_inspection_identity)
            if previous is None:
                accepted[gully_inspection_identity] = (record, line)
            elif previous[0] == record:
                duplicates += 1
            else:
                accepted.pop(gully_inspection_identity)
                banned.add(gully_inspection_identity)
                gully_inspection_rejections.extend(GullyInspectionRejection(position, key, 'conflicting_revision') for position in (previous[1], line))
    except csv.Error as exc:
        raise ValueError(f'malformed_csv at line {reader.line_num}') from exc
    blocked_keys = {key for key, _ in banned}
    result = tuple(value[0] for gully_inspection_identity, value in sorted(accepted.items()) if gully_inspection_identity[0] not in blocked_keys)
    return GullyInspectionIntake(result, tuple(sorted(gully_inspection_rejections, key=lambda row: row.line)), duplicates)


def import_silt_measurements(text: str):
    reader = gully_inspection_csv_stream(io.StringIO(text), RECEIPT_FIELDS)
    rows = []
    invalid = []
    try:
        for row in reader:
            try:
                if not gully_inspection_layout_matches(row):
                    raise ValueError('invalid_columns')
                rows.append(parse_silt_measurement(row))
            except ValueError as exc:
                invalid.append(GullyInspectionRejection(reader.line_num, inbound_key(row), str(exc)))
    except csv.Error as exc:
        raise ValueError(f'malformed_receipts at line {reader.line_num}') from exc
    return tuple(rows), tuple(invalid)


def load_gully_inspection_packet(directory: Path):
    gully_inspection_intake = import_gully_inspections((directory / 'gully_inspections.csv').read_text(encoding='utf-8'))
    silt_measurements, invalid = import_silt_measurements((directory / 'road_cutoffs_receipts.csv').read_text(encoding='utf-8'))
    return gully_inspection_intake, silt_measurements, invalid
