"""One pass per run through the team pipeline: events -> normalisation -> temporal provenance graph -> per-step audit
snapshot -> Karim's static row + R-GCN graph tensors + B1-original + B1r, cached per run.

    python experiments/forecasting_recovery/featurize.py --runs <runs.json> --out <sg>/fr/feat [--workers 24]

``runs.json`` is a list of ``{run_id, run_dir, policies, domain, cohort}``; ``policies`` is the trusted policy file
the registry comes from (the same file the runtime was given). For every decision step t exactly one snapshot
(``audit_graph_at(source, run, t)``) is built and every feature of t is computed from it, as
``context_features.pipeline.run_inputs`` does (checked by ``tests/forecasting_recovery``). No label, verifier output,
audit, ledger or content hash is read. The cache key is the run ID plus the code version (``CODE``); a stale entry is
recomputed, never mixed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

KEYS = ['run_id', 'decision_step', 'resource_id']


def code_version() -> str:
    files = ['context_features/binding.py', 'context_features/binding_registry.py', 'forecasting/exporter.py',
             'forecasting/rgcn.py', 'integration/graph_representation.py', 'event_normalization/__init__.py']
    h = hashlib.sha256()
    for f in files:
        p = ROOT / f
        h.update(f.encode() + b'\0' + (p.read_bytes().replace(b'\r\n', b'\n') if p.exists() else b'-'))
    return h.hexdigest()[:16]


CODE = code_version()


def featurize_run(run_dir: Path, registry) -> dict:
    import numpy as np
    import pandas as pd
    from context_features import binding as B, binding_registry as BR
    from forecasting.exporter import step_features
    from forecasting.rgcn import encode
    from integration.graph_representation import audit_graph_at, build_run, open_source
    t0 = time.perf_counter()
    source = open_source(Path(run_dir) / 'events.jsonl')
    run = build_run(source)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    rows, graphs, b1, b1r = [], [], [], []
    for step in range(1, len(cutoffs) + 1):
        audit = audit_graph_at(source, run, step)
        rows += step_features(audit, step, cutoffs[:step], registry)
        graphs.append(encode(audit, step, cutoffs[:step], registry))
        b1 += B.step_rows(audit, step, cutoffs[:step], registry)
        b1r += BR.step_rows(audit, step, cutoffs[:step], registry)
    run_id = source.run_id
    frame = pd.DataFrame([dict(run_id=run_id, **r) for r in rows])
    out = dict(code=CODE, run_id=run_id, steps=len(cutoffs), frame=frame, graphs=graphs, registry=registry,
               seconds=time.perf_counter() - t0)
    for name, table, cols in (('b1', b1, B.COLUMNS), ('b1r', b1r, BR.COLUMNS)):
        t = pd.DataFrame([dict(run_id=run_id, **r) for r in table])
        out[name] = frame[KEYS].merge(t, on=KEYS, how='left', validate='one_to_one')[list(cols)].to_numpy(np.float32)
        if np.isnan(out[name]).any():
            raise ValueError(f'{run_dir}: {name} rows do not cover the static rows')
    return out


def _task(item):
    run, out = item
    path = Path(out) / f"{run['run_id']}.pkl"
    if path.exists():
        try:
            with path.open('rb') as f:
                if pickle.load(f)['code'] == CODE:
                    return run['run_id'], 'cached', 0.0
        except Exception:  # noqa: BLE001  (a torn write is recomputed)
            pass
    from context_features.binding_registry import registry_with_policy
    registry = registry_with_policy(run['policies'])
    try:
        rec = featurize_run(Path(run['run_dir']), registry)
    except Exception as error:  # noqa: BLE001
        return run['run_id'], f'error: {type(error).__name__}: {error}', 0.0
    if rec['run_id'] != run['run_id']:
        return run['run_id'], f"error: events carry run id {rec['run_id']}", 0.0
    tmp = path.with_suffix('.tmp')
    with tmp.open('wb') as f:
        pickle.dump(rec, f, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(path)
    return run['run_id'], 'ok', rec['seconds']


def featurize(runs: list[dict], out: Path, workers: int = 24) -> dict:
    import multiprocessing as mp
    out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with mp.get_context('spawn').Pool(workers) as pool:
        results = pool.map(_task, [(r, str(out)) for r in runs], chunksize=1)
    status = {}
    for rid, s, _ in results:
        status[s if not s.startswith('error') else 'error'] = status.get(s if not s.startswith('error') else 'error', 0) + 1
    errors = [(rid, s) for rid, s, _ in results if s.startswith('error')]
    return dict(code=CODE, runs=len(runs), status=status, errors=errors, seconds=time.perf_counter() - started,
                run_seconds=sum(t for *_, t in results))


def load(run_id: str, feat: Path) -> dict:
    with (Path(feat) / f'{run_id}.pkl').open('rb') as f:
        rec = pickle.load(f)
    if rec['code'] != CODE:
        raise SystemExit(f'{run_id}: cached features from code {rec["code"]}, current {CODE}; re-run featurize')
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--runs', type=Path, help='runs.json')
    ap.add_argument('--sessions', type=Path, help='a recovery cohort sessions.json (label.py) instead of --runs')
    ap.add_argument('--policies', type=Path, help='with --sessions: the trusted policy snapshot of that cohort')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--workers', type=int, default=24)
    args = ap.parse_args()
    if args.sessions:
        runs = [dict(run_id=s['run_id'], run_dir=str((ROOT / s['run_dir']).resolve()), policies=str(args.policies), cohort=s['cohort'])
                for s in json.loads(args.sessions.read_text(encoding='utf-8'))]
    else:
        runs = json.loads(args.runs.read_text(encoding='utf-8'))
    report = featurize(runs, args.out, args.workers)
    print(json.dumps({k: v for k, v in report.items() if k != 'errors'}, indent=1), len(report['errors']), 'errors')
    for e in report['errors'][:20]:
        print(e)


if __name__ == '__main__':
    main()
