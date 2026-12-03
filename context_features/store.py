"""Context store: per (run, decision step), which graph nodes carry which context vector.

Built by :func:`build` from the same events and the same graph code that produced the R-GCN graph cache, and
checked against that cache node-for-node before anything is written:

- every step's snapshot has exactly as many nodes as the cached graph, and
- Karim's own ``forecasting.rgcn.encode`` on that snapshot reproduces the cached node features exactly,

so node index *i* in the store is node *i* of the tensor the R-GCN reads. The store header pins the schema,
extractor, scrubber, method, encoder fingerprint, graph encoding and a digest of the graph cache; a store built under
anything else is refused at load time.

    python -m context_features.store build --cohort native --method none
"""
from __future__ import annotations

import argparse
import gzip
import os
import hashlib
import json
import pickle
import sys
import time
from pathlib import Path

import numpy as np

from context_features.schema import ContextSchemaError, check_header, header
from context_features.scrub import SCRUBBER_VERSION

ROOT = Path(__file__).resolve().parents[1]
# Cohort data (events, samples, graph caches) live outside git; a short path keeps Windows paths under MAX_PATH.
DATA = Path(os.environ.get('SG_CONTEXT_DATA') or (ROOT.parents[2] if ROOT.parent.name == 'worktrees' else ROOT)
            / '.runtime/sg')


COHORTS = ('native', 'scripted', 'unseen', 'hn-train', 'hn-final', 'b2-train', 'b2-final', 'b2g-final', 'b2g-smoke',
           'hn-para', 'w10-final', 'w10-smoke', 'para-smoke')


def cohort_paths(cohort: str, data: Path = DATA) -> dict:
    """Where each cohort's events, samples and graph cache live (built by Karim's and Hassan's documented commands)."""
    if cohort == 'native':
        return dict(dataset=data / 'native-final', samples=data / 'native-samples',
                    graphs=data / 'native-samples/graphs_compact.pkl.gz')
    if cohort == 'scripted':
        return dict(dataset=data / 'cohort', samples=data / 'samples', graphs=data / 'graphs.pkl')
    if cohort == 'unseen':  # unseen-phrasing evaluation cohort (context_features.unseen.cohort); scripted runtime
        return dict(dataset=data / 'uw/cohort', samples=data / 'uw/samples', graphs=data / 'uw/graphs.pkl')
    if cohort in ('hn-train', 'hn-final', 'b2-train', 'b2-final', 'b2g-final', 'b2g-smoke',
                  'hn-para', 'w10-final', 'w10-smoke', 'para-smoke'):  # hardneg / lineage / paraphrase cohort layouts
        return dict(dataset=data / cohort / 'cohort', samples=data / cohort / 'samples', graphs=data / cohort / 'graphs.pkl')
    raise ValueError(cohort)


def run_paths(cohort: str, dataset: Path) -> list[Path]:
    """The scored runs, selected exactly as Karim's graph caching selects them."""
    if cohort == 'native':
        manifest = json.loads((dataset / 'dataset_manifest.json').read_text(encoding='utf-8'))
        return [dataset / g['path'] / r['path'] / 'events.jsonl' for g in manifest['groups'] for r in g['runs']]
    runs = json.loads((dataset / 'cohort.json').read_text())['runs']
    return [dataset / e['experiment_dir'] / e['run_dir'] / 'events.jsonl' for e in runs if e['status'] == 'success']


def load_cache(path: Path) -> dict:
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rb') as stream:
        return pickle.load(stream)


def cache_digest(cache: dict) -> str:
    """Digest of every cached graph's node features and edge lists (node order included)."""
    h = hashlib.sha256(str(cache.get('encoding')).encode())
    for run in sorted(cache['graphs']):
        h.update(run.encode())
        for g in cache['graphs'][run]:
            h.update(np.ascontiguousarray(np.asarray(g['x'], np.float16)).tobytes())
            for rel in sorted(g['edges']):
                h.update(rel.encode())
                h.update(np.ascontiguousarray(np.asarray(g['edges'][rel], np.int64)).tobytes())
    return h.hexdigest()


