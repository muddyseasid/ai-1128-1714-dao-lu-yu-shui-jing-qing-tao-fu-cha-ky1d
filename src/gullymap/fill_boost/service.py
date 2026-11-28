from collections import defaultdict
from math import isfinite
from statistics import fmean, median

import numpy as np

from ..runoff_signals.service import encode_gully_inspection, fit_gully_inspection_reference
from ..settings import CLASSIFIER, QUANTILE, SIGNALS, TARGET_MAX
from .contracts import SedimentEstimateFit, SedimentEstimate
from .estimator import fit_sediment_estimate_estimator


def historical_reference(silt_measurement_outcomes):
    ordered = sorted(silt_measurement_outcomes)
    point = .85 if QUANTILE is not None else .60
    return ordered[min(len(ordered) - 1, int(point * len(ordered)))]


def fit(gully_inspection_history):
    pairs = tuple(gully_inspection_history)
    if len(pairs) < 24:
        raise ValueError('insufficient_fit_history')
    gully_inspection_reference = fit_gully_inspection_reference(pair.gully_inspection for pair in pairs)
    silt_measurement_outcomes = [pair.target for pair in pairs]
    if CLASSIFIER and len(set(silt_measurement_outcomes)) < 2:
        raise ValueError('single_class_history')
    if not all(isfinite(value) and 0 <= value <= TARGET_MAX for value in silt_measurement_outcomes):
        raise ValueError('outcome_outside_target')
    pooled = historical_reference(silt_measurement_outcomes)
    grouped = defaultdict(list)
    for pair in pairs:
        grouped[pair.gully_inspection.road_class].append(pair.target)
    baselines = {group: (historical_reference(values) * len(values) + 6 * pooled) / (len(values) + 6)
                 for group, values in grouped.items()}
    matrix = np.asarray([encode_gully_inspection(gully_inspection_reference, pair.gully_inspection).vector for pair in pairs], dtype=float)
    sediment_estimate_model = fit_sediment_estimate_estimator(matrix, np.asarray(silt_measurement_outcomes))
    return SedimentEstimateFit(sediment_estimate_model, gully_inspection_reference, pooled, baselines, len(pairs))


def bulk(sediment_estimate_fit, entries):
    array = np.asarray(entries, dtype=float)
    sediment_estimate = sediment_estimate_fit.sediment_estimate_estimator.predict_proba(array)[:, 1] if CLASSIFIER else sediment_estimate_fit.sediment_estimate_estimator.predict(array)
    return np.clip(sediment_estimate, 0, TARGET_MAX).tolist()


def estimate_gully_inspection(sediment_estimate_fit, gully_inspection, attribution=False):
    actual = encode_gully_inspection(sediment_estimate_fit.gully_inspection_reference, gully_inspection)
    variants = [actual.vector]
    if attribution:
        for index, scale in enumerate(sediment_estimate_fit.gully_inspection_reference.gully_inspection_scales):
            variants.append(encode_gully_inspection(sediment_estimate_fit.gully_inspection_reference, gully_inspection, (index, scale.center)).vector)
    predicted, *counterfactual = bulk(sediment_estimate_fit, variants)
    if not isfinite(predicted):
        raise ValueError('nonfinite_prediction')
    differences = [(signal[1], predicted - result) for signal, result in zip(SIGNALS, counterfactual)]
    ordered = tuple(sorted(differences, key=lambda item: (-abs(item[1]), item[0])))
    return SedimentEstimate(gully_inspection.key, predicted, sediment_estimate_fit.baseline_for(gully_inspection.road_class), actual, ordered)


def estimate_gully_inspection_batch(sediment_estimate_fit, gully_inspections):
    rows = tuple(gully_inspections)
    if not rows:
        return ()
    encodings = [encode_gully_inspection(sediment_estimate_fit.gully_inspection_reference, gully_inspection) for gully_inspection in rows]
    values = bulk(sediment_estimate_fit, [item.vector for item in encodings])
    return tuple(SedimentEstimate(row.key, value, sediment_estimate_fit.baseline_for(row.road_class), gully_inspection_vector, ())
                 for row, value, gully_inspection_vector in zip(rows, values, encodings, strict=True))


def sediment_estimate_sensitivity(sediment_estimate_fit, gully_inspection, fractions=(.1, .25)):
    from .sensitivity import signed_perturbations, summarize_perturbation
    base = estimate_gully_inspection(sediment_estimate_fit, gully_inspection).value
    result = []
    for field, gully_inspection_observed, raw_probes, probes in signed_perturbations(gully_inspection, sediment_estimate_fit.gully_inspection_reference, fractions):
        variations = estimate_gully_inspection_batch(sediment_estimate_fit, probes)
        result.append({'signal': field, **summarize_perturbation(base, variations, raw_probes, fractions, gully_inspection_observed)})
    return {'key': gully_inspection.key, 'base': base, 'signals': result}


def spot_effect(sediment_estimate_fit, gully_inspections, chosen):
    from .spotcheck import group_effect
    return group_effect(sediment_estimate_fit, gully_inspections, chosen)


def worst_cases(sediment_estimate_fit, occupancy_review_holdout, limit=6):
    if not 1 <= limit <= 20:
        raise ValueError('invalid_failure_limit')
    rows = []
    for pair in occupancy_review_holdout:
        result = estimate_gully_inspection(sediment_estimate_fit, pair.gully_inspection)
        error = abs(result.value - pair.target)
        sediment_estimate_baseline = abs(result.sediment_estimate_baseline - pair.target)
        if error > sediment_estimate_baseline:
            rows.append({'key': pair.gully_inspection.key, 'cohort': pair.gully_inspection.road_class,
                         'estimate': round(result.value, 3), 'baseline': round(result.sediment_estimate_baseline, 3),
                         'residual': round(result.value - pair.target, 3), 'miss': round(error, 3)})
    return sorted(rows, key=lambda row: (-row['miss'], row['key']))[:limit]
