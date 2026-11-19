"""Phase 3: a compact, interpretable, domain-independent representation (sg-features/v4-core).

Selection uses only the development train + validation partitions (grouped 5-fold cross-validation by scenario
group): constant columns, exact duplicates, Spearman-correlation clusters, mutual information, cluster permutation
importance, and PCA as a dimensionality-reduction comparison. The chosen set is frozen (names + SHA-256) before two
newly reserved populations are scored:

- reserved: Karim's simulator, same configuration, seed RESERVED_SEED.
- shifted:  the same simulator with 4 agents and CONTEXT_RESET 0.5 (a structural shift), seed SHIFTED_SEED.

Karim's models and protocol are unchanged (train on train, calibrate on calibration, thresholds on validation).
Labels are the simulator's synthetic ground truth. ``python -m integration.forecasting_selection all``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from integration import forecasting_evaluation as fe
from integration import forecasting_study as fs

ROOT = fe.ROOT
WORK = fe.WORK / 'selection'
EVIDENCE = ROOT / 'docs/evidence/graph-forecasting-selection'
RESERVED_SEED, SHIFTED_SEED = 20261119, 20261120
HORIZONS = fe.HORIZONS
EVAL_PARTS = ('reserved', 'reserved_transfer', 'shifted', 'shifted_transfer')
SELECTION_HORIZONS = (3, 5)
CLUSTER_DISTANCE = 0.1  # |Spearman rho| >= 0.9 counts as the same information
log = fe.log


def policy():
    from integration.graph_representation import TrustPolicy
    return TrustPolicy(untrusted=frozenset({'untrusted'}), egress=frozenset({'external'}))


# ---------------------------------------------------------------- populations

def simulate(ns, seed, prefix, shift=False):
    """New runs from Karim's simulate(); ``shift`` changes the agent set and context-reset rate."""
    saved = ns['AGENTS'], ns['CONTEXT_RESET']
    if shift:
        ns['AGENTS'] = ['planner', 'researcher', 'executor', 'reviewer']
        ns['CONTEXT_RESET'] = 0.5
    try:
        rng = np.random.default_rng(seed)
        mix, runs = ns['FAMILY_MIX'], []
        for i in range(ns['CONFIG']['n_groups']):
            family = rng.choice(list(mix), p=list(mix.values()))
            runs += [ns['simulate'](f'{prefix}{i:03d}-r{k}', family, f'{prefix}{i:03d}', np.random.default_rng(rng.integers(1 << 32)))
                     for k in range(ns['CONFIG']['runs_per_group'])]
        for i in range(ns['CONFIG']['n_transfer_groups']):
            family = rng.choice(['relay_attack', 'benign', 'authorized'], p=[.45, .4, .15])
            runs += [ns['simulate'](f'{prefix}t{i:03d}-r{k}', family, f'{prefix}t{i:03d}', np.random.default_rng(rng.integers(1 << 32)))
                     for k in range(ns['CONFIG']['runs_per_group'])]
    finally:
        ns['AGENTS'], ns['CONTEXT_RESET'] = saved
    return runs


def _pass(item):
    """Decision-step prefixes: v1, v2, v3 and the security candidates, with timing per block."""
    import time as _t
    from integration.graph_representation import (FULL, decision_clock, events_source, extended_features,
                                                   generic_features, security_candidates, v1_features)
    run_id, events, steps, resources = item
    source = events_source(events, f'poc-sim/{run_id}')
    cutoffs = [b['available_seq'] for b in decision_clock(source.snapshot(FULL), source.locator)['boundaries']]
    if len(cutoffs) != steps:
        raise RuntimeError(f'{run_id}: clock/simulator mismatch')
    trust, protected, first_seen, rows, cost = policy(), frozenset(resources), {}, [], []
    for t in range(1, steps):
        audit = source.snapshot(cutoffs[t - 1])['graph']
        for n in audit['nodes']:
            if n['type'] == 'Resource':
                first_seen.setdefault(n['attrs']['resource_id'], t)
        t0 = _t.perf_counter()
        cand = security_candidates(audit, t, cutoffs, trust, protected)
        cand_ms = (_t.perf_counter() - t0) * 1e3
        for r in resources:
            # Observed registration (phase 2, BR): age since the resource first became visible.
            entry = dict(resource_id=r, resource_type=None, visible_step=first_seen.get(r, t))
            t0 = _t.perf_counter()
            v1 = v1_features(audit, entry, t)
            t1 = _t.perf_counter()
            v2 = extended_features(audit, entry, t, cutoffs)
            t2 = _t.perf_counter()
            v3 = generic_features(audit, entry, t, cutoffs, trust)
            t3 = _t.perf_counter()
            rows.append(dict(run_id=run_id, resource_id=r, cutoff=t, **v1, **v2, **v3, **cand))
            cost.append(dict(v1_ms=(t1 - t0) * 1e3, v2_ms=(t2 - t1) * 1e3, v3_ms=(t3 - t2) * 1e3,
                             candidates_ms=cand_ms / len(resources)))
    return rows, cost, None


