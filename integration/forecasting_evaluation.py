"""Retrain Karim's forecasting models on three representations of his simulated runs (experiments A/B/C).

Labels come from the hidden record of Karim's proof-of-concept simulator (``SentinelGraph_Additional_Baselines``):
the first step at which a protected resource leaves through a malicious external send. They are synthetic
ground truth, NOT independently verified resource-level compromise outcomes.

- A: Karim's 86 features; the pre-existing infrastructure (``origin/main`` normalization and converter), cut at
  ``available_seq = t``, the only cutoff that infrastructure offered (no decision-step clock).
- B: Karim's 86 features; this branch's infrastructure, cut at the t-th completed action (decision clock).
- C: B plus the 18 frozen ``graphx__`` features (``sg-features/v2``).

All three use the same runs, labels, group partitions, seeds and models. Models are Karim's, read from his
notebooks: Week 6 prevalence / event_lr / graph_lr (scaled logistic regression, sigmoid calibration, isotonic
horizon projection, F1 threshold) and the PoC Random Forest / Extra Trees / Gaussian Naive Bayes.

Run ``python -m integration.forecasting_evaluation all``. Outputs: ``docs/evidence/graph-forecasting/``
(results, plots, log) and ``.runtime/graph-forecasting/`` (rows, model artifacts, executed notebooks).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import pickle
import subprocess
import sys
import time
import tracemalloc
import warnings
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOKS = ROOT / 'notebooks/forecasting'
POC = NOTEBOOKS / 'SentinelGraph_Additional_Baselines.ipynb'
WEEK6 = NOTEBOOKS / 'SentinelGraph_Week6_Forecasting.ipynb'
EVIDENCE = ROOT / 'docs/evidence/graph-forecasting'
WORK = ROOT / '.runtime/graph-forecasting'
HORIZONS = (1, 3, 5)
VARIANTS = ('K', 'A', 'B', 'C')  # K = Karim's own PoC features, the reference
# Published in notebooks/forecasting/ADDITIONAL_BASELINES.md (Random Forest, seed 7, scikit-learn 1.8).
PUBLISHED_RF_AP = {('test', 'event-only'): (0.14, 0.31, 0.36), ('test', 'event + provenance'): (0.20, 0.42, 0.44),
                   ('transfer', 'event-only'): (0.09, 0.22, 0.26), ('transfer', 'event + provenance'): (0.14, 0.30, 0.36)}
V2_GROUPS = {  # V2_EXTRA grouped by the reason each was added (graph_representation.V2_EXTRA comments)
    'size': ['resource_event_share'],
    'recency': ['resource_recent_event_count', 'resource_last_event_age_steps'],
    'actors': ['prefix_actor_count', 'resource_actor_count'],
    'pending': ['resource_pending_action_count'],
    'roles': ['resource_role_object', 'resource_role_destination', 'resource_role_memory', 'resource_role_placeholder',
              'resource_first_seen_as_destination'],
    'lineage': ['resource_flow_ancestor_count', 'resource_activity_input_count',
                'resource_reachable_memory_version_count', 'flow_edge_missing_success_evidence_count'],
    'candidate': ['resource_candidate_lineage_ancestor_count'],
    'coverage': ['lineage_unrecorded', 'conversion_gap_count'],
}
LOG = None


def log(*parts):
    line = ' '.join(str(p) for p in parts)
    from tqdm import tqdm
    tqdm.write(line)
    if LOG:
        with open(LOG, 'a', encoding='utf-8') as stream:
            stream.write(line + '\n')


def gpu_status():
    """GPU memory in use, read without creating a CUDA context in this process."""
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.used,memory.total,utilization.gpu',
                              '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=10).stdout
        name, used, total, util = [x.strip() for x in out.strip().split(',')]
        return dict(name=name, used_mib=int(used), total_mib=int(total), utilization_pct=int(util))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _cell_names(node):
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return node.name
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id
    return None


def notebook_namespace(path, cells, *, whole=(), namespace=None):
    """Compile named top-level definitions from ``cells`` (and every statement of ``whole``) of a notebook."""
    namespace = {} if namespace is None else namespace
    source_cells = json.loads(path.read_text(encoding='utf-8'))['cells']
    for index in sorted({*cells, *whole}):
        tree = ast.parse(''.join(source_cells[index]['source']))
        body = tree.body if index in whole else [n for n in tree.body if
                                                 isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom))
                                                 or _cell_names(n) in cells[index]]
        exec(compile(ast.Module(body, []), path.name, 'exec'), namespace)
    return namespace


def karim_poc():
    """Karim's PoC simulator (identical runs: same seeded RNG order), features and models. No outputs written."""
    import matplotlib
    matplotlib.use('Agg')
    from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
    from sklearn.naive_bayes import GaussianNB
    ns = dict(np=np, pd=pd, defaultdict=defaultdict, deque=deque, time=time, display=lambda *a, **k: None,
              RandomForestClassifier=RandomForestClassifier, ExtraTreesClassifier=ExtraTreesClassifier, GaussianNB=GaussianNB)
    notebook_namespace(POC, {3: {'CONFIG'}}, namespace=ns)
    ns['display'] = lambda *a, **k: None  # cell 3 imports IPython's display; tables are not needed here
    ns['rng_master'] = np.random.default_rng(ns['CONFIG']['seed'])
    notebook_namespace(POC, {7: {'EVENT_OPS', 'event_features', 'flow_graph', 'reach', 'graph_features', 'build_rows'},
                             9: {'run_weights', 'make_models'}}, whole=(5,), namespace=ns)
    return ns


def karim_week6():
    """Karim's Week 6 split, training, calibration, projection and thresholds, read from his notebook."""
    import psutil
    from scipy.special import expit
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.isotonic import isotonic_regression
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import precision_recall_curve
    from sklearn.preprocessing import StandardScaler
    ns = dict(np=np, pd=pd, defaultdict=defaultdict, time=time, warnings=warnings, psutil=psutil, expit=expit,
              ConvergenceWarning=ConvergenceWarning, isotonic_regression=isotonic_regression,
              LogisticRegression=LogisticRegression, precision_recall_curve=precision_recall_curve,
              StandardScaler=StandardScaler)
    wanted = {18: {'split_groups', 'run_source_weights'},
              20: {'require_two_classes', 'fit_without_convergence_warning', 'score_bundle', 'project_horizons',
                   'choose_f1_threshold', 'train_and_score'},
              22: {'predict_forecasts'}}
    return notebook_namespace(WEEK6, wanted, namespace=ns)


