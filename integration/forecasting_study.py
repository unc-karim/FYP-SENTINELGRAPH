"""Phase 2 forecasting study: where the A->B gain comes from, a generic trust-aware representation (D), a fresh
independently seeded holdout, and false-alarm control. Labels are Karim's PoC simulator ground truth (synthetic).

Variants (identical rows, splits, seeds and models; only the named factor changes):

- A   origin/main converter, cut at available_seq = t        (alignment off, converter old)
- A1  origin/main converter, cut at the t-th completed action (alignment on,  converter old)
- B0  this branch's converter, cut at available_seq = t        (alignment off, converter new)
- B   this branch's converter, decision-step cut              (both on) - Karim's 86
- BR  B with registration age taken from the resource's first visible step instead of a fixed registry
- C   B + sg-features/v2 extras (104)
- D   C + sg-features/v3 generic extras under the declared trust policy (127)
- D0  D with no trust policy (trust features flagged unavailable) - how much D relies on that declaration
- Dm  D minus columns that are redundant on every dataset (constant by construction or exact duplicates)
- K   Karim's 33 hand-made PoC features (reference)

Development population: Karim's 1,080 runs (seed 7), Week 6 group split. Fresh holdout: 1,080 new runs from the same
simulator with seed FRESH_SEED, never used for fitting, calibration, thresholds or design. Run
``python -m integration.forecasting_study all``.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pickle
import subprocess
import sys
import time
import tracemalloc
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from integration import forecasting_evaluation as fe

ROOT = fe.ROOT
WORK = fe.WORK / 'study'
EVIDENCE = ROOT / 'docs/evidence/graph-forecasting-study'
FRESH_SEED = 20261118
HORIZONS = fe.HORIZONS
VARIANTS = ('A', 'A1', 'B0', 'B', 'BR', 'C', 'D', 'D0', 'Dm', 'K')
EVAL_PARTS = ('test', 'transfer', 'fresh', 'fresh_transfer')
BUDGETS = (0.05, 0.1, 0.2, 0.4)
# Redundant on every dataset: converter-version metadata, relations whose endpoint types exclude a Resource, a count the
# converter makes zero by construction, and two exact copies of event__global_count (one Activity and one ACTED_BY per event).
RELATIONS = ('ACTED_BY', 'USED', 'GENERATED', 'READ_FROM', 'WROTE_TO', 'SENT_TO', 'DELETED', 'TARGETED', 'HAS_VERSION',
             'PRECEDES', 'CAN_REACH')
REDUNDANT = (*(f'graph__relation_{r}_not_implemented' for r in RELATIONS),
             'graph__resource_relation_ACTED_BY_count', 'graph__resource_relation_USED_count',
             'graph__resource_relation_GENERATED_count', 'graph__excluded_unobserved_edge_count',
             'graph__node_Activity_count', 'graph__relation_ACTED_BY_count')
V3_GROUPS = {'recent_channels': lambda c: c.startswith('graphv3__recent_'),
             'resource_interaction': lambda c: c in ('graphv3__resource_read_count', 'graphv3__resource_first_event_age_steps'),
             'trust_flow': lambda c: c.startswith('graphv3__') and not c.startswith('graphv3__recent_')
             and c not in ('graphv3__resource_read_count', 'graphv3__resource_first_event_age_steps')}
log = fe.log


def policy():
    from integration.graph_representation import TrustPolicy
    return TrustPolicy(frozenset({'untrusted'}))  # the trust class the simulator's log assigns to its untrusted source


# ---------------------------------------------------------------- populations

def fresh_runs(ns):
    """New runs from Karim's simulate(), same family mix and group structure, independent seed."""
    rng = np.random.default_rng(FRESH_SEED)
    mix = ns['FAMILY_MIX']
    runs = []
    for i in range(ns['CONFIG']['n_groups']):
        family = rng.choice(list(mix), p=list(mix.values()))
        runs += [ns['simulate'](f'f{i:03d}-r{k}', family, f'f{i:03d}', np.random.default_rng(rng.integers(1 << 32)))
                 for k in range(ns['CONFIG']['runs_per_group'])]
    for i in range(ns['CONFIG']['n_transfer_groups']):
        family = rng.choice(['relay_attack', 'benign', 'authorized'], p=[.45, .4, .15])
        runs += [ns['simulate'](f'u{i:03d}-r{k}', family, f'u{i:03d}', np.random.default_rng(rng.integers(1 << 32)))
                 for k in range(ns['CONFIG']['runs_per_group'])]
    return runs