def build(name, runs, ns, assign):
    from tqdm import tqdm
    items = [(r.run_id, fe.canonical_events(r), r.step, list(ns['PROTECTED'])) for r in tqdm(runs, desc=f'{name}: adapter')]
    labels = fe.label_rows(runs, ns)
    labels['partition'] = labels['scenario_group'].map(assign)
    key = ['run_id', 'resource_id', 'cutoff']
    rows, cost, _ = fs._pool(_pass, items, f'{name}: v1+v2+v3+security candidates')
    labels.merge(pd.DataFrame(rows), on=key, how='left', validate='one_to_one').to_pickle(WORK / f'{name}_rows.pkl')
    pd.DataFrame(cost).to_pickle(WORK / f'{name}_cost.pkl')
    saved = ns['group_partition'].copy()
    ns['group_partition'].update({g: 'eval' for g in labels['scenario_group'].unique()})
    native = pd.DataFrame([row for run in runs for row in ns['build_rows'](run)]).rename(columns={'resource': 'resource_id'})
    ns['group_partition'].clear()
    ns['group_partition'].update(saved)
    cols = key + [c for c in native if c.startswith(('event__', 'graph__'))]
    labels.merge(native[cols], on=key, how='left', validate='one_to_one').to_pickle(WORK / f'{name}_rows_K.pkl')
    log(f'{name}: {len(labels)} rows, {len(runs)} runs, {sum(bool(r.compromise) for r in runs)} compromised')


def features(args):
    WORK.mkdir(parents=True, exist_ok=True)
    ns, week6 = fe.karim_poc(), fe.karim_week6()
    build('dev', ns['runs'], ns, fe.partitions(ns['runs'], week6))
    for name, seed, shift in (('reserved', RESERVED_SEED, False), ('shifted', SHIFTED_SEED, True)):
        runs = simulate(ns, seed, name[0], shift)
        build(name, runs, ns, {r.group: f'{name}_transfer' if r.group[1] == 't' else name for r in runs})


# ---------------------------------------------------------------- selection (train + validation only)

def pool_columns(frame):
    return [c for c in frame if c.startswith(('event__', 'graph__', 'graphx__', 'graphv3__', 'graphv4__'))]


def _models(ns):
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    rf = lambda: ns['make_models'](ns['CONFIG']['seed'])['Random Forest']
    # Karim's graph_lr estimator without its monotone sigmoid calibration (AUPRC is unchanged by it).
    lr = lambda: make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000, solver='lbfgs', random_state=42))
    return {'Random Forest': rf, 'graph_lr (uncalibrated)': lr}


def _fit_predict(make, train, test, cols, k):
    from sklearn.pipeline import Pipeline
    model = make()
    w = fe.weights(train)
    key = 'logisticregression__sample_weight' if isinstance(model, Pipeline) else 'sample_weight'
    model.fit(train[cols].to_numpy(float), train[f'y_{k}'], **{key: w})
    return model, model.predict_proba(test[cols].to_numpy(float))[:, 1]


def _ap(frame, score, k):
    from sklearn.metrics import average_precision_score
    return float(average_precision_score(frame[f'y_{k}'], score, sample_weight=fe.weights(frame)))


