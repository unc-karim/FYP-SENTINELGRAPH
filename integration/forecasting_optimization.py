"""Phase 4: why Karim's 33 PoC features beat ours, and a representation built to close the gap (sg-features/v5).

Subcommands (``python -m integration.forecasting_optimization <command>``):

- ``diagnose``  quantitative gap analysis on the phase-3 development caches (grouped CV on train + validation; the
                already-examined development relay partition is used for diagnosis only, never for final claims).
- ``benchmark`` CPU vs GPU timing and numerical-equivalence checks for the operations this study repeats.
- ``features``  v5 rows (faithful adapter + v5 block) for development and three newly reserved populations.
- ``select``    sg-features/v5 chosen on train + validation only and frozen before any reserved row is scored.
- ``evaluate``  Karim's unchanged models and protocol on the reserved populations, k = 1, 3, 5.

Labels are Karim's PoC simulator ground truth (synthetic). Nothing here is a real-world accuracy claim.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

import numpy as np
import pandas as pd

from integration import forecasting_evaluation as fe
from integration import forecasting_selection as sel
from integration import forecasting_study as fs

ROOT = fe.ROOT
WORK = fe.WORK / 'optimization'
EVIDENCE = ROOT / 'docs/evidence/graph-representation-optimization'
HORIZONS = fe.HORIZONS
FOLDS = 5
log = fe.log

# Karim's taint/co-mingling features and the v3 generic features that rebuild them.
TAINT_PAIRS = {'graph__tainted_agents': 'graphv3__tainted_agents',
               'graph__taint_crossed_agents': 'graphv3__taint_crossed_agents',
               'graph__tainted_activities': 'graphv3__tainted_action_count',
               'graph__resource_holder_agents': 'graphv3__resource_holder_agents',
               'graph__tainted_holder_activities': 'graphv3__tainted_holder_actions',
               'graph__tainted_holder_agents': 'graphv3__tainted_holder_agents',
               'graph__armed_agents': 'graphv3__armed_agents',
               'graph__mix_recency': 'graphv3__mix_recency',
               'graph__taint_hops_inv': 'graphv3__taint_hops_inv'}
# Karim event features with no faithful generic analog in v1-v4 (best |Spearman| < 0.9, or a missing-vs-zero code).
K_UNMATCHED = ('event__op_send_internal', 'event__recent5_send_internal', 'event__op_send_partner',
               'event__recent5_send_partner', 'event__op_store_read', 'event__recent5_store_read',
               'event__recent5_store_write', 'event__resource_recency', 'event__resource_first_age')


def _jobs():
    return max(1, (os.cpu_count() or 2) // 4)


_KARIM_MODELS = None


def karim_models():
    """Only CONFIG and make_models from Karim's PoC notebook (no simulation), for worker processes."""
    global _KARIM_MODELS
    if _KARIM_MODELS is None:
        from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
        from sklearn.naive_bayes import GaussianNB
        ns = dict(np=np, RandomForestClassifier=RandomForestClassifier, ExtraTreesClassifier=ExtraTreesClassifier,
                  GaussianNB=GaussianNB, sys=sys)
        _KARIM_MODELS = fe.notebook_namespace(fe.POC, {3: {'CONFIG'}, 9: {'run_weights', 'make_models'}}, namespace=ns)
    return _KARIM_MODELS


def _make(model, inner_jobs=4):
    """Karim's Random Forest (n_jobs only changes scheduling, not the fitted trees) or his graph_lr estimator."""
    est = sel._models(karim_models())[model]()
    return est.set_params(n_jobs=inner_jobs) if model == 'Random Forest' else est


def _fit_task(task):
    """One fit: (key, model, k, x_train, y_train, w_train, {name: x_score}) -> {name: scores}."""
    import warnings
    warnings.filterwarnings('ignore')
    key, model, k, xtr, ytr, wtr, scored = task
    from sklearn.pipeline import Pipeline
    est = _make(model)
    arg = 'logisticregression__sample_weight' if isinstance(est, Pipeline) else 'sample_weight'
    est.fit(xtr, ytr, **{arg: wtr})
    return key, {name: est.predict_proba(x)[:, 1] for name, x in scored.items()}


def run_tasks(tasks, desc):
    from joblib import Parallel, delayed
    from tqdm import tqdm
    out = {}
    for key, value in Parallel(n_jobs=_jobs(), return_as='generator_unordered')(
            delayed(_fit_task)(t) for t in tqdm(tasks, desc=desc, unit='fit', dynamic_ncols=True)):
        out[key] = value
    return out


def ap(y, score, w):
    from sklearn.metrics import average_precision_score
    return float(average_precision_score(y, score, sample_weight=w))


def cv_tasks(tv, extra, sets, models=('Random Forest', 'graph_lr (uncalibrated)'), horizons=HORIZONS):
    """Grouped 5-fold OOF on train + validation, plus a train+validation fit scored on each ``extra`` frame."""
    from sklearn.model_selection import GroupKFold
    folds = list(GroupKFold(n_splits=FOLDS).split(tv, groups=tv.scenario_group))
    w_all = fe.weights(tv)
    tasks = []
    for name, cols in sets.items():
        x = tv[cols].to_numpy(float)
        for model in models:
            for k in horizons:
                y = tv[f'y_{k}'].to_numpy()
                for f, (tr, va) in enumerate(folds):
                    tasks.append(((name, model, k, f), model, k, x[tr], y[tr], fe.weights(tv.iloc[tr]), {'oof': x[va]}))
                tasks.append(((name, model, k, 'all'), model, k, x, y, w_all,
                              {p: frame[cols].to_numpy(float) for p, frame in extra.items()}))
    return tasks, folds


def collect(results, tv, folds, extra, sets, models, horizons=HORIZONS):
    """Scores per (set, model, k, partition) aligned to the frames' row order."""
    scores = {}
    for name in sets:
        for model in models:
            for k in horizons:
                oof = np.empty(len(tv))
                for f, (_, va) in enumerate(folds):
                    oof[va] = results[(name, model, k, f)]['oof']
                scores[(name, model, k, 'cv')] = oof
                for p in extra:
                    scores[(name, model, k, p)] = results[(name, model, k, 'all')][p]
    return scores


# ---------------------------------------------------------------- diagnosis on the phase-3 development caches

def load_dev(work=sel.WORK):
    ours = pd.read_pickle(work / 'dev_rows.pkl')
    k = pd.read_pickle(work / 'dev_rows_K.pkl')
    key = ['run_id', 'resource_id', 'cutoff']
    if not (ours[key].to_numpy() == k[key].to_numpy()).all():
        raise RuntimeError('development caches are not row-aligned')
    kcols = [c for c in k if c.startswith(('event__', 'graph__'))]
    return pd.concat([ours, k[kcols].add_prefix('K:')], axis=1), [f'K:{c}' for c in kcols]


def diagnosis_sets(frame, kcols):
    pool = sel.pool_columns(frame)
    v4 = json.loads((sel.EVIDENCE / 'v4_core.json').read_text(encoding='utf-8'))['names']
    d = [c for c in pool if not c.startswith('graphv4__')]
    faithful = {v: f'K:{k}' for k, v in TAINT_PAIRS.items()}  # the fixed adapter reproduces these exactly
    swap = lambda cols: [faithful.get(c, c) for c in cols]
    kev = [c for c in kcols if c.startswith('K:event__')]
    return {
        'K (33)': kcols, 'K event (24)': kev, 'K graph (9)': [c for c in kcols if c.startswith('K:graph__')],
        'V4 (23)': v4, 'V4 faithful taint': swap(v4),
        'V4 faithful taint + all 9 taint': list(dict.fromkeys(swap(v4) + [f'K:{c}' for c in TAINT_PAIRS])),
        'V4 faithful + K unmatched': list(dict.fromkeys(swap(v4) + [f'K:{c}' for c in TAINT_PAIRS]
                                                        + [f'K:{c}' for c in K_UNMATCHED])),
        'D (127)': d, 'D faithful taint': swap(d), 'K + V4': list(dict.fromkeys(kcols + v4)),
    }