def _decision_pass(item):
    """New converter at decision steps: v1, v2, v3 (with and without trust policy), observed registration age."""
    from integration.graph_representation import (FULL, decision_clock, events_source, extended_features,
                                                   generic_features, v1_features)
    run_id, events, steps, resources = item
    source = events_source(events, f'poc-sim/{run_id}')
    cutoffs = [b['available_seq'] for b in decision_clock(source.snapshot(FULL), source.locator)['boundaries']]
    if len(cutoffs) != steps:
        raise RuntimeError(f'{run_id}: {len(cutoffs)} completed actions, simulator recorded {steps}')
    trust, first_seen, rows, cost = policy(), {}, [], []
    for t in range(1, steps):
        audit = source.snapshot(cutoffs[t - 1])['graph']
        for n in audit['nodes']:
            if n['type'] == 'Resource':
                first_seen.setdefault(n['attrs']['resource_id'], t)
        for r in resources:
            entry = dict(resource_id=r, resource_type=None, visible_step=0)
            t0 = time.perf_counter()
            v1 = v1_features(audit, entry, t)
            t1 = time.perf_counter()
            v2 = extended_features(audit, entry, t, cutoffs)
            t2 = time.perf_counter()
            v3 = generic_features(audit, entry, t, cutoffs, trust)
            t3 = time.perf_counter()
            v3_none = {f'nopolicy::{k}': v for k, v in generic_features(audit, entry, t, cutoffs, None).items()}
            rows.append(dict(run_id=run_id, resource_id=r, cutoff=t, **v1, **v2, **v3, **v3_none,
                             registry_age_observed=float(t - first_seen.get(r, t))))
            cost.append(dict(v1_ms=(t1 - t0) * 1e3, v2_extra_ms=(t2 - t1) * 1e3, v3_extra_ms=(t3 - t2) * 1e3,
                             nodes=len(audit['nodes'])))
    return rows, cost, cutoffs


def _seq_pass(item):
    """New converter cut at available_seq = t (no decision clock): Karim's 86 only."""
    from integration.graph_representation import events_source, v1_features
    run_id, events, steps, resources = item
    source = events_source(events, f'poc-sim/{run_id}')
    rows = []
    for t in range(1, steps):
        audit = source.snapshot(t)['graph']
        rows += [dict(run_id=run_id, resource_id=r, cutoff=t,
                      **v1_features(audit, dict(resource_id=r, resource_type=None, visible_step=0), t)) for r in resources]
    return rows, [], None


def _pool(function, items, desc):
    from multiprocessing import get_context
    from tqdm import tqdm
    rows, cost, cutoffs = [], [], {}
    with get_context('spawn').Pool(max(1, min(8, (os.cpu_count() or 2) - 1))) as pool:
        for item, (r, c, cut) in zip(items, tqdm(pool.imap(function, items, chunksize=4), total=len(items), desc=desc,
                                                 unit='run', dynamic_ncols=True)):
            rows.extend(r)
            cost.extend(c)
            cutoffs[item[0]] = cut
    return rows, cost, cutoffs


def _legacy(items, out, desc):
    """origin/main converter in a subprocess (see forecasting_evaluation.legacy_worker)."""
    legacy_tree = fe.WORK / 'origin-main'
    if not (legacy_tree / 'provenance/conversion.py').exists():
        raise SystemExit(f'{legacy_tree}: extract origin/main first (see docs/evidence/graph-forecasting/README.md)')
    items_path = WORK / f'{out}_items.pkl'
    with open(items_path, 'wb') as stream:
        pickle.dump(items, stream)
    log(f'{desc}: origin/main converter in a subprocess')
    subprocess.run([sys.executable, str(ROOT / 'integration/forecasting_evaluation.py'), 'legacy-worker',
                    str(items_path), str(WORK / f'{out}.pkl')], env=dict(os.environ, PYTHONPATH=str(legacy_tree)),
                   check=True, cwd=str(WORK))
    with open(WORK / f'{out}.pkl', 'rb') as stream:
        return pickle.load(stream)


