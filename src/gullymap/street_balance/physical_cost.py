from ..settings import SIGNALS


def physical_projection(gully_inspection, sediment_estimate, sweep_schedule_channels, centers=(47.5, 40.5, 33.5)):
    gully_inspections = tuple(value if value is not None else fallback for value, fallback in zip(gully_inspection.values, centers, strict=True))
    cover, days_since, rain_mm = gully_inspections
    submerged_fill = sediment_estimate * (1 + rain_mm / 134)
    days_weight = min(2, 1 + days_since / 80)
    deposit = min(102.5, submerged_fill)
    return {'inspection_depth_cm': deposit, 'repeat_clearance_score': deposit * cover * days_weight / 100,
            'crew_units': sweep_schedule_channels[2], 'road_access_units': sweep_schedule_channels[0]}


def sweep_schedule_dispatch_evidence(gully_inspection, sediment_estimate, assigned, centers, enabled=True):
    """Return the native proof attached to a decision and its immutable release."""
    substituted = tuple(spec[1] for value, spec in zip(gully_inspection.values, SIGNALS, strict=True) if value is None)
    if not enabled:
        physical = {}
    else:
        physical = physical_projection(gully_inspection, sediment_estimate, assigned, centers)
    return {'name': '雨水井清掏范围', 'unit': '厘米', 'missing_inputs': substituted,
             'quantities': {metric: round(quantity, 4) for metric, quantity in physical.items()}}