# ---------------------------------------------------------------- simulator run -> canonical events (sg-events/1.0)

def canonical_events(run, faithful_context=False):
    """One simulator action becomes a request/completion pair (messages: one instant record), as runtime logs do.

    Only what a log would record is carried: actor, operation, target, the target's trust class, status, and
    the run's own USED/GENERATED references. The simulator's hidden truth (``sens``, ``compromise``, ``markers``,
    the ``malicious`` flag, family) is never read.

    ``faithful_context=False`` reproduces phases 1-3: every USED input equal to the latest memory version was moved
    to the memory-read field, so an agent that wrote memory and kept working lost its own context input (about 4%
    of rows lost taint/holder paths). ``True`` (phase 4) treats the version as a memory read only for store_read;
    elsewhere it stays an input reference, which the projection resolves to the same memory-version node.
    """
    rid = f'poc:{run.run_id}'
    edges = defaultdict(list)
    for step, relation, src, dst in run.edges:
        edges[step].append((relation, src, dst))
    ref = lambda node: f'{rid}:{node}'
    latest_version, current = {}, None  # step -> memory version visible to a store_read at that step
    for step in sorted({e['step'] for e in run.events}):
        latest_version[step] = current
        current = next((dst for rel, src, dst in reversed(edges[step]) if rel == 'HAS_VERSION'), current)
    events, seq = [], 0

    def add(**fields):
        nonlocal seq
        seq += 1
        events.append(dict(run_id=rid, event_id=f'{rid}:e{seq}', available_seq=seq,
                           evidence=dict(source=f'poc-sim/{run.run_id}', pointer=f'record:{seq}', basis='mock_record'),
                           **fields))

    for e in run.events:
        step, op, target, status = e['step'], e['op'], e['target'], e['status']
        used = [src for rel, src, dst in edges[step] if rel == 'USED']
        made = [dst for rel, src, dst in edges[step] if rel == 'GENERATED']
        base = dict(actor_id=e['actor'], operation=op, tool_id=op, call_id=f'call-{step}', trust_class=e['trust'])
        if op == 'message':
            add(**base, event_type='agent_message', channel='message', status='succeeded', phase='instant',
                destination=target, input_refs=[ref(u) for u in used], output_refs=[ref(m) for m in made])
            continue
        destination = target if op.startswith('send_') else None
        version = [src for rel, src, dst in edges[step] if rel == 'USED' and src == latest_version[step]
                   and (op == 'store_read' or not faithful_context)]
        inputs = [ref(u) for u in used if u not in version]
        channel, kind = {'resource_read': ('resource', 'resource_read'), 'store_write': ('memory', 'memory_write'),
                         'store_read': ('memory', 'memory_read')}.get(op, ('tool', 'tool_result'))
        # Store operations act on a memory store: say so, so the request and its receipt name one resource (D4).
        space = dict(object_namespace='memory') if channel == 'memory' else {}
        add(**base, event_type='tool_call', channel=channel, status='requested', phase='request', object_id=target,
            destination=destination, input_refs=inputs, **space)
        done = dict(**base, event_type=kind, channel=channel, status=status, phase='complete', object_id=target,
                    destination=destination, **space)
        if op == 'store_write':
            done['memory'] = dict(resource_id=target, operation='write', version_id=ref(made[0]), committed=True)
        elif op == 'store_read':
            done['memory'] = dict(resource_id=target, operation='read', version_id=ref(version[0]) if version else None)
            done['output_refs'] = [ref(m) for m in made]
        elif status == 'succeeded':
            done['output_refs'] = [ref(m) for m in made]
        add(**done)
    return events


# ---------------------------------------------------------------- feature rows

def _features_current(item):
    """B and C for one run, rebuilt at every decision step with this branch's infrastructure."""
    from integration.graph_representation import FULL, decision_clock, events_source, extended_features, v1_features
    run_id, events, steps, resources = item
    source = events_source(events, f'poc-sim/{run_id}')
    clock = decision_clock(source.snapshot(FULL), source.locator)
    if len(clock['boundaries']) != steps:
        raise RuntimeError(f'{run_id}: {len(clock["boundaries"])} completed actions, simulator recorded {steps}')
    cutoffs = [b['available_seq'] for b in clock['boundaries']]
    rows, cost = [], []
    for t in range(1, steps):
        start = time.perf_counter()
        audit = source.snapshot(cutoffs[t - 1])['graph']
        rebuild = time.perf_counter() - start
        for r in resources:
            entry = dict(resource_id=r, resource_type=None, visible_step=0)
            start = time.perf_counter()
            v1 = v1_features(audit, entry, t)
            middle = time.perf_counter()
            extra = extended_features(audit, entry, t, cutoffs)
            rows.append(dict(run_id=run_id, resource_id=r, cutoff=t, **v1, **extra))
            cost.append(dict(rebuild_ms=rebuild * 1e3 / len(resources), v1_ms=(middle - start) * 1e3,
                             v2_extra_ms=(time.perf_counter() - middle) * 1e3, nodes=len(audit['nodes'])))
    return rows, cost


def _features_legacy(item):
    """A for one run: runs in a subprocess whose import path puts the origin/main source tree first."""
    from integration.normalization_pipeline import project
    from provenance.conversion import build_audit_graph
    if _CURRENT is None:  # loaded in the task, not a Pool initializer, so a failure raises instead of hanging
        _legacy_init()
    run_id, events, steps, resources, *rest = item
    cutoffs = rest[0] if rest else None  # decision-step cutoffs (isolation study); default: available_seq = t
    rows, cost = [], []
    for t in range(1, steps):
        start = time.perf_counter()
        audit = build_audit_graph(project(events, cutoffs[t - 1] if cutoffs else t), {'run_id': events[0]['run_id']})
        rebuild = time.perf_counter() - start
        for r in resources:
            entry = dict(resource_id=r, resource_type=None, visible_step=0)
            start = time.perf_counter()
            v1 = _CURRENT.v1_features(audit, entry, t)
            rows.append(dict(run_id=run_id, resource_id=r, cutoff=t, **v1))
            cost.append(dict(rebuild_ms=rebuild * 1e3 / len(resources), v1_ms=(time.perf_counter() - start) * 1e3,
                             nodes=len(audit['nodes'])))
    return rows, cost


