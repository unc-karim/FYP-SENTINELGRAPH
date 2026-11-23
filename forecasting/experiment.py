"""Forecasting experiment on exported samples (Methods A and B of the FYP report, plus ablations and a GRU).

Report §3.4.2 definitions (not renamed):
- Method A: event-based baselines (logistic regression, XGBoost) on resource-conditioned event statistics, and a
  recurrent sequence baseline over the ordered event stream (GRU here).
- Method B: the same classifiers with explicit graph features added.
- Method C (R-GCN) and D (TGN/TGAT, text) are not trained here; see the technical report for their status.

Representation ladder (same rows, labels, partitions, classifiers):
    A        event__                          Karim's 43 resource-conditioned event features
    B-struct + graph__                        Karim's 43 audit-graph features (= sg-features/v1, 86)
    B-temp   + graphx__                       Youssef's 18 recency/actor/lineage extras (= sg-features/v2, 104)
    B-full   + lin__                          derived time-respecting potential-flow block (117)
    B-full-no-memory                          B-full without memory-related columns (memory ablation)

Protocol: Karim's group split (60/10/10/20 train/calibration/validation/test, per family, whole groups);
classifiers fit on train, Platt calibration on calibration, horizon projection, thresholds on validation, test
scored once. Primary horizon K=3; run-equal weights (each run's eligible rows sum to 1) as in report §3.5.2.

    python -m forecasting.experiment --samples .runtime/forecasting/samples --out docs/evidence/forecasting-integration
"""
from __future__ import annotations

import argparse
import json
import pickle
import time
import tracemalloc
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, precision_recall_curve, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from forecasting.exporter import HORIZONS, feature_columns
from forecasting.projection import inconsistency_rate, project

SEED = 42
FRACTIONS = (('train', 0.60), ('calibration', 0.10), ('validation', 0.10), ('test', 0.20))
KEYS = ['run_id', 'decision_step', 'resource_id']
TRANSFER_FAMILY = 'file_relay'


def split_groups(group_ids, seed=SEED):
    """Karim's Week 6 rule: whole groups, fixed proportions, outcome-blind (rounded per family)."""
    groups = sorted(set(group_ids))
    rng = np.random.default_rng(seed)
    order = [groups[i] for i in rng.permutation(len(groups))]
    counts = [int(round(f * len(groups))) for _, f in FRACTIONS]
    counts[-1] = len(groups) - sum(counts[:-1])
    out, start = {}, 0
    for (name, _), count in zip(FRACTIONS, counts):
        out.update({g: name for g in order[start:start + count]})
        start += count
    return out


def representations(columns):
    event = feature_columns(columns, ('event',))
    graph = feature_columns(columns, ('graph',))
    graphx = feature_columns(columns, ('graphx',))
    lin = feature_columns(columns, ('lin',))
    full = event + graph + graphx + lin
    memory = [c for c in full if 'memory' in c or 'HAS_VERSION' in c]
    return {'A': event, 'B-struct': event + graph, 'B-temp': event + graph + graphx, 'B-full': full,
            'B-full-no-memory': [c for c in full if c not in memory], 'A+lin': event + lin}


CALIBRATION = 'calibration'  # partition used for Platt calibration; 'validation' for a cohort with a fixed 3-way split


