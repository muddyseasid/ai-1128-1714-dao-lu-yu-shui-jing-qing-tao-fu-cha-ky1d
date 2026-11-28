from collections import defaultdict


def index_gully_inspections(gully_inspections):
    ledger = defaultdict(list)
    for item in gully_inspections:
        ledger[item.key].append(item)
    for entries in ledger.values():
        entries.sort(key=lambda item: item.inspection_revision, reverse=True)
    return ledger


def gully_inspection_available_at(versions, moment):
    for sweep_schedule_candidate in versions:
        if sweep_schedule_candidate.permit_received <= moment and sweep_schedule_candidate.checked_at <= moment:
            return sweep_schedule_candidate
    return None


def gully_inspection_first_arrival(versions):
    return min(versions, key=lambda item: (item.permit_received, item.inspection_revision))


def silt_measurement_index(silt_measurements):
    ledger = defaultdict(list)
    for result in silt_measurements:
        ledger[result.key, result.inspection_revision].append(result)
    return {key: sorted(values, key=lambda item: (item.permit_received, item.silt_measurement_confirmed_at, item.value))
            for key, values in ledger.items()}


def match_silt_measurement(record, results, horizon):
    sweep_schedule_candidates = results.get(record.gully_inspection_identity)
    if sweep_schedule_candidates is None:
        return None, 'no_receipt'
    arrived = [item for item in sweep_schedule_candidates if item.permit_received <= horizon]
    if not arrived:
        return None, 'late_receipt'
    valid = [item for item in arrived if item.silt_measurement_confirmed_at > record.checked_at]
    if not valid:
        return None, 'premature_receipt'
    if len({item.value for item in valid}) != 1:
        return None, 'conflicting_receipts'
    return valid[-1], None
