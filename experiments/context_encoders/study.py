"""Week 9: alternative frozen context encoders (code-aware, log-aware) against MiniLM, sc_hash and graph only.

Research question: can frozen encoders designed for code or execution logs extract more useful forecasting
information from structured context than a general-purpose sentence encoder (MiniLM) or deterministic structured
hashing (Leen's ``sc_hash``)?

Everything except the context vector is held fixed: Karim's rows, labels, splits and graph cache (``5aacfc0``,
``rgcn-encoding/2``); the E6-L4-static R-GCN with the 16-wide context adapter (``context_features.model``); Leen's 117
B-full static columns (+ the 5 B1 binding columns for ``*-B1`` arms); Karim's training recipe executed by
``context_features.fasttrain`` (deterministic fp32 CUDA, best epoch on validation AP at k = 3, Platt on the
calibration partition, horizon projection); thresholds at the validation-F1 optimum. Epochs: native 40, scripted 25,
hn-train 25. Seeds are identical across arms.

Arms (``ARMS``): G graph only; M MiniLM on messages (``frozen_embedding``); SH ``sc_hash``; SK MiniLM on Leen's
key-value structured input (``sc_kv``); CM UniXcoder on messages; CSJ / CSK UniXcoder on structured JSON / key-value;
LSJ / LSK ModernLogBERT on structured JSON / key-value; PSK all-mpnet-base-v2 on key-value; ``<arm>-B1`` adds B1.

Training cohorts: ``native`` (Hassan's runtime runs; own validation / test / held-out family), ``scripted`` (Karim's
scripted runs; frozen models are also scored on the ``unseen`` wording cohort), ``hn-train`` (counterbalanced hard
negatives; frozen models are scored once on the sealed ``hn-final`` cohort).

Outputs (outside git): ``<data>/context/w9-enc/<cohort>/<arm>/seed<N>/`` and ``<data>/context/w9-enc/eval-<set>/``.

    set SG_CONTEXT_DATA=<repo>/.runtime/sg
    python experiments/context_encoders/study.py build --cohorts native scripted unseen hn-train hn-final --methods ...
    python experiments/context_encoders/study.py train --cohort hn-train --arms G M SH --seeds 7 8 9
    python experiments/context_encoders/study.py screen
    python experiments/context_encoders/study.py score --set unseen --arms G M SH ...
    python experiments/context_encoders/study.py score --set final --arms ...      # once
    python experiments/context_encoders/study.py report
"""
from __future__ import annotations

import argparse
import functools
import gc
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# The graph code that built the R-GCN cache (Karim's worktree, 5aacfc0) must come first on the path, also in the
# ``spawn`` workers of the store build: they re-execute this module's top level, and main's newer
# ``event_normalization`` gives different handoff payloads (Week 9 journal, entry 3).
if os.environ.get('SG_KARIM'):
    sys.path.insert(0, os.environ['SG_KARIM'])

from context_features import store as stores  # noqa: E402

SCHEMA = 'sg-w9-encoder-study/0.1'
HORIZONS = (1, 3, 5)
KEYS = ['run_id', 'decision_step', 'resource_id']
EPOCHS = {'native': 40, 'scripted': 25, 'hn-train': 25}
TRAIN_COHORTS = tuple(EPOCHS)
EVAL_SETS = {'unseen': ('unseen', 'scripted'), 'final': ('hn-final', 'hn-train')}  # set -> (cohort, trained on)
SCREEN_SEEDS = (7, 8, 9)
FULL_SEEDS = tuple(range(7, 17))

BASE_ARMS = {
    'G': ('none', 'graph only'),
    'M': ('frozen_embedding', 'MiniLM, messages'),
    'SH': ('sc_hash', 'structured hashing (Leen)'),
    'SK': ('sc_kv', 'MiniLM, structured key-value (Leen)'),
    'CM': ('enc_unix_msg', 'UniXcoder (code), messages'),
    'CSJ': ('enc_unix_json', 'UniXcoder (code), structured JSON'),
    'CSK': ('enc_unix_kv', 'UniXcoder (code), structured key-value'),
    'LSJ': ('enc_log_json', 'ModernLogBERT (logs), structured JSON'),
    'LSK': ('enc_log_kv', 'ModernLogBERT (logs), structured key-value'),
    'PSK': ('enc_mpnet_kv', 'all-mpnet-base-v2 (general), structured key-value'),
}