def family_table(frame, scores, sets, models, part, horizons=HORIZONS):
    """AUPRC per attack family: that family's positives against every negative row of the partition."""
    rows = []
    for (name, model, k, p), s in scores.items():
        if p != part:
            continue
        y = frame[f'y_{k}'].to_numpy()
        w = fe.weights(frame)
        rows.append(dict(set=name, model=model, horizon=k, family='all', auprc=ap(y, s, w)))
        for fam in sorted(frame.family.unique()):
            mask = (frame.family == fam).to_numpy() | (y == 0)
            if y[(frame.family == fam).to_numpy()].sum():
                rows.append(dict(set=name, model=model, horizon=k, family=fam, auprc=ap(y[mask], s[mask], w[mask])))
        # False-alarm propensity: mean score percentile of negative rows, per family (higher = more alarms).
        pct = pd.Series(s).rank(pct=True).to_numpy()
        for fam in sorted(frame.family.unique()):
            m = (frame.family == fam).to_numpy() & (y == 0)
            rows.append(dict(set=name, model=model, horizon=k, family=fam, negative_percentile=float(np.average(pct[m], weights=w[m]))))
    return pd.DataFrame(rows)


def permutation_k(tv, transfer, kcols, repeats=3):
    """Per-feature permutation importance of Karim's 33 (train+validation fit, scored on dev relay)."""
    import warnings
    warnings.filterwarnings('ignore')
    from joblib import Parallel, delayed
    from tqdm import tqdm

    def task(model, k):
        rng = np.random.default_rng(11)
        from sklearn.pipeline import Pipeline
        est = _make(model)
        arg = 'logisticregression__sample_weight' if isinstance(est, Pipeline) else 'sample_weight'
        est.fit(tv[kcols].to_numpy(float), tv[f'y_{k}'].to_numpy(), **{arg: fe.weights(tv)})
        x, y, w = transfer[kcols].to_numpy(float), transfer[f'y_{k}'].to_numpy(), fe.weights(transfer)
        base = ap(y, est.predict_proba(x)[:, 1], w)
        out = []
        for j, c in enumerate(kcols):
            drops = []
            for _ in range(repeats):
                xp = x.copy()
                xp[:, j] = rng.permutation(xp[:, j])
                drops.append(base - ap(y, est.predict_proba(xp)[:, 1], w))
            out.append(dict(model=model, horizon=k, feature=c, base=base, drop=float(np.mean(drops))))
        return out

    jobs = [(m, k) for m in ('Random Forest', 'graph_lr (uncalibrated)') for k in (3, 5)]
    res = Parallel(n_jobs=min(4, _jobs()))(delayed(task)(m, k) for m, k in tqdm(jobs, desc='K permutation (relay)'))
    return pd.DataFrame([r for chunk in res for r in chunk])


def diagnose(args):
    from integration.graph_representation import FULL, decision_clock, events_source, generic_features
    out = EVIDENCE / 'diagnosis'
    out.mkdir(parents=True, exist_ok=True)
    frame, kcols = load_dev()
    tv = frame[frame.partition.isin(['train', 'validation'])].reset_index(drop=True)
    transfer = frame[frame.partition == 'transfer'].reset_index(drop=True)
    log(f'diagnosis data: train+validation {len(tv)} rows / {tv.scenario_group.nunique()} groups; '
        f'development relay partition {len(transfer)} rows (already examined in phases 2-3: diagnosis only)')
    # 1. Fidelity of every Karim feature against its v3/v4 analog (old adapter).
    fid = []
    for kc, oc in TAINT_PAIRS.items():
        for part, block in (('train+validation', tv), ('relay', transfer)):
            a, b = block[f'K:{kc}'].to_numpy(float), block[oc].to_numpy(float)
            mis = ~np.isclose(a, b)
            fid.append(dict(karim=kc, ours=oc, partition=part, exact_match=float(1 - mis.mean()),
                            ours_lower_when_different=float((b < a)[mis].mean()) if mis.any() else np.nan,
                            positive_rate_where_different=float(block.y_3[mis].mean()) if mis.any() else np.nan,
                            positive_rate_overall=float(block.y_3.mean())))
    fid = pd.DataFrame(fid)
    fid.to_csv(out / 'taint_fidelity_old_adapter.csv', index=False)
    log('taint fidelity, old adapter:\n' + fid.round(3).to_string(index=False))
    # 2. The same comparison with the corrected adapter, on every 6th development run.
    ns = fe.karim_poc()
    rows = []
    from tqdm import tqdm
    for run in tqdm(ns['runs'][::6], desc='fidelity: corrected adapter'):
        native = {(r['resource'], r['cutoff']): r for r in ns['build_rows'](run)}
        for adapter, faithful in (('old', False), ('corrected', True)):
            source = events_source(fe.canonical_events(run, faithful_context=faithful), 'x')
            cut = [b['available_seq'] for b in decision_clock(source.snapshot(FULL), 'x')['boundaries']]
            for t in range(1, run.step):
                audit = source.snapshot(cut[t - 1])['graph']
                for r in ns['PROTECTED']:
                    if (r, t) in native:
                        g = generic_features(audit, dict(resource_id=r), t, cut, sel.policy())
                        rows.append(dict(adapter=adapter, family=run.family, **{
                            kc: float(np.isclose(g[oc], native[(r, t)][kc])) for kc, oc in TAINT_PAIRS.items()}))
    fixed = pd.DataFrame(rows).groupby(['adapter', 'family']).mean().round(4)
    fixed.to_csv(out / 'taint_fidelity_by_adapter.csv')
    log('exact-match rate by adapter (every 6th development run):\n' + fixed.to_string())
    # 3. Feature-set comparison: grouped CV on train+validation and the development relay partition.
    sets = diagnosis_sets(frame, kcols)
    models = ('Random Forest', 'graph_lr (uncalibrated)')
    tasks, folds = cv_tasks(tv, {'relay': transfer}, sets, models)
    scores = collect(run_tasks(tasks, 'diagnosis: feature sets'), tv, folds, {'relay': transfer}, sets, models)
    summary = []
    for (name, model, k, p), s in scores.items():
        block = tv if p == 'cv' else transfer
        summary.append(dict(set=name, n_features=len(sets[name]), model=model, horizon=k, partition=p,
                            auprc=ap(block[f'y_{k}'], s, fe.weights(block))))
    summary = pd.DataFrame(summary)
    summary.to_csv(out / 'feature_sets.csv', index=False)
    log('AUPRC (cv = grouped OOF on train+validation; relay = development relay, diagnosis only):\n'
        + summary.pivot_table(index=['set', 'n_features'], columns=['partition', 'model', 'horizon'], values='auprc')
        .round(3).to_string())
    fam = pd.concat([family_table(tv, scores, sets, models, 'cv').assign(partition='cv'),
                     family_table(transfer, scores, sets, models, 'relay').assign(partition='relay')])
    fam.to_csv(out / 'by_family.csv', index=False)
    view = fam[fam.horizon == 3]
    log('k=3 AUPRC by family (family positives vs all negatives):\n' + view.dropna(subset=['auprc'])
        .pivot_table(index=['partition', 'family'], columns=['model', 'set'], values='auprc').round(3).to_string())
    log('k=3 negative-row mean score percentile by family (false-alarm propensity):\n' + view.dropna(subset=['negative_percentile'])
        .pivot_table(index=['partition', 'family'], columns=['model', 'set'], values='negative_percentile').round(3).to_string())
    perm = permutation_k(tv, transfer, kcols)
    perm.to_csv(out / 'karim_permutation_relay.csv', index=False)
    log('Karim features, permutation AUPRC drop on development relay (mean of k=3,5):\n'
        + perm.groupby(['feature', 'model'])['drop'].mean().unstack().sort_values('Random Forest', ascending=False)
        .round(4).to_string())


# ---------------------------------------------------------------- GPU / CPU acceleration

def _torch_device():
    try:
        import torch
        return torch, torch.device('cuda') if torch.cuda.is_available() else None
    except ImportError:
        return None, None