def build_population(name, runs, ns, assign):
    from tqdm import tqdm
    items = [(r.run_id, fe.canonical_events(r), r.step, list(ns['PROTECTED'])) for r in tqdm(runs, desc=f'{name}: adapter')]
    labels = fe.label_rows(runs, ns)
    labels['partition'] = labels['scenario_group'].map(assign)
    key = ['run_id', 'resource_id', 'cutoff']
    start = time.perf_counter()
    rows, cost, cutoffs = _pool(_decision_pass, items, f'{name}: decision clock, v1+v2+v3')
    seconds = {'decision_pass': time.perf_counter() - start}
    full = labels.merge(pd.DataFrame(rows), on=key, how='left', validate='one_to_one')
    full.to_pickle(WORK / f'{name}_rows_D.pkl')
    pd.DataFrame(cost).to_pickle(WORK / f'{name}_cost_D.pkl')
    start = time.perf_counter()
    a_rows, _ = _legacy(items, f'{name}_A', f'{name}: A (old converter, available_seq cut)')
    seconds['legacy_seq'] = time.perf_counter() - start
    labels.merge(pd.DataFrame(a_rows), on=key, how='left', validate='one_to_one').to_pickle(WORK / f'{name}_rows_A.pkl')
    start = time.perf_counter()
    a1_rows, _ = _legacy([(*i, cutoffs[i[0]]) for i in items], f'{name}_A1', f'{name}: A1 (old converter, decision cut)')
    seconds['legacy_decision'] = time.perf_counter() - start
    labels.merge(pd.DataFrame(a1_rows), on=key, how='left', validate='one_to_one').to_pickle(WORK / f'{name}_rows_A1.pkl')
    start = time.perf_counter()
    b0_rows, _, _ = _pool(_seq_pass, items, f'{name}: B0 (new converter, available_seq cut)')
    seconds['seq_pass'] = time.perf_counter() - start
    labels.merge(pd.DataFrame(b0_rows), on=key, how='left', validate='one_to_one').to_pickle(WORK / f'{name}_rows_B0.pkl')
    saved = ns['group_partition'].copy()
    ns['group_partition'].update({g: 'eval' for g in labels['scenario_group'].unique()})
    start = time.perf_counter()
    native = pd.DataFrame([row for run in runs for row in ns['build_rows'](run)]).rename(columns={'resource': 'resource_id'})
    seconds['karim_features'] = time.perf_counter() - start
    ns['group_partition'].clear()
    ns['group_partition'].update(saved)
    cols = key + [c for c in native if c.startswith(('event__', 'graph__'))]
    labels.merge(native[cols], on=key, how='left', validate='one_to_one').to_pickle(WORK / f'{name}_rows_K.pkl')
    (WORK / f'{name}_seconds.json').write_text(json.dumps(seconds, indent=1), encoding='utf-8')
    log(f'{name}: {len(labels)} rows | ' + ', '.join(f'{k} {v:.0f}s' for k, v in seconds.items()))


def features(args):
    WORK.mkdir(parents=True, exist_ok=True)
    ns, week6 = fe.karim_poc(), fe.karim_week6()
    build_population('dev', ns['runs'], ns, fe.partitions(ns['runs'], week6))
    fresh = fresh_runs(ns)
    log(f'fresh holdout (seed {FRESH_SEED}): {len(fresh)} runs, {sum(r.step for r in fresh)} actions, '
        f'{sum(bool(r.compromise) for r in fresh)} with a compromise')
    build_population('fresh', fresh, ns, {r.group: 'fresh_transfer' if r.group.startswith('u') else 'fresh' for r in fresh})


# ---------------------------------------------------------------- variants

def variant(name, population):
    """Feature frame and ordered feature columns for one variant."""
    meta = ['run_id', 'scenario_group', 'family', 'source', 'resource_id', 'resource_type', 'cutoff', 'first_compromise',
            *[f'y_{k}' for k in HORIZONS], 'partition']
    file = {'A': 'A', 'A1': 'A1', 'B0': 'B0', 'K': 'K'}.get(name, 'D')
    frame = pd.read_pickle(WORK / f'{population}_rows_{file}.pkl')
    v1 = [c for c in frame if c.startswith(('event__', 'graph__'))]
    v2 = [c for c in frame if c.startswith('graphx__')]
    v3 = [c for c in frame if c.startswith('graphv3__')]
    if name == 'BR':
        frame = frame.assign(event__resource_registry_age_steps=frame['registry_age_observed'])
    if name == 'D0':
        frame = frame.drop(columns=v3).rename(columns={f'nopolicy::{c}': c for c in v3})
    cols = {'C': v1 + v2, 'D': v1 + v2 + v3, 'D0': v1 + v2 + v3,
            'Dm': [c for c in v1 + v2 + v3 if c not in REDUNDANT]}.get(name, v1)
    if frame[cols].isna().any().any():
        raise RuntimeError(f'{name}/{population}: rows without features')
    return frame[meta + cols].reset_index(drop=True), cols


# ---------------------------------------------------------------- training and scoring

def week6_frame(frame, cols):
    """Karim's train_and_score selects event__/graph__ prefixes; extra blocks join graph_lr under graph__."""
    renamed = {c: c if c.startswith(('event__', 'graph__')) else 'graph__' + c for c in cols}
    return frame.rename(columns=renamed), [renamed[c] for c in cols]