def arm_spec(arm: str) -> dict:
    base, b1 = (arm[:-3], True) if arm.endswith('-B1') else (arm, False)
    method, label = BASE_ARMS[base]
    return dict(arm=arm, base=base, method=method, binding=b1, label=label + (' + B1' if b1 else ''))


def out_dir(data: Path) -> Path:
    return data / 'context' / 'w9-enc'


def default_karim() -> Path:
    from context_features.train import default_karim as d
    for p in (d(), ROOT.parent / 'worktrees' / 'karim'):
        if (p / 'forecasting').exists():
            return p
    raise SystemExit('Karim worktree (5aacfc0) not found; pass --karim')


def memo_cache():
    """Graph caches are read-only: load each one once per process (every arm of a cohort shares it)."""
    if not hasattr(stores.load_cache, 'cache_info'):
        stores.load_cache = functools.lru_cache(maxsize=4)(stores.load_cache)


# --------------------------------------------------------------------------------------------------------------------
# Stores


def code_origin(_=None) -> dict:
    """Where the graph / normalisation / encoding modules are imported from (run inside a worker)."""
    import event_normalization.normalization as n
    import forecasting.rgcn as r
    import integration.graph_representation as g
    return {m.__name__: str(Path(m.__file__).resolve()) for m in (n, r, g)}


def _scope_steps(audits, cutoffs, path, scope):
    """``context_features.store._run_task`` for one scope, on audit snapshots that are already built."""
    from forecasting.rgcn import encode
    from context_features.extract import node_slots
    if scope == 'structured':
        from context_features.structured import structured_items as context_items
    else:
        from context_features.extract import context_items
    items = context_items(audits[-1])
    by_node = {node: it for it in items for node, _ in it.nodes}
    steps = []
    for s, audit in enumerate(audits, 1):
        for it in context_items(audit):  # prefix consistency, exactly as store._run_task
            last = by_node.get(it.nodes[0][0])
            if last is None or (last.text, last.seq, last.event_type) != (it.text, it.seq, it.event_type) \
                    or not set(it.nodes) <= set(last.nodes):
                raise RuntimeError(f'{path}: context item changed between step {s} and the last step')
        nodes, owners = node_slots(audit, items)
        if any(items[j].seq > cutoffs[s - 1] for j in owners):
            raise RuntimeError(f'{path}: step {s} attaches an item observed after its cutoff')
        x = encode(audit, s, cutoffs[:s], [])['x']
        steps.append((len(audit['nodes']), np.asarray(nodes, np.int32), np.asarray(owners, np.int32),
                      stores._x_digest(x)))
    return items, steps


def _run_task_scopes(task):
    """One run, every requested scope from **one** pass over the audit-graph prefixes (the dominant cost)."""
    from integration.graph_representation import audit_graph_at, build_run, open_source
    path, scopes = task
    source = open_source(path)
    run = build_run(source)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    audits = [audit_graph_at(source, run, s) for s in range(1, len(cutoffs) + 1)]
    return {scope: (source.run_id, *_scope_steps(audits, cutoffs, path, scope)) for scope in scopes}


def extract_scopes(cohort, scopes, workers, data, karim):
    import multiprocessing as mp
    events = stores.run_paths(cohort, stores.cohort_paths(cohort, data)['dataset'])
    started = time.perf_counter()
    with mp.get_context('spawn').Pool(workers) as pool:
        origin = pool.map(code_origin, range(workers))
        bad = {f for o in origin for f in o.values() if not f.lower().startswith(str(karim.resolve()).lower())}
        if bad:
            raise SystemExit(f'workers import graph code outside the pinned worktree {karim}: {sorted(bad)[:3]}')
        results = pool.map(_run_task_scopes, [(str(p), tuple(scopes)) for p in events], chunksize=2)
    seconds = time.perf_counter() - started
    return {s: ([r[s] for r in results], seconds) for s in scopes}, origin[0]