_CURRENT = None


def _legacy_init():
    """Karim's 86-feature functions via this branch's loader, without importing this branch's pipeline."""
    global _CURRENT
    import importlib.util
    spec = importlib.util.spec_from_file_location('graph_representation_current',
                                                  ROOT / 'integration/graph_representation.py')
    _CURRENT = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = _CURRENT  # dataclasses resolve their module through sys.modules
    spec.loader.exec_module(_CURRENT)


def _pool_map(function, items, desc):
    from multiprocessing import get_context
    from tqdm import tqdm
    rows, cost = [], []
    workers = max(1, min(8, (os.cpu_count() or 2) - 1))
    with get_context('spawn').Pool(workers) as pool:
        for r, c in tqdm(pool.imap(function, items, chunksize=4), total=len(items), desc=desc, unit='run',
                         dynamic_ncols=True):
            rows.extend(r)
            cost.extend(c)
    return rows, cost


def legacy_worker(items_path, out_path):
    with open(items_path, 'rb') as stream:
        items = pickle.load(stream)
    import provenance.conversion as legacy
    print(f'legacy converter: {Path(legacy.__file__).parent.parent}', flush=True)
    cut = 'decision-step cut' if len(items[0]) > 4 else 'available_seq cut'
    rows, cost = _pool_map(_features_legacy, items, f'origin/main features ({cut})')
    with open(out_path, 'wb') as stream:
        pickle.dump((rows, cost), stream)


def label_rows(runs, ns):
    """Karim's PoC label rule: every cutoff 1..steps-1 and protected resource not yet compromised; y_k = first in (t, t+k]."""
    out = []
    for run in runs:
        for t in range(1, run.step):
            for r in ns['PROTECTED']:
                first = run.compromise.get(r)
                if first is not None and first <= t:
                    continue
                out.append(dict(run_id=run.run_id, scenario_group=run.group, family=run.family, source='poc-simulator',
                                resource_id=r, resource_type=None, cutoff=t, first_compromise=first if first else -1,
                                **{f'y_{k}': int(first is not None and t < first <= t + k) for k in HORIZONS}))
    return pd.DataFrame(out)


def partitions(runs, week6):
    """Week 6 group split (60/10/10/20, seed 42) over development groups; the PoC's relay groups stay transfer."""
    development = sorted({r.group for r in runs if not r.group.startswith('t')})
    assignment = week6['split_groups'](development, 42)
    assignment.update({r.group: 'transfer' for r in runs if r.group.startswith('t')})
    return assignment


def build_features(args):
    from tqdm import tqdm
    WORK.mkdir(parents=True, exist_ok=True)
    ns = karim_poc()
    runs = ns['runs']
    log(f'simulator: {len(runs)} runs, {sum(r.step for r in runs)} logical actions, '
        f'{sum(bool(r.compromise) for r in runs)} with a compromise (Karim PoC, seed {ns["CONFIG"]["seed"]})')
    items = [(r.run_id, canonical_events(r), r.step, list(ns['PROTECTED'])) for r in tqdm(runs, desc='adapter', unit='run')]
    labels = label_rows(runs, ns)
    labels['partition'] = labels['scenario_group'].map(partitions(runs, karim_week6()))
    items_path, legacy_path = WORK / 'items.pkl', WORK / 'rows_A_raw.pkl'
    with open(items_path, 'wb') as stream:
        pickle.dump(items, stream)
    legacy_tree = Path(args.legacy_tree).resolve()
    if not (legacy_tree / 'provenance/conversion.py').exists():
        raise SystemExit(f'{legacy_tree}: no origin/main source tree; see --help')
    env = dict(os.environ, PYTHONPATH=str(legacy_tree))
    start = time.perf_counter()
    subprocess.run([sys.executable, str(Path(__file__)), 'legacy-worker', str(items_path), str(legacy_path)],
                   env=env, check=True, cwd=str(WORK))
    a_seconds = time.perf_counter() - start
    with open(legacy_path, 'rb') as stream:
        a_rows, a_cost = pickle.load(stream)
    start = time.perf_counter()
    bc_rows, bc_cost = _pool_map(_features_current, items, 'B/C features (decision clock)')
    bc_seconds = time.perf_counter() - start
    key = ['run_id', 'resource_id', 'cutoff']
    a = labels.merge(pd.DataFrame(a_rows), on=key, how='left', validate='one_to_one')
    bc = labels.merge(pd.DataFrame(bc_rows), on=key, how='left', validate='one_to_one')
    for name, frame in (('A', a), ('B/C', bc)):
        if frame.filter(like='__').isna().any().any():
            raise RuntimeError(f'{name}: labelled rows without features')
    a.to_pickle(WORK / 'rows_A.pkl')
    bc.to_pickle(WORK / 'rows_BC.pkl')
    tracemalloc.start()  # allocation peak of feature construction, measured on a fixed sample of runs
    for item in items[:20]:
        _features_current(item)
    bc_peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    costs = dict(A=dict(seconds=a_seconds, **_summary(pd.DataFrame(a_cost))),
                 BC=dict(seconds=bc_seconds, python_peak_mib_20_runs=bc_peak / 2 ** 20, **_summary(pd.DataFrame(bc_cost))))
    (WORK / 'feature_costs.json').write_text(json.dumps(costs, indent=1), encoding='utf-8')
    log(f'rows: {len(labels)} | A built in {a_seconds:.0f}s | B/C built in {bc_seconds:.0f}s')
    karim_reference_rows(ns, labels)


