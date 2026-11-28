from sklearn.ensemble import HistGradientBoostingRegressor


def fit_sediment_estimate_estimator(features, silt_measurement_outcomes):
    if features.ndim != 2 or len(features) != len(silt_measurement_outcomes):
        raise ValueError('misaligned_training_rows')
    sediment_estimate_estimator = HistGradientBoostingRegressor(loss='absolute_error', max_iter=55, max_leaf_nodes=12, min_samples_leaf=10, random_state=61)
    sediment_estimate_estimator.fit(features, silt_measurement_outcomes)
    return sediment_estimate_estimator