def build(cohorts, methods, karim: Path, data: Path, workers: int):
    """One extraction pass per cohort for every scope needed; every method encodes from it. Existing, valid stores
    are kept (a store's header pins method, encoder fingerprint and graph cache)."""
    from context_features.methods import load as load_method
    from context_features.schema import ContextSchemaError
    log = out_dir(data) / 'build_log.jsonl'
    log.parent.mkdir(parents=True, exist_ok=True)
    if code_origin()['event_normalization.normalization'].lower().find(str(karim.resolve()).lower()) != 0:
        raise SystemExit(f'graph code is not imported from {karim}: {code_origin()}')
    for cohort in cohorts:
        cache = stores.load_cache(stores.cohort_paths(cohort, data)['graphs'])
        todo = []
        for name in methods:
            m = load_method(name)
            path = data / 'context' / cohort / m.name
            try:
                stores.load(path, m, cohort, cache, karim)
                print(f'{cohort}/{m.name}: valid store exists, kept', flush=True)
            except (FileNotFoundError, ContextSchemaError) as e:
                if path.exists() and (path / 'store.pkl.gz').exists():
                    raise SystemExit(f'{cohort}/{m.name}: existing store is invalid ({e}); not overwriting')
                todo.append(m)
        if not todo:
            continue
        scopes = sorted({getattr(m, 'scope', 'messages') for m in todo})
        by_scope, origin = extract_scopes(cohort, scopes, workers, data, karim)
        print(f'{cohort} {scopes}: {len(by_scope[scopes[0]][0])} runs extracted in {by_scope[scopes[0]][1]:.0f}s '
              f'(one pass; graph code {origin["event_normalization.normalization"]})', flush=True)
        for m in todo:
            scope = getattr(m, 'scope', 'messages')
            extracted = by_scope[scope]
            from context_features import hf_encoder as H
            loaded = H._LOADED.get((getattr(m, 'encoder_key', None), 'cuda', 'fp32'))
            before = loaded.stats() if loaded else {}
            started = time.perf_counter()
            built = stores.build(cohort, m, karim, data / 'context' / cohort / m.name, data=data, extracted=extracted)
            s = built['stats']
            rec = dict(cohort=cohort, method=m.name, scope=scope, items=s['items'],
                       unique_inputs=s['method_stats'].get('unique_inputs'), extract_seconds=extracted[1],
                       method_seconds=s['method_seconds'], total_seconds=time.perf_counter() - started,
                       cost=s.get('method_cost'), cost_before=before, scopes_in_pass=scopes, graph_code=origin,
                       at=time.strftime('%Y-%m-%dT%H:%M:%S'))
            with log.open('a') as f:
                f.write(json.dumps(rec, default=float) + '\n')
            print(json.dumps({k: rec[k] for k in ('cohort', 'method', 'items', 'unique_inputs', 'method_seconds')},
                             default=float), flush=True)
        stores.load_cache.cache_clear() if hasattr(stores.load_cache, 'cache_clear') else None


# --------------------------------------------------------------------------------------------------------------------
# Training