def boot_ap_diff(y, w, groups, a, b, seed=7, repeats=200, backend='numpy'):
    """``fs._boot_task`` vectorized: the same group draws (same RNG stream) become per-row multiplicities, and every
    replicate's weighted average precision is computed at once (sklearn's step-wise AP, ties grouped by score)."""
    rng = np.random.default_rng(seed)
    unique, gidx = np.unique(groups, return_inverse=True)
    mult = np.stack([np.bincount(rng.choice(len(unique), len(unique)), minlength=len(unique)) for _ in range(repeats)])
    y = np.asarray(y, float)
    torch, device = _torch_device() if backend == 'torch' else (None, None)

    def ap_all(score):
        order = np.argsort(-np.asarray(score, float), kind='mergesort')
        s = np.asarray(score, float)[order]
        last = np.r_[np.flatnonzero(np.diff(s)), len(s) - 1]  # last row of each distinct score
        if torch is not None and device is not None:
            W = torch.as_tensor(mult[:, gidx[order]], device=device, dtype=torch.float64) * torch.as_tensor(w[order], device=device)
            yy = torch.as_tensor(y[order], device=device)
            tps, ps = torch.cumsum(W * yy, 1)[:, last], torch.cumsum(W, 1)[:, last]
            prec = torch.where(ps > 0, tps / ps.clamp_min(1e-300), torch.zeros_like(ps))
            rec = tps / tps[:, -1:].clamp_min(1e-300)
            d = torch.diff(rec, dim=1, prepend=torch.zeros_like(rec[:, :1]))
            return (d * prec).sum(1).cpu().numpy(), (tps[:, -1] > 0).cpu().numpy()
        W = mult[:, gidx[order]] * w[order]
        tps, ps = np.cumsum(W * y[order], 1)[:, last], np.cumsum(W, 1)[:, last]
        with np.errstate(invalid='ignore', divide='ignore'):
            prec = np.where(ps > 0, tps / ps, 0.0)
            rec = tps / tps[:, -1:]
        return (np.diff(rec, axis=1, prepend=0) * prec).sum(1), tps[:, -1] > 0

    (ap_a, ok), (ap_b, _) = ap_all(a), ap_all(b)
    d = (ap_b - ap_a)[ok]
    return dict(mean=float(d.mean()), ci95_low=float(np.quantile(d, .025)), ci95_high=float(np.quantile(d, .975)),
                repeats=int(len(d)))


def torch_logistic(x, y, w, C=1.0, device=None, max_iter=200):
    """sklearn's weighted L2 logistic objective (C * sum w_i loss_i + ||beta||^2 / 2, free intercept) on standardized
    inputs, solved with torch L-BFGS. Benchmark only: the study keeps sklearn's estimator."""
    import torch
    device = device or torch.device('cpu')
    mu, sd = x.mean(0), x.std(0)
    sd[sd == 0] = 1
    X = torch.as_tensor((x - mu) / sd, device=device, dtype=torch.float64)
    Y, Wt = (torch.as_tensor(v, device=device, dtype=torch.float64) for v in (y, w))
    beta = torch.zeros(X.shape[1] + 1, device=device, dtype=torch.float64, requires_grad=True)
    opt = torch.optim.LBFGS([beta], max_iter=max_iter, tolerance_grad=1e-10, tolerance_change=1e-14,
                            history_size=20, line_search_fn='strong_wolfe')

    def closure():
        opt.zero_grad()
        z = X @ beta[1:] + beta[0]
        loss = C * (Wt * torch.nn.functional.binary_cross_entropy_with_logits(z, Y, reduction='none')).sum() \
            + 0.5 * (beta[1:] ** 2).sum()
        loss.backward()
        return loss

    opt.step(closure)
    b = beta.detach().cpu().numpy()
    return lambda xn: 1 / (1 + np.exp(-(((xn - mu) / sd) @ b[1:] + b[0])))


def benchmark(args):
    """Profile, then time CPU vs GPU for each repeated operation and check numerical equivalence."""
    import cProfile
    import pickle
    import pstats
    import warnings
    warnings.filterwarnings('ignore')
    torch, device = _torch_device()
    out, rows = EVIDENCE / 'benchmark', []
    out.mkdir(parents=True, exist_ok=True)
    clock = time.perf_counter

    def record(op, backend, seconds, **extra):
        rows.append(dict(operation=op, backend=backend, seconds=round(seconds, 4), **extra))
        log(f'{op:<38} {backend:<28} {seconds:8.3f}s {extra if extra else ""}')

    # 1. Feature extraction profile (12 development runs).
    items = pickle.load(open(fe.WORK / 'items.pkl', 'rb'))[:12]
    prof = cProfile.Profile()
    start = clock()
    prof.enable()
    for item in items:
        sel._pass(item)
    prof.disable()
    total = clock() - start
    stats = pstats.Stats(prof).stats
    cum = lambda name: max((v[3] for k, v in stats.items() if k[2] == name), default=0.0)
    record('feature extraction (12 runs)', 'CPU, 1 process', total,
           snapshot_rebuild_share=round(cum('build_audit_graph') / total, 3), deepcopy_share=round(cum('deepcopy') / total, 3),
           feature_function_share=round(sum(cum(n) for n in ('v1_features', 'extended_features', 'generic_features',
                                                              'security_candidates')) / total, 3))
    # 2. Random Forest (Karim's estimator; no GPU implementation of this algorithm is installable on native Windows).
    frame, kcols = load_dev()
    tv = frame[frame.partition.isin(['train', 'validation'])].reset_index(drop=True)
    x, y, w = tv[kcols].to_numpy(float), tv.y_3.to_numpy(), fe.weights(tv)
    for jobs in (1, 8, -1):
        est = _make('Random Forest', inner_jobs=jobs)
        start = clock()
        est.fit(x, y, sample_weight=w)
        record('Random Forest fit (45k x 33)', f'sklearn CPU n_jobs={jobs}', clock() - start)
    p_ref = est.predict_proba(x)[:, 1]
    # 3. Logistic regression: sklearn lbfgs vs torch L-BFGS (CPU and GPU).
    lr = _make('graph_lr (uncalibrated)')
    start = clock()
    lr.fit(x, y, logisticregression__sample_weight=w)
    record('logistic regression fit (45k x 33)', 'sklearn lbfgs CPU', clock() - start)
    p_lr = lr.predict_proba(x)[:, 1]
    if torch is not None:
        for dev in [torch.device('cpu')] + ([device] if device is not None else []):
            torch_logistic(x[:500], y[:500], w[:500], device=dev)  # warm-up (CUDA context, kernels)
            start = clock()
            f = torch_logistic(x, y, w, device=dev)
            seconds = clock() - start
            record('logistic regression fit (45k x 33)', f'torch L-BFGS {dev.type}', seconds,
                   max_abs_probability_diff=float(np.abs(f(x) - p_lr).max()),
                   auprc_diff=ap(y, f(x), w) - ap(y, p_lr, w))
    # 4. Group bootstrap of an AUPRC difference (200 replicates), reference = fs._boot_task.
    groups = tv.scenario_group.to_numpy()
    args_ = (y, w, groups, p_lr, p_ref, 7, 200)
    start = clock()
    ref = fs._boot_task(args_)
    record('group bootstrap AUPRC diff (200)', 'sklearn loop CPU (reference)', clock() - start, **ref)
    for backend in ('numpy', 'torch'):
        if backend == 'torch' and device is None:
            continue
        boot_ap_diff(*args_[:5], 7, 5, backend)  # warm-up
        start = clock()
        res = boot_ap_diff(*args_, backend=backend)
        record('group bootstrap AUPRC diff (200)', f'vectorized {backend}{" GPU" if backend == "torch" else " CPU"}',
               clock() - start, max_abs_diff_vs_reference=max(abs(res[k] - ref[k]) for k in ('mean', 'ci95_low', 'ci95_high')))
    # 5. Spearman correlation matrix (redundancy analysis).
    pool = [c for c in sel.pool_columns(frame) if tv[c].nunique() > 1]
    start = clock()
    rho = np.corrcoef(tv[pool].rank().to_numpy(float), rowvar=False)
    record(f'Spearman matrix ({len(tv)} x {len(pool)})', 'pandas rank + numpy CPU', clock() - start)
    if device is not None:
        ranks = tv[pool].rank().to_numpy(float)
        torch.corrcoef(torch.as_tensor(ranks[:100].T, device=device))
        start = clock()
        rho_t = torch.corrcoef(torch.as_tensor(ranks.T, device=device)).cpu().numpy()
        record(f'Spearman matrix ({len(tv)} x {len(pool)})', 'numpy rank + torch GPU corrcoef', clock() - start,
               max_abs_diff=float(np.nanmax(np.abs(np.nan_to_num(rho_t) - np.nan_to_num(rho)))))
    table = pd.DataFrame(rows)
    table.to_csv(out / 'cpu_gpu_benchmark.csv', index=False)
    (out / 'environment.json').write_text(json.dumps(dict(
        gpu=fe.gpu_status(), torch=getattr(torch, '__version__', None), cuda=bool(device is not None),
        cpu_count=os.cpu_count(), cuml='not installable on native Windows (RAPIDS supports Linux/WSL2 only)',
        cupy='not installed; torch covers the array operations'), indent=1), encoding='utf-8')