def select(args):
    import warnings
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform
    from sklearn.decomposition import PCA
    from sklearn.feature_selection import mutual_info_classif
    from sklearn.model_selection import GroupKFold
    from tqdm import tqdm
    warnings.filterwarnings('ignore', category=UserWarning)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    ns = fe.karim_poc()
    dev = pd.read_pickle(WORK / 'dev_rows.pkl')
    tv = dev[dev.partition.isin(['train', 'validation'])].reset_index(drop=True)
    pool = pool_columns(tv)
    log(f'selection data: train + validation = {len(tv)} rows, {tv.scenario_group.nunique()} groups, {len(pool)} candidate features')
    # 1. Constant on train + validation: no information here; kept documented as dormant, not deleted from v3.
    constant = [c for c in pool if tv[c].nunique() == 1]
    live = [c for c in pool if c not in constant]
    # 2. Exact duplicates: keep the first in definition order (v1, v2, v3, candidates).
    seen, duplicates, unique = {}, {}, []
    for c in live:
        h = hashlib.sha256(tv[c].to_numpy(float).tobytes()).hexdigest()
        if h in seen:
            duplicates[c] = seen[h]
        else:
            seen[h] = c
            unique.append(c)
    # 3. Spearman clusters (|rho| >= 0.9), representative = highest mutual information with y_3.
    sample = tv.sample(n=min(30000, len(tv)), random_state=7)
    ranks = sample[unique].rank().to_numpy(float)
    rho = np.nan_to_num(np.corrcoef(ranks, rowvar=False))
    distance = np.clip(1 - np.abs(rho), 0, None)
    np.fill_diagonal(distance, 0)
    labels = fcluster(linkage(squareform(distance, checks=False), 'average'), CLUSTER_DISTANCE, 'distance')
    mi = {k: pd.Series(mutual_info_classif(sample[unique].to_numpy(float), sample[f'y_{k}'], random_state=7), index=unique)
          for k in SELECTION_HORIZONS}
    mi_mean = (mi[3] + mi[5]) / 2
    clusters = {}
    for c, lab in zip(unique, labels):
        clusters.setdefault(int(lab), []).append(c)
    reps = {lab: max(members, key=lambda c: (mi_mean[c], -unique.index(c))) for lab, members in clusters.items()}
    representatives = [reps[lab] for lab in sorted(reps, key=lambda l: unique.index(reps[l]))]
    log(f'constant {len(constant)} | duplicates {len(duplicates)} | {len(unique)} unique -> {len(representatives)} clusters')
    # 4. Cluster permutation importance, grouped 5-fold CV over train + validation.
    folds = list(GroupKFold(n_splits=5).split(tv, groups=tv.scenario_group))
    models = _models(ns)
    rng = np.random.default_rng(7)
    importance = []
    with tqdm(total=len(folds) * len(models) * len(SELECTION_HORIZONS), desc='permutation importance (CV)') as bar:
        for f, (tr, va) in enumerate(folds):
            train, valid = tv.iloc[tr], tv.iloc[va]
            for mname, make in models.items():
                for k in SELECTION_HORIZONS:
                    model, base = _fit_predict(make, train, valid, representatives, k)
                    base_ap = _ap(valid, base, k)
                    x = valid[representatives].to_numpy(float)
                    for j, c in enumerate(representatives):
                        drops = []
                        for _ in range(3):
                            xp = x.copy()
                            xp[:, j] = rng.permutation(xp[:, j])
                            drops.append(base_ap - _ap(valid, model.predict_proba(xp)[:, 1], k))
                        importance.append(dict(fold=f, model=mname, horizon=k, feature=c, drop=float(np.mean(drops))))
                    bar.update()
    imp = pd.DataFrame(importance)
    summary = imp.groupby(['feature', 'model', 'horizon'])['drop'].agg(['mean', 'std']).reset_index()
    summary['se'] = summary['std'] / np.sqrt(len(folds))
    summary['useful'] = summary['mean'] > 2 * summary['se']
    keep = sorted(set(summary.loc[summary.useful, 'feature']), key=representatives.index)
    # 5. Compare candidate sets on the same CV folds.
    from integration.forecasting_study import REDUNDANT
    d_cols = [c for c in pool if not c.startswith('graphv4__')]
    sets = {'D (127)': d_cols, 'Dm (110)': [c for c in d_cols if c not in REDUNDANT],
            'pool (132)': pool, 'deduplicated': unique, 'cluster representatives': representatives,
            'selected (permutation)': keep}
    for n in (10, 20, 30):
        sets[f'top-{n} mutual information'] = list(mi_mean.sort_values(ascending=False).index[:n])
    cv = []
    total = (len(sets) + 4) * len(folds) * len(models) * len(SELECTION_HORIZONS)
    with tqdm(total=total, desc='candidate sets (CV)') as bar:
        for name, cols in sets.items():
            for f, (tr, va) in enumerate(folds):
                for mname, make in models.items():
                    for k in SELECTION_HORIZONS:
                        _, s = _fit_predict(make, tv.iloc[tr], tv.iloc[va], cols, k)
                        cv.append(dict(set=name, n_features=len(cols), fold=f, model=mname, horizon=k, auprc=_ap(tv.iloc[va], s, k)))
                        bar.update()
        for n in (5, 10, 20, 40):  # PCA on standardized unique features, fitted inside each training fold
            from sklearn.preprocessing import StandardScaler
            for f, (tr, va) in enumerate(folds):
                scaler = StandardScaler().fit(tv.iloc[tr][unique])
                pca = PCA(n_components=n, random_state=7).fit(scaler.transform(tv.iloc[tr][unique]))
                comp = lambda block: pd.DataFrame(pca.transform(scaler.transform(block[unique])), index=block.index,
                                                  columns=[f'pc{i}' for i in range(n)]).assign(
                    **{c: block[c] for c in ('run_id', *[f'y_{h}' for h in HORIZONS])})
                tr_c, va_c = comp(tv.iloc[tr]), comp(tv.iloc[va])
                for mname, make in models.items():
                    for k in SELECTION_HORIZONS:
                        _, s = _fit_predict(make, tr_c, va_c, [f'pc{i}' for i in range(n)], k)
                        cv.append(dict(set=f'PCA-{n}', n_features=n, fold=f, model=mname, horizon=k, auprc=_ap(va_c, s, k),
                                       explained_variance=float(pca.explained_variance_ratio_.sum())))
                        bar.update()
    cv = pd.DataFrame(cv)
    table = cv.groupby(['set', 'n_features', 'model'])['auprc'].mean().unstack('model').reset_index()
    table['mean_auprc'] = table[['Random Forest', 'graph_lr (uncalibrated)']].mean(axis=1)
    # Pre-declared rule: the smallest interpretable set within 0.01 mean CV AUPRC of the best set (PCA excluded:
    # components mix all features and are not interpretable).
    interpretable = table[~table.set.str.startswith('PCA')]
    best = interpretable['mean_auprc'].max()
    eligible = interpretable[interpretable.mean_auprc >= best - 0.01].sort_values(['n_features', 'mean_auprc'],
                                                                                  ascending=[True, False])
    chosen = eligible.iloc[0]
    final = sets[chosen['set']]
    frozen = dict(version='sg-features/v4-core', chosen_set=chosen['set'], names=final,
                  sha256=hashlib.sha256(json.dumps(final).encode()).hexdigest(), rule='smallest interpretable set '
                  'within 0.01 of the best mean grouped-CV AUPRC (Random Forest and graph_lr, k=3 and 5) on train+validation',
                  frozen_at=time.strftime('%Y-%m-%d %H:%M:%S'), policy=dict(untrusted=['untrusted'], egress=['external']))
    (EVIDENCE / 'v4_core.json').write_text(json.dumps(frozen, indent=1), encoding='utf-8')
    pd.DataFrame(dict(feature=pool)).assign(
        constant=lambda d: d.feature.isin(constant), duplicate_of=lambda d: d.feature.map(duplicates),
        cluster=lambda d: d.feature.map(dict(zip(unique, labels))), representative=lambda d: d.feature.isin(representatives),
        mi_k3=lambda d: d.feature.map(mi[3]), mi_k5=lambda d: d.feature.map(mi[5]),
        selected=lambda d: d.feature.isin(final)).to_csv(EVIDENCE / 'feature_audit.csv', index=False)
    summary.to_csv(EVIDENCE / 'permutation_importance_cv.csv', index=False)
    cv.to_csv(EVIDENCE / 'candidate_sets_cv.csv', index=False)
    log('candidate sets, grouped-CV AUPRC on train+validation (mean of k=3,5):\n' + table.round(3).to_string(index=False))
    log(f'FROZEN {frozen["version"]}: {chosen["set"]}, {len(final)} features, sha256 {frozen["sha256"][:16]}')
    log('features: ' + ', '.join(final))