def _x_digest(x) -> str:
    return hashlib.sha256(np.ascontiguousarray(np.asarray(x, np.float16)).tobytes()).hexdigest()


def _scope(method) -> str:
    """'messages' (the default contract) or 'structured' (opt-in: context_features.structured)."""
    return getattr(method, 'scope', 'messages')


def _run_task(task):
    """One run: context items (from the last snapshot) and, per step, node slots plus the alignment evidence."""
    from forecasting.rgcn import encode
    from integration.graph_representation import audit_graph_at, build_run, open_source
    from context_features.extract import node_slots
    path, scope = task if isinstance(task, tuple) else (task, 'messages')
    if scope == 'structured':
        from context_features.structured import structured_items as context_items
    else:
        from context_features.extract import context_items
    source = open_source(path)
    run = build_run(source)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    audits = [audit_graph_at(source, run, s) for s in range(1, len(cutoffs) + 1)]
    items = context_items(audits[-1])
    by_node = {node: it for it in items for node, _ in it.nodes}
    steps = []
    for s, audit in enumerate(audits, 1):
        for it in context_items(audit):  # prefix consistency: an item seen at step s is the same at the last step
            last = by_node.get(it.nodes[0][0])
            if last is None or (last.text, last.seq, last.event_type) != (it.text, it.seq, it.event_type)                     or not set(it.nodes) <= set(last.nodes):
                raise RuntimeError(f'{path}: context item changed between step {s} and the last step')
        nodes, owners = node_slots(audit, items)
        if any(items[j].seq > cutoffs[s - 1] for j in owners):
            raise RuntimeError(f'{path}: step {s} attaches an item observed after its cutoff')
        x = encode(audit, s, cutoffs[:s], [])['x']
        steps.append((len(audit['nodes']), np.asarray(nodes, np.int32), np.asarray(owners, np.int32), _x_digest(x)))
    return source.run_id, items, steps


def expected_header(method, cohort: str, cache: dict, graph_code: dict) -> dict:
    scope = {}
    if _scope(method) == 'structured':
        from context_features.structured import STRUCTURED_EVENTS, STRUCTURED_EXTRACTOR_VERSION
        scope = dict(extractor=STRUCTURED_EXTRACTOR_VERSION, permitted_events=STRUCTURED_EVENTS)
    return header(method=method.name, method_version=method.version, encoder=method.fingerprint(), dim=method.dim,
                  scrubber=SCRUBBER_VERSION, cohort=cohort, cache_digest=cache_digest(cache), graph_code=graph_code,
                  **scope)


def extract(cohort: str, scope: str = 'messages', workers: int = 8, data: Path = DATA, limit: int | None = None):
    """Per-run context items and step slots of a cohort (the extraction half of ``build``), with its wall time."""
    import multiprocessing as mp
    events = run_paths(cohort, cohort_paths(cohort, data)['dataset'])[:limit]
    started = time.perf_counter()
    with mp.get_context('spawn').Pool(workers) as pool:
        results = pool.map(_run_task, [(str(p), scope) for p in events], chunksize=2)
    return results, time.perf_counter() - started


