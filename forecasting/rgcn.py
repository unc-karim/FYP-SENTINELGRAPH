"""Method C proof of concept: a resource-conditioned R-GCN on decision-step provenance prefixes (report eq. 3.5).

Each decision step's graph is the audit-graph snapshot rebuilt at that cutoff (``audit_graph_at``), never a trimmed
final graph. Node inputs are generic and observable at the cutoff: node type, activity kind, information kind,
resource namespace, the logical action's status at the cutoff and relative recency. Relations are the audit
relations plus typed inverses marked derived (for propagation only) and self-loops. The head concatenates the target
resource's embedding (zeros plus a flag when it is not yet in the graph), mean-pooled prefix context and the
resource type, then an MLP gives one logit per horizon. Small and CPU-only: 2 layers, 32 hidden units.

Encoding ``rgcn-encoding/2`` (fixes over the first version, which caches record so the two never mix):
- an Activity's kind is its ``event_type`` (version 1 read ``attrs['kind']``, which Activities do not have, so every
  activity was encoded as "other");
- ``SENT_TO`` is split by delivery: ``SENT_TO_EMITTED`` (sender side, unconfirmed) and ``SENT_TO_ACCEPTED`` (receiver
  accepted the exact output), so an attempt is never read as a delivery;
- a target resource is matched on (namespace, identifier) and an ambiguous match is an error;
- the last node column marks an Activity whose logical action is unresolved at the cutoff (pending or unknown).

Options (``RGCNVariant``, Leen's Phase 3 decision, docs/models/DYNAMIC-GRAPH-INPUT.md): ``--e6`` trains E6-L4-static
(4 layers, residuals from the 2nd layer, static B-full features next to the graph embedding); report it over seeds
7-11. Without options the original 2-layer model and its output files are unchanged.

    python -m forecasting.rgcn graphs     # cache per-step graph tensors (.runtime/forecasting/graphs.pkl)
    python -m forecasting.rgcn train      # train/evaluate; writes predictions/C_RGCN.parquet
    python -m forecasting.rgcn train --e6 --seeds 7 8 9 10 11 --out <dir>   # writes <dir>/rgcn-L4-res-static/
"""
from __future__ import annotations

import argparse
import json
import pickle
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from common.config.settings import ROOT
from forecasting.exporter import HORIZONS
from forecasting.projection import inconsistency_rate, project

ENCODING = 'rgcn-encoding/2'
RELATIONS = ('ACTED_BY', 'USED', 'GENERATED', 'READ_FROM', 'WROTE_TO', 'SENT_TO_EMITTED', 'SENT_TO_ACCEPTED', 'TARGETED',
             'HAS_VERSION')
ACTIVITY_KINDS = ('tool_call', 'authorization_check', 'tool_execution_started', 'resource_read', 'resource_write',
                  'tool_result', 'model_request_started', 'model_request_completed', 'memory_write', 'memory_read',
                  'handoff', 'agent_message', 'final_response', 'user_message', 'run_started', 'run_completed')
INFO_KINDS = ('input_artifact', 'output_artifact', 'memory_version')
NAMESPACES = ('file', 'db', 'memory', 'mailbox', 'api', 'web', 'agent')
STATUSES = ('succeeded', 'failed', 'denied', 'not_found')
RTYPES = ('file', 'database')
NODE_DIM = 4 + len(ACTIVITY_KINDS) + 1 + len(INFO_KINDS) + 1 + len(NAMESPACES) + len(STATUSES) + 2
RECENCY, UNRESOLVED = NODE_DIM - 2, NODE_DIM - 1  # last two columns
UNRESOLVED_STATUSES = ('pending', 'unknown')


def relation_of(edge):
    """Encoded relation of an audit edge; SENT_TO by its recorded delivery (never guessed)."""
    if edge['relation'] != 'SENT_TO':
        return edge['relation']
    delivery = edge.get('delivery')
    if delivery == 'confirmed':
        return 'SENT_TO_ACCEPTED'
    if delivery == 'unconfirmed':
        return 'SENT_TO_EMITTED'
    raise ValueError(f'SENT_TO edge {edge.get("id")} has delivery {delivery!r}; not classified')