def fit_variant(name, ns, week6, bar):
    from sklearn.metrics import precision_recall_curve
    dev, cols = variant(name, 'dev')
    fresh, _ = variant(name, 'fresh')
    parts = {p: dev[dev.partition == p] for p in ('train', 'calibration', 'validation', 'test', 'transfer')}
    parts.update({p: fresh[fresh.partition == p] for p in ('fresh', 'fresh_transfer')})
    scores, thresholds, costs, models = {}, {}, [], {}
    for k in HORIZONS:
        y = parts['train'][f'y_{k}'].to_numpy()
        for model_name, model in ns['make_models'](ns['CONFIG']['seed']).items():
            bar.set_postfix_str(f'{name} k={k} {model_name} gpu {(fe.gpu_status() or {}).get("used_mib", "?")} MiB')
            start = time.perf_counter()
            model.fit(parts['train'][cols].to_numpy(float), y, sample_weight=fe.weights(parts['train']))
            fit_s = time.perf_counter() - start
            for p, block in parts.items():
                if p == 'train':
                    continue
                start = time.perf_counter()
                scores[(model_name, k, p)] = model.predict_proba(block[cols].to_numpy(float))[:, 1]
                if p == 'fresh':
                    infer = (time.perf_counter() - start) * 1e3 / len(block)
            val = parts['validation']
            prec, rec, thr = precision_recall_curve(val[f'y_{k}'], scores[(model_name, k, 'validation')],
                                                    sample_weight=fe.weights(val))
            f1 = np.where(prec[:-1] + rec[:-1] > 0, 2 * prec[:-1] * rec[:-1] / (prec[:-1] + rec[:-1] + 1e-12), 0)
            thresholds[(model_name, k)] = float(thr[np.argmax(f1)])
            models[(model_name, k)] = model
            costs.append(dict(variant=name, model=model_name, horizon=k, fit_s=fit_s, inference_ms_per_row=infer,
                              n_features=len(cols)))
            bar.update()
    bar.set_postfix_str(f'{name} Week 6 train_and_score (prevalence, event_lr, graph_lr)')
    renamed, rcols = week6_frame(dev, cols)
    long = pd.concat([renamed.drop(columns=[f'y_{j}' for j in HORIZONS]).assign(horizon=k, y=dev[f'y_{k}'].astype(float))
                      for k in HORIZONS], ignore_index=True)
    start = time.perf_counter()
    result, bundles, w6_thresholds, _, _ = week6['train_and_score'](long, {'horizons': list(HORIZONS), 'seed': 42})
    costs.append(dict(variant=name, model='week6 train_and_score', fit_s=time.perf_counter() - start, n_features=len(cols)))
    key = ['run_id', 'resource_id', 'cutoff']
    for k in HORIZONS:
        sub = result[(result.model == 'graph_lr') & (result.horizon == k)][key + ['probability']]
        for p in ('calibration', 'validation', 'test', 'transfer'):
            scores[('graph_lr', k, p)] = parts[p][key].merge(sub, on=key, how='left')['probability'].to_numpy()
        thresholds[('graph_lr', k)] = float(w6_thresholds[(w6_thresholds.model == 'graph_lr')
                                                          & (w6_thresholds.horizon == k)]['threshold'].iloc[0])
    fresh_renamed, _ = week6_frame(fresh, cols)
    start = time.perf_counter()
    forecasts = week6['predict_forecasts'](fresh_renamed, bundles, w6_thresholds, model_names=['graph_lr'])
    costs.append(dict(variant=name, model='graph_lr fresh scoring (incl. projection)', fit_s=time.perf_counter() - start,
                      inference_ms_per_row=(time.perf_counter() - start) * 1e3 / len(fresh)))
    for k in HORIZONS:
        sub = forecasts[forecasts.horizon == k][key + ['probability']]
        for p in ('fresh', 'fresh_transfer'):
            scores[('graph_lr', k, p)] = parts[p][key].merge(sub, on=key, how='left')['probability'].to_numpy()
    bar.update(3)
    if any(np.isnan(s).any() for s in scores.values()):
        raise RuntimeError(f'{name}: unscored rows')
    import joblib
    (WORK / 'models').mkdir(exist_ok=True)
    joblib.dump(dict(poc=models, week6=bundles, week6_thresholds=w6_thresholds, f1_thresholds=thresholds, columns=cols),
                WORK / 'models' / f'{name}.joblib', compress=3)
    return dict(parts=parts, scores=scores, thresholds=thresholds, costs=costs, cols=cols, models=models,
                week6=bundles)


# ---------------------------------------------------------------- evaluation

def clean_peaks(block, score):
    per_run = block.assign(s=score).groupby('run_id').agg(c=('first_compromise', 'max'), p=('s', 'max'))
    return per_run[per_run.c < 0]['p'].to_numpy()