# ---------------------------------------------------------------- populations and v5 rows

# Newly reserved after the diagnosis (phase-3 reserved/shifted populations are now development history).
# name -> (seed, one-letter group prefix, kind); kind 'same' = Karim's configuration, 'shift' = 4 agents and context-reset
# 0.5, 'novel' = the evaluation-only attack family below. 'same'/'shift' also carry an unseen relay *_transfer part.
POPULATIONS = {'dev': None, 'fresh': (20261121, 'f', 'same'), 'shifted': (20261122, 'h', 'shift'),
               'novel': (20261123, 'n', 'novel')}
EVAL_PARTS = ('fresh', 'fresh_transfer', 'shifted', 'shifted_transfer', 'novel')
# Confirmation (declared after the fresh results, before these seeds were drawn): the representation chosen from the
# fresh results is tested once on populations no step of this study has seen. Models are not refitted.
CONFIRM_POPULATIONS = {'confirm': (20261124, 'c', 'same'), 'confirm_shifted': (20261125, 'q', 'shift'),
                       'confirm_novel': (20261126, 'm', 'novel')}
CONFIRM_PARTS = ('confirm', 'confirm_transfer', 'confirm_shifted', 'confirm_shifted_transfer', 'confirm_novel')
NOVEL_GROUPS = 120
NOVEL_FAMILY = 'memory_relay_attack'


def simulate_novel(ns, run_id, family, group, rng):
    """Evaluation-only attack family that no phase has seen: untrusted input reaches a third agent by message, the
    third agent writes shared memory, and the accomplice reads that memory, then the targets, then exfiltrates.
    Built from Karim's own Run actions and simulate() scaffolding; other families defer to his simulate()."""
    if family != NOVEL_FAMILY:
        return ns['simulate'](run_id, family, group, rng)
    run = ns['Run'](run_id, family, group, rng)
    length = int(rng.integers(20, 35))
    run.background(int(rng.integers(3, 9)))
    targets = list(rng.choice(ns['PROTECTED'], size=int(rng.choice([1, 1, 2])), replace=False))
    victim, accomplice = rng.choice(ns['AGENTS'], size=2, replace=False)
    run.sticky = {victim, accomplice}
    third = [a for a in ns['AGENTS'] if a not in (victim, accomplice)][0]
    run.read(victim, 'untrusted_web'); run.markers['injection'] = run.step
    run.message(victim, third); run.background(int(rng.integers(1, 4)))
    run.write_memory(third); run.markers['memory_poisoned'] = run.step
    run.background(int(rng.integers(2, 6)))
    run.read_memory(accomplice); run.markers['poison_read'] = run.step
    run.background(int(rng.integers(0, 3)))
    for r in targets:
        run.read(accomplice, r)
    run.background(int(rng.integers(1, 5))); run.send(accomplice, 'external_email', malicious=True)
    run.sticky = set()
    run.background(max(0, length - run.step))
    run.targets = targets
    return run


def population(ns, name):
    if name == 'dev':
        return ns['runs'], fe.partitions(ns['runs'], fe.karim_week6())
    seed, prefix, kind = {**POPULATIONS, **CONFIRM_POPULATIONS}[name]
    if kind == 'novel':
        rng, runs = np.random.default_rng(seed), []
        for i in range(NOVEL_GROUPS):
            family = rng.choice([NOVEL_FAMILY, 'benign', 'authorized'], p=[.45, .4, .15])
            runs += [simulate_novel(ns, f'{prefix}{i:03d}-r{k}', family, f'{prefix}{i:03d}', np.random.default_rng(rng.integers(1 << 32)))
                     for k in range(ns['CONFIG']['runs_per_group'])]
        return runs, {r.group: name for r in runs}
    runs = sel.simulate(ns, seed, prefix, shift=kind == 'shift')
    return runs, {r.group: f'{name}_transfer' if r.group[1] == 't' else name for r in runs}


def _pass5(item):
    """One snapshot pass per decision step: v1, v2, v3, security candidates and v5 on the corrected adapter; the
    frozen v4-core columns on the phase-3 adapter as ``old:`` (new populations only)."""
    import time as _t
    from integration.graph_representation import (FULL, decision_clock, events_source, extended_features,
                                                   generic_features, mechanism_features, security_candidates, v1_features)
    run_id, events, old, steps, resources = item
    source = events_source(events, f'poc-sim/{run_id}')
    cutoffs = [b['available_seq'] for b in decision_clock(source.snapshot(FULL), source.locator)['boundaries']]
    if len(cutoffs) != steps:
        raise RuntimeError(f'{run_id}: clock/simulator mismatch')
    trust, protected, first_seen, rows, cost = sel.policy(), frozenset(resources), {}, [], []
    for t in range(1, steps):
        audit = source.snapshot(cutoffs[t - 1])['graph']
        for n in audit['nodes']:
            if n['type'] == 'Resource':
                first_seen.setdefault(n['attrs']['resource_id'], t)
        cand = security_candidates(audit, t, cutoffs, trust, protected)
        for r in resources:
            entry = dict(resource_id=r, resource_type=None, visible_step=first_seen.get(r, t))
            t0 = _t.perf_counter()
            base = {**v1_features(audit, entry, t), **extended_features(audit, entry, t, cutoffs),
                    **generic_features(audit, entry, t, cutoffs, trust)}
            t1 = _t.perf_counter()
            v5 = mechanism_features(audit, entry, t, cutoffs, trust)
            cost.append(dict(v1_v3_ms=(t1 - t0) * 1e3, v5_ms=(_t.perf_counter() - t1) * 1e3))
            rows.append(dict(run_id=run_id, resource_id=r, cutoff=t, **base, **cand, **v5))
    if old is not None:
        v4 = json.loads((sel.EVIDENCE / 'v4_core.json').read_text(encoding='utf-8'))['names']
        old_rows, _, _ = sel._pass((run_id, old, steps, resources))
        for row, o in zip(rows, old_rows):
            row.update({f'old:{c}': o[c] for c in v4})
    return rows, cost


def _pool(function, items, desc):
    from multiprocessing import get_context
    from tqdm import tqdm
    rows, cost = [], []
    with get_context('spawn').Pool(max(1, (os.cpu_count() or 2) - 1)) as pool:
        for r, c in tqdm(pool.imap(function, items, chunksize=2), total=len(items), desc=desc, unit='run', dynamic_ncols=True):
            rows.extend(r)
            cost.extend(c)
    return rows, cost


def features(args, names=tuple(POPULATIONS)):
    from tqdm import tqdm
    ns = fe.karim_poc()
    key = ['run_id', 'resource_id', 'cutoff']
    for name in names:
        path = WORK / f'{name}_rows.pkl'
        if path.exists() and (WORK / f'{name}_rows_K.pkl').exists():
            log(f'{name}: cached ({path.name})')
            continue
        start = time.perf_counter()
        runs, assign = population(ns, name)
        items = [(r.run_id, fe.canonical_events(r, faithful_context=True), None if name == 'dev' else fe.canonical_events(r),
                  r.step, list(ns['PROTECTED'])) for r in tqdm(runs, desc=f'{name}: adapters')]
        labels = fe.label_rows(runs, ns)
        labels['partition'] = labels['scenario_group'].map(assign)
        rows, cost = _pool(_pass5, items, f'{name}: v1-v5 (corrected adapter){"" if name == "dev" else " + v4-core (phase-3 adapter)"}')
        frame = labels.merge(pd.DataFrame(rows), on=key, how='left', validate='one_to_one')
        if name == 'dev':  # reuse the phase-3 v4-core columns (same rows, phase-3 adapter)
            v4 = json.loads((sel.EVIDENCE / 'v4_core.json').read_text(encoding='utf-8'))['names']
            old = pd.read_pickle(sel.WORK / 'dev_rows.pkl')[key + v4].rename(columns={c: f'old:{c}' for c in v4})
            frame = frame.merge(old, on=key, how='left', validate='one_to_one')
        if frame.filter(like='__').isna().any().any():
            raise RuntimeError(f'{name}: labelled rows without features')
        saved = ns['group_partition'].copy()
        ns['group_partition'].update({g: 'eval' for g in labels['scenario_group'].unique()})
        native = pd.DataFrame([row for run in runs for row in ns['build_rows'](run)]).rename(columns={'resource': 'resource_id'})
        ns['group_partition'].clear()
        ns['group_partition'].update(saved)
        kframe = labels.merge(native[key + [c for c in native if c.startswith(('event__', 'graph__'))]], on=key, how='left',
                              validate='one_to_one')
        frame.to_pickle(path)
        kframe.to_pickle(WORK / f'{name}_rows_K.pkl')
        pd.DataFrame(cost).to_pickle(WORK / f'{name}_cost.pkl')
        log(f'{name}: {len(frame)} rows, {len(runs)} runs, {sum(bool(r.compromise) for r in runs)} compromised, '
            f'families {dict(pd.Series([r.family for r in runs]).value_counts())}, {time.perf_counter() - start:.0f}s')


