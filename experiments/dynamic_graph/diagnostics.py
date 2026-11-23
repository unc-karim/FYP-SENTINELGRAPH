"""Phase 2 diagnostics (D1-D4): why the R-GCN underperforms the static features on dynamic graphs.

Inputs are exactly what Karim's R-GCN sees: his per-step graph cache (``forecasting.rgcn`` / ``forecasting.native``
encoding: 38 node features, 8 relations, target node per protected resource) and his samples (rows, labels, split).
Karim's code is imported read-only from his worktree; nothing is trained except small probe classifiers, and
outputs go to ``.runtime/dynamic-graph/<cohort>/`` only.

- D1 reach: hop distance from the target resource to the rest of its graph (undirected, as the R-GCN propagates
  over relations and their inverses), and a k-hop probe: XGBoost on the R-GCN's node features summed per hop ring
  around the target, using rings 0..k. If test AP keeps rising beyond k = 2, two layers cannot see the signal.
- D2 size: graph size and decision step alone as scores (are they shortcuts?).
- D3 information: the probe with every ring (all the R-GCN's information, unlimited reach) against XGBoost on
  Karim's static blocks (A, B-struct, B-full and lin__ alone) on identical rows.
- D4 unseen targets: share of rows whose resource is not yet a node.

    python experiments/dynamic_graph/diagnostics.py --cohort scripted
    python experiments/dynamic_graph/diagnostics.py --cohort native
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
KARIM = ROOT / '.runtime/worktrees/karim'
HORIZONS = (1, 3, 5)
RINGS = 7  # rings 0..5 exact, ring 6 = 6 hops or more
COHORTS = {'scripted': ('.runtime/forecasting/samples', '.runtime/forecasting/graphs.pkl'),
           'native': ('.runtime/forecasting/native-samples', '.runtime/forecasting/native-samples/graphs_compact.pkl.gz')}


def karim_modules(path):
    sys.path.insert(0, str(path))
    import forecasting.experiment as experiment
    import forecasting.exporter as exporter
    import forecasting.rgcn as rgcn
    if Path(rgcn.__file__).resolve().parents[1] != Path(path).resolve():
        raise RuntimeError(f'imported forecasting from {rgcn.__file__}, not from {path}')
    return experiment, exporter, rgcn


def provenance(path, rgcn):
    """Which Karim code produced a result: worktree commit, dirty flag and graph encoding."""
    import subprocess
    git = lambda *a: subprocess.run(['git', '-C', str(path), *a], capture_output=True, text=True, check=True).stdout.strip()
    return dict(karim_commit=git('rev-parse', '--short', 'HEAD'), karim_dirty=bool(git('status', '--porcelain', '--', 'forecasting')),
                encoding=getattr(rgcn, 'ENCODING', 'rgcn-encoding/1'))


def tag(info):
    return info['encoding'].replace('/', '-')


def load_cache(path):
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rb') as stream:
        return pickle.load(stream)


def adjacency(graph):
    n = len(graph['x'])
    adj = [[] for _ in range(n)]
    for pairs in graph['edges'].values():
        for s, d in np.asarray(pairs).reshape(-1, 2):
            adj[s].append(d)
            adj[d].append(s)  # the R-GCN also propagates along each relation's inverse
    return adj


def distances(adj, source):
    dist = np.full(len(adj), -1, np.int32)
    dist[source] = 0
    queue = deque([source])
    while queue:
        u = queue.popleft()
        for v in adj[u]:
            if dist[v] < 0:
                dist[v] = dist[u] + 1
                queue.append(v)
    return dist


def ring_features(frame, cache, rgcn):
    """Per row: node features summed per hop ring (RINGS x NODE_DIM), unseen flag, size, distance summaries."""
    graphs = cache['graphs']
    dim = rgcn.NODE_DIM
    rings = np.zeros((len(frame), RINGS, dim), np.float32)
    info = np.zeros((len(frame), 7), np.float32)  # unseen, nodes, edges, eccentricity, reach2, unreachable, agents_far
    agent_col = 0  # node type one-hot: Agent, Activity, Information, Resource
    memory_cols = [4 + rgcn.ACTIVITY_KINDS.index(k) for k in ('memory_write', 'memory_read')]
    message_cols = [4 + rgcn.ACTIVITY_KINDS.index(k) for k in ('handoff', 'agent_message')]
    near = np.full((len(frame), 3), -1, np.float32)  # nearest agent / memory activity / message activity
    cache_adj = {}
    for i, (run, step, rid) in enumerate(frame[['run_id', 'decision_step', 'resource_id']].itertuples(index=False)):
        graph = graphs[run][step - 1]
        key = (run, step)
        if key not in cache_adj:
            cache_adj = {key: adjacency(graph)}  # rows are grouped by (run, step): keep one graph at a time
        adj = cache_adj[key]
        x = graph['x']
        t = graph['targets'].get(rid, -1)
        info[i, 1] = len(x)
        info[i, 2] = sum(len(np.asarray(p).reshape(-1, 2)) for p in graph['edges'].values())
        if t < 0:
            info[i, 0] = 1
            continue
        d = distances(adj, t)
        reach = d >= 0
        ring = np.minimum(d[reach], RINGS - 1)
        np.add.at(rings[i], ring, x[reach])
        info[i, 3] = d.max()
        info[i, 4] = (reach & (d <= 2)).sum() / len(x)
        info[i, 5] = (~reach).sum()
        agents = (x[:, agent_col] == 1) & reach
        info[i, 6] = (agents & (d > 2)).sum()
        for j, cols in enumerate(([agent_col], memory_cols, message_cols)):
            hit = reach & (x[:, cols].sum(1) > 0)
            near[i, j] = d[hit].min() if hit.any() else -1
    return rings, info, near


def weights(frame):
    w = 1.0 / frame.groupby('run_id').run_id.transform('size').to_numpy(float)
    return w / w.mean()


def probe_ap(X, frame, seeds=(7, 8, 9)):
    """XGBoost probe fit on train, AP on test per horizon (run-equal weights, censored rows dropped)."""
    from sklearn.metrics import average_precision_score
    from xgboost import XGBClassifier
    out = {}
    train, test = (frame.partition == 'train').to_numpy(), (frame.partition == 'test').to_numpy()
    for k in HORIZONS:
        y = frame[f'y_{k}'].to_numpy(float)
        tr, te = train & ~np.isnan(y), test & ~np.isnan(y)
        aps = []
        for seed in seeds:
            model = XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.8,
                                  colsample_bytree=0.8, random_state=seed, n_jobs=2, verbosity=0)
            model.fit(X[tr], y[tr].astype(int), sample_weight=weights(frame[tr]))
            aps.append(average_precision_score(y[te].astype(int), model.predict_proba(X[te])[:, 1],
                                               sample_weight=weights(frame[te])))
        out[f'k={k}'] = dict(mean=float(np.mean(aps)), sd=float(np.std(aps)), seeds=[float(a) for a in aps])
    return out


def single_score_ap(score, frame):
    from sklearn.metrics import average_precision_score
    test = (frame.partition == 'test').to_numpy()
    out = {}
    for k in HORIZONS:
        y = frame[f'y_{k}'].to_numpy(float)
        te = test & ~np.isnan(y)
        out[f'k={k}'] = dict(ap=float(average_precision_score(y[te].astype(int), score[te], sample_weight=weights(frame[te]))),
                             prevalence=float(np.average(y[te], weights=weights(frame[te]))))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=tuple(COHORTS), required=True)
    parser.add_argument('--karim', type=Path, default=KARIM)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    out = args.out or ROOT / '.runtime/dynamic-graph' / args.cohort
    out.mkdir(parents=True, exist_ok=True)
    experiment, exporter, rgcn = karim_modules(args.karim)
    samples, cache_path = (args.karim / p for p in COHORTS[args.cohort])
    started = time.perf_counter()
    frame = experiment.load(samples, transfer=False)
    frame = frame[frame.eligible].sort_values(['run_id', 'decision_step', 'resource_id']).reset_index(drop=True)
    cache = load_cache(cache_path)
    code = provenance(args.karim, rgcn)
    if cache.get('encoding', 'rgcn-encoding/1') != code['encoding']:
        raise RuntimeError(f'cache encoding {cache.get("encoding")!r} differs from the code ({code["encoding"]}); rebuild it')
    rings, info, near = ring_features(frame, cache, rgcn)
    report = dict(cohort=args.cohort, rows=len(frame), runs=int(frame.run_id.nunique()),
                  partitions=frame.partition.value_counts().to_dict(), **code,
                  feature_seconds=time.perf_counter() - started)
    pos3 = frame.y_3.to_numpy(float) == 1
    neg3 = frame.y_3.to_numpy(float) == 0
    seen = info[:, 0] == 0

    def describe(values, mask):
        v = values[mask]
        return dict(n=int(mask.sum()), median=float(np.median(v)) if len(v) else None,
                    p90=float(np.quantile(v, .9)) if len(v) else None)

    # D4 unseen targets
    report['D4_unseen'] = dict(all=float(info[:, 0].mean()), positives_k3=float(info[pos3, 0].mean()),
                               negatives_k3=float(info[neg3, 0].mean()))
    # D2 size and time as single scores
    report['D2_size'] = dict(nodes_positive_k3=describe(info[:, 1], pos3), nodes_negative_k3=describe(info[:, 1], neg3),
                             ap_nodes_alone=single_score_ap(info[:, 1], frame),
                             ap_step_alone=single_score_ap(frame.decision_step.to_numpy(float), frame))
    # D1 reach (seen targets only)
    report['D1_reach'] = dict(
        eccentricity_positive_k3=describe(info[:, 3], pos3 & seen), eccentricity_negative_k3=describe(info[:, 3], neg3 & seen),
        share_of_graph_within_2_hops_positive_k3=describe(info[:, 4], pos3 & seen),
        share_of_graph_within_2_hops_negative_k3=describe(info[:, 4], neg3 & seen),
        agents_beyond_2_hops_positive_k3=describe(info[:, 6], pos3 & seen),
        nearest_agent=describe(near[:, 0], (near[:, 0] >= 0) & pos3),
        nearest_memory_activity_positive_k3=describe(near[:, 1], (near[:, 1] >= 0) & pos3),
        nearest_message_activity_positive_k3=describe(near[:, 2], (near[:, 2] >= 0) & pos3),
        positives_with_memory_activity_beyond_2_hops=float(((near[:, 1] > 2) & pos3).sum() / max(1, (pos3 & seen).sum())),
        positives_with_message_activity_beyond_2_hops=float(((near[:, 2] > 2) & pos3).sum() / max(1, (pos3 & seen).sum())))
    # D1 probe: rings 0..k
    flat = lambda k: np.concatenate([rings[:, :k + 1].reshape(len(frame), -1), info[:, :1]], 1)
    report['D1_probe_rings'] = {f'rings_0_to_{k}' if k < RINGS - 1 else 'all_rings': probe_ap(flat(k), frame)
                                for k in range(RINGS)}
    # D3 information: Karim's static blocks on the same rows
    blocks = {'A_event': ('event',), 'B_struct': ('event', 'graph'), 'B_full': ('event', 'graph', 'graphx', 'lin'),
              'lin_only': ('lin',)}
    report['D3_static'] = {name: probe_ap(frame[exporter.feature_columns(frame.columns, b)].to_numpy(float), frame)
                           for name, b in blocks.items()}
    report['D3_all_rings_plus_lin'] = probe_ap(np.concatenate(
        [flat(RINGS - 1), frame[exporter.feature_columns(frame.columns, ('lin',))].to_numpy(float)], 1), frame)
    report['seconds'] = time.perf_counter() - started
    (out / f'diagnostics-{tag(code)}.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(json.dumps(report, indent=1))


if __name__ == '__main__':
    main()