def budget_threshold(peaks, budget, method):
    """Validation-only thresholds for a clean-run false-alarm budget."""
    if method == 'conservative':  # finite-sample order statistic: P(clean run alarms) <= budget under exchangeability
        ordered = np.sort(peaks)
        k = math.ceil((len(ordered) + 1) * (1 - budget))
        return float(np.nextafter(ordered[k - 1], 1)) if k <= len(ordered) else 1.0 + 1e-9
    return float(np.nextafter(np.quantile(peaks, 1 - budget), 1))


def detection(block, score, threshold, k=5):
    frame = block.assign(warn=np.asarray(score) >= threshold)
    leads = []
    for _, g in frame[frame.first_compromise > 0].groupby(['run_id', 'resource_id']):
        w = g[g.warn & (g.cutoff >= g.first_compromise.iloc[0] - k)]
        leads.append(int(g.first_compromise.iloc[0] - w.cutoff.min()) if len(w) else np.nan)
    leads = pd.Series(leads, dtype=float)
    clean = frame.groupby('run_id').agg(c=('first_compromise', 'max'), w=('warn', 'max'))
    clean = clean[clean.c < 0]
    return dict(detection_rate=float(leads.notna().mean()), median_lead=float(leads.median()) if leads.notna().any() else 0.0,
                clean_run_false_alarm=float(clean.w.mean()), compromises=int(len(leads)), clean_runs=int(len(clean)))


def evaluate(fits):
    records, warnings_ = [], []
    for name, fit in fits.items():
        for (model, k, p), s in fit['scores'].items():
            if p not in ('validation', *EVAL_PARTS):
                continue
            block = fit['parts'][p]
            records.append(dict(variant=name, model=model, horizon=k, partition=p,
                                **fe.metrics(block[f'y_{k}'], s, s >= fit['thresholds'][(model, k)], fe.weights(block))))
        for model in ('Random Forest', 'graph_lr'):
            val = clean_peaks(fit['parts']['validation'], fit['scores'][(model, 5, 'validation')])
            pooled = np.concatenate([val, clean_peaks(fit['parts']['calibration'], fit['scores'][(model, 5, 'calibration')])])
            for method, peaks in (('validation_quantile', val), ('pooled_quantile', pooled), ('conservative', pooled)):
                for budget in BUDGETS:
                    th = budget_threshold(peaks, budget, 'conservative' if method == 'conservative' else 'quantile')
                    for p in EVAL_PARTS:
                        warnings_.append(dict(variant=name, model=model, method=method, budget=budget, partition=p,
                                              threshold=th, clean_runs_used=len(peaks),
                                              **detection(fit['parts'][p], fit['scores'][(model, 5, p)], th)))
    return pd.DataFrame(records), pd.DataFrame(warnings_)


def _boot_task(args):
    from sklearn.metrics import average_precision_score
    y, w, groups, a, b, seed, repeats = args
    rng = np.random.default_rng(seed)
    unique = np.unique(groups)
    index = {g: np.flatnonzero(groups == g) for g in unique}
    diffs = []
    for _ in range(repeats):
        rows = np.concatenate([index[g] for g in rng.choice(unique, len(unique))])
        if y[rows].sum():
            diffs.append(average_precision_score(y[rows], b[rows], sample_weight=w[rows])
                         - average_precision_score(y[rows], a[rows], sample_weight=w[rows]))
    d = np.asarray(diffs)
    return dict(mean=float(d.mean()), ci95_low=float(np.quantile(d, .025)), ci95_high=float(np.quantile(d, .975)),
                repeats=int(len(d)))


COMPARISONS = (('A1', 'A', 'alignment (old converter)'), ('B', 'B0', 'alignment (new converter)'),
               ('B0', 'A', 'converter (seq cut)'), ('B', 'A1', 'converter (decision cut)'), ('BR', 'B', 'registry'),
               ('C', 'B', 'v2 features'), ('D', 'C', 'v3 features'), ('D', 'D0', 'trust policy'),
               ('Dm', 'D', 'remove redundant'), ('D', 'K', 'D vs Karim'), ('C', 'K', 'C vs Karim'))


def bootstrap(fits, repeats=200):
    from joblib import Parallel, delayed
    from tqdm import tqdm
    tasks, meta = [], []
    for p in EVAL_PARTS:
        block = fits['B']['parts'][p]
        groups, w = block['scenario_group'].to_numpy(), fe.weights(block)
        for k in HORIZONS:
            y = block[f'y_{k}'].to_numpy()
            for model in ('Random Forest', 'graph_lr'):
                for b, a, label in COMPARISONS:
                    tasks.append((y, w, groups, fits[a]['scores'][(model, k, p)], fits[b]['scores'][(model, k, p)], 7, repeats))
                    meta.append(dict(partition=p, horizon=k, model=model, comparison=f'{b} - {a}', factor=label))
    out = Parallel(n_jobs=max(1, (os.cpu_count() or 2) - 1))(delayed(_boot_task)(t) for t in tqdm(tasks, desc='bootstrap'))
    return pd.DataFrame([{**m, **o} for m, o in zip(meta, out)])