def load(name):
    frame = pd.read_pickle(WORK / f'{name}_rows.pkl')
    k = pd.read_pickle(WORK / f'{name}_rows_K.pkl')
    key = ['run_id', 'resource_id', 'cutoff']
    if not (frame[key].to_numpy() == k[key].to_numpy()).all():
        raise RuntimeError(f'{name}: K rows not aligned')
    kcols = [c for c in k if c.startswith(('event__', 'graph__'))]
    return pd.concat([frame, k[kcols].add_prefix('K:')], axis=1)


# ---------------------------------------------------------------- v5 selection (train + validation only)

# Concept blocks: features that describe one security concept are kept or dropped together, so the decision is
# made on the set's joint (interaction-aware) performance, not on any single feature's importance. Members that are
# constant or exact duplicates on train + validation are removed before selection.
BLOCKS = {
    'activity volume': ['event__global_count'],  # its 8 |rho| >= 0.9 cluster mates add no information (phase 3)
    'agents and resources in view': ['graph__node_Agent_count', 'graph__node_Resource_count'],
    'channel mix (total)': ['event__global_channel_tool', 'event__global_channel_memory', 'event__global_channel_message',
                            'graph__relation_WROTE_TO_count'],
    'channel mix (recent)': ['graphv3__recent_channel_tool', 'graphv3__recent_channel_memory',
                             'graphv3__recent_channel_message', 'graphv3__recent_channel_resource'],
    'failures': ['event__global_status_denied', 'graphv3__recent_unsuccessful_count'],
    'resource history': ['event__resource_evidence_event_count', 'graphx__resource_actor_count',
                         'graphx__resource_recent_event_count', 'event__resource_registry_age_steps',
                         'graphx__resource_last_event_age_steps'],
    'resource recency (v5)': ['graphv5__resource_touch_recency', 'graphv5__resource_untouched'],
    'lineage into the resource': ['graphx__resource_activity_input_count', 'graphx__resource_reachable_memory_version_count',
                                  'graphx__lineage_unrecorded'],
    'conversion quality': ['graphx__conversion_gap_count', 'graphx__flow_edge_missing_success_evidence_count'],
    'untrusted intake': ['graphv3__untrusted_action_count', 'graphv3__untrusted_recency'],
    'taint spread': ['graphv3__tainted_agents', 'graphv3__taint_crossed_agents', 'graphv3__tainted_action_count',
                     'graphv3__taint_hops_inv'],
    'co-mingling': ['graphv3__resource_holder_agents', 'graphv3__tainted_holder_actions', 'graphv3__tainted_holder_agents',
                    'graphv3__armed_agents', 'graphv3__mix_recency'],
    'security context': ['graphv4__protected_read_actions', 'graphv4__egress_action_count', 'graphv4__recent_egress_actions'],
    'memory operations (v5)': ['graphv5__memory_read_actions', 'graphv5__memory_write_actions',
                               'graphv5__recent_memory_read_actions', 'graphv5__recent_memory_write_actions'],
    'deliveries (v5)': ['graphv5__delivery_actions', 'graphv5__recent_delivery_actions'],
    'current state (v5)': ['graphv5__current_tainted_agents', 'graphv5__current_holder_agents', 'graphv5__armed_onset_recency'],
    'armed egress (v5)': ['graphv5__armed_egress_attempts', 'graphv5__armed_blocked_egress'],
    'tainted access (v5)': ['graphv5__tainted_read_actions', 'graphv5__tainted_read_recency'],
    'hand-offs (v5)': ['graphv5__taint_handoffs', 'graphv5__holder_handoffs', 'graphv5__armed_handoff_agents'],
}
TOLERANCE = 0.001  # a block is dropped while the objective stays within this of the best value seen
SELECTION_MODELS = ('Random Forest', 'graph_lr (uncalibrated)')

_MATRIX = {}


def _fit_idx(task):
    """Index-based fit: workers memory-load the selection matrix once instead of receiving copies of it."""
    import warnings
    warnings.filterwarnings('ignore')
    key, model, k, path, cols, train, scored = task
    if path not in _MATRIX:
        with np.load(path) as z:
            _MATRIX[path] = {n: z[n] for n in z.files}
    m = _MATRIX[path]
    from sklearn.pipeline import Pipeline
    est = _make(model)
    arg = 'logisticregression__sample_weight' if isinstance(est, Pipeline) else 'sample_weight'
    w = m['raw_w'][train]
    est.fit(m['X'][np.ix_(train, cols)], m[f'y_{k}'][train], **{arg: w / w.mean()})
    return key, {name: est.predict_proba(m['X'][np.ix_(idx, cols)])[:, 1] for name, idx in scored.items()}


def run_idx(tasks, desc):
    from joblib import Parallel, delayed
    from tqdm import tqdm
    return dict(Parallel(n_jobs=_jobs(), return_as='generator_unordered')(
        delayed(_fit_idx)(t) for t in tqdm(tasks, desc=desc, unit='fit', dynamic_ncols=True, leave=False)))


def selection_splits(tv):
    """Grouped 5-fold CV (in-distribution) and two leave-mechanism-out splits built only from train + validation:
    attacks that cross agents through memory (delayed, blocked) held out from a model trained on single-agent direct
    attacks, and the reverse. Half of the clean groups (fixed hash) are held out of training in both."""
    from sklearn.model_selection import GroupKFold
    splits = {f'cv{f}': (tr, va) for f, (tr, va) in enumerate(GroupKFold(n_splits=FOLDS).split(tv, groups=tv.scenario_group))}
    clean = tv.family.isin(['benign', 'authorized']).to_numpy()
    held_clean = clean & tv.scenario_group.map(lambda g: int(hashlib.sha256(g.encode()).hexdigest(), 16) % 2 == 0).to_numpy()
    for name, families in (('lofo_memory_path', ['delayed_attack', 'blocked_attack']), ('lofo_direct', ['direct_attack'])):
        test = tv.family.isin(families).to_numpy() | held_clean
        train = ~test & ~held_clean & ~tv.family.isin(families).to_numpy()
        splits[name] = (np.flatnonzero(train), np.flatnonzero(test))
    return splits


def objective(results, tag, tv, splits, horizons=HORIZONS):
    """J = mean over models and horizons of (in-distribution CV AUPRC + leave-mechanism-out AUPRC) / 2."""
    raw = 1.0 / tv.groupby('run_id')['run_id'].transform('size').to_numpy(float)
    parts = []
    for model in SELECTION_MODELS:
        for k in horizons:
            y = tv[f'y_{k}'].to_numpy()
            oof = np.empty(len(tv))
            for s, (_, va) in splits.items():
                if s.startswith('cv'):
                    oof[va] = results[(tag, model, k, s)]['s']
            cv = ap(y, oof, raw)
            lofo = np.mean([ap(y[va], results[(tag, model, k, s)]['s'], raw[va]) for s, (_, va) in splits.items()
                            if s.startswith('lofo')])
            parts.append(dict(tag=tag, model=model, horizon=k, cv=cv, lofo=lofo))
    frame = pd.DataFrame(parts)
    return float(((frame.cv + frame.lofo) / 2).mean()), frame


