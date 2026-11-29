"""Paired evaluation of review methods on the same saved forecasts."""
from __future__ import annotations

from hashlib import sha256
import json

import numpy as np
import pandas as pd

from forecasting.review_metrics import KEYS, PRIMARY_BUDGET, PRIMARY_HORIZON, REVIEW_METHODS, metrics, run_weights

COMPARISON_PARTITIONS = {'test', 'held_out', 'heldout_family'}
MIN_GROUPS = 5
BOOTSTRAP_DRAWS = 2000
BOOTSTRAP_SEED = 901


def _stable_ties(rows):
    """Give tied scores a deterministic order derived only from row identity."""
    return np.asarray([
        sha256(json.dumps(key, separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()
        for key in rows[KEYS].itertuples(index=False, name=None)
    ])


def matched_flags(rows, scores, budget):
    """Offline ranking comparison at identical counts of reviewed rows."""
    quota = int(np.floor(len(rows) * budget + 1e-12))
    order = np.lexsort((_stable_ties(rows), -np.asarray(scores, dtype=float)))
    reviewed = np.zeros(len(rows), dtype=bool)
    reviewed[order[:quota]] = True
    return reviewed


def _cluster_totals(rows, k, method, groups):
    known = rows[f'y_{k}'].notna().to_numpy()
    review = rows[f'review_{method}_{k}'].to_numpy(bool)
    y = rows[f'y_{k}'].to_numpy(float)
    errors = known & (rows[f'alert_{k}'].to_numpy(bool) != y)
    weights = np.zeros(len(rows))
    weights[known] = run_weights(rows[known])
    workload_weights = run_weights(rows)
    kept = known & ~review
    tallies = pd.DataFrame({
        'reviewed': workload_weights * review,
        'eligible': workload_weights,
        'captured_errors': weights * (errors & review),
        'errors': weights * errors,
        'retained_errors': weights * (errors & kept),
        'retained': weights * kept,
    }, index=pd.Index(rows.group_id, name='group_id'))
    return tallies.groupby(level=0, sort=True).sum().reindex(groups, fill_value=0).to_numpy(float)


def _rates(totals):
    numerator, denominator = totals[..., ::2], totals[..., 1::2]
    return np.divide(numerator, denominator, out=np.full_like(numerator, np.nan), where=denominator > 0)


def paired_intervals(rows, k, *, draws=BOOTSTRAP_DRAWS, seed=BOOTSTRAP_SEED):
    """Bootstrap scenario groups with fixed rules and original run weights."""
    groups = pd.Index(sorted(rows.group_id.unique()), name='group_id')
    first, second = (_cluster_totals(rows, k, method, groups) for method in REVIEW_METHODS)
    point = _rates(first.sum(axis=0)) - _rates(second.sum(axis=0))
    differences = np.empty((0, len(point)))
    if len(groups) >= MIN_GROUPS and draws:
        rng = np.random.default_rng(seed)
        # Group multiplicities keep each resampled copy's original run weight.
        distribution = np.full(len(groups), 1.0 / len(groups))
        samples = rng.multinomial(len(groups), distribution, size=draws)
        differences = _rates(samples @ first) - _rates(samples @ second)
    output = {}
    for index, name in enumerate(('workload_review_rate', 'error_capture_rate', 'retained_error_rate')):
        values = differences[:, index]
        valid = values[np.isfinite(values)]
        sufficient = bool(draws and len(valid) >= 0.95 * draws)
        lower, upper = np.quantile(valid, [0.025, 0.975]) if sufficient else (None, None)
        output[name] = dict(
            estimate=float(point[index]) if np.isfinite(point[index]) else None,
            lower=float(lower) if lower is not None else None,
            upper=float(upper) if upper is not None else None,
            valid_draws=len(valid), requested_draws=draws,
        )
    return {'groups': len(groups), 'minimum_groups': MIN_GROUPS, 'seed': seed, 'differences': output}


def _incident_opportunities(rows, horizon, method):
    """Count distinct run/resource pairs with at least one verified positive window."""
    positive = rows[rows[f'y_{horizon}'].eq(1).fillna(False)]
    flags = (np.zeros(len(positive), dtype=bool) if method == 'none'
             else positive[f'review_{method}_{horizon}'].to_numpy(bool))
    windows = positive[['run_id', 'resource_id']].assign(
        alert=positive[f'alert_{horizon}'].to_numpy(bool) & ~flags,
        review=flags,
    )
    incidents = windows.groupby(['run_id', 'resource_id'])[['alert', 'review']].any()
    return dict(incidents_with_positive_window=len(incidents),
                incidents_with_unflagged_alert=int(incidents.alert.sum()),
                incidents_with_review_only=int((~incidents.alert & incidents.review).sum()),
                incidents_without_alert_or_review=int((~incidents.alert & ~incidents.review).sum()))


def comparisons(flagged, rules, *, draws=BOOTSTRAP_DRAWS):
    """Compare frozen rules and provide an equal-review-count diagnostic.

    The diagnostic ranks a complete saved partition. It never writes rules and
    cannot affect online flags or held-out alert thresholds.
    """
    k = PRIMARY_HORIZON
    if rules['review_budget'] != PRIMARY_BUDGET:
        raise ValueError('paired comparison requires the predeclared primary budget')
    threshold = rules['horizons'][str(k)]['alert_threshold']
    results = []
    for partition, rows in flagged.groupby('partition', sort=True):
        if partition not in COMPARISON_PARTITIONS:
            continue
        ranked = rows.copy()
        ranked[f'review_disagreement_{k}'] = matched_flags(rows, rows[f'disagreement_{k}'], PRIMARY_BUDGET)
        ranked[f'review_margin_{k}'] = matched_flags(rows, -abs(rows[f'p_{k}'] - threshold), PRIMARY_BUDGET)
        frozen = {method: metrics(rows, k, method) for method in ('none', *REVIEW_METHODS)}
        matched = {method: metrics(ranked, k, method) for method in REVIEW_METHODS}
        if matched['disagreement']['reviewed_rows'] != matched['margin']['reviewed_rows']:
            raise RuntimeError('matched comparison produced different review workloads')
        opportunity_counts = {
            'frozen': {method: _incident_opportunities(rows, k, method) for method in frozen},
            'matched_count': {method: _incident_opportunities(ranked, k, method) for method in matched},
        }
        results.append(dict(partition=str(partition), horizon=k, target_budget=PRIMARY_BUDGET,
                            frozen=frozen, matched_count=matched, incident_opportunities=opportunity_counts,
                            paired_group_intervals=paired_intervals(rows, k, draws=draws)))
    return results