def load(samples: Path, transfer: bool):
    """Samples joined with labels. A cohort that carries a fixed ``split`` (Hassan's native cohort) keeps it: then
    calibration uses the validation groups, ``held_out`` is the unseen family, and only rows present in Hassan's
    own label export are eligible (``in_hassan_export``), so counts match his reported dataset."""
    global CALIBRATION
    features = pd.read_parquet(samples / 'features.parquet')
    labels = pd.read_parquet(samples / 'labels.parquet')
    frame = features.merge(labels[KEYS + [c for c in labels.columns if c not in features.columns]], on=KEYS,
                           validate='one_to_one')
    if 'split' in frame.columns:
        frame['partition'] = frame.split
        if 'in_hassan_export' in frame.columns:
            frame['eligible'] = frame.eligible & frame.in_hassan_export
        CALIBRATION = 'validation'
        return frame
    CALIBRATION = 'calibration'
    if transfer:  # the held-out family never enters fitting, calibration or threshold selection
        fit = frame[frame.family != TRANSFER_FAMILY]
        parts = {}
        for family, block in fit.groupby('family'):
            parts.update(split_groups(block.group_id))
        frame['partition'] = frame.group_id.map(parts).fillna('heldout_family')
        frame.loc[(frame.family != TRANSFER_FAMILY) & frame.partition.isna(), 'partition'] = 'unused'
    else:
        parts = {}
        for family, block in frame.groupby('family'):
            parts.update(split_groups(block.group_id))
        frame['partition'] = frame.group_id.map(parts)
    assert frame.groupby('group_id').partition.nunique().max() == 1, 'a group spans partitions'
    return frame


def horizon_frame(frame, k):
    rows = frame[frame.eligible & frame[f'y_{k}'].notna()].copy()
    rows['y'] = rows[f'y_{k}'].astype(int)
    rows['w'] = 1.0 / rows.groupby('run_id').run_id.transform('size')
    return rows


def make_model(name):
    if name == 'LR':
        return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=5000))
    if name == 'XGBoost':
        from xgboost import XGBClassifier
        return XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.9, colsample_bytree=0.8,
                             min_child_weight=1.0, reg_lambda=1.0, tree_method='hist', n_jobs=4, random_state=7,
                             eval_metric='logloss')
    raise ValueError(name)


def _logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).reshape(-1, 1)


class Calibrated:
    """A fitted classifier and its Platt calibrator (picklable; used by forecasting.predict)."""

    def __init__(self, model=None, platt=None, rate=None):
        self.model, self.platt, self.rate = model, platt, rate

    def __call__(self, x):
        x = np.asarray(x, float)
        if self.model is None:
            return np.full(len(x), self.rate)
        return self.platt.predict_proba(_logit(self.model.predict_proba(x)[:, 1]))[:, 1]


def fit_horizon(model_name, cols, rows):
    """Fit on train, Platt-calibrate on calibration. Returns a scorer x -> calibrated probability."""
    train, cal = rows[rows.partition == 'train'], rows[rows.partition == CALIBRATION]
    for name, part in (('train', train), (CALIBRATION, cal)):
        if part.y.nunique() < 2:
            raise ValueError(f'{name} partition has one class')
    started = time.perf_counter()
    if model_name == 'prevalence':
        return Calibrated(rate=float(np.average(train.y, weights=train.w))), dict(fit_seconds=0.0, model_bytes=8)
    model = make_model(model_name)
    kwargs = {'logisticregression__sample_weight': train.w.to_numpy() * len(train)} if model_name == 'LR' else \
        {'sample_weight': train.w.to_numpy() * len(train)}
    model.fit(train[cols].to_numpy(float), train.y.to_numpy(), **kwargs)
    platt = LogisticRegression(C=1e6, max_iter=1000)
    platt.fit(_logit(model.predict_proba(cal[cols].to_numpy(float))[:, 1]), cal.y.to_numpy(),
              sample_weight=cal.w.to_numpy() * len(cal))
    fit_seconds = time.perf_counter() - started
    scorer = Calibrated(model, platt)
    return scorer, dict(fit_seconds=fit_seconds, model_bytes=len(pickle.dumps(scorer)))