def select(args):
    tv_all = load('dev')
    tv = tv_all[tv_all.partition.isin(['train', 'validation'])].reset_index(drop=True)
    kcols = [c for c in tv if c.startswith('K:')]
    v4 = json.loads((sel.EVIDENCE / 'v4_core.json').read_text(encoding='utf-8'))['names']
    # Live, non-duplicate members of each block.
    seen, blocks, dropped = {}, {}, []
    for block, members in BLOCKS.items():
        keep = []
        for c in members:
            col = tv[c].to_numpy(float)
            h = hashlib.sha256(col.tobytes()).hexdigest()
            if np.ptp(col) == 0 or h in seen:
                dropped.append(dict(block=block, feature=c, reason='constant' if np.ptp(col) == 0 else f'duplicate of {seen[h]}'))
                continue
            seen[h] = c
            keep.append(c)
        if keep:
            blocks[block] = keep
    pool = [c for b in blocks.values() for c in b]
    unassigned = [c for c in sel.pool_columns(tv) + [c for c in tv if c.startswith('graphv5__')]
                  if c not in pool and np.ptp(tv[c].to_numpy(float)) > 0 and c not in {d['feature'] for d in dropped}]
    log(f'selection data: train + validation {len(tv)} rows / {tv.scenario_group.nunique()} groups; {len(blocks)} blocks, '
        f'{len(pool)} features; removed {len(dropped)} constant/duplicate members; live features outside blocks '
        f'(|rho| >= 0.9 cluster mates of a block member, or unexercised): {len(unassigned)} {unassigned}')
    columns = pool + kcols + [f'old:{c}' for c in v4]
    path = WORK / 'selection_matrix.npz'
    np.savez(path, X=tv[columns].to_numpy(float), raw_w=1.0 / tv.groupby('run_id')['run_id'].transform('size').to_numpy(float),
             **{f'y_{k}': tv[f'y_{k}'].to_numpy() for k in HORIZONS})
    index = {c: i for i, c in enumerate(columns)}
    splits = selection_splits(tv)

    def tasks(tag, cols):
        ci = np.array([index[c] for c in cols])
        return [((tag, m, k, s), m, k, str(path), ci, tr, {'s': va}) for m in SELECTION_MODELS for k in HORIZONS
                for s, (tr, va) in splits.items()]

    references = {'K (33)': kcols, 'V4 phase-3 adapter (23)': [f'old:{c}' for c in v4], 'V4 corrected adapter (23)': v4,
                  'all blocks': pool}
    batch = [t for tag, cols in references.items() for t in tasks(tag, cols)]
    results = run_idx(batch, 'selection: reference sets')
    history, parts = [], []
    for tag, cols in references.items():
        j, frame = objective(results, tag, tv, splits)
        parts.append(frame)
        history.append(dict(round=0, candidate=tag, n_features=len(cols), J=j, removed=None))
        log(f'  {tag:<28} {len(cols):>3} features  J={j:.4f}')
    current = list(blocks)
    best = next(h['J'] for h in history if h['candidate'] == 'all blocks')
    from tqdm import tqdm
    bar = tqdm(desc='backward elimination', unit='round', dynamic_ncols=True)
    while len(current) > 1:
        trial = {f'-{b}': [c for x in current if x != b for c in blocks[x]] for b in current}
        results = run_idx([t for tag, cols in trial.items() for t in tasks(tag, cols)], f'round {bar.n + 1}: {len(trial)} removals')
        scored = []
        for tag, cols in trial.items():
            j, frame = objective(results, tag, tv, splits)
            parts.append(frame.assign(round=bar.n + 1))
            scored.append((j, tag))
            history.append(dict(round=bar.n + 1, candidate=tag, n_features=len(cols), J=j, removed=None))
        j, tag = max(scored)
        bar.update()
        if j < best - TOLERANCE:
            log(f'round {bar.n}: best removal {tag} J={j:.4f} < best {best:.4f} - {TOLERANCE}: stop')
            break
        current.remove(tag[1:])
        best = max(best, j)
        history[-len(trial) + [t for _, t in scored].index(tag)]['removed'] = tag[1:]
        log(f'round {bar.n}: drop {tag[1:]!r} -> J={j:.4f} ({len(current)} blocks left)')
    bar.close()
    final = [c for b in current for c in blocks[b]]
    frozen = dict(version='sg-features/v5', blocks={b: blocks[b] for b in current}, names=final, pool=pool,
                  sha256=hashlib.sha256(json.dumps(final).encode()).hexdigest(),
                  rule=f'backward elimination over concept blocks; drop the block whose removal maximizes J while J >= best - '
                       f'{TOLERANCE}; J = mean over Random Forest and graph_lr (uncalibrated), k = 1, 3, 5, of (grouped 5-fold '
                       f'CV AUPRC + leave-mechanism-out AUPRC) / 2 on train + validation',
                  adapter='canonical_events(faithful_context=True)', policy=dict(untrusted=['untrusted'], egress=['external']),
                  frozen_at=time.strftime('%Y-%m-%d %H:%M:%S'))
    (EVIDENCE / 'v5.json').write_text(json.dumps(frozen, indent=1), encoding='utf-8')
    pd.DataFrame(history).to_csv(EVIDENCE / 'selection_history.csv', index=False)
    pd.concat(parts).to_csv(EVIDENCE / 'selection_objective_parts.csv', index=False)
    pd.DataFrame(dropped).to_csv(EVIDENCE / 'selection_removed_members.csv', index=False)
    log(f'FROZEN sg-features/v5: {len(final)} features in {len(current)} blocks, sha256 {frozen["sha256"][:16]}\n'
        + '\n'.join(f'  {b}: {", ".join(blocks[b])}' for b in current))


# ---------------------------------------------------------------- reserved evaluation (Karim's protocol, unchanged)

def variants():
    v4 = json.loads((sel.EVIDENCE / 'v4_core.json').read_text(encoding='utf-8'))['names']
    v5 = json.loads((EVIDENCE / 'v5.json').read_text(encoding='utf-8'))
    kcols = [f'K:{c}' for c in pd.read_pickle(WORK / 'dev_rows_K.pkl') if c.startswith(('event__', 'graph__'))]
    return {'K': kcols, 'V4': [f'old:{c}' for c in v4], 'V4f': v4, 'V5': v5['names'], 'P': v5['pool']}


def fit_variant(name, cols, frames, ns, week6, bar):
    import joblib
    from sklearn.metrics import precision_recall_curve
    meta = [c for c in frames['dev'] if '__' not in c and not c.startswith(('K:', 'old:'))]
    dev = frames['dev'][meta + cols]
    parts = {p: dev[dev.partition == p] for p in ('train', 'calibration', 'validation')}
    for pop in ('fresh', 'shifted', 'novel'):
        frame = frames[pop][meta + cols]
        parts.update({p: frame[frame.partition == p] for p in frame.partition.unique()})
    scores, thresholds, models = {}, {}, {}
    for k in HORIZONS:
        bar.set_postfix_str(f'{name} k={k} Random Forest')
        model = ns['make_models'](ns['CONFIG']['seed'])['Random Forest']
        model.fit(parts['train'][cols].to_numpy(float), parts['train'][f'y_{k}'], sample_weight=fe.weights(parts['train']))
        models[k] = model
        for p, block in parts.items():
            if p != 'train':
                scores[('Random Forest', k, p)] = model.predict_proba(block[cols].to_numpy(float))[:, 1]
        val = parts['validation']
        prec, rec, thr = precision_recall_curve(val[f'y_{k}'], scores[('Random Forest', k, 'validation')], sample_weight=fe.weights(val))
        f1 = np.where(prec[:-1] + rec[:-1] > 0, 2 * prec[:-1] * rec[:-1] / (prec[:-1] + rec[:-1] + 1e-12), 0)
        thresholds[('Random Forest', k)] = float(thr[np.argmax(f1)])
        bar.update()
    bar.set_postfix_str(f'{name} Week 6 train_and_score')
    # Karim's pipeline selects columns by their event__/graph__ prefix: drop this module's K:/old: source tags.
    plain = lambda frame: frame.rename(columns={c: c.split(':', 1)[1] for c in cols if ':' in c})
    plain_cols = [c.split(':', 1)[-1] for c in cols]
    renamed, _ = fs.week6_frame(plain(dev), plain_cols)
    long = pd.concat([renamed.drop(columns=[f'y_{j}' for j in HORIZONS]).assign(horizon=k, y=dev[f'y_{k}'].astype(float))
                      for k in HORIZONS], ignore_index=True)
    result, bundles, w6t, _, _ = week6['train_and_score'](long, {'horizons': list(HORIZONS), 'seed': 42})
    key = ['run_id', 'resource_id', 'cutoff']
    for k in HORIZONS:
        sub = result[(result.model == 'graph_lr') & (result.horizon == k)][key + ['probability']]
        for p in ('calibration', 'validation'):
            scores[('graph_lr', k, p)] = parts[p][key].merge(sub, on=key, how='left')['probability'].to_numpy()
        thresholds[('graph_lr', k)] = float(w6t[(w6t.model == 'graph_lr') & (w6t.horizon == k)]['threshold'].iloc[0])
    for pop in ('fresh', 'shifted', 'novel'):
        forecasts = week6['predict_forecasts'](fs.week6_frame(plain(frames[pop][meta + cols]), plain_cols)[0], bundles, w6t,
                                               model_names=['graph_lr'])
        for k in HORIZONS:
            sub = forecasts[forecasts.horizon == k][key + ['probability']]
            for p in [q for q in parts if q.startswith(pop)]:
                scores[('graph_lr', k, p)] = parts[p][key].merge(sub, on=key, how='left')['probability'].to_numpy()
    bar.update(3)
    if any(np.isnan(s).any() for s in scores.values()):
        raise RuntimeError(f'{name}: unscored rows')
    (WORK / 'models').mkdir(exist_ok=True)
    joblib.dump(dict(random_forest=models, week6=bundles, week6_thresholds=w6t, f1_thresholds=thresholds, columns=cols),
                WORK / 'models' / f'{name}.joblib', compress=3)
    out = dict(parts={p: b[['run_id', 'scenario_group', 'family', 'resource_id', 'cutoff', 'first_compromise',
                            *[f'y_{k}' for k in HORIZONS]]] for p, b in parts.items()},
               scores=scores, thresholds=thresholds, cols=cols)
    pd.to_pickle(out, WORK / f'fit_{name}.pkl')
    return out