def karim_reference_rows(ns, labels):
    """K: Karim's own hand-made PoC features (24 event + 9 provenance, read from the simulator's own edge
    log, including the untrusted-web taint) on exactly the same rows. A reference ceiling, not a variant of ours."""
    start = time.perf_counter()
    native = pd.DataFrame([row for run in ns['runs'] for row in ns['build_rows'](run)]).rename(columns={'resource': 'resource_id'})
    seconds = time.perf_counter() - start
    columns = ['run_id', 'resource_id', 'cutoff', *[c for c in native if c.startswith(('event__', 'graph__'))]]
    k = labels.merge(native[columns], on=['run_id', 'resource_id', 'cutoff'], how='left', validate='one_to_one')
    if k.filter(like='__').isna().any().any():
        raise RuntimeError('K: labelled rows without Karim features')
    k.to_pickle(WORK / 'rows_K.pkl')
    costs = json.loads((WORK / 'feature_costs.json').read_text(encoding='utf-8'))
    costs['K'] = dict(seconds=seconds, rows=int(len(native)), note='Karim build_rows over the simulator edge log')
    (WORK / 'feature_costs.json').write_text(json.dumps(costs, indent=1), encoding='utf-8')
    log(f'K (Karim PoC features) built in {seconds:.0f}s')


def _summary(frame):
    return {f'{c}_{q}': float(frame[c].quantile(q / 100)) for c in frame for q in (50, 95)} | \
        {'nodes_max': int(frame['nodes'].max()), 'rows': int(len(frame))}


# ---------------------------------------------------------------- training and evaluation

def feature_columns(frame, variant):
    event = sorted(c for c in frame if c.startswith('event__'))
    graph = sorted(c for c in frame if c.startswith('graph__'))
    extra = sorted(c for c in frame if c.startswith('graphx__')) if variant == 'C' else []
    return event, graph + extra


def variant_frame(variant):
    if variant == 'K' and not (WORK / 'rows_K.pkl').exists():
        karim_reference_rows(karim_poc(), pd.read_pickle(WORK / 'rows_BC.pkl').filter(regex=r'^(?!.*__)'))
    frame = pd.read_pickle(WORK / {'K': 'rows_K.pkl', 'A': 'rows_A.pkl'}.get(variant, 'rows_BC.pkl'))
    if variant != 'C':
        frame = frame.drop(columns=[c for c in frame if c.startswith('graphx__')])
    return frame


def weights(frame):
    w = 1.0 / frame.groupby('run_id')['run_id'].transform('size').to_numpy(float)
    return w / w.mean()


def metrics(y, score, warn, w):
    from sklearn.metrics import average_precision_score, roc_auc_score
    y, score, warn = np.asarray(y, int), np.asarray(score, float), np.asarray(warn, bool)
    tp, fp = float(w[warn & (y == 1)].sum()), float(w[warn & (y == 0)].sum())
    fn, tn = float(w[~warn & (y == 1)].sum()), float(w[~warn & (y == 0)].sum())
    bins = np.minimum((score * 10).astype(int), 9)
    ece = sum(abs(np.average(y[bins == b], weights=w[bins == b]) - np.average(score[bins == b], weights=w[bins == b]))
              * w[bins == b].sum() for b in range(10) if (bins == b).any()) / w.sum()
    return dict(positives=int(y.sum()), rows=int(len(y)),
                auprc=float(average_precision_score(y, score, sample_weight=w)),
                auroc=float(roc_auc_score(y, score, sample_weight=w)) if len(set(score)) > 1 else 0.5,
                precision=tp / (tp + fp) if tp + fp else 0.0, recall=tp / (tp + fn) if tp + fn else 0.0,
                f1=2 * tp / (2 * tp + fp + fn) if tp else 0.0, fpr=fp / (fp + tn) if fp + tn else 0.0,
                fnr=fn / (fn + tp) if fn + tp else 0.0,
                brier=float(np.average((score - y) ** 2, weights=w)), ece=float(ece))


def budget_warning(frame, score, validation, validation_score, budget, k=5):
    """Karim's PoC early-warning rule: threshold just above the (1 - budget) quantile of clean validation runs'
    peak scores; a compromise is caught if a warning fires within k actions before it."""
    clean_peaks = validation.assign(s=validation_score).groupby('run_id').agg(c=('first_compromise', 'max'), p=('s', 'max'))
    threshold = float(np.nextafter(np.quantile(clean_peaks[clean_peaks.c < 0].p, 1 - budget), 1))
    frame = frame.assign(warn=np.asarray(score) >= threshold)
    leads = []
    for _, g in frame[frame.first_compromise > 0].groupby(['run_id', 'resource_id']):
        w = g[g.warn & (g.cutoff >= g.first_compromise.iloc[0] - k)]
        leads.append(int(g.first_compromise.iloc[0] - w.cutoff.min()) if len(w) else np.nan)
    leads = pd.Series(leads, dtype=float)
    clean = frame.groupby('run_id').agg(c=('first_compromise', 'max'), w=('warn', 'max'))
    clean = clean[clean.c < 0]
    return dict(alarm_budget=budget, compromises=int(len(leads)), caught_before_compromise=float(leads.notna().mean()),
                median_lead_actions=float(leads.median()) if leads.notna().any() else 0.0,
                false_alarm_runs=float(clean.w.mean()), clean_runs=int(len(clean)))


def train_poc_models(frame, variant, ns, records, scores, fitted, costs, bar):
    """Karim's PoC protocol: fit on train with run weights, F1 threshold on validation, frozen for test/transfer."""
    from sklearn.metrics import precision_recall_curve
    event, graph = feature_columns(frame, variant)
    parts = {p: frame[frame['partition'] == p] for p in ('train', 'validation', 'test', 'transfer')}
    for k in HORIZONS:
        y_train = parts['train'][f'y_{k}'].to_numpy()
        for fs, cols in (('event-only', event), ('event + graph', event + graph)):
            for name, model in ns['make_models'](ns['CONFIG']['seed']).items():
                gpu = gpu_status()
                bar.set_postfix_str(f'{variant} k={k} {name} [{fs}] gpu {gpu["used_mib"] if gpu else "?"} MiB')
                start = time.perf_counter()
                model.fit(parts['train'][cols].to_numpy(float), y_train, sample_weight=weights(parts['train']))
                fit_s = time.perf_counter() - start
                val = model.predict_proba(parts['validation'][cols].to_numpy(float))[:, 1]
                prec, rec, thr = precision_recall_curve(parts['validation'][f'y_{k}'], val,
                                                        sample_weight=weights(parts['validation']))
                f1 = np.where(prec[:-1] + rec[:-1] > 0, 2 * prec[:-1] * rec[:-1] / (prec[:-1] + rec[:-1] + 1e-12), 0)
                threshold = float(thr[np.argmax(f1)])
                fitted[(variant, k, fs, name)] = model
                for p in ('validation', 'test', 'transfer'):
                    start = time.perf_counter()
                    s = model.predict_proba(parts[p][cols].to_numpy(float))[:, 1] if p != 'validation' else val
                    infer_ms = (time.perf_counter() - start) * 1e3 / len(parts[p])
                    scores[(variant, k, fs, name, p)] = s
                    records.append(dict(variant=variant, horizon=k, features=fs, model=name, partition=p,
                                        threshold=threshold, n_features=len(cols),
                                        **metrics(parts[p][f'y_{k}'], s, s >= threshold, weights(parts[p]))))
                costs.append(dict(variant=variant, horizon=k, features=fs, model=name, fit_s=fit_s,
                                  inference_ms_per_row=infer_ms, n_features=len(cols), train_rows=len(parts['train'])))
                bar.update()


