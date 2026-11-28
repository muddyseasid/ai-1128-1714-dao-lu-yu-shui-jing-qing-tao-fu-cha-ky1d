from ..settings import COHORTS


def market_share(row, scheduled):
    base = 0.55 if row.road_class == COHORTS[2] else 0.32
    return round(base + (0.06 if scheduled else 0) + min(0.05, row.flooding_rank / 190), 5)


def silt_load(leaves, age):
    if leaves is None or age is None:
        return None
    return round(leaves * min(age, 90) / 190, 3)
