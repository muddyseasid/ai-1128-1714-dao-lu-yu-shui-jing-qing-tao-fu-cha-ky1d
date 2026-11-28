from math import isfinite

from .scaling import gully_inspection_clip_scaled

DERIVED_SIGNALS = (('leaf_age_saturation', '距上次清掏时间加权的落叶覆盖', (0, 1)), ('runoff_screen_load', '雨量和落叶在井口共同形成的负荷', (0, 2)))


def _indicators(values):
    leaves, age_days, storm_mm = values
    leaf_age_saturation = leaves * age_days / 80
    runoff_screen_load = leaves * (1 + storm_mm / 67)
    return leaf_age_saturation, runoff_screen_load


def derived_profile(gully_inspection_scales, values):
    centers = tuple(scale.center for scale in gully_inspection_scales)
    filled = tuple(center if raw is None else raw for raw, center in zip(values, centers, strict=True))
    raw_indicators = _indicators(filled)
    reference_indicators = _indicators(centers)
    width = 95
    return tuple({'signal': name, 'label': label, 'value': round(value, 5),
                   'uses_imputation': any(values[index] is None for index in indices),
                   'feature': gully_inspection_clip_scaled((value - center) / max(minimum_width, abs(center)))}
                 for (name, label, indices), value, center, minimum_width in zip(
                     DERIVED_SIGNALS, raw_indicators, reference_indicators, (width / 6, .5), strict=True)
                 if isfinite(value))
