from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from .gully_inspections.service import load_gully_inspection_packet
from .road_cutoffs.contracts import PermitRevisionWindow
from .road_cutoffs.service import trace_permit_revision, reconstruct_gully_inspection_history
from .runoff_signals.service import describe_sediment_estimate_inputs, explain_indicators
from .fill_boost.service import fit, estimate_gully_inspection
from .gully_holdout.service import replay_sweep_schedule, review_sediment_estimate
from .sweep_permits.contracts import SweepScheduleCapacity
from .sweep_permits.service import prepare_sweep_schedule, propose_sweep_schedule_line
from .street_balance.service import compare, districts, sweep_schedule_physical_readout, balance_sweep_schedule
from .gully_registry.export import digest
from .settings import AREA_LIMIT, CHANNELS, CHANNEL_LIMITS, DEFAULT_BUDGET, SIGNALS, TARGET_NAME
from .settings import EVALUATION_END, FREEZE, VALIDATION_START, EMBARGO_HOURS, MODEL_LABEL, CAPACITY_LABEL

ROOT = Path(__file__).resolve().parents[2]


class SweepScheduleDesk:
    def __init__(self, records=ROOT / 'sample_data', permit_revision_window=None):
        self.permit_revision_window = permit_revision_window or PermitRevisionWindow(VALIDATION_START, EVALUATION_END, FREEZE, EMBARGO_HOURS)
        self.gully_inspection_intake, silt_measurements, self.silt_measurement_rejections = load_gully_inspection_packet(records)
        self.gully_inspection_population = reconstruct_gully_inspection_history(self.gully_inspection_intake.records, silt_measurements, self.permit_revision_window)
        self.sediment_estimate_model = fit(self.gully_inspection_population.sediment_estimate_training)
        self.occupancy_review_report = replay_sweep_schedule(self.sediment_estimate_model, self.gully_inspection_population.occupancy_review_holdout)
        self.active_gully_inspections = {row.key: row for row in self.gully_inspection_population.active_gully_inspections}
        self.sediment_estimates = {key: estimate_gully_inspection(self.sediment_estimate_model, gully_inspection, attribution=True) for key, gully_inspection in self.active_gully_inspections.items()}
        self.forecasts = {key: review_sediment_estimate(self.active_gully_inspections[key], sediment_estimate, self.occupancy_review_report)
                          for key, sediment_estimate in self.sediment_estimates.items()}
        self.replay = lru_cache(maxsize=16)(self._replay)

    def _replay(self, budget):
        return compare(self.sediment_estimate_model, self.occupancy_review_report, self.gully_inspection_population.occupancy_review_holdout, self.sweep_schedule_capacity(budget)).json()

    def sweep_schedule_capacity(self, budget):
        if not isinstance(budget, int) or not 0 <= budget <= 150:
            raise ValueError('budget_out_of_range')
        return SweepScheduleCapacity(budget, CHANNEL_LIMITS, AREA_LIMIT)

    def sweep_schedule(self, budget=DEFAULT_BUDGET):
        sweep_schedule_capacity = self.sweep_schedule_capacity(budget)
        choices = [propose_sweep_schedule_line(row, self.forecasts[key], self.permit_revision_window.permit_revision_frozen_at) for key, row in self.active_gully_inspections.items()]
        sweep_schedule = prepare_sweep_schedule(choices, sweep_schedule_capacity)
        audit = balance_sweep_schedule(sweep_schedule, sweep_schedule_capacity)
        rows = []
        for item in sweep_schedule.rows:
            key = item.propose_sweep_schedule_line.key
            rows.append({**item.gully_inspection_reference(), **self.forecasts[key].serialize(),
                         'revision': self.active_gully_inspections[key].inspection_revision, 'impact': self.active_gully_inspections[key].flooding_rank,
                         'operational_evidence': sweep_schedule_physical_readout(self.active_gully_inspections[key], self.forecasts[key].chosen, item, self.sediment_estimate_model.gully_inspection_reference)})
        return {'budget': budget, 'freeze': self.permit_revision_window.permit_revision_frozen_at.isoformat(), 'audit': audit,
                'model_validated': self.occupancy_review_report.usable, 'rows': rows, 'districts': districts(sweep_schedule)}

    def preview_sweep_schedule(self, budget=DEFAULT_BUDGET):
        sweep_schedule = self.sweep_schedule(budget)
        return {'plan': sweep_schedule, 'document': digest(sweep_schedule), 'backcheck': self.occupancy_review_report.serialize(),
                'replay': self.replay(budget), 'dataset': self.gully_inspection_population.counts(),
                'model': MODEL_LABEL, 'capacity_label': CAPACITY_LABEL, 'target': TARGET_NAME, 'channels': CHANNELS}

    def survey(self):
        return {'counts': self.gully_inspection_population.counts(), 'retries': self.gully_inspection_intake.gully_inspection_retries,
                'rejected': [asdict(entry) for entry in self.gully_inspection_intake.gully_inspection_rejections],
                'invalid_receipts': [asdict(entry) for entry in self.silt_measurement_rejections]}

    def detail(self, key):
        if key not in self.active_gully_inspections:
            evidence = trace_permit_revision(self.gully_inspection_population, key)
            return {'key': key, 'evidence': evidence} if evidence else None
        row = self.active_gully_inspections[key]
        measurements = {label: value for (_, label, *_), value in zip(SIGNALS, row.values, strict=True)}
        return {'key': key, 'area': row.carriageway, 'cohort': row.road_class, 'due_at': row.lane_access_until.isoformat(),
                'evidence': trace_permit_revision(self.gully_inspection_population, key), 'measurements': measurements,
                'indicators': explain_indicators(self.sediment_estimate_model.gully_inspection_reference, row),
                'estimator': self.sediment_estimates[key].display(), 'review': self.forecasts[key].serialize()}

    def sweep_schedule_channel_audit(self):
        from .street_balance.service import operations_readout
        from .sweep_permits.service import prepare_sweep_schedule, propose_sweep_schedule_line
        choices = [propose_sweep_schedule_line(row, self.forecasts[key], self.permit_revision_window.permit_revision_frozen_at) for key, row in self.active_gully_inspections.items()]
        sheet = prepare_sweep_schedule(choices, self.sweep_schedule_capacity(DEFAULT_BUDGET))
        silt_measurement_outcomes = {key: sediment_estimate.value for key, sediment_estimate in self.sediment_estimates.items()}
        return operations_readout(sheet, silt_measurement_outcomes)

    def features(self):
        return describe_sediment_estimate_inputs(self.sediment_estimate_model.gully_inspection_reference)

    def sediment_estimate_stability(self, key):
        from .fill_boost.service import sediment_estimate_sensitivity
        gully_inspection = self.active_gully_inspections.get(key)
        return sediment_estimate_sensitivity(self.sediment_estimate_model, gully_inspection) if gully_inspection else None

    def stamps(self, key):
        from .road_cutoffs.service import gully_inspection_offered_versions
        return gully_inspection_offered_versions(self.gully_inspection_population, self.gully_inspection_intake.records, key)

    def occupancy_review_signal_summary(self):
        from .runoff_signals.service import drift_report
        from .gully_holdout.service import occupancy_review_register
        return {'population': drift_report(self.gully_inspection_population.sediment_estimate_training, self.active_gully_inspections.values()),
                'cohorts': occupancy_review_register(self.active_gully_inspections.values(), self.sediment_estimates, self.occupancy_review_report)}

    def alternatives(self, before, after):
        from .sweep_permits.service import scenario
        sweep_schedule_candidates = [propose_sweep_schedule_line(row, self.forecasts[key], self.permit_revision_window.permit_revision_frozen_at) for key, row in self.active_gully_inspections.items()]
        return scenario(sweep_schedule_candidates, self.sweep_schedule_capacity(before), self.sweep_schedule_capacity(after))