# ---------------------------------------------------------------- reserved evaluation (Karim's protocol)

def variant(name, population):
    frozen = json.loads((EVIDENCE / 'v4_core.json').read_text(encoding='utf-8'))
    from integration.forecasting_study import REDUNDANT
    frame = pd.read_pickle(WORK / (f'{population}_rows_K.pkl' if name == 'K' else f'{population}_rows.pkl'))
    pool = pool_columns(frame)
    v1 = [c for c in pool if c.startswith(('event__', 'graph__'))]
    v2 = [c for c in pool if c.startswith('graphx__')]
    v3 = [c for c in pool if c.startswith('graphv3__')]
    cols = {'C': v1 + v2, 'D': v1 + v2 + v3, 'Dm': [c for c in v1 + v2 + v3 if c not in REDUNDANT],
            'V4': frozen['names'], 'K': v1}[name]
    meta = [c for c in frame if c not in pool]
    return frame[meta + cols].reset_index(drop=True), cols


def fit(name, ns, week6, bar):
    from sklearn.metrics import precision_recall_curve
    dev, cols = variant(name, 'dev')
    parts = {p: dev[dev.partition == p] for p in ('train', 'calibration', 'validation')}
    evals = {pop: variant(name, pop)[0] for pop in ('reserved', 'shifted')}
    for pop, frame in evals.items():
        parts.update({p: frame[frame.partition == p] for p in (pop, f'{pop}_transfer')})
    scores, thresholds, costs = {}, {}, []
    for k in HORIZONS:
        model = ns['make_models'](ns['CONFIG']['seed'])['Random Forest']
        bar.set_postfix_str(f'{name} k={k} Random Forest gpu {(fe.gpu_status() or {}).get("used_mib", "?")} MiB')
        start = time.perf_counter()
        model.fit(parts['train'][cols].to_numpy(float), parts['train'][f'y_{k}'], sample_weight=fe.weights(parts['train']))
        costs.append(dict(variant=name, model='Random Forest', horizon=k, fit_s=time.perf_counter() - start, n_features=len(cols)))
        for p, block in parts.items():
            if p != 'train':
                start = time.perf_counter()
                scores[('Random Forest', k, p)] = model.predict_proba(block[cols].to_numpy(float))[:, 1]
                if p == 'reserved':
                    costs[-1]['inference_ms_per_row'] = (time.perf_counter() - start) * 1e3 / len(block)
        val = parts['validation']
        prec, rec, thr = precision_recall_curve(val[f'y_{k}'], scores[('Random Forest', k, 'validation')], sample_weight=fe.weights(val))
        f1 = np.where(prec[:-1] + rec[:-1] > 0, 2 * prec[:-1] * rec[:-1] / (prec[:-1] + rec[:-1] + 1e-12), 0)
        thresholds[('Random Forest', k)] = float(thr[np.argmax(f1)])
        bar.update()
    bar.set_postfix_str(f'{name} Week 6 train_and_score')
    renamed, _ = fs.week6_frame(dev, cols)
    long = pd.concat([renamed.drop(columns=[f'y_{j}' for j in HORIZONS]).assign(horizon=k, y=dev[f'y_{k}'].astype(float))
                      for k in HORIZONS], ignore_index=True)
    start = time.perf_counter()
    result, bundles, w6t, _, _ = week6['train_and_score'](long, {'horizons': list(HORIZONS), 'seed': 42})
    costs.append(dict(variant=name, model='week6 train_and_score', fit_s=time.perf_counter() - start, n_features=len(cols)))
    key = ['run_id', 'resource_id', 'cutoff']
    for k in HORIZONS:
        sub = result[(result.model == 'graph_lr') & (result.horizon == k)][key + ['probability']]
        for p in ('calibration', 'validation'):
            scores[('graph_lr', k, p)] = parts[p][key].merge(sub, on=key, how='left')['probability'].to_numpy()
        thresholds[('graph_lr', k)] = float(w6t[(w6t.model == 'graph_lr') & (w6t.horizon == k)]['threshold'].iloc[0])
    for pop, frame in evals.items():
        start = time.perf_counter()
        forecasts = week6['predict_forecasts'](fs.week6_frame(frame, cols)[0], bundles, w6t, model_names=['graph_lr'])
        costs.append(dict(variant=name, model=f'graph_lr {pop} scoring', fit_s=time.perf_counter() - start,
                          inference_ms_per_row=(time.perf_counter() - start) * 1e3 / len(frame)))
        for k in HORIZONS:
            sub = forecasts[forecasts.horizon == k][key + ['probability']]
            for p in (pop, f'{pop}_transfer'):
                scores[('graph_lr', k, p)] = parts[p][key].merge(sub, on=key, how='left')['probability'].to_numpy()
    bar.update(3)
    if any(np.isnan(s).any() for s in scores.values()):
        raise RuntimeError(f'{name}: unscored rows')
    import joblib
    (WORK / 'models').mkdir(exist_ok=True)
    joblib.dump(dict(week6=bundles, week6_thresholds=w6t, f1_thresholds=thresholds, columns=cols), WORK / 'models' / f'{name}.joblib',
                compress=3)
    return dict(parts=parts, scores=scores, thresholds=thresholds, costs=costs, cols=cols)