def positive_rate(y, known, train):
    """Share of positive labels among the TRAIN rows' known labels (all horizons pooled)."""
    train_known = known[train]
    return float((y[train] * train_known).sum() / train_known.sum().clamp(min=1))
KEYS = ['run_id', 'decision_step', 'resource_id']


def encode(audit, step, cutoffs, registry):
    """One prefix -> (node features, edges per relation, target node index per protected resource)."""
    nodes = audit['nodes']
    index = {n['id']: i for i, n in enumerate(nodes)}
    action_status = {a['id']: a['status'] if a['completed_at_seq'] is not None else 'pending' for a in audit['actions']}
    status_of = {m['activity_id']: action_status.get(m['logical_action_id']) for m in audit['event_mapping']}
    x = np.zeros((len(nodes), NODE_DIM), np.float32)
    offsets = np.cumsum([0, 4, len(ACTIVITY_KINDS) + 1, len(INFO_KINDS) + 1, len(NAMESPACES), len(STATUSES)])
    first_step = lambda seq: next((i for i, c in enumerate(cutoffs, 1) if seq <= c), step)
    for i, n in enumerate(nodes):
        x[i, ('Agent', 'Activity', 'Information', 'Resource').index(n['type'])] = 1
        kind = n['attrs'].get('kind')
        if n['type'] == 'Activity':
            kind = n['attrs'].get('event_type') or n.get('label')  # Activities carry event_type, not kind
            x[i, offsets[1] + (ACTIVITY_KINDS.index(kind) if kind in ACTIVITY_KINDS else len(ACTIVITY_KINDS))] = 1
            status = status_of.get(n['id'])
            if status in STATUSES:
                x[i, offsets[4] + STATUSES.index(status)] = 1
            elif status in UNRESOLVED_STATUSES:
                x[i, UNRESOLVED] = 1
        elif n['type'] == 'Information':
            x[i, offsets[2] + (INFO_KINDS.index(kind) if kind in INFO_KINDS else len(INFO_KINDS))] = 1
        elif n['type'] == 'Resource':
            rid = n['attrs']['resource_id']
            ns = 'memory' if n['attrs'].get('namespace') == 'memory' else rid.split(':', 1)[0] if ':' in rid else None
            if ns in NAMESPACES:
                x[i, offsets[3] + NAMESPACES.index(ns)] = 1
        seq = (n.get('time') or {}).get('available_seq')
        if seq is not None:
            x[i, RECENCY] = min(step - first_step(seq), 20) / 20.0
    edges = {r: [] for r in RELATIONS}
    for e in audit['edges']:
        relation = relation_of(e)
        if relation in edges and e['source'] in index and e['target'] in index:
            edges[relation].append((index[e['source']], index[e['target']]))
    targets = {}
    for entry in registry:
        identity = (entry.get('resource_namespace'), entry['resource_id'])
        hit = [i for i, n in enumerate(nodes) if n['type'] == 'Resource'
               and (n['attrs'].get('namespace'), n['attrs']['resource_id']) == identity]
        if len(hit) > 1:
            raise ValueError(f'resource {identity} names {len(hit)} Resource nodes')
        targets[entry['resource_id']] = hit[0] if hit else -1
    return dict(x=x, edges={r: np.array(v, np.int64).reshape(-1, 2) for r, v in edges.items()}, targets=targets)


def _graph_task(item):
    from integration.graph_representation import audit_graph_at, build_run, open_source
    root, entry, registry = item
    path = Path(root) / entry['experiment_dir'] / entry['run_dir'] / 'events.jsonl'
    source = open_source(path)
    run = build_run(source)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    return run['run_id'], [encode(audit_graph_at(source, run, s), s, cutoffs[:s], registry) for s in range(1, len(cutoffs) + 1)]