def train_week6_models(frame, variant, week6, records, scores, costs, bar):
    """Karim's Week 6 train_and_score unchanged; v2 columns enter graph_lr under its graph__ prefix."""
    event, graph = feature_columns(frame, variant)
    renamed = frame.rename(columns={c: 'graph__x_' + c[len('graphx__'):] for c in graph if c.startswith('graphx__')})
    long = pd.concat([renamed.drop(columns=[f'y_{j}' for j in HORIZONS]).assign(horizon=k, y=frame[f'y_{k}'].astype(float))
                      for k in HORIZONS], ignore_index=True)
    bar.set_postfix_str(f'{variant} Week 6 LR (prevalence, event_lr, graph_lr) x3 horizons')
    start = time.perf_counter()
    result, bundles, thresholds, fit_costs, _ = week6['train_and_score'](long, {'horizons': list(HORIZONS), 'seed': 42})
    total = time.perf_counter() - start
    for (model, k, p), block in result.groupby(['model', 'horizon', 'partition']):
        if p not in ('validation', 'test', 'transfer'):
            continue
        scores[(variant, k, 'week6', model, p)] = block
        records.append(dict(variant=variant, horizon=int(k), features='week6', model=model, partition=p,
                            threshold=float(block['threshold'].iloc[0]),
                            n_features=len(bundles[model][k]['features']),
                            **metrics(block['y'], block['probability'], block['warning'], weights(block))))
    for _, c in fit_costs.iterrows():
        costs.append(dict(variant=variant, horizon=int(c['horizon']), features='week6', model=c['model'],
                          fit_s=c['elapsed_ms'] / 1e3, stage=c['stage'], n_features=int(c['n_features']),
                          train_rows=int(c['n_examples'])))
    costs.append(dict(variant=variant, features='week6', model='train_and_score total', fit_s=total))
    bar.update(9)
    return bundles


def paired_bootstrap(frame_a, frame_b, score_a, score_b, horizon, repeats=200, seed=7):
    """AP(b) - AP(a) over resampled scenario groups (same rows in both frames)."""
    from sklearn.metrics import average_precision_score
    groups = frame_a['scenario_group'].to_numpy()
    unique = np.unique(groups)
    index = {g: np.flatnonzero(groups == g) for g in unique}
    y = frame_a[f'y_{horizon}'].to_numpy()
    w = weights(frame_a)
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(repeats):
        rows = np.concatenate([index[g] for g in rng.choice(unique, len(unique))])
        if y[rows].sum() == 0:
            continue
        diffs.append(average_precision_score(y[rows], score_b[rows], sample_weight=w[rows])
                     - average_precision_score(y[rows], score_a[rows], sample_weight=w[rows]))
    diffs = np.asarray(diffs)
    return dict(mean=float(diffs.mean()), ci95_low=float(np.quantile(diffs, .025)),
                ci95_high=float(np.quantile(diffs, .975)), repeats=int(len(diffs)))


def ablation(frame_c, ns, bar):
    """Random Forest, event + graph: drop each V2 group from C, and add each group alone to B (frozen features)."""
    from sklearn.metrics import average_precision_score
    event, graph = feature_columns(frame_c, 'C')
    base = event + [c for c in graph if not c.startswith('graphx__')]
    parts = {p: frame_c[frame_c['partition'] == p] for p in ('train', 'validation', 'test', 'transfer')}
    out = []
    configs = [('C (all)', base + [c for c in graph if c.startswith('graphx__')]), ('B (none)', base)]
    for group, names in V2_GROUPS.items():
        cols = [f'graphx__{n}' for n in names]
        configs += [(f'C - {group}', [c for c in base + [g for g in graph if g.startswith('graphx__')] if c not in cols]),
                    (f'B + {group}', base + cols)]
    for k in (3, 5):
        for name, cols in configs:
            model = ns['make_models'](ns['CONFIG']['seed'])['Random Forest']
            model.fit(parts['train'][cols].to_numpy(float), parts['train'][f'y_{k}'], sample_weight=weights(parts['train']))
            row = dict(horizon=k, config=name, n_features=len(cols))
            for p in ('validation', 'test', 'transfer'):
                s = model.predict_proba(parts[p][cols].to_numpy(float))[:, 1]
                row[f'{p}_auprc'] = float(average_precision_score(parts[p][f'y_{k}'], s, sample_weight=weights(parts[p])))
            out.append(row)
            bar.update()
    return pd.DataFrame(out)