def train(cohort: str, arms, seeds, karim: Path, data: Path, device='cuda'):
    from context_features import fasttrain as ft
    from context_features.hardneg import experiment as X
    torch = ft.setup_torch(deterministic=True)
    for arm in arms:
        spec = arm_spec(arm)
        todo = [s for s in seeds if not (out_dir(data) / cohort / arm / f'seed{s}' / 'summary.json').exists()]
        if not todo:
            print(f'{cohort}/{arm}: all seeds done', flush=True)
            continue
        c = ft.load_cohort(cohort, spec['method'], karim, data, binding=spec['binding'])
        torch.cuda.reset_peak_memory_stats()
        trainer = ft.Trainer(torch, c['rgcn'], c['frame'], c['cache'], c['store'], c['static'], device)
        packed_bytes = trainer.packed.nbytes()
        header = json.loads((data / 'context' / cohort / spec['method'] / 'store_header.json').read_text()) \
            if spec['method'] != 'none' else {}
        parts = tuple(p for p in ('validation', 'test', 'heldout_family') if (c['frame'].partition == p).any())
        for seed in todo:
            out = out_dir(data) / cohort / arm / f'seed{seed}'
            out.mkdir(parents=True, exist_ok=True)
            torch.cuda.reset_peak_memory_stats()
            with X.GpuSampler() as gpu:
                started = time.perf_counter()
                model, info = trainer.train(seed, EPOCHS[cohort], 'fp32', log=lambda m: None)
                scored, calibration, _ = trainer.score(model)
                wall = time.perf_counter() - started
            peak = torch.cuda.max_memory_allocated()
            p50, p95 = trainer.latency(model)
            name = f'R-GCN w9:{arm}'
            scored['model'], scored['method'] = name, 'C'
            metrics = pd.DataFrame(c['experiment'].evaluate(c['frame'], scored, 'C', name, parts=parts))
            thr = X.thresholds(c['frame'], scored, c['experiment'])
            torch.save(model.state_dict(), out / 'state.pt')
            np.savez(out / 'static_stats.npz', mean=c['static_stats'][0], std=c['static_stats'][1])
            scored.to_parquet(out / 'predictions.parquet', index=False)
            metrics.to_csv(out / 'metrics.csv', index=False)
            summary = dict(schema=SCHEMA, cohort=cohort, **spec, seed=seed, device=device, trainer=ft.FAST_VERSION,
                           deterministic=True, epochs_run=EPOCHS[cohort], calibration=calibration, thresholds=thr,
                           static_columns=c['static_cols'], ctx_dim=trainer.ctx_dim,
                           parameters=sum(p.numel() for p in model.parameters()), wall_seconds=wall,
                           pack_seconds=trainer.pack_seconds, packed_bytes=packed_bytes, peak_gpu_bytes=peak,
                           latency_ms_p50=p50, latency_ms_p95=p95, gpu=gpu.summary(),
                           store_key_digest=header.get('key_digest'), store_stats=header.get('stats'),
                           encoder=header.get('encoder'), **info, **c['code'])
            (out / 'summary.json').write_text(json.dumps(summary, indent=1, default=float))
            ap = lambda part: metrics.query(f"partition == '{part}' and scores == 'projected'").sort_values('horizon').ap
            print(f'{cohort}/{arm} seed {seed}: {wall:.0f}s, val AP ' + ' / '.join(f'{a:.3f}' for a in ap('validation'))
                  + ' | test ' + ' / '.join(f'{a:.3f}' for a in ap('test')), flush=True)
        del trainer, c
        gc.collect()
        torch.cuda.empty_cache()


# --------------------------------------------------------------------------------------------------------------------
# Results tables


def seed_metrics(data: Path, cohort: str, arm: str, seeds=None) -> pd.DataFrame:
    folder = out_dir(data) / cohort / arm
    rows = []
    for d in sorted(folder.glob('seed*')):
        s = int(d.name[4:])
        if (seeds is None or s in seeds) and (d / 'summary.json').exists():
            rows.append(pd.read_csv(d / 'metrics.csv').assign(seed=s, arm=arm, cohort=cohort))
    if not rows:
        return pd.DataFrame()
    m = pd.concat(rows)
    return m[(m.scores == 'projected') & ~m.partition.str.contains(':')]


def trained_arms(data: Path, cohort: str):
    folder = out_dir(data) / cohort
    return sorted(p.name for p in folder.iterdir() if p.is_dir()) if folder.exists() else []


SCREEN_RULE = ("Pre-registered before any result: for each encoder (UniXcoder, ModernLogBERT), the structured "
               "serialisation (JSON or key-value) with the higher validation AP at k = 3, averaged over the three "
               "training cohorts and the screening seeds 7-9, is that encoder's structured arm in the full evaluation. "
               "The optional general-purpose arm (PSK) advances only if it beats both SK and SH on the same average. "
               "The encoder arm combined with B1 is the advanced encoder arm with the highest hn-train validation AP "
               "at k = 3 (B1 is only evaluated on the counterbalanced cohort).")