def cache_graphs(cohort: Path, samples: Path, out: Path, workers=8):
    import multiprocessing as mp
    registry = json.loads((samples / 'manifest.json').read_text())['registry']
    runs = [(str(cohort), e, registry) for e in json.loads((cohort / 'cohort.json').read_text())['runs'] if e['status'] == 'success']
    started = time.perf_counter()
    with mp.get_context('spawn').Pool(workers) as pool:
        graphs = dict(pool.map(_graph_task, runs, chunksize=4))
    out.write_bytes(pickle.dumps(dict(graphs=graphs, registry=registry, encoding=ENCODING,
                                      seconds=time.perf_counter() - started)))
    return out


class RGCNLayer(torch.nn.Module):
    def __init__(self, dim_in, dim_out, relations):
        super().__init__()
        self.self_loop = torch.nn.Linear(dim_in, dim_out)
        self.rel = torch.nn.Parameter(torch.randn(relations, dim_in, dim_out) * (1.0 / dim_in ** 0.5))

    def forward(self, h, edge_lists):
        out = self.self_loop(h)
        for r, (src, dst) in enumerate(edge_lists):
            if len(src) == 0:
                continue
            msg = h[src] @ self.rel[r]
            agg = h.new_zeros(h.shape[0], msg.shape[1]).index_add_(0, dst, msg)
            deg = h.new_zeros(h.shape[0]).index_add_(0, dst, h.new_ones(len(dst))).clamp(min=1).unsqueeze(1)
            out = out + agg / deg  # c_{v,r} = |N_r(v)|
        return torch.relu(out)


class RGCN(torch.nn.Module):
    def __init__(self, hidden=32):
        super().__init__()
        relations = 2 * len(RELATIONS)
        self.l1, self.l2 = RGCNLayer(NODE_DIM, hidden, relations), RGCNLayer(hidden, hidden, relations)
        self.head = torch.nn.Sequential(torch.nn.Linear(2 * hidden + 1 + len(RTYPES), hidden), torch.nn.ReLU(),
                                        torch.nn.Linear(hidden, len(HORIZONS)))

    def forward(self, batch):
        h = self.l2(self.l1(batch['x'], batch['edges']), batch['edges'])
        pooled = h.new_zeros(batch['graphs'], h.shape[1]).index_add_(0, batch['graph_of'], h)
        pooled = pooled / torch.bincount(batch['graph_of'], minlength=batch['graphs']).clamp(min=1).unsqueeze(1)
        t = batch['target']
        emb = torch.where((t >= 0).unsqueeze(1), h[t.clamp(min=0)], h.new_zeros(len(t), h.shape[1]))
        z = torch.cat([emb, pooled[batch['sample_graph']], (t < 0).float().unsqueeze(1), batch['rtype']], 1)
        return self.head(z)


class RGCNVariant(torch.nn.Module):
    """Configurable R-GCN (Leen's Phase 3 layout, ``experiments/dynamic_graph/variants.py``; decision in
    ``docs/models/DYNAMIC-GRAPH-INPUT.md``). E6-L4-static = ``layers=4, residual=True, static_dim=117``: 4 relational
    layers, residual connections from the second layer on, readout = target embedding + graph mean + "not yet in the
    graph" flag + resource type, plus the standardized static B-full features of the row.
    With ``layers=2, residual=False, static_dim=0`` and ``RGCN``'s weights it computes exactly ``RGCN``'s logits."""

    def __init__(self, layers=2, residual=False, static_dim=0, hidden=32):
        super().__init__()
        relations = 2 * len(RELATIONS)
        dims = [NODE_DIM] + [hidden] * layers
        self.layers = torch.nn.ModuleList(RGCNLayer(a, b, relations) for a, b in zip(dims, dims[1:]))
        self.residual, self.static_dim = residual, static_dim
        self.head = torch.nn.Sequential(torch.nn.Linear(2 * hidden + 1 + len(RTYPES) + static_dim, hidden),
                                        torch.nn.ReLU(), torch.nn.Linear(hidden, len(HORIZONS)))

    def forward(self, batch):
        h = batch['x']
        for i, layer in enumerate(self.layers):
            new = layer(h, batch['edges'])
            h = new if i == 0 or not self.residual else h + new
        pooled = h.new_zeros(batch['graphs'], h.shape[1]).index_add_(0, batch['graph_of'], h)
        pooled = pooled / torch.bincount(batch['graph_of'], minlength=batch['graphs']).clamp(min=1).unsqueeze(1)
        t = batch['target']
        emb = torch.where((t >= 0).unsqueeze(1), h[t.clamp(min=0)], h.new_zeros(len(t), h.shape[1]))
        parts = [emb, pooled[batch['sample_graph']], (t < 0).float().unsqueeze(1), batch['rtype']]
        if self.static_dim:
            parts.append(batch['static'])
        return self.head(torch.cat(parts, 1))