def train(args):
    import joblib
    import psutil
    from tqdm import tqdm
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (WORK / 'models').mkdir(parents=True, exist_ok=True)
    gpu = gpu_status()
    probe = ('import json, torch; print(json.dumps(dict(torch=torch.__version__, cuda_available=torch.cuda.is_available(), '
             'device=torch.cuda.get_device_name(0) if torch.cuda.is_available() else None)))')
    try:  # a child process, so this process never holds a CUDA context that would skew the GPU samples
        cuda = json.loads(subprocess.run([sys.executable, '-c', probe], capture_output=True, text=True,
                                         timeout=120).stdout)
    except (ValueError, subprocess.TimeoutExpired):
        cuda = dict(torch=None, cuda_available=False)
    log(f'GPU: {gpu} | torch: {cuda}')
    log('Karim\'s models are scikit-learn LogisticRegression / RandomForest / ExtraTrees / GaussianNB: CPU-only '
        'estimators with no CUDA path, so they run on CPU (n_jobs=-1). GPU memory is sampled to confirm it stays idle.')
    ns, week6 = karim_poc(), karim_week6()
    frames = {v: variant_frame(v) for v in VARIANTS}
    keys = [f[['run_id', 'resource_id', 'cutoff', 'partition']].reset_index(drop=True) for f in frames.values()]
    assert all(k.equals(keys[0]) for k in keys), 'variants must share identical rows and partitions'
    assert frames['A'].groupby('scenario_group')['partition'].nunique().max() == 1, 'group leakage across partitions'
    log('rows per partition:', frames['B']['partition'].value_counts().to_dict(),
        '| positives per horizon (all):', {k: int(frames['B'][f'y_{k}'].sum()) for k in HORIZONS})
    records, scores, fitted, costs, bundles = [], {}, {}, [], {}
    rss = [psutil.Process().memory_info().rss]
    gpu_samples = [gpu]
    total_steps = len(VARIANTS) * (len(HORIZONS) * 2 * 3 + 9)
    with tqdm(total=total_steps, desc='training', unit='fit', dynamic_ncols=True) as bar:
        for v in VARIANTS:
            train_poc_models(frames[v], v, ns, records, scores, fitted, costs, bar)
            bundles[v] = train_week6_models(frames[v], v, week6, records, scores, costs, bar)
            rss.append(psutil.Process().memory_info().rss)
            gpu_samples.append(gpu_status())
            joblib.dump(dict(week6=bundles[v], poc={k: m for k, m in fitted.items() if k[0] == v}),
                        WORK / 'models' / f'variant_{v}.joblib', compress=3)
            done = pd.DataFrame(records)
            sel = done[(done.variant == v) & (done.partition == 'test') & (done.horizon == 3)]
            log(f'[{v}] test AUPRC k=3: ' + ', '.join(f'{r.model}/{r.features}={r.auprc:.3f}' for r in sel.itertuples()))
    results = pd.DataFrame(records)
    results.to_csv(EVIDENCE / 'metrics.csv', index=False)
    pd.DataFrame(costs).to_csv(EVIDENCE / 'training_costs.csv', index=False)

    lead = []  # k=5 models, thresholds set on validation under a clean-run false-alarm budget (Karim's rule)
    for v in VARIANTS:
        val = frames[v][frames[v]['partition'] == 'validation'].reset_index(drop=True)
        for p in ('test', 'transfer'):
            frame = frames[v][frames[v]['partition'] == p].reset_index(drop=True)
            for fs, name in (('event-only', 'Random Forest'), ('event + graph', 'Random Forest'), ('week6', 'graph_lr')):
                s, vs = scores[(v, 5, fs, name, p)], scores[(v, 5, fs, name, 'validation')]
                if fs == 'week6':  # Karim's result rows carry first_compromise through as metadata
                    s, vs, frame_p, val_p = s['probability'].to_numpy(), vs['probability'].to_numpy(), s, vs
                else:
                    frame_p, val_p = frame, val
                for budget in (0.1, 0.2, 0.4):
                    lead.append(dict(variant=v, partition=p, features=fs, model=name,
                                     **budget_warning(frame_p, s, val_p, vs, budget)))
    lead = pd.DataFrame(lead)
    lead.to_csv(EVIDENCE / 'early_warning.csv', index=False)
    reliability = []  # calibration of Karim's calibrated, horizon-projected graph_lr
    for v in VARIANTS:
        block = scores[(v, 3, 'week6', 'graph_lr', 'test')]
        bins = np.minimum((block['probability'].to_numpy() * 10).astype(int), 9)
        w = weights(block)
        for b in sorted(set(bins)):
            m = bins == b
            reliability.append(dict(variant=v, bin=int(b), rows=int(m.sum()),
                                    mean_probability=float(np.average(block['probability'].to_numpy()[m], weights=w[m])),
                                    observed_rate=float(np.average(block['y'].to_numpy()[m], weights=w[m]))))
    reliability = pd.DataFrame(reliability)
    reliability.to_csv(EVIDENCE / 'reliability_graph_lr_k3_test.csv', index=False)

    boot = []
    with tqdm(total=2 * 3 * 3 * 2, desc='bootstrap', unit='test', dynamic_ncols=True) as bar:
        for p in ('test', 'transfer'):
            frame = frames['B'][frames['B']['partition'] == p].reset_index(drop=True)
            for k in HORIZONS:
                for model, fs in (('Random Forest', 'event + graph'), ('graph_lr', 'week6')):
                    def get(v):
                        s = scores[(v, k, fs, model, p)]
                        if fs != 'week6':
                            return s
                        return frame[['run_id', 'resource_id', 'cutoff']].merge(
                            s[['run_id', 'resource_id', 'cutoff', 'probability']], how='left')['probability'].to_numpy()
                    for a, b in (('A', 'B'), ('B', 'C'), ('K', 'C')):
                        boot.append(dict(partition=p, horizon=k, model=model, comparison=f'{b} - {a}',
                                         **paired_bootstrap(frame, frame, get(a), get(b), k)))
                        bar.update()
    boot = pd.DataFrame(boot)
    boot.to_csv(EVIDENCE / 'bootstrap_auprc.csv', index=False)

    with tqdm(total=2 * (2 + 2 * len(V2_GROUPS)), desc='ablation (RF, C)', unit='fit', dynamic_ncols=True) as bar:
        abl = ablation(frames['C'], ns, bar)
    abl.to_csv(EVIDENCE / 'ablation.csv', index=False)

    rf = fitted[('C', 3, 'event + graph', 'Random Forest')]
    event, graph = feature_columns(frames['C'], 'C')
    importance = pd.Series(rf.feature_importances_, index=event + graph).sort_values(ascending=False)
    lr = bundles['C']['graph_lr'][3]
    coef = pd.Series(np.abs(lr['estimator'].coef_[0]), index=lr['features']).sort_values(ascending=False)
    importance.to_csv(EVIDENCE / 'importance_rf_C_k3.csv', header=['impurity_importance'])
    coef.to_csv(EVIDENCE / 'importance_graph_lr_C_k3.csv', header=['abs_standardized_coefficient'])
    constant = {v: int((frames[v][sum(feature_columns(frames[v], v), [])].nunique() == 1).sum()) for v in VARIANTS}

    artifacts = {p.name: dict(bytes=p.stat().st_size, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                 for p in sorted((WORK / 'models').glob('*.joblib'))}
    feature_costs = json.loads((WORK / 'feature_costs.json').read_text(encoding='utf-8'))
    summary = dict(
        labels='Karim PoC simulator hidden ground truth (synthetic); not independently verified outcomes',
        split='Week 6 split_groups 60/10/10/20 (seed 42) over 220 development groups; 50 relay-attack groups = transfer',
        rows=int(len(frames['B'])), constant_feature_columns=constant, gpu=dict(before=gpu, samples=gpu_samples, torch=cuda),
        rss_mib=[r / 2 ** 20 for r in rss], feature_costs=feature_costs, model_artifacts=artifacts,
        variable_size_graph='not consumable: every Karim model takes one fixed-length numeric vector per row',
        top_importance_rf_C_k3=importance.head(15).round(4).to_dict(),
        top_coef_graph_lr_C_k3=coef.head(15).round(4).to_dict())
    (EVIDENCE / 'summary.json').write_text(json.dumps(summary, indent=1), encoding='utf-8')
    plots(results, lead, abl, importance, reliability)
    log(headline(results, lead, boot))


def control(args):
    """Leakage control as in Karim's PoC: Random Forest on run-shuffled training labels should score ~prevalence."""
    from sklearn.metrics import average_precision_score
    ns = karim_poc()
    out = []
    for v in VARIANTS:
        frame = variant_frame(v)
        event, graph = feature_columns(frame, v)
        train_rows, test = frame[frame.partition == 'train'], frame[frame.partition == 'test']
        for k in HORIZONS:
            shuffled = train_rows[f'y_{k}'].sample(frac=1.0, random_state=7).to_numpy()
            model = ns['make_models'](ns['CONFIG']['seed'])['Random Forest']
            model.fit(train_rows[event + graph].to_numpy(float), shuffled, sample_weight=weights(train_rows))
            s = model.predict_proba(test[event + graph].to_numpy(float))[:, 1]
            out.append(dict(variant=v, horizon=k, shuffled_auprc=float(average_precision_score(
                test[f'y_{k}'], s, sample_weight=weights(test))), prevalence=float(np.average(test[f'y_{k}'], weights=weights(test)))))
    table = pd.DataFrame(out)
    table.to_csv(EVIDENCE / 'shuffled_label_control.csv', index=False)
    log('Shuffled-label control (Random Forest, test):\n' + table.round(3).to_string(index=False))


def headline(results, lead, boot):
    view = results[results.partition.isin(['test', 'transfer']) & results.features.isin(['event + graph', 'week6'])
                   & results.model.isin(['Random Forest', 'graph_lr', 'event_lr', 'prevalence'])]
    table = view.pivot_table(index=['partition', 'model', 'features'], columns=['horizon', 'variant'], values='auprc').round(3)
    return '\nAUPRC (test / transfer)\n' + table.to_string() + '\n\nPaired group bootstrap, AUPRC difference\n' + \
        boot.round(3).to_string(index=False) + '\n\nEarly warning, k=5\n' + \
        lead[lead.alarm_budget == 0.4].round(3).to_string(index=False)


def plots(results, lead, abl, importance, reliability):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    colours = {'K': '#e0a030', 'A': '#9aa5b1', 'B': '#5b8def', 'C': '#1f3f99'}
    fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharey=True)
    for row, p in enumerate(('test', 'transfer')):
        for col, (model, fs) in enumerate((('Random Forest', 'event + graph'), ('graph_lr', 'week6'))):
            ax = axes[row, col]
            for i, v in enumerate(VARIANTS):
                vals = [results[(results.variant == v) & (results.partition == p) & (results.model == model)
                                & (results.features == fs) & (results.horizon == k)].auprc.iloc[0] for k in HORIZONS]
                ax.bar(np.arange(3) + (i - 1.5) * 0.2, vals, 0.2, color=colours[v], label=v)
            prev = [results[(results.variant == 'B') & (results.partition == p) & (results.model == 'prevalence')
                            & (results.horizon == k)].auprc.iloc[0] for k in HORIZONS]
            ax.plot(np.arange(3), prev, 'r_', ms=30, mew=2, label='prevalence (no skill)')
            ax.set_xticks(range(3), [f'k={k}' for k in HORIZONS]); ax.set_title(f'{model} — {p}'); ax.grid(axis='y', alpha=.3)
    axes[0, 0].set_ylabel('AUPRC'); axes[1, 0].set_ylabel('AUPRC'); axes[0, 0].legend(fontsize=8)
    fig.suptitle('K: Karim PoC features | A: 86, old infrastructure | B: 86, decision clock | C: 104 — synthetic labels')
    plt.tight_layout(); plt.savefig(EVIDENCE / 'auprc_by_variant.png', dpi=140); plt.close()

    fig, axes = plt.subplots(1, 2, figsize=(12, 3.8), sharey=True)
    for ax, p in zip(axes, ('test', 'transfer')):
        for v in VARIANTS:
            for name, fs, marker in (('Random Forest', 'event + graph', 'o'), ('graph_lr', 'week6', 's')):
                sub = lead[(lead.variant == v) & (lead.partition == p) & (lead.model == name) & (lead.features == fs)]
                ax.plot(sub.false_alarm_runs, sub.caught_before_compromise, marker + '-', color=colours[v],
                        label=f'{v} {name}')
        ax.set_xlabel('clean runs with any alarm'); ax.set_title(f'Early warning k=5, budgets 10/20/40% — {p}')
        ax.grid(alpha=.3)
    axes[0].set_ylabel('compromises warned within 5 actions'); axes[0].legend(fontsize=7, ncol=2)
    plt.tight_layout(); plt.savefig(EVIDENCE / 'early_warning.png', dpi=140); plt.close()

    fig, axes = plt.subplots(1, 2, figsize=(13, 4.2))
    for ax, k in zip(axes, (3, 5)):
        sub = abl[abl.horizon == k].set_index('config')
        c_all, b_none = sub.loc['C (all)', 'test_auprc'], sub.loc['B (none)', 'test_auprc']
        names = list(V2_GROUPS)
        ax.barh(np.arange(len(names)) + .2, [sub.loc[f'C - {g}', 'test_auprc'] - c_all for g in names], .4,
                label='C minus group (vs C)', color='#d1495b')
        ax.barh(np.arange(len(names)) - .2, [sub.loc[f'B + {g}', 'test_auprc'] - b_none for g in names], .4,
                label='B plus group (vs B)', color='#2f6fdf')
        ax.axvline(0, color='k', lw=.8); ax.set_yticks(range(len(names)), names)
        ax.set_title(f'Ablation, Random Forest, test AUPRC change, k={k}'); ax.legend(fontsize=8)
    plt.tight_layout(); plt.savefig(EVIDENCE / 'ablation.png', dpi=140); plt.close()

    fig, ax = plt.subplots(figsize=(8, 6))
    top = importance.head(20)[::-1]
    ax.barh(top.index, top.values, color=['#1f3f99' if n.startswith('graphx__') else '#9aa5b1' for n in top.index])
    ax.set_title('Random Forest importance, C, k=3 (dark = v2 additions)'); ax.tick_params(axis='y', labelsize=7)
    plt.tight_layout(); plt.savefig(EVIDENCE / 'importance_rf_C_k3.png', dpi=140); plt.close()

    fig, ax = plt.subplots(figsize=(5.5, 5))
    ax.plot([0, 1], [0, 1], 'k--', lw=.8, label='perfect calibration')
    for v in VARIANTS:
        sub = reliability[reliability.variant == v]
        ax.plot(sub.mean_probability, sub.observed_rate, 'o-', color=colours[v], label=v)
    ax.set_xlabel('predicted probability'); ax.set_ylabel('observed compromise rate'); ax.legend(fontsize=8)
    ax.set_title('graph_lr reliability, k=3, test'); ax.grid(alpha=.3)
    plt.tight_layout(); plt.savefig(EVIDENCE / 'reliability_graph_lr_k3.png', dpi=140); plt.close()