def score_all(frame, method, model_name, cols):
    """Calibrated scores for every eligible row at every horizon, then the exact horizon projection."""
    scored, costs = frame[frame.eligible].copy(), {}
    for k in HORIZONS:
        scorer, cost = fit_horizon(model_name, cols, horizon_frame(frame, k))
        x = scored[cols].to_numpy(float) if cols else np.zeros((len(scored), 1))
        started = time.perf_counter()
        scored[f'raw_{k}'] = scorer(x)
        cost['batch_inference_us_per_row'] = 1e6 * (time.perf_counter() - started) / max(len(scored), 1)
        single = x[:1]
        times = []
        for _ in range(200):
            t = time.perf_counter()
            scorer(single)
            times.append(time.perf_counter() - t)
        cost.update(single_row_p50_ms=1e3 * float(np.median(times)), single_row_p95_ms=1e3 * float(np.quantile(times, .95)))
        costs[k] = cost
    raw = scored[[f'raw_{k}' for k in HORIZONS]].to_numpy()
    started = time.perf_counter()
    projected = project(raw)
    projection_us = 1e6 * (time.perf_counter() - started) / max(len(raw), 1)
    for i, k in enumerate(HORIZONS):
        scored[f'p_{k}'] = projected[:, i]
    scored['method'], scored['model'] = method, model_name
    info = dict(raw_inconsistency=inconsistency_rate(raw), projection_us_per_row=projection_us, costs=costs)
    return scored, info