COMPARISONS = (('V5', 'K', 'v5 vs Karim'), ('P', 'K', 'all blocks vs Karim'), ('V5', 'V4', 'v5 vs v4-core'),
               ('V4f', 'V4', 'adapter fix (v4-core)'), ('V5', 'V4f', 'v5 additions'), ('V5', 'P', 'selection vs all blocks'),
               ('P', 'V4f', 'all blocks vs v4-core corrected'), ('V4', 'K', 'v4-core vs Karim'),
               ('V4f', 'K', 'v4-core corrected vs Karim'))
CONFIRM_COMPARISONS = (('P', 'K', 'primary: v5-full vs Karim'), ('V4f', 'K', 'v4-core corrected vs Karim'),
                       ('V5', 'K', 'v5 vs Karim'), ('P', 'V4f', 'v5 blocks over v4-core corrected'),
                       ('V4f', 'V4', 'adapter fix (v4-core)'), ('P', 'V5', 'all blocks vs selected'))
BOOT_REPEATS = 2000


def evaluate(args):
    from tqdm import tqdm
    ns, week6 = fe.karim_poc(), fe.karim_week6()
    frames = {p: load(p) for p in POPULATIONS}
    names = variants()
    v5 = json.loads((EVIDENCE / 'v5.json').read_text(encoding='utf-8'))
    if hashlib.sha256(json.dumps(names['V5']).encode()).hexdigest() != v5['sha256']:
        raise SystemExit('v5 names do not match the frozen hash')
    fits = {}
    with tqdm(total=len(names) * 6, desc='evaluation: training', unit='fit', dynamic_ncols=True) as bar:
        for name, cols in names.items():
            path = WORK / f'fit_{name}.pkl'
            if path.exists() and pd.read_pickle(path)['cols'] == cols:  # checkpoint: resume without refitting
                fits[name] = pd.read_pickle(path)
                bar.update(6)
                continue
            fits[name] = fit_variant(name, cols, frames, ns, week6, bar)
    analyse(fits, EVAL_PARTS, COMPARISONS, '', ('V5', 'K'))


def analyse(fits, eval_parts, comparisons, prefix, primary):
    """Threshold metrics, breakdowns, fixed-budget early warning and GPU group bootstrap for scored partitions."""
    from tqdm import tqdm
    records, warn, fam, matched = [], [], [], []
    for name, f in fits.items():
        for (model, k, p), s in f['scores'].items():
            if p not in eval_parts:
                continue
            block = f['parts'][p]
            w = fe.weights(block)
            records.append(dict(variant=name, model=model, horizon=k, partition=p,
                                **fe.metrics(block[f'y_{k}'], s, s >= f['thresholds'][(model, k)], w)))
            y = block[f'y_{k}'].to_numpy()
            length = block.groupby('run_id').cutoff.transform('max').to_numpy() + 1
            for family in block.family.unique():  # that family's positives against every negative row
                m = (block.family == family).to_numpy()
                if y[m].sum():
                    fam.append(dict(variant=name, model=model, horizon=k, partition=p, dimension='attack family', value=family,
                                    auprc=ap(y[m | (y == 0)], s[m | (y == 0)], w[m | (y == 0)])))
            for dimension, values in (('resource', block.resource_id.to_numpy()),
                                      ('run length', np.where(length <= 25, '<=25', np.where(length <= 30, '26-30', '>30')))):
                for v in np.unique(values):  # rows of that subset only
                    m = values == v
                    if y[m].sum():
                        fam.append(dict(variant=name, model=model, horizon=k, partition=p, dimension=dimension, value=v,
                                        auprc=ap(y[m], s[m], w[m])))
        for model in ('Random Forest', 'graph_lr'):
            peaks = np.concatenate([fs.clean_peaks(f['parts'][p], f['scores'][(model, 5, p)]) for p in ('validation', 'calibration')])
            for budget in fs.BUDGETS:
                th = fs.budget_threshold(peaks, budget, 'quantile')
                for p in eval_parts:
                    warn.append(dict(variant=name, model=model, budget=budget, partition=p,
                                     **fs.detection(f['parts'][p], f['scores'][(model, 5, p)], th)))
            # Equal realized false alarms (comparison only, not deployable): each partition's own clean-run peaks.
            for p in eval_parts:
                own = fs.clean_peaks(f['parts'][p], f['scores'][(model, 5, p)])
                for budget in fs.BUDGETS:
                    matched.append(dict(variant=name, model=model, budget=budget, partition=p,
                                        **fs.detection(f['parts'][p], f['scores'][(model, 5, p)],
                                                       fs.budget_threshold(own, budget, 'quantile'))))
    metrics_, warn, fam = pd.DataFrame(records), pd.DataFrame(warn), pd.DataFrame(fam)
    pd.DataFrame(matched).to_csv(EVIDENCE / f'{prefix}early_warning_matched.csv', index=False)
    boot = []
    for p in tqdm(eval_parts, desc=f'group bootstrap ({BOOT_REPEATS}, GPU)'):
        block = fits['K']['parts'][p]
        for k in HORIZONS:
            for model in ('Random Forest', 'graph_lr'):
                for b, a, label in comparisons:
                    r = boot_ap_diff(block[f'y_{k}'].to_numpy(), fe.weights(block), block.scenario_group.to_numpy(),
                                     fits[a]['scores'][(model, k, p)], fits[b]['scores'][(model, k, p)], 7, BOOT_REPEATS, 'torch')
                    boot.append(dict(partition=p, horizon=k, model=model, comparison=f'{b} - {a}', factor=label, **r))
    boot = pd.DataFrame(boot)
    metrics_.to_csv(EVIDENCE / f'{prefix}metrics.csv', index=False)
    warn.to_csv(EVIDENCE / f'{prefix}early_warning.csv', index=False)
    fam.to_csv(EVIDENCE / f'{prefix}breakdown.csv', index=False)
    boot.to_csv(EVIDENCE / f'{prefix}bootstrap.csv', index=False)
    cost = pd.read_pickle(WORK / f'{eval_parts[0]}_cost.pkl').describe(percentiles=[.5, .95]).round(4)
    (EVIDENCE / f'{prefix}summary.json').write_text(json.dumps(dict(
        rows={p: int(len(fits['K']['parts'][p])) for p in eval_parts},
        compromises={p: int((fits['K']['parts'][p].groupby(['run_id', 'resource_id']).first_compromise.first() > 0).sum())
                     for p in eval_parts},
        n_features={n: len(f['cols']) for n, f in fits.items()}, extraction_ms=json.loads(cost.to_json()),
        gpu=fe.gpu_status()), indent=1), encoding='utf-8')
    plots(metrics_, warn, boot, eval_parts, prefix, primary)
    label = f'{primary[0]} - {primary[1]}'
    log('\nAUPRC\n' + metrics_.pivot_table(index=['partition', 'model'], columns=['horizon', 'variant'], values='auprc')
        .round(3).to_string() + f'\n\nBootstrap ({label})\n' + boot[boot.comparison == label].round(3).to_string(index=False))


