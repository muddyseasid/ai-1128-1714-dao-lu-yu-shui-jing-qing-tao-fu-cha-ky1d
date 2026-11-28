from collections import Counter

from .contracts import GullyInspectionFeatureVector, GullyInspectionFeatureReference
from .scaling import fit_gully_inspection_scales, gully_inspection_clip_scaled
from .indicators import DERIVED_SIGNALS, derived_profile
from ..settings import SIGNALS, COHORTS


def fit_gully_inspection_reference(gully_inspections) -> GullyInspectionFeatureReference:
    rows = tuple(gully_inspections)
    if len(rows) < 12:
        raise ValueError('too_few_training_tickets')
    names = tuple(signal[0] for signal in SIGNALS)
    out = (*names, *(f'missing:{name}' for name in names),
           *(item[0] for item in DERIVED_SIGNALS),
           *(f'cohort:{name}' for name in COHORTS))
    return GullyInspectionFeatureReference(fit_gully_inspection_scales(rows), dict(Counter(r.road_class for r in rows)), out)


def describe_sediment_estimate_inputs(gully_inspection_reference: GullyInspectionFeatureReference):
    return {
        'cohort_support': gully_inspection_reference.support,
        'feature_order': gully_inspection_reference.names,
        'training_bounds': {
            name: {'center': stats.center, 'scale': stats.span, 'p05': stats.lower,
                   'p95': stats.upper, 'nonmissing': stats.nonmissing}
            for (name, *_), stats in zip(SIGNALS, gully_inspection_reference.gully_inspection_scales, strict=True)
        },
    }


def encode_gully_inspection(gully_inspection_reference: GullyInspectionFeatureReference, gully_inspection, replacement=None):
    values = list(gully_inspection.values)
    if replacement is not None:
        index, value = replacement
        values[index] = value
    normalized = []
    missing = []
    beyond = []
    gully_inspection_missing_flags = []
    for item, scale, (name, *_) in zip(values, gully_inspection_reference.gully_inspection_scales, SIGNALS, strict=True):
        if item is None:
            missing.append(name)
            normalized.append(0.0)
            gully_inspection_missing_flags.append(1.0)
        else:
            normalized.append(gully_inspection_clip_scaled(scale.position(item)))
            gully_inspection_missing_flags.append(0.0)
            if not scale.covers(item):
                beyond.append(name)
    interactions = [trace['feature'] for trace in derived_profile(gully_inspection_reference.gully_inspection_scales, values)]
    known = gully_inspection.road_class in gully_inspection_reference.support
    cohort_encoding = [float(known and gully_inspection.road_class == name) for name in COHORTS]
    return GullyInspectionFeatureVector(tuple([*normalized, *gully_inspection_missing_flags, *interactions, *cohort_encoding]), tuple(missing), tuple(beyond), known,
                    gully_inspection_reference.support.get(gully_inspection.road_class, 0))


def drift_report(sediment_estimate_training, active_gully_inspections):
    from .drift import population
    return population((pair.gully_inspection for pair in sediment_estimate_training), active_gully_inspections)


def dispersion_report(gully_inspection_population):
    from .dispersion import target_spread
    labels = {pair.gully_inspection.road_class for pair in gully_inspection_population.sediment_estimate_training}
    spread = target_spread(gully_inspection_population.sediment_estimate_training)
    return {'support': len(gully_inspection_population.sediment_estimate_training), 'total_groups': len(labels),
            'groups': {name: {'value': value, 'supported': name in labels} for name, value in sorted(spread.items())}}


def explain_indicators(gully_inspection_reference, gully_inspection):
    return derived_profile(gully_inspection_reference.gully_inspection_scales, gully_inspection.values)