def screen(data: Path, seeds=SCREEN_SEEDS):
    rows = []
    for cohort in TRAIN_COHORTS:
        for arm in trained_arms(data, cohort):
            m = seed_metrics(data, cohort, arm, seeds)
            v = m[m.partition == 'validation']
            if v.seed.nunique() < len(seeds):
                continue
            for k in HORIZONS:
                x = v[v.horizon == k].ap
                rows.append(dict(cohort=cohort, arm=arm, horizon=k, val_ap_mean=x.mean(), val_ap_sd=x.std(), seeds=len(x)))
    t = pd.DataFrame(rows)
    k3 = t[t.horizon == 3].pivot(index='arm', columns='cohort', values='val_ap_mean')
    k3['mean'] = k3[[c for c in TRAIN_COHORTS if c in k3]].mean(axis=1, skipna=False)  # all three cohorts or NaN
    pick = {}
    for enc, (a, b) in {'unixcoder': ('CSJ', 'CSK'), 'logbert': ('LSJ', 'LSK')}.items():
        if a in k3.index and b in k3.index:
            pick[enc] = a if k3.loc[a, 'mean'] > k3.loc[b, 'mean'] else b
    psk = bool('PSK' in k3.index and all(r in k3.index for r in ('SK', 'SH'))
               and k3.loc['PSK', 'mean'] > max(k3.loc['SK', 'mean'], k3.loc['SH', 'mean']))
    cands = [x for x in ['CM', *pick.values()] + (['PSK'] if psk else []) if x in k3.index]
    complete = cands and 'hn-train' in k3 and k3.loc[cands, 'hn-train'].notna().all()
    best_b1 = max(cands, key=lambda x: k3.loc[x, 'hn-train']) if complete else None  # None: not all screened yet
    res = dict(rule=SCREEN_RULE, seeds=list(seeds), structured_pick=pick, psk_advances=psk, b1_encoder_arm=best_b1,
               validation_ap_k3=k3.round(4).reset_index().to_dict('records'))
    (out_dir(data) / 'screening.json').write_text(json.dumps(res, indent=1, default=float))
    t.to_csv(out_dir(data) / 'screening.csv', index=False)
    pd.set_option('display.width', 200)
    print(k3.sort_values('mean', ascending=False).round(3).to_string())
    print(json.dumps({k: v for k, v in res.items() if k != 'validation_ap_k3'}, indent=1))
    return res


# --------------------------------------------------------------------------------------------------------------------
# Frozen scoring of the evaluation cohorts


def score_set(set_name: str, arms, seeds, karim: Path, data: Path, device='cuda'):
    from context_features import binding as B
    from context_features import fasttrain as ft
    from context_features.hardneg import experiment as X
    from context_features.methods import load as load_method
    from context_features.train import leen_modules
    torch = ft.setup_torch(deterministic=True)
    experiment, exporter, rgcn, _, _ = leen_modules(karim)
    cohort, trained_on = EVAL_SETS[set_name]
    frame = X.eval_frame(cohort, data, experiment)
    cache = stores.load_cache(stores.cohort_paths(cohort, data)['graphs'])
    preds, timing = [], []
    for arm in arms:
        spec = arm_spec(arm)
        method = load_method(spec['method'])
        store = stores.load(data / 'context' / cohort / spec['method'], method, cohort, cache, karim) \
            if getattr(method, 'attaches', True) else None
        bind = B.load(cohort, data, frame) if spec['binding'] else None
        trainer = None
        for seed in seeds:
            src = out_dir(data) / trained_on / arm / f'seed{seed}'
            summary = json.loads((src / 'summary.json').read_text())
            st = np.load(src / 'static_stats.npz')
            static, cols, _ = ft.static_block(frame, exporter, bind, stats=(st['mean'], st['std']))
            if cols != summary['static_columns']:
                raise SystemExit(f'{arm}: static columns differ from training')
            if trainer is None:
                trainer = ft.Trainer(torch, rgcn, frame, cache, store, static, device)
                if trainer.ctx_dim != summary['ctx_dim']:
                    raise SystemExit(f'{arm}: context width differs from training')
            trainer.static = torch.from_numpy(static).to(trainer.device)
            model = trainer.new_model(seed)
            model.load_state_dict(torch.load(src / 'state.pt', map_location=trainer.device))
            cal = {int(k): tuple(v) for k, v in summary['calibration'].items()}
            started = time.perf_counter()
            scored, _, _ = trainer.score(model, calibration=cal)
            timing.append(dict(arm=arm, seed=seed, rows=len(scored), seconds=time.perf_counter() - started))
            for k in HORIZONS:
                scored[f'thr_{k}'] = summary['thresholds'][str(k)]
            preds.append(scored.assign(arm=arm, seed=seed))
        del trainer
        gc.collect()
        torch.cuda.empty_cache()
    return frame, pd.concat(preds, ignore_index=True), pd.DataFrame(timing)


