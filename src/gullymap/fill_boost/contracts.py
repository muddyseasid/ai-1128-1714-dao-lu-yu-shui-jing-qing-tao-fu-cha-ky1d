from dataclasses import dataclass

from ..runoff_signals.contracts import GullyInspectionFeatureVector, GullyInspectionFeatureReference


@dataclass(frozen=True, slots=True)
class SedimentEstimate:
    key: str
    value: float
    sediment_estimate_baseline: float
    feature_evidence: GullyInspectionFeatureVector
    effects: tuple[tuple[str, float], ...]

    def display(self):
        return {
            'estimate': round(self.value, 4), 'baseline': round(self.sediment_estimate_baseline, 4),
            'effects': [{'signal': name, 'delta': round(value, 4)} for name, value in self.effects],
            **self.feature_evidence.evidence(),
        }


@dataclass(frozen=True, slots=True)
class SedimentEstimateFit:
    sediment_estimate_estimator: object
    gully_inspection_reference: GullyInspectionFeatureReference
    pooled: float
    sediment_estimate_group_reference: dict[str, float]
    sediment_estimate_training_size: int

    def baseline_for(self, road_class):
        return self.sediment_estimate_group_reference.get(road_class, self.pooled)


def names(gully_inspections):
    return tuple(signal[0] for signal in SIGNALS)