STATIC_BLOCKS = ('event', 'graph', 'graphx', 'lin')  # B-full: 117 static features


def model_name(layers, residual, static):
    """'R-GCN L4-res-static' for E6-L4-static; the plain 'R-GCN' name stays reserved for the original model."""
    return 'R-GCN ' + '-'.join([f'L{layers or 2}'] + (['res'] if residual else []) + (['static'] if static else []))


def static_matrix(frame):
    """Static B-full features of the rows ``train`` iterates (frame[eligible], same order), standardized on train."""
    from forecasting.exporter import feature_columns
    data = frame[frame.eligible].reset_index(drop=True)
    x = data[feature_columns(data.columns, STATIC_BLOCKS)].to_numpy(np.float32)
    train_rows = (data.partition == 'train').to_numpy()
    mean, std = x[train_rows].mean(0), x[train_rows].std(0)
    return np.nan_to_num((x - mean) / np.where(std > 0, std, 1)).astype(np.float32)


def collate(items):
    """items: (graph dict, [(resource_id, rtype one-hot, row index)])."""
    xs, edges, graph_of, target, sample_graph, rtype, rows = [], [[[], []] for _ in range(2 * len(RELATIONS))], [], [], [], [], []
    offset = 0
    for g, (graph, samples) in enumerate(items):
        n = len(graph['x'])
        xs.append(graph['x'])
        graph_of.append(np.full(n, g))
        for r, rel in enumerate(RELATIONS):
            pairs = graph['edges'][rel]
            if len(pairs):
                edges[r][0].append(pairs[:, 0] + offset); edges[r][1].append(pairs[:, 1] + offset)
                inv = r + len(RELATIONS)  # derived inverse, propagation only
                edges[inv][0].append(pairs[:, 1] + offset); edges[inv][1].append(pairs[:, 0] + offset)
        for rid, onehot, row in samples:
            t = graph['targets'][rid]
            target.append(t + offset if t >= 0 else -1)
            sample_graph.append(g); rtype.append(onehot); rows.append(row)
        offset += n
    cat = lambda parts: torch.from_numpy(np.concatenate(parts).astype(np.int64)) if parts else torch.zeros(0, dtype=torch.long)
    return dict(x=torch.from_numpy(np.concatenate(xs).astype(np.float32)), edges=[(cat(s), cat(d)) for s, d in edges],
                graph_of=torch.from_numpy(np.concatenate(graph_of)), graphs=len(items),
                target=torch.tensor(target), sample_graph=torch.tensor(sample_graph),
                rtype=torch.tensor(np.array(rtype), dtype=torch.float32)), rows


def to_device(batch, device):
    return {k: (v.to(device) if torch.is_tensor(v) else [(a.to(device), b.to(device)) for a, b in v] if k == 'edges' else v)
            for k, v in batch.items()}


TRAIN_DEFAULTS = dict(lr=3e-3, weight_decay=1e-4, pos_weight_power=0.5, focal_gamma=0.0, train_partition='train',
                      calibrate_on=None, select_best=True)