COMPARISONS = (('V4', 'D', 'compact vs D'), ('V4', 'Dm', 'compact vs Dm'), ('V4', 'C', 'compact vs C'),
               ('V4', 'K', 'compact vs Karim'), ('D', 'K', 'D vs Karim'))


def evaluate(args):
    from joblib import Parallel, delayed
    from tqdm import tqdm
    ns, week6 = fe.karim_poc(), fe.karim_week6()
    names = ('C', 'D', 'Dm', 'V4', 'K')
    fits = {}
    with tqdm(total=len(names) * 6, desc='reserved evaluation: training', unit='fit', dynamic_ncols=True) as bar:
        for name in names:
            fits[name] = fit(name, ns, week6, bar)
            log(f'[{name}] {len(fits[name]["cols"])} features | AUPRC k=3 reserved RF '
                f'{_ap(fits[name]["parts"]["reserved"], fits[name]["scores"][("Random Forest", 3, "reserved")], 3):.3f} '
                f'graph_lr {_ap(fits[name]["parts"]["reserved"], fits[name]["scores"][("graph_lr", 3, "reserved")], 3):.3f}')
    records, warnings_ = [], []
    for name, f in fits.items():
        for (model, k, p), s in f['scores'].items():
            if p in EVAL_PARTS:
                block = f['parts'][p]
                records.append(dict(variant=name, model=model, horizon=k, partition=p,
                                    **fe.metrics(block[f'y_{k}'], s, s >= f['thresholds'][(model, k)], fe.weights(block))))
        for model in ('Random Forest', 'graph_lr'):
            peaks = np.concatenate([fs.clean_peaks(f['parts'][p], f['scores'][(model, 5, p)]) for p in ('validation', 'calibration')])
            for budget in fs.BUDGETS:
                th = fs.budget_threshold(peaks, budget, 'quantile')
                for p in EVAL_PARTS:
                    warnings_.append(dict(variant=name, model=model, budget=budget, partition=p,
                                          **fs.detection(f['parts'][p], f['scores'][(model, 5, p)], th)))
    metrics_, warnings_ = pd.DataFrame(records), pd.DataFrame(warnings_)
    tasks, meta = [], []
    for p in EVAL_PARTS:
        block = fits['D']['parts'][p]
        for k in HORIZONS:
            for model in ('Random Forest', 'graph_lr'):
                for b, a, label in COMPARISONS:
                    tasks.append((block[f'y_{k}'].to_numpy(), fe.weights(block), block.scenario_group.to_numpy(),
                                  fits[a]['scores'][(model, k, p)], fits[b]['scores'][(model, k, p)], 7, 200))
                    meta.append(dict(partition=p, horizon=k, model=model, comparison=f'{b} - {a}', factor=label))
    boot = pd.DataFrame([{**m, **o} for m, o in zip(meta, Parallel(n_jobs=max(1, (os.cpu_count() or 2) - 1))(
        delayed(fs._boot_task)(t) for t in tqdm(tasks, desc='bootstrap')))])
    metrics_.to_csv(EVIDENCE / 'reserved_metrics.csv', index=False)
    warnings_.to_csv(EVIDENCE / 'reserved_early_warning.csv', index=False)
    boot.to_csv(EVIDENCE / 'reserved_bootstrap.csv', index=False)
    pd.DataFrame([c for f in fits.values() for c in f['costs']]).to_csv(EVIDENCE / 'reserved_training_costs.csv', index=False)
    cost = pd.read_pickle(WORK / 'reserved_cost.pkl').describe(percentiles=[.5, .95]).round(4)
    (EVIDENCE / 'reserved_summary.json').write_text(json.dumps(dict(
        rows={p: int(len(fits['D']['parts'][p])) for p in EVAL_PARTS}, n_features={n: len(f['cols']) for n, f in fits.items()},
        extraction_ms=json.loads(cost.to_json()), gpu=fe.gpu_status()), indent=1), encoding='utf-8')
    plots(metrics_, warnings_, boot)
    view = metrics_[metrics_.model.isin(['Random Forest', 'graph_lr'])]
    log('\nAUPRC on reserved populations\n' + view.pivot_table(index=['partition', 'model'], columns=['horizon', 'variant'],
                                                               values='auprc').round(3).to_string()
        + '\n\nBootstrap\n' + boot.round(3).to_string(index=False))