def comparisons(arms):
    """Every arm against G, M and SH; every *-B1 arm against G-B1 and against its own base."""
    out = []
    for a in arms:
        for ref in ('G', 'M', 'SH'):
            if a != ref and ref in arms and not a.endswith('-B1'):
                out.append((ref, a))
        if a.endswith('-B1') and a != 'G-B1':
            out += [(r, a) for r in ('G-B1', a[:-3]) if r in arms]
        if a == 'G-B1' and 'G' in arms:
            out.append(('G', a))
    return out


def score(set_name: str, arms, seeds, karim: Path, data: Path, device='cuda'):
    from context_features.hardneg import experiment as X
    from context_features.train import leen_modules
    out = out_dir(data) / f'eval-{set_name}'
    marker = out / ('EVALUATED.json' if set_name == 'final' else 'info.json')
    cohort, trained_on = EVAL_SETS[set_name]
    missing = [(a, s) for a in arms for s in seeds
               if not (out_dir(data) / trained_on / a / f'seed{s}' / 'summary.json').exists()]
    if missing:
        raise SystemExit(f'train every arm and seed first; missing {missing[:4]}')
    if set_name == 'final':
        if marker.exists():
            raise SystemExit(f'the sealed set was already scored for this study ({marker}); it is scored once')
        sealed = json.loads((data / 'hn-final' / 'cohort' / 'SEALED.json').read_text())
        digest = hashlib.sha256((data / 'hn-final' / 'cohort' / 'cohort.json').read_bytes()).hexdigest()
        if digest != sealed['cohort_sha256']:
            raise SystemExit('the sealed cohort manifest changed since it was sealed')
    experiment = leen_modules(karim)[0]
    out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    frame, preds, timing = score_set(set_name, arms, seeds, karim, data, device)
    view_set = 'final' if set_name == 'final' else 'dev'
    preds.to_parquet(out / 'predictions.parquet', index=False)
    timing.to_csv(out / 'scoring_time.csv', index=False)
    X.metric_rows(frame, preds, view_set, experiment, seeds).to_csv(out / 'metrics.csv', index=False)
    risk = X.run_risk(frame, preds)
    risk.to_csv(out / 'run_risk.csv', index=False)
    X.pairwise(risk).to_csv(out / 'pairwise.csv', index=False)
    X.bootstrap(frame, preds, view_set, experiment, comparisons(list(arms))).to_csv(out / 'bootstrap.csv', index=False)
    info = dict(schema=SCHEMA, set=set_name, cohort=cohort, trained_on=trained_on, arms=list(arms), seeds=list(seeds),
                seconds=time.perf_counter() - started, evaluated_at=time.strftime('%Y-%m-%dT%H:%M:%S'),
                cohort_sha256=hashlib.sha256((stores.cohort_paths(cohort, data)['dataset'] / 'cohort.json')
                                             .read_bytes()).hexdigest(),
                rows=int(frame.eligible.sum()),
                positives={k: int(frame[frame.eligible][f'y_{k}'].sum()) for k in HORIZONS})
    marker.write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


# --------------------------------------------------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build')
    b.add_argument('--cohorts', nargs='+', required=True)
    b.add_argument('--methods', nargs='+', required=True)
    b.add_argument('--workers', type=int, default=16)
    t = sub.add_parser('train')
    t.add_argument('--cohort', choices=TRAIN_COHORTS, required=True)
    t.add_argument('--arms', nargs='+', required=True)
    t.add_argument('--seeds', type=int, nargs='+', default=list(SCREEN_SEEDS))
    sub.add_parser('screen')
    s = sub.add_parser('score')
    s.add_argument('--set', choices=tuple(EVAL_SETS), required=True)
    s.add_argument('--arms', nargs='+', required=True)
    s.add_argument('--seeds', type=int, nargs='+', default=list(FULL_SEEDS))
    for p in sub.choices.values():
        p.add_argument('--karim', type=Path, default=None)
        p.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    karim = Path(args.karim or default_karim()).resolve()
    os.environ['SG_KARIM'] = str(karim)  # spawn workers put the pinned graph code first
    sys.path.insert(0, str(karim))
    memo_cache()
    if args.command == 'build':
        build(args.cohorts, args.methods, karim, args.data, args.workers)
    elif args.command == 'train':
        train(args.cohort, args.arms, args.seeds, karim, args.data)
    elif args.command == 'screen':
        screen(args.data)
    elif args.command == 'score':
        score(args.set, args.arms, args.seeds, karim, args.data)


if __name__ == '__main__':
    main()