def build(cohort: str, method, karim: Path, out: Path, workers: int = 8, data: Path = DATA, limit: int | None = None,
          extracted=None):
    """``extracted``: the (results, seconds) of an earlier ``extract`` call with this method's scope, so several
    methods of one scope can share one extraction pass (identical output)."""
    from context_features.train import karim_provenance
    paths = cohort_paths(cohort, data)
    cache = load_cache(paths['graphs'])
    results, extract_seconds = extracted or extract(cohort, _scope(method), workers, data, limit)
    # Alignment with the R-GCN cache, node for node.
    mismatched = []
    for run_id, _, steps in results:
        cached = cache['graphs'].get(run_id)
        if cached is None or len(cached) != len(steps):
            mismatched.append((run_id, 'steps'))
            continue
        for s, (n, _, _, digest) in enumerate(steps):
            if len(cached[s]['x']) != n or _x_digest(cached[s]['x']) != digest:
                mismatched.append((run_id, s + 1))
    if mismatched:
        raise ContextSchemaError(f'{len(mismatched)} run/steps do not match the R-GCN graph cache, e.g. {mismatched[:3]}')
    histories, owners = [], []
    for r, (run_id, items, _) in enumerate(results):
        for j in range(len(items)):
            histories.append(tuple(items[:j + 1]))
            owners.append((r, j))
    started = time.perf_counter()
    table = method.represent(histories) if getattr(method, 'attaches', True) else np.zeros((len(histories), method.dim), np.float32)
    method_seconds = time.perf_counter() - started
    if table.shape != (len(histories), method.dim) or not np.isfinite(table).all():
        raise ContextSchemaError(f'method {method.name} returned {table.shape}, expected ({len(histories)}, {method.dim})')
    offsets, runs, offset = {}, {}, 0
    for run_id, items, steps in results:
        attach = getattr(method, 'attaches', True)
        runs[run_id] = [(n, nodes if attach else nodes[:0], (owners_ + offset) if attach else owners_[:0])
                        for n, nodes, owners_, _ in steps]
        offset += len(items)
    head = expected_header(method, cohort, cache, karim_provenance(karim))
    stats = dict(runs=len(results), steps=sum(len(s) for _, _, s in results), items=len(histories),
                 attached_node_slots=int(sum(len(n) for v in runs.values() for _, n, _ in v)),
                 extract_seconds=extract_seconds, method_seconds=method_seconds,
                 method_seconds_per_item=method_seconds / max(len(histories), 1), method_stats=method.stats,
                 method_cost=getattr(method, 'cost', lambda: {})())
    out.mkdir(parents=True, exist_ok=True)
    store = dict(header=head, table=table.astype(np.float32), runs=runs, stats=stats)
    with gzip.open(out / 'store.pkl.gz', 'wb', compresslevel=6) as stream:
        pickle.dump(store, stream, protocol=5)
    (out / 'store_header.json').write_text(json.dumps(dict(head, stats=stats), indent=1, default=float))
    with (out / 'items.jsonl').open('w', encoding='utf-8') as stream:  # audit trail of the encoder inputs
        for run_id, items, _ in results:
            for j, it in enumerate(items):
                stream.write(json.dumps(dict(run_id=run_id, item=j, seq=it.seq, event_type=it.event_type,
                                             roles=sorted({r for _, r in it.nodes}), text=it.text)) + '\n')
    return store


def load(path: Path, method, cohort: str, cache: dict, karim: Path) -> dict:
    """A store, only if it was built under exactly the current contract and graph cache."""
    from context_features.train import karim_provenance
    with gzip.open(Path(path) / 'store.pkl.gz', 'rb') as stream:
        store = pickle.load(stream)
    expected = expected_header(method, cohort, cache, karim_provenance(karim))
    check_header(store.get('header'), expected)
    for run_id, graphs in cache['graphs'].items():
        steps = store['runs'].get(run_id)
        if steps is None or [n for n, _, _ in steps] != [len(g['x']) for g in graphs]:
            raise ContextSchemaError(f'context store does not cover run {run_id} step for step')
    return store


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('build',))
    parser.add_argument('--cohort', choices=COHORTS, required=True)
    parser.add_argument('--method', required=True)
    parser.add_argument('--karim', type=Path, default=ROOT.parent / 'karim' if ROOT.parent.name == 'worktrees'
                        else ROOT / '.runtime/worktrees/karim')
    parser.add_argument('--data', type=Path, default=DATA)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--limit', type=int, help='first N runs only (smoke test)')
    args = parser.parse_args()
    sys.path.insert(0, str(args.karim))  # the graph code that built the R-GCN cache (read-only)
    from context_features.methods import load as load_method
    method = load_method(args.method)
    out = args.data / 'context' / args.cohort / args.method
    store = build(args.cohort, method, args.karim, out, args.workers, args.data, args.limit)
    print(json.dumps(store['stats'], indent=1, default=float))


if __name__ == '__main__':
    main()