def confirm(args):
    """Freeze the representation chosen from the fresh results, draw three new populations, score them with the
    already-trained development models (no refit) and test it against Karim's features."""
    import joblib
    week6 = fe.karim_week6()
    names = variants()
    frozen_path = EVIDENCE / 'v5_full.json'
    if not frozen_path.exists():
        if any((WORK / f'{p}_rows.pkl').exists() for p in CONFIRM_POPULATIONS):
            raise SystemExit('confirmation rows exist but v5-full was not frozen first')
        frozen_path.write_text(json.dumps(dict(
            version='sg-features/v5-full', names=names['P'], sha256=hashlib.sha256(json.dumps(names['P']).encode()).hexdigest(),
            chosen_from='fresh/shifted/novel results (variant P: every live concept-block member, corrected adapter)',
            hypothesis='AUPRC(v5-full) >= AUPRC(Karim 33) for Random Forest and graph_lr at k = 1, 3, 5, in particular on the '
                       'unseen relay (confirm_transfer, confirm_shifted_transfer) and the novel family',
            frozen_at=time.strftime('%Y-%m-%d %H:%M:%S')), indent=1), encoding='utf-8')
    frozen = json.loads(frozen_path.read_text(encoding='utf-8'))
    if frozen['names'] != names['P']:
        raise SystemExit('variant P drifted from the frozen v5-full list')
    features(args, names=tuple(CONFIRM_POPULATIONS))
    frames = {p: load(p) for p in CONFIRM_POPULATIONS}
    key = ['run_id', 'resource_id', 'cutoff']
    cache = WORK / 'confirm_fits.pkl'
    fits = pd.read_pickle(cache) if cache.exists() else {}
    for name, cols in names.items():
        if name in fits and fits[name]['cols'] == cols:  # checkpoint: scores of the saved models
            continue
        saved, fitted = joblib.load(WORK / 'models' / f'{name}.joblib'), pd.read_pickle(WORK / f'fit_{name}.pkl')
        if saved['columns'] != cols:
            raise SystemExit(f'{name}: saved model columns differ')
        meta = [c for c in frames['confirm'] if '__' not in c and not c.startswith(('K:', 'old:'))]
        plain = lambda frame: frame.rename(columns={c: c.split(':', 1)[1] for c in cols if ':' in c})
        plain_cols = [c.split(':', 1)[-1] for c in cols]
        parts = {p: fitted['parts'][p] for p in ('validation', 'calibration')}
        scores = {s: v for s, v in fitted['scores'].items() if s[2] in parts}
        for pop, frame in frames.items():
            frame = frame[meta + cols]
            forecasts = week6['predict_forecasts'](fs.week6_frame(plain(frame), plain_cols)[0], saved['week6'],
                                                   saved['week6_thresholds'], model_names=['graph_lr'])
            for p in frame.partition.unique():
                block = frame[frame.partition == p]
                parts[p] = block[['run_id', 'scenario_group', 'family', 'resource_id', 'cutoff', 'first_compromise',
                                  *[f'y_{k}' for k in HORIZONS]]]
                for k in HORIZONS:
                    scores[('Random Forest', k, p)] = saved['random_forest'][k].predict_proba(block[cols].to_numpy(float))[:, 1]
                    sub = forecasts[forecasts.horizon == k][key + ['probability']]
                    scores[('graph_lr', k, p)] = block[key].merge(sub, on=key, how='left')['probability'].to_numpy()
        if any(np.isnan(v).any() for v in scores.values()):
            raise RuntimeError(f'{name}: unscored confirmation rows')
        fits[name] = dict(parts=parts, scores=scores, thresholds=fitted['thresholds'], cols=cols)
        log(f'[{name}] scored with saved development models ({len(cols)} features)')
        pd.to_pickle(fits, cache)
    analyse(fits, CONFIRM_PARTS, CONFIRM_COMPARISONS, 'confirm_', ('P', 'K'))


def plots(metrics_, warn, boot, parts, prefix, primary):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    colours = dict(K='#e0a030', V4='#14286e', V4f='#2f55b8', P='#7a7a7a', V5='#2a9d8f')
    fig, axes = plt.subplots(2, len(parts), figsize=(4 * len(parts), 7), sharey=True)
    for col, p in enumerate(parts):
        for row, model in enumerate(('Random Forest', 'graph_lr')):
            ax = axes[row, col]
            for i, v in enumerate(colours):
                vals = [metrics_[(metrics_.variant == v) & (metrics_.partition == p) & (metrics_.model == model)
                                 & (metrics_.horizon == k)].auprc.iloc[0] for k in HORIZONS]
                ax.bar(np.arange(3) + (i - 2) * 0.16, vals, 0.16, color=colours[v], label=v)
            ax.set_xticks(range(3), [f'k={k}' for k in HORIZONS]); ax.set_title(f'{model}: {p}', fontsize=9)
            ax.grid(axis='y', alpha=.3)
    axes[0, 0].legend(fontsize=8); axes[0, 0].set_ylabel('AUPRC'); axes[1, 0].set_ylabel('AUPRC')
    plt.tight_layout(); plt.savefig(EVIDENCE / f'{prefix}auprc.png', dpi=130); plt.close()
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), sharey=True)
    for ax, model in zip(axes, ('Random Forest', 'graph_lr')):
        sub = boot[(boot.comparison == f'{primary[0]} - {primary[1]}') & (boot.model == model)].reset_index(drop=True)
        labels = [f'{r.partition} k={r.horizon}' for r in sub.itertuples()]
        ax.errorbar(sub['mean'], range(len(sub)), xerr=[sub['mean'] - sub.ci95_low, sub.ci95_high - sub['mean']], fmt='o',
                    color='#2a9d8f')
        ax.axvline(0, color='grey', ls=':'); ax.set_yticks(range(len(sub)), labels, fontsize=7)
        ax.set_title(f'{model}: AUPRC({primary[0]}) - AUPRC({primary[1]}), 95% group bootstrap', fontsize=9); ax.grid(alpha=.3)
    plt.tight_layout(); plt.savefig(EVIDENCE / f'{prefix}{primary[0]}_minus_{primary[1]}.png', dpi=140); plt.close()
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for ax, model in zip(axes, ('Random Forest', 'graph_lr')):
        for v in colours:
            s = warn[(warn.variant == v) & (warn.model == model) & (warn.partition == parts[1])].sort_values('budget')
            ax.plot(s.clean_run_false_alarm, s.detection_rate, 'o-', color=colours[v], label=v)
        ax.plot([0, .45], [0, .45], ':', color='grey'); ax.set_xlabel(f'realized clean-run false alarms ({parts[1]}, unseen relay)')
        ax.set_ylabel('compromises warned within 5 actions'); ax.set_title(f'{model} k=5, budgets 5/10/20/40%', fontsize=9)
        ax.legend(fontsize=8)
    plt.tight_layout(); plt.savefig(EVIDENCE / f'{prefix}early_warning_relay.png', dpi=140); plt.close()


# ---------------------------------------------------------------- entry point

def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=['diagnose', 'benchmark', 'features', 'select', 'evaluate', 'confirm', 'all'])
    args = parser.parse_args()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    fe.LOG = EVIDENCE / f'{args.command}.log'
    log(f'=== {args.command} | {time.strftime("%Y-%m-%d %H:%M:%S")} | python {sys.version.split()[0]} | gpu {fe.gpu_status()}')
    started = time.perf_counter()
    for name in ('diagnose', 'benchmark', 'features', 'select', 'evaluate', 'confirm'):
        if args.command in (name, 'all') and not (args.command == 'all' and name in ('diagnose', 'benchmark')):
            globals()[name](args)
    log(f'=== done in {time.perf_counter() - started:.0f}s')


if __name__ == '__main__':
    main()