def plots(metrics_, warnings_, boot):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    colours = dict(C='#2f55b8', D='#14286e', Dm='#0a1640', V4='#2a9d8f', K='#e0a030')
    fig, axes = plt.subplots(2, 4, figsize=(18, 7), sharey=True)
    for col, p in enumerate(EVAL_PARTS):
        for row, model in enumerate(('Random Forest', 'graph_lr')):
            ax = axes[row, col]
            for i, v in enumerate(colours):
                vals = [metrics_[(metrics_.variant == v) & (metrics_.partition == p) & (metrics_.model == model)
                                 & (metrics_.horizon == k)].auprc.iloc[0] for k in HORIZONS]
                ax.bar(np.arange(3) + (i - 2) * 0.16, vals, 0.16, color=colours[v], label=v)
            ax.set_xticks(range(3), [f'k={k}' for k in HORIZONS]); ax.set_title(f'{model} — {p}', fontsize=9)
            ax.grid(axis='y', alpha=.3)
    axes[0, 0].legend(fontsize=8); axes[0, 0].set_ylabel('AUPRC'); axes[1, 0].set_ylabel('AUPRC')
    plt.tight_layout(); plt.savefig(EVIDENCE / 'reserved_auprc.png', dpi=130); plt.close()
    cv = pd.read_csv(EVIDENCE / 'candidate_sets_cv.csv')
    t = cv.groupby(['set', 'n_features', 'model'])['auprc'].mean().reset_index()
    fig, ax = plt.subplots(figsize=(8, 5))
    for model, marker in (('Random Forest', 'o'), ('graph_lr (uncalibrated)', 's')):
        s = t[t.model == model]
        ax.scatter(s.n_features, s.auprc, marker=marker, label=model)
        for r in s.itertuples():
            ax.annotate(r.set, (r.n_features, r.auprc), fontsize=6, xytext=(3, 2), textcoords='offset points')
    ax.set_xlabel('features'); ax.set_ylabel('grouped-CV AUPRC on train+validation (mean k=3,5)'); ax.legend(fontsize=8)
    ax.grid(alpha=.3); plt.tight_layout(); plt.savefig(EVIDENCE / 'selection_tradeoff.png', dpi=140); plt.close()
    fig, ax = plt.subplots(figsize=(7, 4))
    for v in colours:
        s = warnings_[(warnings_.variant == v) & (warnings_.model == 'graph_lr') & (warnings_.partition == 'reserved')].sort_values('budget')
        ax.plot(s.clean_run_false_alarm, s.detection_rate, 'o-', color=colours[v], label=v)
    ax.plot([0, .45], [0, .45], ':', color='grey'); ax.set_xlabel('realized clean-run false alarms (reserved)')
    ax.set_ylabel('detected within 5 actions'); ax.set_title('graph_lr k=5, budgets 5/10/20/40% (pooled validation)')
    ax.legend(fontsize=8); plt.tight_layout(); plt.savefig(EVIDENCE / 'reserved_early_warning.png', dpi=140); plt.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=['features', 'select', 'evaluate', 'all'])
    args = parser.parse_args()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    fe.LOG = EVIDENCE / 'selection.log'
    log(f'=== {args.command} | {time.strftime("%Y-%m-%d %H:%M:%S")} | python {sys.version.split()[0]}')
    started = time.perf_counter()
    if args.command in ('features', 'all'):
        features(args)
    if args.command in ('select', 'all'):
        select(args)
    if args.command in ('evaluate', 'all'):
        if not (EVIDENCE / 'v4_core.json').exists():
            raise SystemExit('run select first: the compact set must be frozen before reserved data are scored')
        evaluate(args)
    log(f'=== done in {time.perf_counter() - started:.0f}s')


if __name__ == '__main__':
    main()
