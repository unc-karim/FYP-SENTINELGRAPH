"""Workload and accuracy metrics for review decisions on saved forecasts."""
import numpy as np
import pandas as pd

KEYS = ['run_id', 'decision_step', 'resource_id']
HORIZONS = (1, 3, 5)
PRIMARY_HORIZON = 3
PRIMARY_BUDGET = 0.20
REVIEW_METHODS = ('disagreement', 'margin')


def run_weights(rows):
    return (1.0 / rows.groupby('run_id').run_id.transform('size')).to_numpy(float)


def _ratio(numerator, denominator):
    return float(numerator / denominator) if denominator else None


def workload_summary(flagged):
    records = []
    for (budget, partition), rows in flagged.groupby(['review_budget', 'partition'], sort=True):
        weights = run_weights(rows)
        for horizon in HORIZONS:
            for method in REVIEW_METHODS:
                chosen = rows[f'review_{method}_{horizon}'].to_numpy(bool)
                rate = _ratio(weights[chosen].sum(), weights.sum())
                records.append(dict(
                    budget=float(budget), partition=str(partition), horizon=horizon, method=method,
                    rows=len(rows), reviewed_rows=int(chosen.sum()),
                    raw_review_rate=_ratio(chosen.sum(), len(rows)), workload_review_rate=rate,
                    workload_difference_pp=(rate - budget) * 100,
                    above_validation_budget=rate > budget + 1e-12,
                ))
    return pd.DataFrame(records)


def metrics(rows, horizon, method):
    labels = rows[f'y_{horizon}']
    known_mask = labels.notna().to_numpy()
    known = rows[known_mask]
    all_flags = (np.zeros(len(rows), dtype=bool) if method == 'none'
                 else rows[f'review_{method}_{horizon}'].to_numpy(bool))
    reviewed = all_flags[known_mask]
    labels = known[f'y_{horizon}'].to_numpy(float)
    alerts = known[f'alert_{horizon}'].to_numpy(bool)
    errors = alerts != labels
    false_alarm = (labels == 0) & alerts
    miss = (labels == 1) & ~alerts
    kept = ~reviewed
    known_weights = run_weights(known)
    all_weights = run_weights(rows)
    reviewed_count = int(all_flags.sum())
    reviewed_unknown = int(all_flags[~known_mask].sum())
    return dict(
        rows=len(rows), known_rows=len(known), unknown_rows=len(rows) - len(known),
        reviewed_rows=reviewed_count, reviewed_known_rows=int(reviewed.sum()), reviewed_unknown_rows=reviewed_unknown,
        workload_review_rate=_ratio(all_weights[all_flags].sum(), all_weights.sum()),
        raw_review_rate=_ratio(reviewed_count, len(rows)),
        unknown_review_rate=_ratio(reviewed_unknown, len(rows) - len(known)),
        eligible_runs=int(rows.run_id.nunique()), reviewed_runs=int(rows[all_flags].run_id.nunique()),
        runs=int(known.run_id.nunique()), groups=int(known.group_id.nunique()), positive_rows=int((labels == 1).sum()),
        errors=int(errors.sum()), reviewed_errors=int((errors & reviewed).sum()),
        reviewed_misses=int((miss & reviewed).sum()), reviewed_false_alarms=int((false_alarm & reviewed).sum()),
        reviewed_correct=int((~errors & reviewed).sum()),
        review_error_precision=_ratio(known_weights[errors & reviewed].sum(), known_weights[reviewed].sum()),
        review_rate=_ratio(known_weights[reviewed].sum(), known_weights.sum()),
        error_capture_rate=_ratio(known_weights[errors & reviewed].sum(), known_weights[errors].sum()),
        unnecessary_review_rate=_ratio(known_weights[~errors & reviewed].sum(), known_weights[~errors].sum()),
        full_error_rate=_ratio(known_weights[errors].sum(), known_weights.sum()),
        retained_coverage=_ratio(known_weights[kept].sum(), known_weights.sum()),
        retained_error_count=int((errors & kept).sum()),
        retained_false_alarms=int((false_alarm & kept).sum()), retained_misses=int((miss & kept).sum()),
        retained_error_rate=_ratio(known_weights[errors & kept].sum(), known_weights[kept].sum()),
        retained_false_alarm_rate=_ratio(known_weights[false_alarm & kept].sum(), known_weights[(labels == 0) & kept].sum()),
        retained_miss_rate=_ratio(known_weights[miss & kept].sum(), known_weights[(labels == 1) & kept].sum()),
    )
