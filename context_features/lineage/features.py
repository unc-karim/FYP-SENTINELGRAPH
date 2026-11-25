"""B2 feature tables (``sg-content-lineage/0.1``): four columns per (run, decision step, protected resource).

One pass per run: the normalised events (Activity nodes of the run's audit graph, in ``available_seq`` order) are fed
to a :class:`tracker.LineageTracker` once each; at every decision-step cutoff (Karim's decision clock) the four
features of every registry resource are read from the tracker's state. The rows are exactly Karim's static rows
(``KEYS``); ``load`` refuses a table built from another export, measure, evidence class or version.

Per-event update and per-step read latencies are recorded during the build (``latency.npz``).

    python -m context_features.lineage.features build --cohort b2-train --workers 12
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from context_features.lineage.content import CONTENT_VERSION, version as content_version
from context_features.lineage.observer import OBSERVER_VERSION, ContentAccess, ContentObserver
from context_features.lineage.tracker import COLUMNS, TRACKER_VERSION, LineageTracker, columns

LINEAGE_SCHEMA = 'sg-content-lineage/0.1'
VERSION = f'{TRACKER_VERSION}+{CONTENT_VERSION}+{OBSERVER_VERSION}'


def version(measure: str) -> str:
    """Table version; ``VERSION`` (unchanged) for the content/1 measures, so existing tables stay valid."""
    return f'{TRACKER_VERSION}+{content_version(measure)}+{OBSERVER_VERSION}'
KEYS = ['run_id', 'decision_step', 'resource_id']


def activities(graph) -> list[dict]:
    acts = [n['attrs'] for n in graph['nodes'] if n['type'] == 'Activity']
    return sorted(acts, key=lambda a: int(a['available_seq']))


def stream(acts, cutoffs, rids, tracker: LineageTracker, timings: dict | None = None):
    """Feed ``acts`` (sorted) and yield ``(step, [features of each rid])`` at every cutoff."""
    i, n = 0, len(acts)
    clock = time.perf_counter
    for step, cut in enumerate(cutoffs, 1):
        while i < n and int(acts[i]['available_seq']) <= cut:
            t = clock()
            tracker.update(acts[i])
            if timings is not None:
                timings['update'].append(clock() - t)
            i += 1
        t = clock()
        feats = tracker.step_features(rids)
        if timings is not None:
            timings['read'].append(clock() - t)
        yield step, feats


def run_rows(events_path, registry, cohort, measure='value', restricted=True):
    from integration.graph_representation import FULL as FULL_CUTOFF, decision_clock, open_source
    timings = dict(update=[], read=[])
    t0 = time.perf_counter()
    source = open_source(Path(events_path))
    snap = source.snapshot(FULL_CUTOFF)
    t_snap = time.perf_counter() - t0
    cutoffs = [b['available_seq'] for b in decision_clock(snap, source.locator)['boundaries']]
    acts = activities(snap['graph'])
    if isinstance(registry, dict):  # per-run registries (native: the resources each run's static rows cover)
        registry = registry.get(source.run_id, [])
    rids = [e['resource_id'] for e in registry]
    tracker = LineageTracker(ContentObserver(ContentAccess.grant(cohort, restricted), approx=measure == 'approx'),
                             measure)
    cols = columns(measure)
    rows = []
    for step, feats in stream(acts, cutoffs, rids, tracker, timings):
        for rid, f in zip(rids, feats):
            rows.append(dict(run_id=source.run_id, decision_step=step, resource_id=rid, **dict(zip(cols, f))))
    stats = dict(events=len(acts), steps=len(cutoffs), snapshot_s=t_snap, versions=len(tracker.versions),
                 sources=len(tracker.sources))
    return rows, np.asarray(timings['update'], np.float64), np.asarray(timings['read'], np.float64), stats


def _task(item):
    path, registry, karim, cohort, measure, restricted = item
    if karim not in sys.path:
        sys.path.insert(0, karim)
    return run_rows(path, registry, cohort, measure, restricted)


def run_registries(registry, keys: pd.DataFrame):
    """The registry as a list when every run carries every entry (generated cohorts), else per run: the entries for
    the resources that run's static rows cover, in registry order (Hassan's native cohort registers resources per
    group, and the same id can appear in several groups)."""
    ids = [e['resource_id'] for e in registry]
    if len(set(ids)) == len(ids) and keys.groupby('run_id').resource_id.nunique().eq(len(ids)).all():
        return registry
    first = {}
    for e in registry:
        first.setdefault(e['resource_id'], e)
    out = {}
    for run, rids in keys.groupby('run_id').resource_id:
        wanted = set(rids)
        out[run] = [first[r] for r in dict.fromkeys(e['resource_id'] for e in registry) if r in wanted]
    return out


def table_dir(data: Path, cohort: str, measure: str, restricted: bool) -> Path:
    suffix = '' if (measure == 'value' and restricted) else f'-{measure}' + ('' if restricted else '-permitted')
    return data / 'context' / cohort / f'lineage{suffix}'


def build(cohort, karim: Path, data: Path, workers=8, measure='value', restricted=True) -> pd.DataFrame:
    import multiprocessing as mp
    from context_features import store as stores
    ContentAccess.grant(cohort, restricted)  # refuse before any work
    paths = stores.cohort_paths(cohort, data)
    manifest = json.loads((paths['samples'] / 'manifest.json').read_text())
    registry = manifest['registry']
    events = stores.run_paths(cohort, paths['dataset'])
    registry = run_registries(registry, pd.read_parquet(paths['samples'] / 'features.parquet', columns=KEYS))
    started = time.perf_counter()
    with mp.get_context('spawn').Pool(workers) as pool:
        parts = pool.map(_task, [(str(p), registry, str(karim), cohort, measure, restricted) for p in events],
                         chunksize=2)
    seconds = time.perf_counter() - started
    table = pd.DataFrame([r for rows, *_ in parts for r in rows])
    features = pd.read_parquet(paths['samples'] / 'features.parquet', columns=KEYS)
    joined = features.merge(table, on=KEYS, how='left', validate='one_to_one')
    cols = list(columns(measure))
    if joined[cols].isna().any().any() or len(table) != len(features):
        raise SystemExit(f'lineage rows do not match the static rows ({len(table)} vs {len(features)})')
    out = table_dir(data, cohort, measure, restricted)
    out.mkdir(parents=True, exist_ok=True)
    joined.to_parquet(out / 'lineage.parquet', index=False)
    upd = np.concatenate([u for _, u, _, _ in parts]) if parts else np.zeros(0)
    rd = np.concatenate([r for _, _, r, _ in parts]) if parts else np.zeros(0)
    stats = pd.DataFrame([s for *_, s in parts])
    np.savez_compressed(out / 'latency.npz', update=upd, read=rd, snapshot=stats.snapshot_s.to_numpy(),
                        events=stats.events.to_numpy(), steps=stats.steps.to_numpy())
    q = lambda a, p: float(np.percentile(a, p) * 1e6) if len(a) else None
    header = dict(schema=LINEAGE_SCHEMA, version=version(measure), measure=measure, evidence=ContentAccess.grant(
        cohort, restricted).evidence, cohort=cohort, columns=cols, rows=len(joined), runs=len(events),
        seconds=round(seconds, 1), workers=workers,
        samples_manifest_sha256=hashlib.sha256((paths['samples'] / 'manifest.json').read_bytes()).hexdigest(),
        means={c: float(joined[c].mean()) for c in cols},
        latency_us=dict(update_p50=q(upd, 50), update_p95=q(upd, 95), update_max=q(upd, 100), read_p50=q(rd, 50),
                        read_p95=q(rd, 95), events=int(len(upd)), reads=int(len(rd))),
        tracker_seconds_total=float(upd.sum() + rd.sum()), snapshot_seconds_total=float(stats.snapshot_s.sum()))
    (out / 'lineage_header.json').write_text(json.dumps(header, indent=1))
    return joined


def load(cohort: str, data: Path, frame: pd.DataFrame, measure='value', restricted=True) -> np.ndarray:
    """The B2 columns of ``frame[eligible]`` in the order Karim's ``train`` iterates; refuses gaps."""
    from context_features import store as stores
    paths = stores.cohort_paths(cohort, data)
    path = table_dir(data, cohort, measure, restricted)
    header = json.loads((path / 'lineage_header.json').read_text())
    digest = hashlib.sha256((paths['samples'] / 'manifest.json').read_bytes()).hexdigest()
    if header['schema'] != LINEAGE_SCHEMA or header['version'] != version(measure) or header['measure'] != measure \
            or header['samples_manifest_sha256'] != digest:
        raise SystemExit(f'lineage table of {cohort} is stale or from another export; rebuild it')
    table = pd.read_parquet(path / 'lineage.parquet')
    rows = frame[frame.eligible].reset_index(drop=True)[KEYS]
    joined = rows.merge(table, on=KEYS, how='left', validate='one_to_one')
    cols = list(columns(measure))
    if len(joined) != len(rows) or joined[cols].isna().any().any():
        raise SystemExit(f'lineage table of {cohort} does not cover every eligible row')
    return joined[cols].to_numpy(np.float32)


def main():
    from context_features import store as stores
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('build',))
    parser.add_argument('--cohort', choices=stores.COHORTS, required=True)
    parser.add_argument('--karim', type=Path, default=stores.ROOT.parent / 'karim' if stores.ROOT.parent.name == 'worktrees'
                        else stores.ROOT / '.runtime/worktrees/karim')
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--measure', default='value')
    parser.add_argument('--permitted-only', action='store_true', help='no restricted payloads (memory versions only)')
    args = parser.parse_args()
    sys.path.insert(0, str(args.karim))
    table = build(args.cohort, args.karim, args.data, args.workers, args.measure, not args.permitted_only)
    print(json.dumps({c: float(table[c].mean()) for c in columns(args.measure)}, indent=1), len(table), 'rows')


if __name__ == '__main__':
    main()