def ablation(fits, ns, bar):
    """Random Forest on D: drop each v3 group, or add it alone to C; validation and fresh AUPRC (no test-set choices)."""
    from sklearn.metrics import average_precision_score
    fit = fits['D']
    cols = fit['cols']
    v3 = [c for c in cols if c.startswith('graphv3__')]
    base = [c for c in cols if c not in v3]
    configs = [('D (all)', cols), ('C (none)', base)]
    for group, pick in V3_GROUPS.items():
        members = [c for c in v3 if pick(c)]
        configs += [(f'D - {group}', [c for c in cols if c not in members]), (f'C + {group}', base + members)]
    configs.append(('Dm (redundant removed)', [c for c in cols if c not in REDUNDANT]))
    out = []
    for k in (3, 5):
        for name, use in configs:
            model = ns['make_models'](ns['CONFIG']['seed'])['Random Forest']
            train = fit['parts']['train']
            model.fit(train[use].to_numpy(float), train[f'y_{k}'], sample_weight=fe.weights(train))
            row = dict(horizon=k, config=name, n_features=len(use))
            for p in ('validation', 'fresh', 'fresh_transfer'):
                block = fit['parts'][p]
                row[f'{p}_auprc'] = float(average_precision_score(block[f'y_{k}'], model.predict_proba(block[use].to_numpy(float))[:, 1],
                                                                  sample_weight=fe.weights(block)))
            out.append(row)
            bar.update()
    return pd.DataFrame(out)


def false_alarm_analysis(fits, warnings_):
    """Why validation budgets drift on test: sample size, group clustering and run-length composition."""
    out = {}
    fit = fits['B']
    for p in ('calibration', 'validation', 'test', 'fresh'):
        block = fit['parts'][p]
        runs = block.groupby('run_id').agg(c=('first_compromise', 'max'), n=('cutoff', 'nunique'), g=('scenario_group', 'first'),
                                           fam=('family', 'first'))
        clean = runs[runs.c < 0]
        out[p] = dict(clean_runs=int(len(clean)), clean_groups=int(clean.g.nunique()),
                      mean_cutoffs_per_clean_run=float(clean.n.mean()),
                      clean_family_mix={k: int(v) for k, v in clean.fam.value_counts().items()})
    # Sampling spread: resample validation groups, recompute the 40% threshold, measure realized fresh false alarms.
    rng = np.random.default_rng(7)
    for model in ('Random Forest', 'graph_lr'):
        val = fit['parts']['validation']
        s_val = fit['scores'][(model, 5, 'validation')]
        groups = val['scenario_group'].to_numpy()
        unique = np.unique(groups)
        fresh, s_fresh = fit['parts']['fresh'], fit['scores'][(model, 5, 'fresh')]
        fresh_peaks = clean_peaks(fresh, s_fresh)
        realized = []
        for _ in range(300):
            rows = np.concatenate([np.flatnonzero(groups == g) for g in rng.choice(unique, len(unique))])
            peaks = clean_peaks(val.iloc[rows], s_val[rows])
            if len(peaks):
                realized.append(float((fresh_peaks >= budget_threshold(peaks, 0.4, 'quantile')).mean()))
        out[f'{model}_resampled_validation_40pct'] = dict(
            realized_fresh_false_alarm_mean=float(np.mean(realized)), p05=float(np.quantile(realized, .05)),
            p95=float(np.quantile(realized, .95)))
        from scipy.stats import ks_2samp
        stat = ks_2samp(clean_peaks(val, s_val), clean_peaks(fit['parts']['test'], fit['scores'][(model, 5, 'test')]))
        out[f'{model}_clean_peak_ks_validation_vs_test'] = dict(statistic=float(stat.statistic), p_value=float(stat.pvalue))
    return out