def train(frame, cache, epochs=25, seed=7, batch_size=48, device=None, layers=None, residual=False, static=False, *,
          lr=3e-3, weight_decay=1e-4, pos_weight_power=0.5, focal_gamma=0.0, train_partition='train',
          calibrate_on=None, select_best=True, init_state=None, state_out=None):
    """``layers``/``residual``/``static`` select ``RGCNVariant`` (E6-L4-static: layers=4, residual=True, static=True).
    Left at their defaults, training is exactly the original 2-layer ``RGCN`` (same model, batches and results).

    Keyword-only options (week 10; their defaults are the original expressions, so the default path is unchanged):
    ``lr``, ``weight_decay``; ``pos_weight_power`` (pos_weight = (neg/pos) ** power: 0.5 original, 0 none, 1 full);
    ``focal_gamma`` (> 0 multiplies the loss by (1 - p_t) ** gamma); ``train_partition`` (rows fitted, and the rows the
    positive rate is taken from); ``calibrate_on`` (Platt partition; default calibration, else validation);
    ``select_best`` (False keeps the last epoch: fine-tuning, where no target validation exists);
    ``init_state`` (start from these weights); ``state_out`` (a dict that receives the kept weights, on CPU)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import average_precision_score
    torch.manual_seed(seed)
    variant = layers is not None or residual or static
    static_x = static_matrix(frame) if static else None

    def make_batch(items):
        batch, rows = collate(items)  # module-global name, looked up per call (experiment harnesses swap it)
        if static_x is not None:
            batch['static'] = torch.from_numpy(static_x[np.asarray(rows, dtype=int)])
        return batch, rows
    if cache.get('encoding') != ENCODING:
        raise ValueError(f'graph cache encoding {cache.get("encoding")!r}, code expects {ENCODING!r}: rebuild the cache')
    graphs = cache['graphs']
    rtypes = {e['resource_id']: [float(e['resource_type'] == t) for t in RTYPES] for e in cache['registry']}
    data = frame[frame.eligible].reset_index(drop=True)
    by_graph = {}
    for i, row in enumerate(data[KEYS].itertuples(index=False)):
        by_graph.setdefault((row.run_id, row.decision_step), []).append((row.resource_id, rtypes[row.resource_id], i))
    parts = data.groupby(['run_id', 'decision_step']).partition.first().to_dict()
    keys = {p: [k for k in by_graph if parts[k] == p] for p in set(parts.values())}
    y = torch.tensor(np.nan_to_num(data[[f'y_{k}' for k in HORIZONS]].to_numpy(float)), dtype=torch.float32)
    known = torch.tensor(data[[f'y_{k}' for k in HORIZONS]].notna().to_numpy(), dtype=torch.float32)
    w = torch.tensor(1.0 / data.groupby('run_id').run_id.transform('size').to_numpy(), dtype=torch.float32).unsqueeze(1)
    pos = positive_rate(y, known, torch.tensor((data.partition == train_partition).to_numpy()))
    loss_fn = torch.nn.BCEWithLogitsLoss(reduction='none',
                                         pos_weight=torch.tensor(((1 - pos) / max(pos, 1e-3)) ** pos_weight_power))
    device = torch.device(device or ('cuda' if torch.cuda.is_available() else 'cpu'))
    print('device', device, flush=True)
    y, known, w = y.to(device), known.to(device), w.to(device)
    loss_fn.pos_weight = loss_fn.pos_weight.to(device)
    model = (RGCNVariant(layers=layers or 2, residual=residual, static_dim=0 if static_x is None else static_x.shape[1])
             if variant else RGCN()).to(device)
    if init_state is not None:
        model.load_state_dict(init_state)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)

    def logits_for(split):
        model.eval()
        out = np.zeros((len(data), len(HORIZONS)), np.float32)
        with torch.no_grad():
            for i in range(0, len(keys[split]), 256):
                chunk = keys[split][i:i + 256]
                batch, rows = make_batch([(graphs[r][s - 1], by_graph[(r, s)]) for r, s in chunk])
                out[rows] = model(to_device(batch, device)).cpu().numpy()
        return out

    best, best_state, started = -1, None, time.perf_counter()
    rng = np.random.default_rng(seed)
    fitted = keys[train_partition]
    for epoch in range(epochs):
        model.train()
        order = rng.permutation(len(fitted))
        for i in range(0, len(order), batch_size):
            chunk = [fitted[j] for j in order[i:i + batch_size]]
            batch, rows = make_batch([(graphs[r][s - 1], by_graph[(r, s)]) for r, s in chunk])
            rows = torch.tensor(rows, device=device)
            batch = to_device(batch, device)
            optimizer.zero_grad()
            mask = known[rows] * w[rows]
            logits = model(batch)
            losses = loss_fn(logits, y[rows])
            if focal_gamma:
                p = torch.sigmoid(logits)
                p_t = y[rows] * p + (1 - y[rows]) * (1 - p)
                losses = losses * (1 - p_t) ** focal_gamma
            loss = (losses * mask).sum() / mask.sum().clamp(min=1e-9)
            loss.backward()
            optimizer.step()
        sel = (data.partition == 'validation') & data.y_3.notna()
        if not select_best and data.y_3[sel].nunique() < 2:
            print(f'epoch {epoch + 1}: (no validation AP; last epoch kept)', flush=True)
            continue
        val = logits_for('validation')
        ap = average_precision_score(data.y_3[sel].astype(int), val[sel.to_numpy(), 1])
        print(f'epoch {epoch + 1}: validation AP(K=3) {ap:.3f}', flush=True)
        if select_best and ap > best:
            best, best_state = ap, {k: v.clone() for k, v in model.state_dict().items()}
        elif not select_best:
            best = ap  # the last epoch's validation AP, reported only
    if select_best:
        model.load_state_dict(best_state)
    if state_out is not None:
        state_out.update({k: v.detach().cpu().clone() for k, v in model.state_dict().items()})
    fit_seconds = time.perf_counter() - started
    logits = np.zeros((len(data), len(HORIZONS)), np.float32)
    t = time.perf_counter()
    for split in keys:
        part = logits_for(split)
        rows = (data.partition == split).to_numpy()
        logits[rows] = part[rows]
    batch_us = 1e6 * (time.perf_counter() - t) / len(data)
    scored = data[KEYS].copy()
    cal = (data.partition == (calibrate_on or ('calibration' if (data.partition == 'calibration').any()
                                               else 'validation'))).to_numpy()
    for j, k in enumerate(HORIZONS):
        sel = cal & data[f'y_{k}'].notna().to_numpy()
        platt = LogisticRegression(C=1e6, max_iter=1000).fit(logits[sel, j:j + 1], data[f'y_{k}'][sel].astype(int))
        scored[f'raw_{k}'] = platt.predict_proba(logits[:, j:j + 1])[:, 1]
    raw = scored[[f'raw_{k}' for k in HORIZONS]].to_numpy()
    projected = project(raw)
    for j, k in enumerate(HORIZONS):
        scored[f'p_{k}'] = projected[:, j]
    scored['method'], scored['model'] = 'C', 'R-GCN' if not variant else model_name(layers, residual, static)
    probe = keys['test'][0] if keys.get('test') else next(iter(by_graph))  # timing probe: first test graph
    one = to_device(make_batch([(graphs[probe[0]][probe[1] - 1], by_graph[probe])])[0], device)
    times = []
    model.eval()
    with torch.no_grad():
        for _ in range(100):
            t = time.perf_counter(); model(one); times.append(time.perf_counter() - t)
    params = sum(p.numel() for p in model.parameters())
    costs = {k: dict(fit_seconds=fit_seconds, model_bytes=4 * params, batch_inference_us_per_row=batch_us,
                     single_row_p50_ms=1e3 * float(np.median(times)), single_row_p95_ms=1e3 * float(np.quantile(times, .95)))
             for k in HORIZONS}
    options = dict(lr=lr, weight_decay=weight_decay, pos_weight_power=pos_weight_power, focal_gamma=focal_gamma,
                   train_partition=train_partition, calibrate_on=calibrate_on, select_best=select_best)
    changed = {k: v for k, v in options.items() if TRAIN_DEFAULTS[k] != v}
    if init_state is not None:
        changed['init_state'] = 'given'
    return scored, dict(raw_inconsistency=inconsistency_rate(raw), best_validation_ap_k3=best, parameters=params,
                        costs=costs, epochs=epochs, device=str(device), seed=seed, encoding=ENCODING,
                        model=dict(layers=layers or 2, residual=residual, static=static),
                        **(dict(train_options=changed) if changed else {}))


def main():
    from forecasting.experiment import evaluate, lead_times, load
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=('graphs', 'train'))
    parser.add_argument('--cohort', type=Path, default=ROOT / '.runtime/forecasting/cohort')
    parser.add_argument('--samples', type=Path, default=ROOT / '.runtime/forecasting/samples')
    parser.add_argument('--out', type=Path, default=ROOT / 'docs/evidence/forecasting-integration')
    parser.add_argument('--graphs', type=Path, help='graph cache (.pkl or compact .pkl.gz); default next to samples')
    parser.add_argument('--epochs', type=int, default=25)
    parser.add_argument('--layers', type=int, help='relational layers (E6: 4); omit for the original 2-layer RGCN')
    parser.add_argument('--residual', action='store_true', help='residual connections from the 2nd layer on (E6)')
    parser.add_argument('--static', action='store_true', help='static B-full features next to the graph embedding (E6)')
    parser.add_argument('--e6', action='store_true', help='shorthand for --layers 4 --residual --static')
    parser.add_argument('--seeds', type=int, nargs='+', default=[7], help='E6 protocol: 7 8 9 10 11')
    parser.add_argument('--device', help="'cpu' or 'cuda' (default: cuda when available)")
    args = parser.parse_args()
    if args.e6:
        args.layers, args.residual, args.static = 4, True, True
    cache_path = args.graphs or args.samples.parent / 'graphs.pkl'
    if args.command == 'graphs':
        cache_graphs(args.cohort, args.samples, cache_path)
        print('cached', cache_path)
        return
    import gzip
    opener = gzip.open if str(cache_path).endswith('.gz') else open
    with opener(cache_path, 'rb') as stream:
        cache = pickle.load(stream)
    frame = load(args.samples, transfer=False)
    parts = tuple(p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any())
    if not (args.layers or args.residual or args.static):  # the original model: same files as before
        scored, info = train(frame, cache, epochs=args.epochs, seed=args.seeds[0], device=args.device)
        scored.to_parquet(args.samples / 'predictions' / 'C_RGCN.parquet', index=False)
        metrics = evaluate(frame, scored, 'C', 'R-GCN', parts=parts)
        leads = lead_times(frame, scored)
        pd.DataFrame(metrics).to_csv(args.out / 'metrics_rgcn.csv', index=False)
        pd.DataFrame(leads).assign(method='C', model='R-GCN').to_csv(args.out / 'early_warning_rgcn.csv', index=False)
        (args.out / 'rgcn_summary.json').write_text(json.dumps(info, indent=1, default=float))
        print(pd.DataFrame(metrics).query("partition=='test' and scores=='projected'")[['horizon', 'ap', 'auroc', 'brier']])
        return
    # Variants (E6 and others): one folder per configuration, one file set per seed, never the original files.
    name = model_name(args.layers, args.residual, args.static)
    out = args.out / name.replace('R-GCN ', 'rgcn-')
    out.mkdir(parents=True, exist_ok=True)
    all_metrics = []
    for seed in args.seeds:
        scored, info = train(frame, cache, epochs=args.epochs, seed=seed, device=args.device,
                             layers=args.layers, residual=args.residual, static=args.static)
        metrics = pd.DataFrame(evaluate(frame, scored, 'C', name, parts=parts)).assign(seed=seed)
        scored.to_parquet(out / f'predictions_seed{seed}.parquet', index=False)
        metrics.to_csv(out / f'metrics_seed{seed}.csv', index=False)
        (out / f'summary_seed{seed}.json').write_text(json.dumps(info, indent=1, default=float))
        all_metrics.append(metrics)
    m = pd.concat(all_metrics).query("scores == 'projected' and partition in @parts")
    mean = m.groupby(['partition', 'horizon']).ap.agg(['mean', 'std', 'count']).reset_index()
    mean.to_csv(out / 'ap_mean_over_seeds.csv', index=False)
    print(name, f'{len(args.seeds)} seeds\n', mean.round(3).to_string(index=False))


if __name__ == '__main__':
    main()
