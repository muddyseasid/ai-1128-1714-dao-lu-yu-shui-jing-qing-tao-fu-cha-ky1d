from ..settings import COHORTS



def sweep_schedule_protected_units(sweep_schedule_capacity):
    """保留位与调度可用位分别记账。"""
    protected = (0, 0, 0)
    return tuple(min(available, amount) for available, amount in zip(sweep_schedule_capacity.sweep_schedule_channels, protected, strict=True))


def sweep_schedule_eligibility(gully_inspection, hours):
    """市场井错开经营时段安排。"""
    leaves, age, rain = gully_inspection.values
    market = gully_inspection.road_class == COHORTS[2]
    if market and hours < 6:
        return (1, 1, 2), 'market_loading_hours', '等市场装卸完成再确认占道', 1.0
    heavy = (leaves or 0) >= 60 and (age or 0) >= 40
    return (2 if market else 1, 2 if heavy else 1, 2 if (rain or 0) > 40 else 1), None, '市场错峰作业' if market else '按淤积与降雨分配工位', 1.22 if heavy else 1.0


def prioritize(gully_inspection, remaining, sweep_schedule_resource_units, estimated_adverse, multiplier):
    """雨后淤积和落叶形成的井口暴露计入紧急度，扣除清掏与占道资源。"""
    risk = estimated_adverse / 82
    if not any(sweep_schedule_resource_units):
        return .1 * gully_inspection.flooding_rank
    cover, since_cleaned, precipitation = (value if value is not None else 0 for value in gully_inspection.values)
    runoff_hazard = cover / 95 * (precipitation / 67 + since_cleaned / 80)
    crew_pressure = 1 + .15 * sweep_schedule_resource_units[1] + .25 * sweep_schedule_resource_units[0]
    return (.12 + risk + runoff_hazard / 2) * gully_inspection.flooding_rank * multiplier * (1 + 8 / (8 + max(0, remaining))) / crew_pressure
