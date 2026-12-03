"""Week 10 on live Qwen (Karim): better models, alternative configurations, unseen families and adaptation, and the
full comparison against the team default and the two strongest baselines.

Data and protocol are Youssef's forecasting-recovery study, reused unchanged (``experiments/forecasting_recovery``,
``docs/validation/forecasting-recovery/PROTOCOL.md``): the same live Qwen3-8B cohorts (historical ``flv`` + ``pilot``,
``dev``, ``dev2``), rows, verifier labels, B1r columns, graph tensors (``train.assemble``) and partitions (live
lineages a/b train, c calibration, d validation; historical runs by whole family). Training is Karim's
``forecasting.rgcn_train.train`` (= ``rgcn.train`` with the week-10 options; 25 epochs, best epoch on validation AP at k = 3, Platt on calibration, horizon
projection) through ``dynamic_rgcn``; metrics are Youssef's (``evaluate.evaluate``: run-weighted AP with a
scenario-family bootstrap, anticipation of exact-onset compromises, false alarms; ``analysis.paired``).

**Every choice is made on the live validation partition.** The sealed test cohorts (``test``, ``testx``) were opened
once by Youssef on 2 Dec for his pre-registered selection; they are read only by ``final`` (the last stage), and those
results are reported as a post-hoc comparison on an already-opened test, never used to choose.

Stages (outputs under ``<sg>/karim/week10/`` only; nothing under ``<sg>/fr/`` is written):

    flow      flow marks for every live run, from its events, checked graph by graph against Youssef's cached tensors
    variants  the model variants below (5 seeds) on live data; the like-for-like reference is E6-b1r, the F10
              architecture retrained with this trainer; frozen F10, XGBoost and the rule are read from Youssef's scores
    grid      one change at a time around the variant the rule selects
    lofo      leave one development family out: how much worse is a family the model never saw?
    adapt     the unseen family (default the memory relay, which every system misses) with a few labelled runs:
              zero-shot, recalibrate, fine-tune, retrain
    final     the selected configuration and E6-b1r with 10 seeds each, then every system on live validation and on
              the (already opened) sealed test: AP with family intervals, paired differences, anticipation, lead time,
              false alarms per benign execution, by mechanism and held-out family

Baselines, both from the literature (``forecasting.literature_baselines``, on identical rows): an **LSTM
event-sequence forecaster** in the style of DeepLog (CCS 2017) and Tiresias (CCS 2018), trained under the F10
protocol, and the **prompt-injection detector** that AgentDojo (NeurIPS 2024) and Agent Security Bench (ICLR 2025)
evaluate, used zero-shot on tool outputs. The recovery study's XGBoost (117 static + 7 B1r) and registry rule stay in
every table as internal references, and frozen F10 is the team default.

    python -m forecasting.live_study flow --sg .runtime/sg --workers 4
    python -m forecasting.live_study variants --sg .runtime/sg --device cuda
    python -m forecasting.live_study final --sg .runtime/sg --device cuda
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from common.config.settings import ROOT
from forecasting import dynamic_rgcn as dr
from forecasting import generalization as g
from forecasting import rgcn
from forecasting.flow_labels import FLOW_ENCODING

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEV = ('flv', 'pilot', 'dev', 'dev2')
TEST = ('test', 'testx')
PART = {'live_train': 'train', 'live_cal': 'calibration', 'live_val': 'validation', 'test': 'test'}
HORIZONS = (1, 3, 5)
KEYS = ['run_id', 'decision_step', 'resource_id']
EPOCHS = 25                    # the recovery protocol (live runs are short; 25 as for F10)
SEEDS = (7, 8, 9, 10, 11)
SEEDS10 = tuple(range(7, 17))  # F10 has 10 members (seeds 7-16)
REFERENCE = 'E6-b1r'

# E6 = Leen's E6-L4-static (4 layers + 117 static); b1r = Youssef's 7 registry-aware binding columns in the readout.
LIVE_VARIANTS = {
    'E6': dict(layers=4, static=True),                                             # = arm E (live, no binding)
    'E6-b1r': dict(layers=4, static=True, context=('b1r',)),                         # = F10's architecture
    'flow-b1r': dict(layers=4, flow=True, context=('b1r',)),
    'flow-static-b1r': dict(layers=4, flow=True, static=True, context=('b1r',)),
    'flow-pool-static-b1r': dict(layers=4, flow=True, flow_pool=True, static=True, context=('b1r',)),
    'flow-pool-static': dict(layers=4, flow=True, flow_pool=True, static=True),
}
SIMPLER = list(LIVE_VARIANTS)  # tie-break order (fewer inputs first)

# Youssef's saved scores and operating points of the published systems (read only).
PUBLISHED = {
    'F10': dict(dev='fr/scores/dev_final/F10.parquet', ops='fr/bundles/recovery-F-10s.operating_points.json'),
    'XGB': dict(dev='fr/scores/dev_final/XGB.parquet', ops='fr/models/XGB/operating_points.json'),
    'rule': dict(dev='fr/scores/dev_screening/rule.parquet', ops='fr/bundles/rule.operating_points.json'),
    'B': dict(dev='fr/scores/dev_screening/B.parquet', ops='fr/bundles/frozen-B.operating_points.json'),
}
ROLE = {'F10': 'team default (frozen, live + B1r, 10 members)',
        'XGB': 'internal reference: XGBoost, 117 static + 7 B1r (recovery study)',
        'rule': 'internal reference: registry rule (recovery study)', 'B': 'previous default (frozen 1 Dec, scripted-trained B1)'}


def recovery():
    from experiments.forecasting_recovery import analysis as A, evaluate as EV, featurize as FZ, train as T
    return A, EV, FZ, T


def out_root(sg, smoke=False):
    return Path(sg) / 'karim' / ('week10-smoke' if smoke else 'week10')


def tag(epochs, device):
    return g.run_tag(epochs, device)


# --------------------------------------------------------------------------------------------------- data

def frame_of(data):
    """Youssef's assembled rows with Karim's partition names; rows of other roles (scripted) are dropped."""
    f = data['frame']
    keep = f.role.isin(PART).to_numpy()
    frame = f[keep].reset_index(drop=True).copy()
    frame['partition'] = frame.role.map(PART)
    frame['eligible'] = frame.eligible.fillna(False).astype(bool)
    frame['family'] = frame.family.fillna('unknown').astype(str)
    group = (frame['group'] if 'group' in frame else frame.run_id).astype(object)
    group = group.where(group.notna(), frame.run_id).astype(str)
    # historical group names ('main', 'v1') recur across families: a group is (cohort, family, group)
    frame['group_id'] = frame.cohort.astype(str) + ':' + frame.family + ':' + group
    return frame, dict(b1r=data['b1r'][keep])


def check_features(sg):
    """Stops early, with the cause, when Youssef's cached features were built under another feature code than this
    checkout's: ``featurize.load`` would otherwise refuse every run, one by one. The code hashes forecasting/rgcn.py
    (and five other files), which must stay byte-identical to the version the cache was built with."""
    _, _, FZ, _ = recovery()
    sample = next(iter(sorted((Path(sg) / 'fr/feat').glob('*.pkl'))), None)
    if sample is None:
        raise SystemExit(f'no cached features under {Path(sg) / "fr/feat"}')
    with sample.open('rb') as stream:
        built = pickle.load(stream)['code']
    if built != FZ.CODE:
        raise SystemExit(f'the cached features ({Path(sg) / "fr/feat"}) were built under feature code {built}, this '
                         f'checkout computes {FZ.CODE}. One of the hashed files differs from the version they were built '
                         'with (experiments/forecasting_recovery/featurize.code_version: forecasting/rgcn.py, '
                         'forecasting/exporter.py, integration/graph_representation.py, context_features/binding*.py, '
                         'event_normalization/__init__.py). Restore those files; never rebuild <sg>/fr/feat.')
    return built


def load(sg, with_test=False, flow=False, smoke=False):
    _, _, _, T = recovery()
    check_features(sg)
    started = time.perf_counter()
    data = T.assemble(Path(sg), DEV + (TEST if with_test else ()))
    frame, ctx = frame_of(data)
    cache = data['cache']
    # The featurizer's code hash covers forecasting/rgcn.py and featurize.load refuses any other hash, so these tensors
    # are rgcn.encode output of the current code; the trainer wants that stated on the cache.
    cache['encoding'] = rgcn.ENCODING
    if flow:
        attach_flow(cache, sg, frame.run_id.unique())
    print(f'live rows {len(frame):,} (eligible {int(frame.eligible.sum()):,}), runs {frame.run_id.nunique():,}, '
          f'partitions {frame.drop_duplicates("run_id").partition.value_counts().to_dict()} '
          f'[{time.perf_counter() - started:.0f}s]', flush=True)
    return frame, cache, ctx


# ---------------------------------------------------------------------------------------------- flow marks

def flow_code():
    _, _, FZ, _ = recovery()
    return f'{FLOW_ENCODING}+{rgcn.ENCODING}+{FZ.CODE}'


def _run_path(run_dir):
    run_dir = Path(run_dir)
    return str(((run_dir if run_dir.is_absolute() else ROOT / run_dir) / 'events.jsonl').resolve())


def events_index(sg, needed, roots=None):
    """run_id -> events.jsonl for every run in ``needed``: the recovery cohorts' ``sessions.json``, then any
    ``runs.json`` (``[{run_id, run_dir}]``, the featurizer's input) under ``<sg>``, then, only for runs still missing,
    a scan of ``roots`` (default ``<sg>`` and ``<repo>/.runtime``) for events.jsonl whose first record names the run.
    An indexed path that does not exist does not count."""
    sg = Path(sg)
    index = {}
    for cohort in DEV + TEST:
        path = sg / 'fr/data' / cohort / 'sessions.json'
        if path.exists():
            for s in json.loads(path.read_text(encoding='utf-8')):
                index[s['run_id']] = _run_path(s['run_dir'])
    for path in [*sg.glob('*/runs.json'), *sg.glob('*/*/runs.json'), *sg.glob('*/*/*/runs.json')]:
        try:
            runs = json.loads(path.read_text(encoding='utf-8'))
            for r in runs if isinstance(runs, list) else []:
                if isinstance(r, dict) and r.get('run_id') and r.get('run_dir'):
                    index.setdefault(r['run_id'], _run_path(r['run_dir']))
        except (OSError, ValueError):
            continue
    index = {r: p for r, p in index.items() if Path(p).exists()}
    if all(r in index for r in needed):
        return index
    seen, found = set(), {}
    for root in roots or [sg, ROOT / '.runtime']:
        root = Path(root).resolve()
        if root in seen or not root.exists():
            continue
        seen.add(root)
        for path in root.rglob('events.jsonl'):
            try:
                with path.open(encoding='utf-8') as stream:
                    first = json.loads(stream.readline())
            except (OSError, ValueError):
                continue
            rid = first.get('run_id') or first.get('episode_id')
            if rid and rid not in index:
                found.setdefault(rid, []).append(path.resolve())
    # several copies of one run (e.g. truncated prefix copies left by an audit): the longest log is the full run; a
    # wrong pick still cannot pass silently, since every graph is checked against the cached tensor
    index.update({rid: str(max(paths, key=lambda q: q.stat().st_size)) for rid, paths in found.items()})
    return index


def _same_graph(a, b):
    return (np.array_equal(np.asarray(a['x'], np.float32), np.asarray(b['x'], np.float32))
            and set(a['edges']) == set(b['edges'])
            and all(np.array_equal(np.asarray(a['edges'][r]).reshape(-1, 2), np.asarray(b['edges'][r]).reshape(-1, 2))
                    for r in a['edges'])
            and a['targets'] == b['targets'])


def _flow_task(item):
    """Flow marks of one run, from the same per-step audit snapshots the featurizer used; every encoded graph is
    compared with Youssef's cached tensor before a mark is kept (a mismatch would misalign marks and nodes)."""
    run_id, events, feat_dir, out_dir, code = item
    out = Path(out_dir) / f'{run_id}.pkl'
    if out.exists():
        try:
            with out.open('rb') as stream:
                if pickle.load(stream)['code'] == code:
                    return run_id, 'cached'
        except Exception:  # noqa: BLE001  (a torn write is recomputed)
            pass
    from experiments.forecasting_recovery.featurize import load as load_feat
    from forecasting.flow_labels import marks, sparse
    from integration.graph_representation import audit_graph_at, build_run, open_source
    try:
        rec = load_feat(run_id, Path(feat_dir))
        source = open_source(Path(events))
        if source.run_id != run_id:
            return run_id, f'error: {events} carries run id {source.run_id}'
        run = build_run(source)
        cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
        if len(cutoffs) != len(rec['graphs']):
            return run_id, f'error: {len(cutoffs)} decision steps, cached graphs {len(rec["graphs"])}'
        flows = []
        for step in range(1, len(cutoffs) + 1):
            audit = audit_graph_at(source, run, step)
            graph = rgcn.encode(audit, step, cutoffs[:step], rec['registry'])
            if not _same_graph(graph, rec['graphs'][step - 1]):
                return run_id, f'error: step {step} graph differs from the cached tensor'
            flows.append({e['resource_id']: sparse(marks(audit, step, cutoffs[:step], e, graph['targets'][e['resource_id']]))
                          for e in rec['registry']})
    except Exception as error:  # noqa: BLE001
        return run_id, f'error: {type(error).__name__}: {error}'
    tmp = out.with_suffix('.tmp')
    with tmp.open('wb') as stream:
        pickle.dump(dict(code=code, run_id=run_id, flow=flows), stream, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(out)
    return run_id, 'ok'


def build_flow(sg, workers=4, with_test=True, roots=None):
    """Flow marks for every labelled live run (development and sealed test, so the final model can score both)."""
    import multiprocessing as mp
    _, _, _, T = recovery()
    sg = Path(sg)
    check_features(sg)
    runs = sorted(pd.concat([T.label_rows(sg, c)[['run_id']] for c in DEV + (TEST if with_test else ())]).run_id.unique())
    index = events_index(sg, runs, roots)
    missing = [r for r in runs if r not in index]
    root = out_root(sg)
    root.mkdir(parents=True, exist_ok=True)
    (root / 'events_index.json').write_text(json.dumps({r: index.get(r) for r in runs}, indent=0), encoding='utf-8')
    if missing:
        (root / 'flow_missing_events.txt').write_text('\n'.join(missing), encoding='utf-8')
        raise SystemExit(f'{len(missing)} of {len(runs)} labelled live runs have no events.jsonl under the searched '
                         f'roots (listed in {root / "flow_missing_events.txt"}); pass --roots with their folder')
    flow_dir = sg / 'karim' / 'flow'
    flow_dir.mkdir(parents=True, exist_ok=True)
    code = flow_code()
    items = [(r, index[r], str(sg / 'fr/feat'), str(flow_dir), code) for r in runs]
    started = time.perf_counter()
    with mp.get_context('spawn').Pool(workers) as pool:
        results = pool.map(_flow_task, items, chunksize=4)
    status = pd.Series([s if not s.startswith('error') else 'error' for _, s in results]).value_counts().to_dict()
    errors = [(r, s) for r, s in results if s.startswith('error')]
    report = dict(code=code, runs=len(runs), status=status, seconds=time.perf_counter() - started, errors=errors[:50])
    (root / 'flow_report.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'errors'}), flush=True)
    if errors:
        raise SystemExit(f'{len(errors)} runs failed (first: {errors[0]}); see {root / "flow_report.json"}')
    return report


def attach_flow(cache, sg, run_ids):
    code, flow_dir = flow_code(), Path(sg) / 'karim' / 'flow'
    missing = []
    for rid in run_ids:
        path = flow_dir / f'{rid}.pkl'
        if not path.exists():
            missing.append(rid)
            continue
        with path.open('rb') as stream:
            rec = pickle.load(stream)
        if rec['code'] != code:
            raise SystemExit(f'{path}: flow marks from code {rec["code"]}, current {code}; re-run the flow stage')
        graphs = cache['graphs'][rid]
        if len(graphs) != len(rec['flow']):
            raise SystemExit(f'{rid}: {len(rec["flow"])} flow steps for {len(graphs)} graphs')
        for graph, marks in zip(graphs, rec['flow']):
            graph['flow'] = marks
    if missing:
        raise SystemExit(f'{len(missing)} runs have no flow marks (e.g. {missing[:3]}); run the flow stage first')


# ------------------------------------------------------------------------------------------ evaluation

def operating_points(frame, scores):
    """F1 and 1 / 5 / 10 % FPR thresholds on the live validation partition (Youssef's ``train.thresholds``)."""
    _, _, _, T = recovery()
    return T.thresholds(frame, scores, 'validation')


def published(sg, split, labels):
    """The published systems' scores and operating points on ``split`` ('dev' = live validation, 'test')."""
    A, _, _, _ = recovery()
    sg = Path(sg)
    scores, ops = {}, {}
    pre = None
    if split == 'test':
        pre = json.loads((ROOT / 'docs/validation/forecasting-recovery/PREREGISTRATION.json').read_text())['systems']
    for name, spec in PUBLISHED.items():
        path = sg / ('fr/scores/test' if split == 'test' else '') / (f'{name}.parquet' if split == 'test' else spec['dev'])
        ops_path = sg / (pre[name]['operating_points'] if pre and name in pre else spec['ops'])
        if not path.exists() or not ops_path.exists():
            print(f'{name}: no saved {split} scores ({path}) or operating points; not compared', flush=True)
            continue
        scores[name] = pd.read_parquet(path)
        ops[name] = A.load_ops(ops_path)
    return scores, ops


def with_literature(sg, frame, scores, ops, smoke, device):
    """Adds every finished literature baseline (``forecasting.literature_baselines``) to ``scores`` / ``ops``, with
    operating points from live validation like every other system; returns their names."""
    from forecasting import literature_baselines as LB
    found = LB.saved(sg, smoke, EPOCHS, device)
    for name, s in found.items():
        scores[name], ops[name] = s, operating_points(frame, s)
    if not found:
        print('literature baselines: none finished yet (run forecasting.literature_baselines)', flush=True)
    return list(found)


def role_of(arm):
    from forecasting import literature_baselines as LB
    return ROLE.get(arm) or LB.role_of(arm) or 'this study (Karim)'


def compare(labels, scores, ops, pairs, out, reps=1000):
    """Youssef's evaluation of every system on identical rows, written as CSV tables."""
    A, EV, _, _ = recovery()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = labels[KEYS].drop_duplicates()
    scores = {name: s.merge(rows, on=KEYS) for name, s in scores.items()}  # identical rows for every system
    per = {name: EV.evaluate(labels, s, ops[name], name, reps=reps) for name, s in scores.items()}
    tables = dict(metrics=pd.concat([r['summary'] for r in per.values()], ignore_index=True),
                  operating=pd.concat([r['operating'] for r in per.values()], ignore_index=True),
                  breakdown=pd.concat([r['breakdown'] for r in per.values()], ignore_index=True),
                  paired=A.paired(labels, scores, [p for p in pairs if p[0] in scores and p[1] in scores], reps))
    ant = [r['anticipation'] for r in per.values() if len(r['anticipation'])]
    tables['anticipation'] = pd.concat(ant, ignore_index=True) if ant else pd.DataFrame()
    tables['false_alarms'], tables['false_alarms_by_family'] = A.false_alarms(labels, scores, ops)
    tables['monotonicity'] = A.monotonicity(scores)
    for name, table in tables.items():
        table.to_csv(out / f'{name}.csv', index=False)
    show = tables['metrics'].pivot_table(index='arm', columns='k', values=['ap', 'ap_lo', 'ap_hi', 'auroc'])
    print(show.round(3).to_string(), flush=True)
    op = tables['operating']
    print(op[(op.op.isin(['f1', 'fpr5'])) & (op.k == 3)][['arm', 'op', 'recall', 'fpr', 'anticipated', 'exact_compromises',
                                                          'lead_median', 'runs_with_false_alarm']].round(3).to_string(index=False))
    if len(tables['paired']):
        print(tables['paired'][['k', 'a', 'b', 'ap_diff', 'ap_diff_lo', 'ap_diff_hi']].round(3).to_string(index=False))
    return tables


def ensemble_scores(out):
    scores, n = g.seed_mean(out)
    return scores, n


# ------------------------------------------------------------------------------------------------ stages

def needs_flow(names, configs=None):
    configs = configs or LIVE_VARIANTS
    return any(configs[n].get('flow') for n in names)


def variants(sg, names=tuple(LIVE_VARIANTS), seeds=SEEDS, device='cuda', smoke=False, allow_dirty=False, reps=1000):
    code = g.check_code(smoke, allow_dirty)
    epochs, seeds = (1, seeds[:1]) if smoke else (EPOCHS, seeds)
    frame, cache, ctx = load(sg, flow=needs_flow(names), smoke=smoke)
    root = out_root(sg, smoke) / 'variants'
    for name in names:
        g.train_seeds(frame, cache, 'live', name, LIVE_VARIANTS[name], root / name / tag(epochs, device), seeds, epochs,
                      device, code, smoke=smoke, context_columns=ctx, meta=dict(experiment='live-variants'))
    return dev_report(sg, frame, root, names, epochs, device, reps, 'variants', smoke)


def dev_report(sg, frame, root, names, epochs, device, reps, label, smoke=False, extra=()):
    """Every finished configuration's seed ensemble against the published systems on live validation (``extra``:
    variants-stage configurations shown alongside, e.g. the reference and the grid's base)."""
    labels = frame[frame.role == 'live_val'].reset_index(drop=True)
    scores, ops = published(sg, 'dev', labels)
    seeds = {}
    folders = {n: root / n / tag(epochs, device) for n in names}
    folders.update({n: out_root(sg, smoke) / 'variants' / n / tag(epochs, device) for n in extra if n not in folders})
    for name, folder in folders.items():
        s, n = ensemble_scores(folder)
        if s is None:
            continue
        scores[name], seeds[name] = s, n
        ops[name] = operating_points(frame, s)
    mine = [n for n in folders if n in seeds]
    if not mine:
        print('no finished configurations yet')
        return None
    lit = with_literature(sg, frame, scores, ops, smoke, device)
    pairs = [(n, ref) for n in mine for ref in (REFERENCE, 'F10', *lit, 'XGB', 'rule') if n != ref]
    tables = compare(labels, scores, ops, pairs, root / 'dev_comparison', reps)
    m = tables['metrics']
    rank = m[(m.k == 3) & m.arm.isin(names)][['arm', 'ap', 'ap_lo', 'ap_hi']].assign(seeds=lambda d: d.arm.map(seeds))
    rank = rank.sort_values('ap', ascending=False)
    rank.to_csv(root / f'{label}_ranking.csv', index=False)
    print(f'\n{label}: run-weighted AP at k = 3 on live validation (5-seed ensembles)\n' + rank.round(3).to_string(index=False))
    return tables


def selection(sg, device='cuda', smoke=False):
    """The configuration the rule selects from the finished variants and grid: highest run-weighted ensemble AP at
    k = 3 on live validation; within 0.01 of the best, the simpler configuration (variants in their listed order,
    then grid changes)."""
    root = out_root(sg, smoke)
    rows = []
    for label in ('variants', 'grid'):
        for path in sorted((root / label).rglob(f'{label}_ranking.csv')) if (root / label).exists() else []:
            rows.append(pd.read_csv(path).assign(stage=label))
    if not rows:
        raise SystemExit('no finished variants yet: run the variants stage first')
    table = pd.concat(rows, ignore_index=True).drop_duplicates('arm')
    best = table.ap.max()
    tied = table[table.ap >= best - 0.01].copy()
    order = {n: i for i, n in enumerate(SIMPLER)}
    tied['order'] = [order.get(a, len(order) + i) for i, a in enumerate(tied.arm)]
    choice = tied.sort_values(['order', 'ap'], ascending=[True, False]).iloc[0].arm
    config = config_of(choice)
    result = dict(selected=choice, config=config, best_ap_k3=float(best), tied_within_0_01=list(tied.arm),
                  rule='highest run-weighted ensemble AP at k = 3 on live validation; ties within 0.01 -> simpler')
    (root / 'selection.json').write_text(json.dumps(result, indent=1), encoding='utf-8')
    print(json.dumps(result, indent=1), flush=True)
    return choice, config


def config_of(name):
    if name in LIVE_VARIANTS:
        return dict(LIVE_VARIANTS[name])
    base, change = name.split('+', 1)
    return dict(LIVE_VARIANTS[base], **g.GRID[change])


def grid(sg, base=None, changes=tuple(g.GRID), seeds=(7, 8, 9), device='cuda', smoke=False, allow_dirty=False, reps=1000):
    code = g.check_code(smoke, allow_dirty)
    epochs, seeds = (1, seeds[:1]) if smoke else (EPOCHS, seeds)
    base = base or selection(sg, device, smoke)[0]
    if '+' in base:
        base = base.split('+')[0]
    names = [f'{base}+{c}' for c in changes if not (c == 'L5' and LIVE_VARIANTS[base].get('layers', 4) != 4)]
    frame, cache, ctx = load(sg, flow=needs_flow([base]), smoke=smoke)
    root = out_root(sg, smoke) / 'grid' / base
    for name in names:
        g.train_seeds(frame, cache, 'live', name, config_of(name), root / name / tag(epochs, device), seeds, epochs,
                      device, code, smoke=smoke, context_columns=ctx,
                      meta=dict(experiment='live-grid', base=base, change=g.GRID[name.split('+')[1]]))
    return dev_report(sg, frame, root, names, epochs, device, reps, 'grid', smoke, extra=(base, REFERENCE))


def development_families(frame):
    """The 14 families of the new live cohorts (pilot, dev, dev2), each split into the four lineages."""
    live = frame[frame.cohort.isin(('pilot', 'dev', 'dev2'))]
    return sorted(live.family.unique())


def fold(frame, family):
    """``family`` never trained on: its training and calibration rows are unused, and its calibration and validation
    rows (lineages c, d) are the held-out evaluation; epoch selection uses the other families' validation rows."""
    f = frame.copy()
    fam = (f.family == family) & f.cohort.isin(('pilot', 'dev', 'dev2'))
    f.loc[fam & f.partition.isin(['train']), 'partition'] = 'unused'
    f.loc[fam & f.partition.isin(['calibration', 'validation']), 'partition'] = 'heldout_family'
    return f


def run_bootstrap_ap(rows, a, b, reps=1000, seed=20261203):
    """AP(b) - AP(a) on the same rows, bootstrap over runs (one family: the runs are the units)."""
    _, EV, _, _ = recovery()
    runs = {r: d for r, d in rows.groupby('run_id')}
    names = list(runs)
    rng = np.random.default_rng(seed)
    diff = lambda d: EV._ap(d.y.to_numpy(), d[b].to_numpy(), d.w.to_numpy()) - EV._ap(d.y.to_numpy(), d[a].to_numpy(), d.w.to_numpy())
    point, boot = diff(rows), []
    for _ in range(reps):
        v = diff(pd.concat([runs[r] for r in rng.choice(names, len(names))], ignore_index=True))
        if v == v:
            boot.append(v)
    lo, hi = (np.quantile(boot, [.025, .975]) if boot else (np.nan, np.nan))
    return float(point), float(lo), float(hi)


def lofo(sg, names=(REFERENCE,), families=None, seeds=(7, 8, 9), device='cuda', smoke=False, allow_dirty=False):
    """Per development family: the model trained without it, scored on its held-out lineages, against the model
    trained with it (the variants stage) on the same rows. Benign families have no positives: for them the
    false-alarm rate on the held-out rows is reported instead."""
    _, EV, _, _ = recovery()
    code = g.check_code(smoke, allow_dirty)
    epochs, seeds = (1, seeds[:1]) if smoke else (EPOCHS, seeds)
    frame, cache, ctx = load(sg, flow=needs_flow(names), smoke=smoke)
    families = families or development_families(frame)[:2 if smoke else None]
    root = out_root(sg, smoke)
    rows = []
    for family in families:
        f = fold(frame, family)
        if not g.two_classes(f, 'validation') or not g.two_classes(f, 'train'):
            print(f'fold {family}: validation or train has one class; skipped', flush=True)
            continue
        for name in names:
            out = root / 'lofo' / family / name / tag(epochs, device)
            g.train_seeds(f, cache, 'live', name, LIVE_VARIANTS[name], out, seeds, epochs, device, code, smoke=smoke,
                          context_columns=ctx, meta=dict(experiment='live-lofo', heldout_family=family))
            unseen, _ = ensemble_scores(out)
            seen, _ = ensemble_scores(root / 'variants' / name / tag(epochs, device))
            if unseen is None:
                continue
            held = f[f.partition == 'heldout_family']
            thr = operating_points(f, unseen)
            for k in HORIZONS:
                hr = EV.horizon_rows(held, k).merge(unseen[KEYS + [f'p_{k}']].rename(columns={f'p_{k}': 'unseen'}), on=KEYS)
                if seen is not None:
                    hr = hr.merge(seen[KEYS + [f'p_{k}']].rename(columns={f'p_{k}': 'seen'}), on=KEYS)
                neg = hr.y == 0
                row = dict(family=family, variant=name, k=k, runs=int(hr.run_id.nunique()), rows=len(hr),
                           positives=int(hr.y.sum()),
                           ap_unseen=EV._ap(hr.y.to_numpy(), hr.unseen.to_numpy(), hr.w.to_numpy()),
                           alert_rate_negatives_unseen=float((hr.unseen[neg] >= thr[k]['f1']).mean()) if neg.any() else np.nan)
                if 'seen' in hr:
                    row['ap_seen'] = EV._ap(hr.y.to_numpy(), hr.seen.to_numpy(), hr.w.to_numpy())
                    if 0 < hr.y.sum() < len(hr):
                        row['diff'], row['diff_lo'], row['diff_hi'] = run_bootstrap_ap(hr, 'seen', 'unseen')
                rows.append(row)
    table = pd.DataFrame(rows)
    if len(table):
        g.save(table, root / 'lofo' / 'lofo_summary.csv')
        print(table[table.k == 3].round(3).to_string(index=False))
    return table


def adapt(sg, names=(REFERENCE,), family='f08_memory_relay', sizes=(5, 10, 20), draws=3, seeds=(7, 8, 9), ft_epochs=10,
          ft_lr=1e-3, device='cuda', smoke=False, allow_dirty=False):
    """The unseen family with a few labelled runs (its training lineages a/b are the pool; its lineages c/d are the
    evaluation, as in ``lofo``). Zero-shot is the lofo model; then recalibrate (Platt refitted on the chosen runs),
    fine-tune (from the zero-shot weights, last epoch, calibrated on the chosen runs) and retrain (chosen runs added
    to train, from scratch). The memory relay is the default target: every system misses it on the sealed test."""
    import torch
    _, EV, _, _ = recovery()
    code = g.check_code(smoke, allow_dirty)
    epochs = 1 if smoke else EPOCHS
    seeds, sizes, draws, ft_epochs = (seeds[:1], sizes[:1], 1, 1) if smoke else (seeds, sizes, draws, ft_epochs)
    frame, cache, ctx = load(sg, flow=needs_flow(names), smoke=smoke)
    base = fold(frame, family)
    pool = sorted(frame[(frame.family == family) & (frame.partition == 'train') &
                        frame.cohort.isin(('pilot', 'dev', 'dev2'))].run_id.unique())
    plans, seen = [], set()
    for d in range(draws):
        order = [pool[i] for i in np.random.default_rng(20261203 + d).permutation(len(pool))]
        for n in sizes:
            chosen = tuple(sorted(order[:n]))
            if n <= len(pool) and chosen not in seen:
                seen.add(chosen)
                plans.append((n, d, chosen))
    root = out_root(sg, smoke) / 'adapt' / family
    g.save(pd.DataFrame([dict(size=n, draw=d, runs=' '.join(c)) for n, d, c in plans]), root / 'plan.csv')
    rows = []
    for name in names:
        model_config, options = g.split_config(LIVE_VARIANTS[name])
        t = tag(epochs, device)
        for seed in seeds:
            src = root / name / 'zero-shot' / t
            state_file = src / f'state_seed{seed}.pt'
            if g.seed_done(src, seed) and state_file.exists() and not smoke:
                state = torch.load(state_file, map_location='cpu')
                scored = pd.read_parquet(src / f'predictions_seed{seed}.parquet')
            else:
                state = {}
                prepared = dr.prepare(base, 'live', model_config, context_columns=ctx)
                scored, info, sec = dr.fit_seed(base, cache, prepared, seed, epochs, device, state_out=state, **options)
                src.mkdir(parents=True, exist_ok=True)
                torch.save(state, state_file)
                g.write_seed(src, seed, base, scored, info, sec, name=name, config=LIVE_VARIANTS[name], cohort='live',
                             epochs=epochs, device=device, code=code, parts=('validation', 'heldout_family'),
                             meta=dict(experiment='live-adapt', method='zero-shot', family=family))
            for n, d, chosen in plans:
                runs = list(chosen)
                ft = base.copy()
                ft.loc[ft.run_id.isin(runs), 'partition'] = 'adapt'
                rt = base.copy()
                rt.loc[rt.run_id.isin(runs), 'partition'] = 'train'
                meta = dict(experiment='live-adapt', family=family, size=n, draw=d, runs=runs)
                out = root / name / 'recalibrate' / f'n{n}_d{d}' / t
                if not g.seed_done(out, seed) or smoke:
                    recal = g.recalibrate(scored, base.assign(group_id=base.run_id), runs)
                    if recal is not None:
                        g.write_seed(out, seed, base, recal, dict(note='Platt refitted on the chosen runs'), 0.0,
                                     name=f'{name} recalibrated', config=LIVE_VARIANTS[name], cohort='live', epochs=epochs,
                                     device=device, code=code, parts=('heldout_family',), meta=dict(meta, method='recalibrate'))
                out = root / name / 'finetune' / f'n{n}_d{d}' / t
                if not g.seed_done(out, seed) or smoke:
                    calibrate = 'adapt' if all(g.two_classes(ft, 'adapt', k) for k in HORIZONS) else 'calibration'
                    prepared = dr.prepare(ft, 'live', model_config, context_columns=ctx)
                    tuned, info, sec = dr.fit_seed(ft, cache, prepared, seed, ft_epochs, device, init_state=state,
                                                   **dict(options, lr=ft_lr), train_partition='adapt',
                                                   calibrate_on=calibrate, select_best=False)
                    g.write_seed(out, seed, ft, tuned, info, sec, name=f'{name} fine-tuned', config=LIVE_VARIANTS[name],
                                 cohort='live', epochs=ft_epochs, device=device, code=code, parts=('heldout_family',),
                                 meta=dict(meta, method='finetune', lr=ft_lr, calibrated_on=calibrate))
                out = root / name / 'retrain' / f'n{n}_d{d}' / t
                if not g.seed_done(out, seed) or smoke:
                    prepared = dr.prepare(rt, 'live', model_config, context_columns=ctx)
                    fresh, info, sec = dr.fit_seed(rt, cache, prepared, seed, epochs, device, **options)
                    g.write_seed(out, seed, rt, fresh, info, sec, name=f'{name} retrained', config=LIVE_VARIANTS[name],
                                 cohort='live', epochs=epochs, device=device, code=code,
                                 parts=('validation', 'heldout_family'), meta=dict(meta, method='retrain'))
        held = base[base.partition == 'heldout_family']
        for method in ('zero-shot', 'recalibrate', 'finetune', 'retrain'):
            folders = [(0, -1, root / name / 'zero-shot' / t)] if method == 'zero-shot' else \
                [(n, d, root / name / method / f'n{n}_d{d}' / t) for n, d, _ in plans]
            for n, d, folder in folders:
                s, k_seeds = ensemble_scores(folder)
                if s is None:
                    continue
                for k in HORIZONS:
                    hr = EV.horizon_rows(held, k).merge(s[KEYS + [f'p_{k}']], on=KEYS)
                    y, p, w = hr.y.to_numpy(), hr[f'p_{k}'].to_numpy(), hr.w.to_numpy()
                    rows.append(dict(variant=name, method=method, size=n, draw=d, seeds=k_seeds, k=k, rows=len(hr),
                                     positives=int(y.sum()), ap=EV._ap(y, p, w), auroc=EV._auroc(y, p, w),
                                     brier=float(np.average((p - y) ** 2, weights=w)) if len(y) else np.nan))
    table = pd.DataFrame(rows)
    if len(table):
        g.save(table, root / 'adapt_runs.csv')
        summary = table.groupby(['variant', 'method', 'size', 'k'])[['ap', 'auroc', 'brier']].mean().reset_index()
        g.save(summary, root / 'adapt_summary.csv')
        print(summary[summary.k == 3].round(3).to_string(index=False))
    return table


def final(sg, names=None, seeds=SEEDS10, device='cuda', smoke=False, allow_dirty=False, reps=1000):
    """The selected configuration and the like-for-like reference (E6-b1r) with 10 seeds, trained once on the live
    training partition with the sealed-test rows present only to be scored; then the full comparison on live
    validation (where everything was chosen) and on the sealed test (post-hoc: already opened by the recovery study)."""
    code = g.check_code(smoke, allow_dirty)
    epochs, seeds = (1, seeds[:1]) if smoke else (EPOCHS, seeds)
    if names is None:
        choice, _ = selection(sg, device, smoke)
        names = [choice] + ([REFERENCE] if choice != REFERENCE else [])
    frame, cache, ctx = load(sg, with_test=True, flow=any(config_of(n).get('flow') for n in names), smoke=smoke)
    root = out_root(sg, smoke) / 'final'
    for name in names:
        g.train_seeds(frame, cache, 'live', name, config_of(name), root / name / tag(epochs, device), seeds, epochs,
                      device, code, smoke=smoke, context_columns=ctx, meta=dict(experiment='live-final'))
    results = {}
    for split, role in (('dev', 'live_val'), ('test', 'test')):
        labels = frame[frame.role == role].reset_index(drop=True)
        scores, ops = published(sg, split, labels)
        for name in names:
            s, n = ensemble_scores(root / name / tag(epochs, device))
            if s is None:
                continue
            label = f'{name} ({n} seeds)'
            scores[label] = s
            ops[label] = operating_points(frame, s)  # always from live validation, also for the test
        lit = with_literature(sg, frame, scores, ops, smoke, device)
        mine = [k for k in scores if k not in PUBLISHED and k not in lit]
        pairs = [(m, ref) for m in mine for ref in lit + list(PUBLISHED) + [x for x in mine if x != m]]
        pairs += [('F10', b) for b in lit]  # the team default against each literature baseline
        print(f'\n===== {split}: {"live validation (selection data)" if split == "dev" else "sealed test, post-hoc"}')
        results[split] = compare(labels, scores, ops, pairs, root / f'comparison_{split}', reps)
    write_summary(root, results, names)
    return results


def write_summary(root, results, names):
    """A short markdown table of the headline numbers for the report (the CSVs hold everything)."""
    lines = ['# Week 10 live comparison (generated by forecasting.live_study final)', '',
             'Run-weighted AP with the 95 % scenario-family bootstrap interval; anticipation = exact-onset compromises '
             'with an alert 1..k steps before onset, at the F1 threshold of live validation. The test was opened on '
             '2 Dec by the recovery study: these test numbers are a post-hoc comparison.', '']
    for split, tables in results.items():
        m, op = tables['metrics'], tables['operating']
        lines += [f'## {split}', '', '| system | role | AP k=1 | AP k=3 | AP k=5 | AUROC k=3 | anticipated k=3 (F1) | '
                  'benign runs with an alert (k=3, F1) |', '|---|---|---|---|---|---|---|---|']
        for arm in m.arm.unique():
            a = m[m.arm == arm].set_index('k')
            o = op[(op.arm == arm) & (op.k == 3) & (op.op == 'f1')]
            fmt = lambda k: f'{a.ap[k]:.3f} [{a.ap_lo[k]:.3f}, {a.ap_hi[k]:.3f}]' if k in a.index else '-'
            ant = f'{int(o.anticipated.iloc[0])} / {int(o.exact_compromises.iloc[0])}' if len(o) else '-'
            fa = f'{o.runs_with_false_alarm.iloc[0]:.2f}' if len(o) else '-'
            role = role_of(arm)
            lines.append(f'| {arm} | {role} | {fmt(1)} | {fmt(3)} | {fmt(5)} | '
                         f'{a.auroc[3]:.3f} | {ant} | {fa} |' if 3 in a.index else f'| {arm} | {role} | - | - | - | - | {ant} | {fa} |')
        lines.append('')
    (root / 'SUMMARY.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'-> {root / "SUMMARY.md"}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('flow', 'variants', 'grid', 'select', 'lofo', 'adapt', 'final'))
    parser.add_argument('--sg', type=Path, default=ROOT / '.runtime/sg')
    parser.add_argument('--device', default='cuda')
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--workers', type=int, default=4, help='flow: worker processes (each holds whole runs in '
                        'memory; more than ~4 next to llama-server exhausted the Windows paging file)')
    parser.add_argument('--roots', type=Path, nargs='+', help='flow: folders to search for events.jsonl')
    parser.add_argument('--variant', nargs='+', choices=tuple(LIVE_VARIANTS))
    parser.add_argument('--names', nargs='+', help='final: configurations (default: the selection and E6-b1r)')
    parser.add_argument('--base', choices=tuple(LIVE_VARIANTS))
    parser.add_argument('--configs', nargs='+', choices=tuple(g.GRID), default=list(g.GRID))
    parser.add_argument('--families', nargs='+')
    parser.add_argument('--family', default='f08_memory_relay')
    parser.add_argument('--sizes', type=int, nargs='+', default=[5, 10, 20])
    parser.add_argument('--seeds', type=int, nargs='+')
    parser.add_argument('--reps', type=int, default=1000, help='bootstrap repetitions')
    parser.add_argument('--smoke', action='store_true', help='1 epoch, 1 seed, into week10-smoke/: checks code paths')
    parser.add_argument('--allow-dirty', action='store_true')
    args = parser.parse_args()
    import torch
    torch.set_num_threads(args.threads)
    sg = args.sg.resolve()
    run = dict(device=args.device, smoke=args.smoke, allow_dirty=args.allow_dirty)
    if args.command == 'flow':
        build_flow(sg, args.workers, roots=args.roots)
    elif args.command == 'variants':
        variants(sg, tuple(args.variant or LIVE_VARIANTS), tuple(args.seeds or SEEDS), reps=args.reps, **run)
    elif args.command == 'grid':
        grid(sg, args.base, tuple(args.configs), tuple(args.seeds or (7, 8, 9)), reps=args.reps, **run)
    elif args.command == 'select':
        selection(sg, args.device, args.smoke)
    elif args.command == 'lofo':
        lofo(sg, tuple(args.variant or (REFERENCE,)), args.families, tuple(args.seeds or (7, 8, 9)), **run)
    elif args.command == 'adapt':
        adapt(sg, tuple(args.variant or (REFERENCE,)), args.family, tuple(args.sizes), seeds=tuple(args.seeds or (7, 8, 9)),
              **run)
    else:
        final(sg, args.names, tuple(args.seeds or SEEDS10), reps=args.reps, **run)


if __name__ == '__main__':
    main()