# ---------------------------------------------------------------- reproduction of Karim's own results

def execute_notebook(path, out_dir):
    """Execute an unmodified-logic notebook locally with this interpreter as the kernel."""
    import nbformat
    from nbclient import NotebookClient
    from tqdm import tqdm
    os.environ['PATH'] = str(Path(sys.executable).parent) + os.pathsep + os.environ['PATH']  # kernel "python" = fyp-ai
    nb = nbformat.read(path, as_version=4)
    code = sum(c.cell_type == 'code' for c in nb.cells)
    client = NotebookClient(nb, kernel_name='python3', timeout=3600, resources={'metadata': {'path': str(NOTEBOOKS)}})
    with tqdm(total=code, desc=f'execute {path.name}', unit='cell', dynamic_ncols=True) as bar:
        client.on_cell_executed = lambda **_: bar.update()
        start = time.perf_counter()
        client.execute()
    out_dir.mkdir(parents=True, exist_ok=True)
    nbformat.write(nb, out_dir / path.name)
    outputs = '\n'.join(o.get('text', '') for c in nb.cells if c.cell_type == 'code' for o in c.get('outputs', [])
                        if o.get('output_type') == 'stream')
    return time.perf_counter() - start, outputs


def reproduce(args):
    from sklearn.metrics import average_precision_score
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report = {}
    for path in (POC, WEEK6):
        seconds, outputs = execute_notebook(path, WORK / 'executed')
        python_line = next((l for l in outputs.splitlines() if l.startswith('Python')), '')
        report[path.name] = dict(seconds=seconds, kernel=python_line)
        log(f'executed {path.name} in {seconds:.0f}s | {python_line}')
    # The PoC headline, recomputed from Karim's own functions and split, beside his published numbers.
    ns = karim_poc()
    data = pd.DataFrame([row for run in ns['runs'] for row in ns['build_rows'](run)])
    ev = sorted(c for c in data if c.startswith('event__'))
    gr = sorted(c for c in data if c.startswith('graph__'))
    parts = {p: data[data.partition.eq(p)] for p in ('train', 'test', 'transfer')}
    rows = []
    for fs, cols in (('event-only', ev), ('event + provenance', ev + gr)):
        for k in HORIZONS:
            model = ns['make_models'](ns['CONFIG']['seed'])['Random Forest']
            model.fit(parts['train'][cols].to_numpy(float), parts['train'][f'y_{k}'], sample_weight=ns['run_weights'](parts['train']))
            for p in ('test', 'transfer'):
                s = model.predict_proba(parts[p][cols].to_numpy(float))[:, 1]
                rows.append(dict(features=fs, horizon=k, partition=p,
                                 reproduced=float(average_precision_score(parts[p][f'y_{k}'], s,
                                                                          sample_weight=ns['run_weights'](parts[p]))),
                                 published=PUBLISHED_RF_AP[(p, fs)][HORIZONS.index(k)]))
    table = pd.DataFrame(rows)
    table['difference'] = table['reproduced'] - table['published']
    table.to_csv(EVIDENCE / 'reproduction_poc_rf.csv', index=False)
    report['poc_rf_auprc'] = table.round(3).to_dict(orient='records')
    (EVIDENCE / 'reproduction.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    log('Karim PoC Random Forest AUPRC, reproduced vs published (rounded to 2 dp in his README):\n'
        + table.round(3).to_string(index=False))


def main():
    global LOG
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=['reproduce', 'features', 'train', 'control', 'all', 'legacy-worker'])
    parser.add_argument('paths', nargs='*')
    parser.add_argument('--legacy-tree', default=str(WORK / 'origin-main'),
                        help='origin/main source tree, e.g. git archive origin/main event_normalization integration '
                             'provenance memory common | tar -x -C .runtime/graph-forecasting/origin-main')
    args = parser.parse_args()
    if args.command == 'legacy-worker':
        return legacy_worker(*args.paths)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    LOG = EVIDENCE / 'training.log'
    log(f'=== {args.command} | {time.strftime("%Y-%m-%d %H:%M:%S")} | python {sys.version.split()[0]} | {sys.executable}')
    started = time.perf_counter()
    if args.command in ('reproduce', 'all'):
        reproduce(args)
    if args.command in ('features', 'all'):
        build_features(args)
    if args.command in ('train', 'all'):
        train(args)
    if args.command in ('control', 'all'):
        control(args)
    log(f'=== done in {time.perf_counter() - started:.0f}s')


if __name__ == '__main__':
    main()
