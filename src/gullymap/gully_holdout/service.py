from collections import defaultdict

from ..fill_boost.service import estimate_gully_inspection_batch
from ..settings import COHORTS, TARGET_MAX, MIN_GROUP, CLASSIFIER
from .contracts import OccupancyReviewReport, OccupancyReview
from .validation import sediment_estimate_calibration_bins, sediment_estimate_metric_name, summarize


def replay_sweep_schedule(sediment_estimate_fit, occupancy_review_holdout):
    estimates = estimate_gully_inspection_batch(sediment_estimate_fit, (example.gully_inspection for example in occupancy_review_holdout))
    all_pairs = []
    groups = defaultdict(list)
    for example, sediment_estimate in zip(occupancy_review_holdout, estimates, strict=True):
        actual_estimate = (example.target, sediment_estimate)
        all_pairs.append(actual_estimate)
        groups[example.gully_inspection.road_class].append(actual_estimate)
    combined = summarize(all_pairs)
    acceptable = combined.count >= 16 and combined.sediment_estimate_error <= combined.sediment_estimate_baseline_error * 1.05
    reason = ('backcheck_ok' if acceptable else 'holdout_too_small' if combined.count < 16
              else 'baseline_better')
    if acceptable and CLASSIFIER and len({actual for actual, _ in all_pairs}) < 2:
        acceptable, reason = False, 'holdout_single_class'
    return OccupancyReviewReport(combined, {group: summarize(groups[group]) for group in COHORTS},
                     sediment_estimate_calibration_bins(all_pairs), acceptable, reason, sediment_estimate_metric_name())


def review_sediment_estimate(gully_inspection, sediment_estimate, occupancy_review_report):
    evidence = sediment_estimate.feature_evidence
    group = occupancy_review_report.groups.get(gully_inspection.road_class)
    reason = None
    requires_review = False
    if not evidence.sediment_estimate_known_group or evidence.sediment_estimate_group_support < MIN_GROUP:
        reason, requires_review = 'unknown_or_sparse_cohort', True
    elif len(evidence.missing) >= 2:
        reason, requires_review = 'insufficient_readings', True
    elif len(evidence.sediment_estimate_out_of_reference) >= 2:
        reason, requires_review = 'outlying_signals', True
    elif not occupancy_review_report.usable:
        reason = occupancy_review_report.reason
    elif group.count >= MIN_GROUP and group.sediment_estimate_error > group.sediment_estimate_baseline_error * 1.25:
        reason = 'local_baseline_better'
    chosen = sediment_estimate.sediment_estimate_baseline if reason else sediment_estimate.value
    band = group.sediment_estimate_error_width if group and group.count >= MIN_GROUP else occupancy_review_report.overall.sediment_estimate_error_width
    width = band if band is not None else TARGET_MAX
    lower, upper = max(0.0, chosen - width), min(TARGET_MAX, chosen + width)
    # Blend expected severity with the holdout-based upper scenario.
    sediment_estimate_exposure = .70 * chosen + .30 * upper if reason is None else upper
    return OccupancyReview(chosen, lower, upper, reason, requires_review, sediment_estimate_exposure)


def occupancy_review_register(gully_inspections, sediment_estimates, occupancy_review_report):
    result = defaultdict(lambda: {'tickets': 0, 'manual': 0, 'fallback': 0, 'flags': {}})
    for row in gully_inspections:
        decision = review_sediment_estimate(row, sediment_estimates[row.key], occupancy_review_report)
        group = result[row.road_class]
        group['tickets'] += 1
        if decision.requires_review:
            group['manual'] += 1
        if decision.fallback is not None:
            group['fallback'] += 1
            group['flags'][decision.fallback] = group['flags'].get(decision.fallback, 0) + 1
    return dict(result)


def road_permit_book_eligibility(occupancy_review_report):
    reasons = []
    if not occupancy_review_report.usable:
        reasons.append(occupancy_review_report.reason)
    if occupancy_review_report.overall.count < 16:
        reasons.append('holdout_under_sixteen')
    if occupancy_review_report.overall.sediment_estimate_error > occupancy_review_report.overall.sediment_estimate_baseline_error:
        reasons.append('model_worse_than_historical_baseline')
    if any(group.count < MIN_GROUP for group in occupancy_review_report.groups.values()):
        reasons.append('cohort_support_incomplete')
    return {'blocked': bool(reasons), 'reasons': reasons, 'metric': occupancy_review_report.metric,
            'count': occupancy_review_report.overall.count, 'model_loss': occupancy_review_report.overall.sediment_estimate_error,
            'baseline_loss': occupancy_review_report.overall.sediment_estimate_baseline_error}