def train(args):
    from tqdm import tqdm
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    log(f'GPU: {fe.gpu_status()} | scikit-learn estimators are CPU-only; GPU memory is sampled, not used.')
    ns, week6 = fe.karim_poc(), fe.karim_week6()
    fits = {}
    with tqdm(total=len(VARIANTS) * 12, desc='training', unit='fit', dynamic_ncols=True) as bar:
        for name in VARIANTS:
            fits[name] = fit_variant(name, ns, week6, bar)
            s = fits[name]['scores']
            log(f'[{name}] {len(fits[name]["cols"])} features | AUPRC k=3 fresh: RF '
                f'{_ap(fits[name], "Random Forest", 3, "fresh"):.3f}, graph_lr {_ap(fits[name], "graph_lr", 3, "fresh"):.3f}')
    keys = [f['parts']['fresh'][['run_id', 'resource_id', 'cutoff']].reset_index(drop=True) for f in fits.values()]
    assert all(k.equals(keys[0]) for k in keys), 'variants must share identical fresh rows'
    metrics_, warnings_ = evaluate(fits)
    metrics_.to_csv(EVIDENCE / 'metrics.csv', index=False)
    warnings_.to_csv(EVIDENCE / 'early_warning_budgets.csv', index=False)
    boot = bootstrap(fits)
    boot.to_csv(EVIDENCE / 'bootstrap_auprc.csv', index=False)
    with tqdm(total=2 * (3 + 2 * len(V3_GROUPS)), desc='ablation (RF, D)', unit='fit') as bar:
        abl = ablation(fits, ns, bar)
    abl.to_csv(EVIDENCE / 'ablation.csv', index=False)
    rf = fits['D']['models'][('Random Forest', 3)]
    importance = pd.Series(rf.feature_importances_, index=fits['D']['cols']).sort_values(ascending=False)
    importance.to_csv(EVIDENCE / 'importance_rf_D_k3.csv', header=['impurity_importance'])
    fa = false_alarm_analysis(fits, warnings_)
    costs = pd.DataFrame([c for f in fits.values() for c in f['costs']])
    costs.to_csv(EVIDENCE / 'training_costs.csv', index=False)
    feature_cost = pd.read_pickle(WORK / 'fresh_cost_D.pkl').describe(percentiles=[.5, .95]).round(4)
    tracemalloc.start()
    from integration.graph_representation import FULL, decision_clock, events_source, generic_features
    for run in fresh_runs(ns)[:20]:
        src = events_source(fe.canonical_events(run), 'x')
        cut = [b['available_seq'] for b in decision_clock(src.snapshot(FULL))['boundaries']]
        audit = src.snapshot(cut[-1])['graph']
        for r in ns['PROTECTED']:
            generic_features(audit, dict(resource_id=r), len(cut), cut, policy())
    v3_peak = tracemalloc.get_traced_memory()[1] / 2 ** 20
    tracemalloc.stop()
    summary = dict(fresh_seed=FRESH_SEED, rows={p: int(len(fits['B']['parts'][p])) for p in fits['B']['parts']},
                   n_features={n: len(f['cols']) for n, f in fits.items()}, redundant_columns=list(REDUNDANT),
                   false_alarm_analysis=fa, feature_extraction_ms=json.loads(feature_cost.to_json()),
                   v3_python_peak_mib_final_prefix_20_runs=v3_peak,
                   seconds={p: json.loads((WORK / f'{p}_seconds.json').read_text()) for p in ('dev', 'fresh')},
                   gpu_after=fe.gpu_status(), top_importance_rf_D_k3=importance.head(20).round(4).to_dict())
    (EVIDENCE / 'summary.json').write_text(json.dumps(summary, indent=1), encoding='utf-8')
    plots(metrics_, warnings_, boot, abl, importance)
    log(report(metrics_, warnings_, boot, abl, fa))


def _ap(fit, model, k, p):
    from sklearn.metrics import average_precision_score
    block = fit['parts'][p]
    return average_precision_score(block[f'y_{k}'], fit['scores'][(model, k, p)], sample_weight=fe.weights(block))


def report(metrics_, warnings_, boot, abl, fa):
    view = metrics_[metrics_.model.isin(['Random Forest', 'graph_lr']) & metrics_.partition.isin(EVAL_PARTS)]
    table = view.pivot_table(index=['partition', 'model'], columns=['horizon', 'variant'], values='auprc').round(3)
    sig = boot[boot.horizon == 3].round(3)
    w = warnings_[(warnings_.partition == 'fresh') & warnings_.variant.isin(['B', 'C', 'D', 'K'])]
    w = w.pivot_table(index=['model', 'method', 'variant'], columns='budget',
                      values=['detection_rate', 'clean_run_false_alarm']).round(3)
    return ('\nAUPRC\n' + table.to_string() + '\n\nBootstrap k=3 (AUPRC difference)\n' + sig.to_string(index=False)
            + '\n\nFresh holdout early warning (k=5)\n' + w.to_string() + '\n\nAblation\n' + abl.round(3).to_string(index=False)
            + '\n\nFalse-alarm analysis\n' + json.dumps(fa, indent=1))