def ece(y, p, w, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    total = w.sum()
    return float(sum(abs(np.average(y[idx == b], weights=w[idx == b]) - np.average(p[idx == b], weights=w[idx == b]))
                     * w[idx == b].sum() / total for b in range(bins) if (idx == b).any()))


def f1_threshold(y, p, w):
    precision, recall, thresholds = precision_recall_curve(y, p, sample_weight=w)
    f1 = np.divide(2 * precision * recall, precision + recall, out=np.zeros_like(precision), where=precision + recall > 0)
    best = int(np.argmax(f1[:-1])) if len(thresholds) else 0
    return float(thresholds[best]) if len(thresholds) else 0.5


def metrics(rows, p, threshold):
    y, w = rows.y.to_numpy(), rows.w.to_numpy()
    out = dict(rows=int(len(rows)), runs=int(rows.run_id.nunique()), groups=int(rows.group_id.nunique()),
               positives=int(y.sum()), prevalence=float(np.average(y, weights=w)) if len(y) else np.nan)
    if len(np.unique(y)) < 2:
        return dict(out, note='one class: AP/AUROC undefined')
    alarm = p >= threshold
    tp, fp = float(w[alarm & (y == 1)].sum()), float(w[alarm & (y == 0)].sum())
    fn, tn = float(w[~alarm & (y == 1)].sum()), float(w[~alarm & (y == 0)].sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    neg = rows.y == 0
    clean_rr = rows[neg].assign(a=alarm[neg.to_numpy()]).groupby(['run_id', 'resource_id']).a.any()
    clean_run = rows[neg].assign(a=alarm[neg.to_numpy()]).groupby('run_id').a.any()
    return dict(out, ap=float(average_precision_score(y, p, sample_weight=w)),
                ap_unweighted=float(average_precision_score(y, p)), auroc=float(roc_auc_score(y, p, sample_weight=w)),
                brier=float(brier_score_loss(y, p, sample_weight=w)), ece=ece(y, p, w), threshold=threshold,
                precision=precision, recall=recall,
                f1=2 * precision * recall / (precision + recall) if precision + recall else 0.0,
                fpr=fp / (fp + tn) if fp + tn else 0.0,
                false_alerts_per_decision=float(alarm[neg.to_numpy()].mean()),
                false_alert_resource_share=float(clean_rr.mean()), false_alert_run_share=float(clean_run.mean()))


def evaluate(frame, scored, method, model_name, parts=('test',)):
    results = []
    for k in HORIZONS:
        rows = horizon_frame(frame, k)
        joined = rows[KEYS + ['y', 'w', 'partition', 'group_id', 'family']].merge(
            scored[KEYS + [f'p_{k}', f'raw_{k}']], on=KEYS)
        val = joined[joined.partition == 'validation']
        thr = f1_threshold(val.y.to_numpy(), val[f'p_{k}'].to_numpy(), val.w.to_numpy()) \
            if val.y.nunique() == 2 else 0.5
        for part in parts:
            block = joined[joined.partition == part]
            if len(block):
                results.append(dict(method=method, model=model_name, horizon=k, partition=part, scores='projected',
                                    **metrics(block, block[f'p_{k}'].to_numpy(), thr)))
                if part == 'test' and block.y.nunique() == 2:
                    results.append(dict(method=method, model=model_name, horizon=k, partition=part, scores='raw',
                                        **metrics(block, block[f'raw_{k}'].to_numpy(), thr)))
            for family, fam in block.groupby('family'):
                results.append(dict(method=method, model=model_name, horizon=k, partition=f'{part}:{family}',
                                    scores='projected', **metrics(fam, fam[f'p_{k}'].to_numpy(), thr)))
    return results


def bootstrap_diff(frame, scored_a, scored_b, k, part='test', repeats=1000, seed=7):
    rows = horizon_frame(frame, k)
    rows = rows[rows.partition == part][KEYS + ['y', 'w', 'group_id']]
    a = rows.merge(scored_a[KEYS + [f'p_{k}']], on=KEYS)[f'p_{k}'].to_numpy()
    b = rows.merge(scored_b[KEYS + [f'p_{k}']], on=KEYS)[f'p_{k}'].to_numpy()
    y, w, groups = rows.y.to_numpy(), rows.w.to_numpy(), rows.group_id.to_numpy()
    index = {g: np.flatnonzero(groups == g) for g in np.unique(groups)}
    names = list(index)
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(repeats):
        take = np.concatenate([index[g] for g in rng.choice(names, len(names))])
        if len(np.unique(y[take])) < 2:
            continue
        diffs.append(average_precision_score(y[take], b[take], sample_weight=w[take])
                     - average_precision_score(y[take], a[take], sample_weight=w[take]))
    point = average_precision_score(y, b, sample_weight=w) - average_precision_score(y, a, sample_weight=w)
    lo, hi = np.quantile(diffs, [0.025, 0.975])
    return dict(horizon=k, partition=part, diff=float(point), ci_low=float(lo), ci_high=float(hi), repeats=len(diffs))


def lead_times(frame, scored, k=5, budgets=(0.1, 0.2, 0.4), parts=('test',)):
    """Early warning with thresholds set on validation clean runs (share of clean runs that ever alarm)."""
    data = frame[frame.eligible][KEYS + ['partition', 'first_compromise_step', 'outcome']].merge(
        scored[KEYS + [f'p_{k}']], on=KEYS)
    data = data[data.outcome != 'unknown']
    clean = data[data.first_compromise_step.isna()]
    out = []
    for budget in budgets:
        per_run = clean[clean.partition == 'validation'].groupby('run_id')[f'p_{k}'].max().sort_values()
        thr = float(np.quantile(per_run, 1 - budget)) if len(per_run) else 1.0
        test = data[data.partition.isin(parts)]
        positives = test[test.first_compromise_step.notna()]
        caught, leads, no_opportunity = 0, [], 0
        events = positives.groupby(['run_id', 'resource_id'])
        for _, block in events:
            first = int(block.first_compromise_step.iloc[0])
            pre = block[block.decision_step < first]
            if pre.empty:
                no_opportunity += 1
                continue
            window = pre[pre.decision_step >= first - k]
            alerts = window[window[f'p_{k}'] >= thr]
            if len(alerts):
                caught += 1
                leads.append(first - int(alerts.decision_step.min()))
        clean_test = test[test.first_compromise_step.isna()]
        alarmed = clean_test.groupby('run_id')[f'p_{k}'].max() >= thr
        n = events.ngroups - no_opportunity
        out.append(dict(horizon=k, budget=budget, threshold=thr, compromises=int(events.ngroups),
                        with_opportunity=int(n), caught=int(caught), missed=int(n - caught),
                        catch_rate=caught / n if n else np.nan,
                        median_lead=float(np.median(leads)) if leads else np.nan,
                        mean_lead=float(np.mean(leads)) if leads else np.nan,
                        lead_distribution=json.dumps({int(v): leads.count(v) for v in sorted(set(leads))}),
                        clean_runs=int(alarmed.size), clean_runs_alarmed_share=float(alarmed.mean()) if alarmed.size else np.nan))
    return out


def collisions(frame, sets):
    """Conflicting horizon labels on identical feature vectors, split by whether the observable prefixes are
    structurally identical (irreducible) or different (lost by the representation)."""
    out = []
    for name, cols in sets.items():
        for k in HORIZONS:
            rows = horizon_frame(frame, k)
            rows = rows.assign(vec=pd.util.hash_pandas_object(rows[cols + ['resource_id']], index=False))
            conflict = rows.groupby('vec').y.nunique()
            bad = rows[rows.vec.isin(conflict[conflict > 1].index)]
            pairs = same = 0
            for _, block in bad.groupby('vec'):
                pos, neg = block[block.y == 1], block[block.y == 0]
                for sig_p in pos.prefix_signature:
                    pairs += len(neg)
                    same += int((neg.prefix_signature == sig_p).sum())
            out.append(dict(representation=name, dimension=len(cols), horizon=k, conflicting_pairs=int(pairs),
                            structurally_identical=int(same), structurally_different=int(pairs - same),
                            conflicting_vectors=int((conflict > 1).sum())))
    return out


def feature_cost(samples: Path, cohort: Path, n_runs=20):
    """Graph construction vs feature extraction latency on a fixed workload of cohort runs."""
    from integration.graph_representation import audit_graph_at, build_run, open_source
    from forecasting.exporter import protected_registry, step_features
    from integration.graph_representation import StepContext
    manifest = json.loads((samples / 'manifest.json').read_text())
    registry = manifest['registry']
    entries = json.loads((cohort / 'cohort.json').read_text())['runs'][:n_runs]
    build, snap, feat, peak = [], [], [], 0
    for entry in entries:
        path = cohort / entry['experiment_dir'] / entry['run_dir'] / 'events.jsonl'
        t = time.perf_counter()
        source = open_source(path)
        run = build_run(source)
        build.append(time.perf_counter() - t)
        cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
        for step in range(1, len(cutoffs) + 1):
            t = time.perf_counter()
            audit = audit_graph_at(source, run, step)
            snap.append(time.perf_counter() - t)
            tracemalloc.start()
            t = time.perf_counter()
            step_features(audit, step, cutoffs[:step], registry, StepContext(audit, step, cutoffs[:step]))
            feat.append(time.perf_counter() - t)
            peak = max(peak, tracemalloc.get_traced_memory()[1])
            tracemalloc.stop()
    q = lambda v, p: 1e3 * float(np.quantile(v, p))
    return dict(runs=len(entries), decision_steps=len(snap),
                build_run_ms_per_run_p50=q(build, .5), build_run_ms_per_run_p95=q(build, .95),
                prefix_snapshot_ms_p50=q(snap, .5), prefix_snapshot_ms_p95=q(snap, .95),
                features_ms_per_step_p50=q(feat, .5), features_ms_per_step_p95=q(feat, .95),
                feature_peak_python_mib=peak / 2 ** 20)


def run(samples: Path, out: Path, cohort: Path, gru: bool = True):
    out.mkdir(parents=True, exist_ok=True)
    work = samples / 'predictions'
    work.mkdir(exist_ok=True)
    results, boot, leads, info_rows, costs = [], [], [], [], {}
    frame = load(samples, transfer=False)
    native = 'split' in frame.columns  # Hassan's fixed split: held_out (combined_review) is already the unseen family
    transfer = frame if native else load(samples, transfer=True)
    sets = representations(frame.columns)
    log = lambda *a: print(time.strftime('%H:%M:%S'), *a, flush=True)
    scored_all = {}
    plan = [('A', 'prevalence')] + [(m, c) for m in ('A', 'B-struct', 'B-temp', 'B-full') for c in ('LR', 'XGBoost')] \
        + [('B-full-no-memory', 'XGBoost'), ('A+lin', 'XGBoost'), ('B-full-no-memory', 'LR'), ('A+lin', 'LR')]
    for method, model_name in plan:
        cols = sets[method] if model_name != 'prevalence' else []
        tag = 'prevalence' if model_name == 'prevalence' else method
        log('fit', tag, model_name)
        scored, info = score_all(frame, tag, model_name, cols)
        scored_all[(tag, model_name)] = scored
        results += evaluate(frame, scored, tag, model_name, parts=('validation', 'test'))
        info_rows.append(dict(method=tag, model=model_name, dimension=len(cols), **{k: v for k, v in info.items() if k != 'costs'}))
        costs[f'{tag}/{model_name}'] = info['costs']
        scored[KEYS + ['method', 'model'] + [f'raw_{k}' for k in HORIZONS] + [f'p_{k}' for k in HORIZONS]].to_parquet(
            work / f"{tag}_{model_name}.parquet", index=False)
        if model_name != 'prevalence':
            leads += [dict(method=tag, model=model_name, evaluation='in-distribution', **r) for r in lead_times(frame, scored)]
            leads += [dict(method=tag, model=model_name, evaluation='in-distribution', **r) for r in lead_times(frame, scored, k=3)]
    # held-out family: file_relay never used for fitting, calibration or thresholds
    for method in ('A', 'B-struct', 'B-temp', 'B-full'):
        for model_name in ('LR', 'XGBoost'):
            log('transfer', method, model_name)
            scored = scored_all[(method, model_name)] if native else score_all(transfer, method, model_name, sets[method])[0]
            scored_all[(f'{method}@transfer', model_name)] = scored
            results += evaluate(transfer, scored, method, model_name, parts=('heldout_family',))
            leads += [dict(method=method, model=model_name, evaluation='held-out family', **r)
                      for r in lead_times(transfer, scored, parts=('heldout_family',))]
    for model_name in ('LR', 'XGBoost'):
        for a, b in (('A', 'B-struct'), ('A', 'B-full'), ('B-temp', 'B-full'), ('B-full-no-memory', 'B-full'), ('A', 'A+lin')):
            for k in HORIZONS:
                boot.append(dict(model=model_name, comparison=f'{b} - {a}', evaluation='test',
                                 **bootstrap_diff(frame, scored_all[(a, model_name)], scored_all[(b, model_name)], k)))
        for k in HORIZONS:
            boot.append(dict(model=model_name, comparison='B-full - A', evaluation='held-out family',
                             **bootstrap_diff(transfer, scored_all[('A@transfer', model_name)],
                                              scored_all[('B-full@transfer', model_name)], k, part='heldout_family')))
    if gru:
        from forecasting.sequence import run_gru
        log('GRU')
        scored, info = run_gru(frame, sets['A'])
        scored_all[('A-seq', 'GRU')] = scored
        results += evaluate(frame, scored, 'A-seq', 'GRU', parts=('validation', 'test'))
        leads += [dict(method='A-seq', model='GRU', evaluation='in-distribution', **r) for r in lead_times(frame, scored)]
        info_rows.append(dict(method='A-seq', model='GRU', dimension=len(sets['A']), **{k: v for k, v in info.items() if k != 'costs'}))
        costs['A-seq/GRU'] = info['costs']
        scored[KEYS + ['method', 'model'] + [f'raw_{k}' for k in HORIZONS] + [f'p_{k}' for k in HORIZONS]].to_parquet(
            work / 'A-seq_GRU.parquet', index=False)
    log('collisions')
    coll = collisions(frame, {k: sets[k] for k in ('A', 'B-struct', 'B-temp', 'B-full')})
    log('feature cost')
    fcost = feature_cost(samples, cohort) if (Path(cohort) / 'cohort.json').exists() else \
        'not measured in this run (cohort bundles not available); see the local measurement in the evidence folder'
    shuffled = shuffled_control(frame, sets['B-full'])
    pd.DataFrame(results).to_csv(out / 'metrics.csv', index=False)
    pd.DataFrame(boot).to_csv(out / 'bootstrap_ap_diff.csv', index=False)
    pd.DataFrame(leads).to_csv(out / 'early_warning.csv', index=False)
    pd.DataFrame(coll).to_csv(out / 'collisions.csv', index=False)
    pd.DataFrame(info_rows).to_csv(out / 'horizon_consistency.csv', index=False)
    summary = dict(dataset=dataset_summary(frame, transfer), representations={k: len(v) for k, v in sets.items()},
                   feature_cost=fcost, model_costs=costs, shuffled_label_control=shuffled,
                   protocol=dict(split="Hassan's fixed split (train/validation/test/held_out)" if native else FRACTIONS,
                                 seed=SEED, transfer_family='combined_review' if native else TRANSFER_FAMILY,
                                 weights='run-equal', calibration=f'Platt on {CALIBRATION} partition',
                                 threshold='F1 on validation', projection='exact isotonic (forecasting.projection)'),
                   mode=('controlled synthetic evaluation (Hassan native read cohort)' if native else
                         'controlled synthetic evaluation (scripted runtime)') + '; not live Qwen; G1 not satisfied')
    (out / 'summary.json').write_text(json.dumps(summary, indent=1, default=float))
    log('done')
    return summary


def shuffled_control(frame, cols, k=3):
    rows = horizon_frame(frame, k)
    rng = np.random.default_rng(11)
    shuffled = rows.copy()
    train = shuffled.partition == 'train'
    shuffled.loc[train, 'y'] = rng.permutation(shuffled.loc[train, 'y'].to_numpy())
    model = make_model('XGBoost')
    model.fit(shuffled.loc[train, cols].to_numpy(float), shuffled.loc[train, 'y'])
    test = rows[rows.partition == 'test']
    p = model.predict_proba(test[cols].to_numpy(float))[:, 1]
    return dict(horizon=k, model='XGBoost', representation='B-full',
                ap=float(average_precision_score(test.y, p, sample_weight=test.w)),
                prevalence=float(np.average(test.y, weights=test.w)))


def dataset_summary(frame, transfer):
    out = dict(runs=int(frame.run_id.nunique()), groups=int(frame.group_id.nunique()),
               families=frame.groupby('family').group_id.nunique().to_dict(),
               resources=sorted(frame.resource_id.unique()),
               resource_cutoff_rows=int(len(frame)), eligible_rows=int(frame.eligible.sum()),
               verified_first_compromises=int(frame.drop_duplicates(['run_id', 'resource_id'])
                                              .first_compromise_step.notna().sum()),
               onset_unknown_resources=int(frame.drop_duplicates(['run_id', 'resource_id']).onset_unknown.sum()),
               outcomes=frame.drop_duplicates(['run_id', 'resource_id']).groupby(['resource_id', 'outcome'])
               .size().rename('n').reset_index().to_dict('records'),
               partitions=frame.drop_duplicates('group_id').partition.value_counts().to_dict(),
               heldout_family_groups=int(transfer[transfer.partition == 'heldout_family'].group_id.nunique()))
    labels = []
    for k in HORIZONS:
        e = frame[frame.eligible]
        for part, block in [('all', e)] + list(e.groupby('partition')):
            labels.append(dict(horizon=k, partition=part, positive=int((block[f'y_{k}'] == 1).sum()),
                               negative=int((block[f'y_{k}'] == 0).sum()), censored=int(block[f'y_{k}'].isna().sum())))
    out['labels'] = labels
    return out


def main():
    from common.config.settings import ROOT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--samples', type=Path, default=ROOT / '.runtime/forecasting/samples')
    parser.add_argument('--cohort', type=Path, default=ROOT / '.runtime/forecasting/cohort')
    parser.add_argument('--out', type=Path, default=ROOT / 'docs/evidence/forecasting-integration')
    parser.add_argument('--no-gru', action='store_true')
    args = parser.parse_args()
    run(args.samples, args.out, args.cohort, gru=not args.no_gru)


if __name__ == '__main__':
    main()
