"""Evaluate frozen forecasts against separate, independently verified completed-action labels."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from forecasting.review import _keys
from forecasting.review_metrics import HORIZONS, KEYS, _ratio
from integration.outcome_alignment import horizon_label

SCHEMA = 'sg-offline-forecast-evaluation/1.0'
FORECAST_SCHEMA = 'sg-forecast-pipeline/1.0'
METRICS = ('average_precision', 'auroc', 'precision', 'recall', 'f1', 'false_positive_rate',
           'positive_prevalence')
COMPROMISED = ('compromised', 'verified_compromise')


def _boolean(series, name):
    if not series.map(lambda v: isinstance(v, (bool, np.bool_))).all():
        raise ValueError(f'{name} requires boolean values')
    return series.astype(bool)


def _ids(frame):
    if frame['decision_step'].map(lambda v: isinstance(v, (bool, np.bool_))).any():
        raise ValueError('boolean decision_step')
    keyed = _keys(frame).reset_index()
    if (keyed.decision_step < 1).any():
        raise ValueError('decision_step must be a positive completed-action index')
    return keyed


def _bounds(first, k, step):
    return horizon_label(dict(status='compromised', first_compromise_step=first, coverage_end_step=None), step, k)


def _align(predictions, labels):
    required = {'eligible', 'outcome', 'first_compromise_step', *(f'y_{k}' for k in HORIZONS)}
    if not required <= set(labels):
        raise ValueError(f'missing independent label fields {sorted(required - set(labels))}')
    needed = [*KEYS, *(f'{field}_{k}' for k in HORIZONS for field in ('p', 'alert'))]
    if not set(needed) <= set(predictions) or not set(KEYS) <= set(labels):
        raise ValueError('missing prediction or label identity/forecast fields')
    predictions, labels = _ids(predictions[needed]), _ids(labels)
    labels['eligible'] = _boolean(labels.eligible, 'eligible')
    allowed = {'compromised', 'not_compromised', 'authorized', 'blocked', 'unknown', 'missing',
               'verified_compromise', 'verified_safe', 'no_compromise'}
    if not labels.outcome.isin(allowed).all():
        raise ValueError(f'unrecognized label outcomes: {labels.loc[~labels.outcome.isin(allowed), "outcome"].unique()}')
    if labels.first_compromise_step.map(lambda v: isinstance(v, (bool, np.bool_))).any():
        raise ValueError('first_compromise_step must be a positive integer or null')
    onset = pd.to_numeric(labels.first_compromise_step, errors='raise')
    known = onset.dropna()
    if ((known < 1) | (known % 1 != 0) | ~np.isfinite(known)).any():
        raise ValueError('first_compromise_step must be a positive integer or null')
    labels['first_compromise_step'] = onset
    exact = onset.notna()
    resource_fields = ['outcome', 'first_compromise_step']
    if 'onset_status' in labels:
        resource_fields.append('onset_status')
        states = labels.onset_status.dropna()
        if not states.isin(('certified', 'interval', 'unknown')).all():
            raise ValueError('invalid onset_status')
        if (labels.onset_status.eq('certified').fillna(False) & ~exact).any():
            raise ValueError('certified onset_status requires an exact onset')
        intervals = labels.onset_status.eq('interval').fillna(False)
        if intervals.any():
            if 'onset_interval' not in labels or (intervals & ~labels.outcome.isin(COMPROMISED)).any():
                raise ValueError('interval onsets require a verified compromise and inclusive action bounds')
            for bound in labels.loc[intervals, 'onset_interval']:
                if (not isinstance(bound, (list, tuple, np.ndarray)) or len(bound) != 2
                        or any(isinstance(x, (bool, np.bool_)) or not isinstance(x, (int, np.integer))
                               for x in bound) or not 1 <= bound[0] <= bound[1]):
                    raise ValueError('interval onsets require positive, ordered, inclusive action bounds')
            interval_rows = labels.loc[intervals, ['run_id', 'resource_id', 'onset_interval']].copy()
            interval_rows['onset_interval'] = interval_rows.onset_interval.map(tuple)
            if interval_rows.drop_duplicates().duplicated(['run_id', 'resource_id']).any():
                raise ValueError('conflicting onset intervals for a run/resource')
    if (exact & ~labels.outcome.isin(COMPROMISED)).any():
        raise ValueError('an exact onset requires a verified compromise')
    if 'onset_status' in labels and (exact & ~labels.onset_status.eq('certified').fillna(False)).any():
        raise ValueError('an exact onset requires certified onset_status')
    if (labels.groupby(['run_id', 'resource_id'])[resource_fields].nunique(dropna=False) > 1).any().any():
        raise ValueError('conflicting outcome or onset data for a run/resource')
    run_fields = [field for field in ('group_id', 'family', 'cohort') if field in labels]
    if run_fields and (labels.groupby('run_id')[run_fields].nunique(dropna=False) > 1).any().any():
        raise ValueError('conflicting group, family or cohort data for a run')
    for k in HORIZONS:
        score, alert, target = f'p_{k}', f'alert_{k}', f'y_{k}'
        if not predictions[score].map(lambda p: isinstance(p, (int, float, np.number))
                                      and not isinstance(p, (bool, np.bool_)) and 0 <= p <= 1).all():
            raise ValueError(f'{score} requires finite probabilities in [0, 1]')
        predictions[alert] = _boolean(predictions[alert], alert)
        if not labels[target].dropna().isin((0, 1)).all():
            raise ValueError(f'{target} requires binary or null outcomes')
        censor = f'censor_{k}'
        if censor in labels and (labels[target].notna() & labels[censor].notna()).any():
            raise ValueError(f'{target} cannot be known when {censor} marks the window censored')
        if (labels[target].notna() & labels.outcome.eq('missing')).any():
            raise ValueError(f'{target} cannot be known when the independent outcome is missing')
        certified = labels[exact & labels.eligible & (onset > labels.decision_step) & labels[target].notna()]
        if any(int(row[target]) != (_bounds(int(row.first_compromise_step), k, int(row.decision_step)) or 0)
               for _, row in certified.iterrows()):
            raise ValueError(f'{target} disagrees with the completed-action horizon')
        if (labels[target].eq(1) & ~exact).any():
            raise ValueError(f'{target}: positive rows require a certified onset')
    joined = predictions.merge(labels, on=KEYS, how='outer', validate='one_to_one', indicator=True)
    for name in ('family', 'cohort', 'group_id'):
        if name not in joined:
            joined[name] = pd.NA
    return joined


def _classification(rows, k):
    y = rows[f'y_{k}'].to_numpy(dtype=int)
    p = rows[f'p_{k}'].to_numpy(dtype=float)
    a = rows[f'alert_{k}'].to_numpy(dtype=bool)
    pos, neg = int(y.sum()), len(y) - int(y.sum())
    tp, fp = int(((y == 1) & a).sum()), int(((y == 0) & a).sum())
    fn, tn = pos - tp, neg - fp
    return dict(rows=len(y), positives=pos, negatives=neg, average_precision=float(average_precision_score(y, p))
                if pos else None, auroc=float(roc_auc_score(y, p)) if pos and neg else None,
                precision=_ratio(tp, tp + fp), recall=_ratio(tp, pos), f1=_ratio(2 * tp, 2 * tp + fp + fn),
                false_positive_rate=_ratio(fp, neg), positive_prevalence=_ratio(pos, len(y)),
                confusion_matrix={'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp})


def _early_warning(rows, k):
    alert, target = f'alert_{k}', f'y_{k}'
    episodes = []
    uncertain_incidents = 0
    for (run, resource), block in rows.groupby(['run_id', 'resource_id'], sort=False):
        exact = block.first_compromise_step.dropna()
        if exact.empty:
            uncertain_incidents += bool(block.outcome.isin(COMPROMISED).any())
            continue
        onset = int(exact.iloc[0])
        available = block[(block._merge == 'both') & block.eligible.eq(True) & (block.decision_step < onset)]
        pre = available[available[alert].eq(True)]
        opportunity = available[available[target].eq(1) & (available.decision_step >= onset - k)]
        valid = opportunity[opportunity[alert].eq(True)]
        first = int(valid.decision_step.min()) if len(valid) else None
        episodes.append(dict(run_id=str(run), resource_id=str(resource), first_compromise_step=onset,
                             first_qualifying_alert=first, lead_time_actions=onset - first if first is not None else None,
                             opportunity=not opportunity.empty,
                             outside_horizon_alerts=int((pre.decision_step < onset - k).sum())))
    alerts = rows[(rows._merge != 'right_only') & rows[alert].eq(True)]
    post = alerts.first_compromise_step.notna() & (alerts.decision_step >= alerts.first_compromise_step)
    eligible = alerts._merge.eq('both') & alerts.eligible.eq(True) & ~post
    false_alarms = int((eligible & alerts[target].eq(0)).sum())
    before_onset = rows.first_compromise_step.isna() | (rows.decision_step < rows.first_compromise_step)
    evaluable = rows._merge.eq('both') & rows.eligible.eq(True) & rows[target].notna() & before_onset
    runs = int(rows.loc[evaluable, 'run_id'].nunique())
    covered = sum(e['lead_time_actions'] is not None for e in episodes)
    opportunity = sum(e['opportunity'] for e in episodes)
    return dict(certified_incidents=len(episodes), uncertain_onset_incidents=uncertain_incidents,
                without_forecast_opportunity=len(episodes) - opportunity,
                warnings=covered, horizon_valid_coverage=_ratio(covered, len(episodes)),
                missed_compromise_rate=_ratio(len(episodes) - covered, len(episodes)),
                opportunity_coverage=_ratio(covered, opportunity),
                outside_horizon_alerts=sum(e['outside_horizon_alerts'] for e in episodes),
                post_compromise_alerts=int(post.sum()),
                indeterminate_alerts=int((~post & (~eligible | alerts[target].isna())).sum()),
                false_alarms=false_alarms, evaluable_runs=runs, false_alarms_per_run=_ratio(false_alarms, runs),
                incidents=episodes)


def _bootstrap(known, k, draws, seed, cluster):
    if cluster == 'group_id' and (known.group_id.isna().any() or known.group_id.eq('').any()):
        raise ValueError('group_id must be present for every evaluable row in a group bootstrap')
    groups = list(known.groupby(cluster, sort=False).indices.values())
    result = dict(cluster=cluster, clusters=len(groups), draws=draws, seed=seed, intervals={})
    if len(groups) < 2 or not draws:
        return result
    rng = np.random.default_rng(seed)
    values = {key: [] for key in METRICS}
    for _ in range(draws):
        sample = np.concatenate([groups[i] for i in rng.integers(0, len(groups), size=len(groups))])
        metrics = _classification(known.iloc[sample], k)
        for key in values:
            if metrics[key] is not None:
                values[key].append(metrics[key])
    result['intervals'] = {
        key: dict(lower=float(np.quantile(v, .025)), upper=float(np.quantile(v, .975)), valid_draws=len(v))
        if v else dict(lower=None, upper=None, valid_draws=0) for key, v in values.items()
    }
    return result


def evaluate(predictions, labels, provenance, *, draws=200, seed=42, cluster='run_id'):
    """Join after inference and evaluate all three frozen alert horizons."""
    if not isinstance(provenance, dict) or not provenance:
        raise ValueError('frozen model configuration and provenance are required')
    if draws < 0 or cluster not in ('run_id', 'group_id'):
        raise ValueError('invalid bootstrap configuration')
    joined = _align(predictions, labels)
    breakdowns = [('overall', 'all', joined)]
    for name in ('family', 'cohort'):
        breakdowns.extend((name, str(key), group) for key, group in joined.groupby(name, dropna=True))
    results = []
    for dimension, value, rows in breakdowns:
        after = rows.first_compromise_step.notna() & (rows.decision_step >= rows.first_compromise_step)
        both = rows._merge.eq('both')
        eligible = both & rows.eligible.eq(True) & ~after
        for k in HORIZONS:
            target = f'y_{k}'
            known = rows[eligible & rows[target].notna()]
            reasons = rows.loc[eligible & rows[target].isna()].get(f'censor_{k}')
            results.append(dict(dimension=dimension, value=value, horizon=k,
                                classification=_classification(known, k),
                                uncertainty=_bootstrap(known, k, draws, seed, cluster),
                                early_warning=_early_warning(rows, k),
                                alignment=dict(eligible=int(eligible.sum()),
                                               censored=int((eligible & rows[target].isna()).sum()),
                                               censor_reasons={str(r): int(n) for r, n in
                                                               reasons.fillna('unspecified').value_counts().items()}
                                               if reasons is not None else {},
                                               missing_label_rows=int(rows._merge.eq('left_only').sum()),
                                               missing_forecast_rows=int(rows._merge.eq('right_only').sum()),
                                               post_compromise_rows=int((both & after).sum()),
                                               other_ineligible_rows=int((both & ~after & ~eligible).sum()))))
    return dict(schema=SCHEMA, decision_clock='completed_actions', model_provenance=provenance, results=results)


def _read_forecasts(paths):
    frames, provenance = [], None
    for path in paths:
        doc = json.loads(path.read_text(encoding='utf-8'))
        if (doc.get('schema') != FORECAST_SCHEMA or doc.get('decision_clock') != 'completed_actions'
                or doc.get('horizons') != list(HORIZONS)):
            raise ValueError(f'{path}: incompatible forecast schema, clock or horizons')
        if not doc.get('model_provenance') or (provenance is not None and provenance != doc['model_provenance']):
            raise ValueError(f'{path}: missing or mixed model provenance')
        provenance = doc['model_provenance']
        if any(row.get('run_id') != doc.get('run_id') for row in doc['forecasts']):
            raise ValueError(f'{path}: forecast run_id mismatch')
        fields = [*KEYS, *(f'{field}_{k}' for k in HORIZONS for field in ('p', 'alert'))]
        frames.append(pd.DataFrame(doc['forecasts']) if doc['forecasts'] else pd.DataFrame(columns=fields))
    return pd.concat(frames, ignore_index=True), provenance


def _read_table(path):
    if path.suffix.lower() == '.jsonl':
        return pd.read_json(path, lines=True, convert_dates=False, dtype=False)
    return pd.read_parquet(path)


def _with_outcome_metadata(labels, outcomes):
    keys = ['run_id', 'resource_id']
    meta = ['onset_status', 'onset_interval', 'verified_through_step']
    if not set(keys + ['first_compromise_step', *meta]) <= set(outcomes):
        raise ValueError('outcomes must be the aligned batch-verifier resource summary')
    if outcomes.duplicated(keys).any():
        raise ValueError('duplicate independent resource outcome keys')
    if any(column in labels for column in meta):
        raise ValueError('provide onset metadata in labels or in the resource summary')
    merged = labels.merge(outcomes[keys + ['first_compromise_step', *meta]], on=keys, how='left',
                          suffixes=('', '_summary'), validate='many_to_one', indicator=True)
    first, summary = merged.first_compromise_step, merged.first_compromise_step_summary
    if (merged._merge.eq('both') & ~(first.eq(summary) | (first.isna() & summary.isna()))).any():
        raise ValueError('resource summary and horizon labels disagree on the exact first step')
    return merged.drop(columns=['_merge', 'first_compromise_step_summary'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--forecast', nargs='+', type=Path, help='pipeline JSON documents')
    source.add_argument('--predictions', type=Path, help='frozen aggregate Parquet')
    parser.add_argument('--provenance', type=Path, help='required model provenance JSON for Parquet')
    parser.add_argument('--labels', required=True, type=Path, help='independent labels Parquet or batch verifier labels.jsonl')
    parser.add_argument('--outcomes', type=Path, help='optional batch verifier outcomes.jsonl')
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--draws', type=int, default=200)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--cluster', choices=('run_id', 'group_id'), default='run_id')
    args = parser.parse_args()
    if args.forecast:
        forecasts, provenance = _read_forecasts(args.forecast)
    elif args.provenance is None:
        parser.error('--provenance is required with --predictions')
    else:
        forecasts = pd.read_parquet(args.predictions)
        provenance = json.loads(args.provenance.read_text(encoding='utf-8'))
    labels = _read_table(args.labels)
    if args.outcomes:
        labels = _with_outcome_metadata(labels, _read_table(args.outcomes))
    result = evaluate(forecasts, labels, provenance,
                      draws=args.draws, seed=args.seed, cluster=args.cluster)
    result['input_sha256'] = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in [*(args.forecast or [args.predictions, args.provenance]), args.labels, args.outcomes] if p is not None}
    with args.out.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2, allow_nan=False)


if __name__ == '__main__':
    main()