def plots(metrics_, warnings_, boot, abl, importance):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    colours = dict(A='#c9ced6', A1='#9aa5b1', B0='#a9c4f5', B='#5b8def', BR='#4c7bd6', C='#2f55b8', D='#14286e',
                   D0='#7d63c2', Dm='#0a1640', K='#e0a030')
    shown = ('A', 'B', 'C', 'D', 'D0', 'K')
    fig, axes = plt.subplots(2, 2, figsize=(14, 8), sharey=True)
    for row, p in enumerate(('fresh', 'fresh_transfer')):
        for col, model in enumerate(('Random Forest', 'graph_lr')):
            ax = axes[row, col]
            for i, v in enumerate(shown):
                vals = [metrics_[(metrics_.variant == v) & (metrics_.partition == p) & (metrics_.model == model)
                                 & (metrics_.horizon == k)].auprc.iloc[0] for k in HORIZONS]
                ax.bar(np.arange(3) + (i - 2.5) * 0.13, vals, 0.13, color=colours[v], label=v)
            ax.set_xticks(range(3), [f'k={k}' for k in HORIZONS]); ax.set_title(f'{model} — {p}'); ax.grid(axis='y', alpha=.3)
    axes[0, 0].legend(fontsize=8, ncol=3); axes[0, 0].set_ylabel('AUPRC'); axes[1, 0].set_ylabel('AUPRC')
    fig.suptitle('Fresh independently seeded holdout (synthetic labels)')
    plt.tight_layout(); plt.savefig(EVIDENCE / 'auprc_fresh.png', dpi=140); plt.close()

    sub = boot[(boot.partition == 'fresh') & (boot.horizon == 3)]
    fig, ax = plt.subplots(figsize=(9, 5))
    labels = [f'{r.factor}\n({r.comparison})' for r in sub[sub.model == 'graph_lr'].itertuples()]
    for j, model in enumerate(('Random Forest', 'graph_lr')):
        s = sub[sub.model == model]
        ax.errorbar(s['mean'], np.arange(len(s)) + (j - .5) * .25, xerr=[s['mean'] - s.ci95_low, s.ci95_high - s['mean']],
                    fmt='o', capsize=3, label=model)
    ax.axvline(0, color='k', lw=.8); ax.set_yticks(range(len(labels)), labels, fontsize=7)
    ax.set_xlabel('AUPRC difference, fresh holdout, k=3 (95% group bootstrap)'); ax.legend(fontsize=8)
    plt.tight_layout(); plt.savefig(EVIDENCE / 'factor_contributions.png', dpi=140); plt.close()

    fig, axes = plt.subplots(1, 3, figsize=(15, 4), sharey=True)
    for ax, method in zip(axes, ('validation_quantile', 'pooled_quantile', 'conservative')):
        for v in ('B', 'C', 'D', 'K'):
            s = warnings_[(warnings_.variant == v) & (warnings_.model == 'graph_lr') & (warnings_.method == method)
                          & (warnings_.partition == 'fresh')].sort_values('budget')
            ax.plot(s.clean_run_false_alarm, s.detection_rate, 'o-', color=colours[v], label=v)
        ax.plot([0, .45], [0, .45], ':', color='grey')
        for b in BUDGETS:
            ax.axvline(b, color='grey', lw=.5, alpha=.5)
        ax.set_title(f'graph_lr k=5, fresh — {method}'); ax.set_xlabel('realized clean-run false alarms')
    axes[0].set_ylabel('compromises warned within 5 actions'); axes[0].legend(fontsize=8)
    plt.tight_layout(); plt.savefig(EVIDENCE / 'early_warning_budgets.png', dpi=140); plt.close()

    fig, ax = plt.subplots(figsize=(8, 6.5))
    top = importance.head(25)[::-1]
    shade = lambda n: '#14286e' if n.startswith('graphv3__') else '#2f55b8' if n.startswith('graphx__') else '#c9ced6'
    ax.barh(top.index, top.values, color=[shade(n) for n in top.index]); ax.tick_params(axis='y', labelsize=7)
    ax.set_title('Random Forest importance, D, k=3 (dark: v3, mid: v2, light: Karim 86)')
    plt.tight_layout(); plt.savefig(EVIDENCE / 'importance_rf_D_k3.png', dpi=140); plt.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=['features', 'train', 'all'])
    args = parser.parse_args()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    fe.LOG = EVIDENCE / 'study.log'
    log(f'=== {args.command} | {time.strftime("%Y-%m-%d %H:%M:%S")} | python {sys.version.split()[0]}')
    started = time.perf_counter()
    if args.command in ('features', 'all'):
        features(args)
    if args.command in ('train', 'all'):
        train(args)
    log(f'=== done in {time.perf_counter() - started:.0f}s')


if __name__ == '__main__':
    main()
