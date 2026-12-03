"""GPU-resident, deterministic re-implementation of Karim's ``rgcn.train`` for the context R-GCN (``fast-train/1``).

Same model, same mathematics, same protocol; only the execution changes. Held identical to Karim's
``forecasting.rgcn.train`` (5aacfc0) and ``context_features.train``:

- model: ``context_features.model.context_model_class`` (E6-L4-static + context adapter), constructed right after
  ``torch.manual_seed(seed)`` exactly as in ``rgcn.train``, so initial weights are bit-identical;
- rows, keys and their order (``by_graph`` insertion order), the per-epoch permutation
  (``np.random.default_rng(seed)``), 48 graphs per step, run-equal weights, ``pos_weight``, Adam (3e-3, 1e-4),
  best epoch on validation AP at k=3 (strictly greater), Platt on the calibration partition, Karim's projection;
- static block: Leen's ``static_matrix`` (117 B-full columns standardised on train rows), optionally followed by the
  five B1 binding columns, standardised the same way.

What changes, and why it does not change the model:

1. **Everything resident on the GPU.** Every graph is packed once into flat device tensors (node features, context
   row per node, one edge table for the 18 relations); a batch is assembled on the GPU with index arithmetic instead
   of Python/NumPy collation and a host-to-device copy per step.
2. **Fused relations.** ``RGCNLayer`` loops over 18 relations, each with a gather, a matmul, a scatter and a degree
   count. Here ``h @ W_r`` is computed for all relations in one matmul, messages are gathered per edge, scaled by the
   precomputed ``1/|N_r(v)|`` of their relation, and summed in one scatter:
   ``sum_r (sum_{u in N_r(v)} h_u W_r) / |N_r(v)| = sum_{e=(u,v,r)} h_u W_r / |N_r(v)|``. Same parameters, same
   function; only the floating-point summation order differs (``test_fused_forward_equals_the_original``).
3. **Deterministic CUDA** (``torch.use_deterministic_algorithms``): scatter-adds no longer depend on thread timing,
   so a seed gives the same model on every run. The original GPU path is not reproducible (``unseen_phrasing.md``:
   identical re-runs flipped seeds between modes); this is a reproducibility fix, not a change of the model.
4. Large inference chunks (inference is per graph, so chunking does not change any logit beyond rounding).

Mixed precision is supported (``precision='bf16'``) but off by default: it is measured in the benchmark and only
worth it if it buys throughput without moving the selected epoch or the metrics.

    python -m context_features.fasttrain bench --cohort scripted --method frozen_embedding --epochs 2
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')  # cuBLAS determinism; must precede CUDA init

from context_features import store as stores
from context_features.model import CTX_WIDTH, context_model_class

FAST_VERSION = 'fast-train/1'
HORIZONS = (1, 3, 5)
KEYS = ['run_id', 'decision_step', 'resource_id']
BATCH_GRAPHS = 48          # Karim's batch_size: part of the training protocol, never tuned
EVAL_GRAPHS = 1024         # inference chunk (does not change logits); bounds activation memory


def setup_torch(deterministic: bool = True, threads: int = 4):
    import torch
    torch.set_num_threads(threads)
    torch.backends.cuda.matmul.allow_tf32 = False  # TF32 would change the arithmetic of the original fp32 model
    torch.backends.cudnn.allow_tf32 = False
    if deterministic:
        torch.use_deterministic_algorithms(True)
    return torch


# --------------------------------------------------------------------------------------------------------------------
# Packing


class Packed:
    """Graphs of a set of (run, step) keys as flat device tensors, plus per-row targets and graph membership."""

    def __init__(self, torch, rgcn, cache, store, graph_keys, rows_of, targets_of, device):
        relations = rgcn.RELATIONS
        nrel = len(relations)
        xs, ctxidx, srcs, dsts, rels, invdeg = [], [], [], [], [], []
        node_ptr, edge_ptr = [0], [0]
        for run, step in graph_keys:
            g = cache['graphs'][run][step - 1]
            n = len(g['x'])
            xs.append(np.asarray(g['x'], np.float32))
            c = np.full(n, -1, np.int64)
            if store is not None:
                n_store, nodes, trows = store['runs'][run][step - 1]
                assert n_store == n
                c[np.asarray(nodes, np.int64)] = np.asarray(trows, np.int64)
            ctxidx.append(c)
            e_src, e_dst, e_rel = [], [], []
            for r, rel in enumerate(relations):
                pairs = np.asarray(g['edges'][rel], np.int64).reshape(-1, 2)
                if len(pairs):
                    e_src += [pairs[:, 0], pairs[:, 1]]
                    e_dst += [pairs[:, 1], pairs[:, 0]]
                    e_rel += [np.full(len(pairs), r), np.full(len(pairs), r + nrel)]  # derived inverse r + |R|
            if e_src:
                s, d, rl = np.concatenate(e_src), np.concatenate(e_dst), np.concatenate(e_rel)
                # 1 / |N_r(v)|: in-degree of the destination within its relation (Karim: deg per relation per batch;
                # graphs in a batch are disjoint, so the per-graph degree is the same number)
                key = rl * n + d
                counts = np.bincount(key, minlength=2 * nrel * n)
                inv = 1.0 / counts[key]
            else:
                s = d = rl = np.zeros(0, np.int64)
                inv = np.zeros(0, np.float64)
            srcs.append(s); dsts.append(d); rels.append(rl); invdeg.append(inv)
            node_ptr.append(node_ptr[-1] + n)
            edge_ptr.append(edge_ptr[-1] + len(s))
        t = lambda a, dt: torch.from_numpy(np.ascontiguousarray(a)).to(device=device, dtype=dt)
        self.x = t(np.concatenate(xs), torch.float32)
        self.ctxidx = t(np.concatenate(ctxidx), torch.int64)
        self.src = t(np.concatenate(srcs), torch.int32)
        self.dst = t(np.concatenate(dsts), torch.int32)
        self.rel = t(np.concatenate(rels), torch.int32)
        self.invdeg = t(np.concatenate(invdeg), torch.float32)
        self.node_ptr = t(np.asarray(node_ptr), torch.int64)
        self.edge_ptr = t(np.asarray(edge_ptr), torch.int64)
        # rows: for graph j, the data rows it carries (Karim's by_graph order) and their target node (local, or -1)
        row_ptr, rows, targets = [0], [], []
        for key in graph_keys:
            rows += rows_of[key]
            targets += targets_of[key]
            row_ptr.append(len(rows))
        self.row_ptr = t(np.asarray(row_ptr), torch.int64)
        self.rows = t(np.asarray(rows, np.int64), torch.int64)
        self.targets = t(np.asarray(targets, np.int64), torch.int64)
        self.graphs = len(graph_keys)
        self.torch = torch
        self.device = torch.device(device)
        # host copies of the pointers: batch sizes are known without a device-to-host sync
        self.ptr_np = {name: np.asarray(v, np.int64) for name, v in
                       (('node', node_ptr), ('edge', edge_ptr), ('row', row_ptr))}

    def nbytes(self):
        return sum(v.element_size() * v.nelement() for v in vars(self).values() if hasattr(v, 'element_size'))

    def batch(self, gidx_np):
        """Batch of graphs ``gidx_np`` (host int64 array of positions), assembled on the device without a sync."""
        torch = self.torch
        gidx_np = np.asarray(gidx_np, np.int64)
        N, M, K = (int((self.ptr_np[p][gidx_np + 1] - self.ptr_np[p][gidx_np]).sum()) for p in ('node', 'edge', 'row'))
        gidx = torch.from_numpy(gidx_np).to(self.device, non_blocking=True)
        b = len(gidx_np)
        n = self.node_ptr[gidx + 1] - self.node_ptr[gidx]
        m = self.edge_ptr[gidx + 1] - self.edge_ptr[gidx]
        k = self.row_ptr[gidx + 1] - self.row_ptr[gidx]
        off = torch.cumsum(n, 0) - n
        ar = torch.arange(b, device=gidx.device)
        graph_of = torch.repeat_interleave(ar, n, output_size=N)
        nodes = torch.arange(N, device=gidx.device) - off[graph_of] + self.node_ptr[gidx][graph_of]
        egraph = torch.repeat_interleave(ar, m, output_size=M)
        eoff = torch.cumsum(m, 0) - m
        edges = torch.arange(M, device=gidx.device) - eoff[egraph] + self.edge_ptr[gidx][egraph]
        rgraph = torch.repeat_interleave(ar, k, output_size=K)
        roff = torch.cumsum(k, 0) - k
        ridx = torch.arange(K, device=gidx.device) - roff[rgraph] + self.row_ptr[gidx][rgraph]
        local_t = self.targets[ridx]
        target = torch.where(local_t >= 0, local_t + off[rgraph], torch.full_like(local_t, -1))
        return dict(x=self.x[nodes], ctxidx=self.ctxidx[nodes], graph_of=graph_of, graphs=b,
                    src=self.src[edges].long() + off[egraph], dst=self.dst[edges].long() + off[egraph],
                    rel=self.rel[edges].long(), invdeg=self.invdeg[edges], rows=self.rows[ridx], target=target,
                    sample_graph=rgraph)


# --------------------------------------------------------------------------------------------------------------------
# Fused forward (same parameters as ContextRGCN; see the module docstring)


def fused_forward(model, batch, ctx_table, rtype, static, torch):
    idx = batch['ctxidx']
    flag = (idx >= 0).to(batch['x'].dtype).unsqueeze(1)
    ctx = ctx_table[idx.clamp(min=0)]
    h = torch.cat([batch['x'], flag, torch.tanh(model.adapter(ctx)) * flag], 1)
    src, dst, rel, inv = batch['src'], batch['dst'], batch['rel'], batch['invdeg'].unsqueeze(1)
    for i, layer in enumerate(model.layers):
        w = layer.rel  # (R, in, out)
        R, din, dout = w.shape
        hw = (h @ w.permute(1, 0, 2).reshape(din, R * dout)).view(-1, R, dout)
        msg = hw[src, rel] * inv.to(hw.dtype)  # fp32 path: no-op cast
        out = layer.self_loop(h).index_add(0, dst, msg)
        new = torch.relu(out)
        h = new if i == 0 else h + new
    t = batch['target']
    seen = (t >= 0).unsqueeze(1)
    emb = torch.where(seen, h[t.clamp(min=0)], h.new_zeros(len(t), h.shape[1]))
    pooled = h.new_zeros(batch['graphs'], h.shape[1]).index_add_(0, batch['graph_of'], h)
    pooled = pooled / torch.bincount(batch['graph_of'], minlength=batch['graphs']).clamp(min=1).unsqueeze(1)
    rows = batch['rows']
    parts = [emb, pooled[batch['sample_graph']], (~seen).to(h.dtype), rtype[rows]]
    if static is not None:
        parts.append(static[rows])
    return model.head(torch.cat(parts, 1))


# --------------------------------------------------------------------------------------------------------------------
# Data preparation (identical row bookkeeping to rgcn.train)


def static_block(frame, exporter, binding_cols=None, stats=None, lineage_cols=None, lineage_names=None,
                 binding_names=None):
    """Leen's 117 B-full columns (+ optional binding columns, + optional B2 lineage columns ``lineage_names``),
    standardised on the train rows of ``frame`` or with given ``stats`` (mean, std) for frozen scoring of another
    cohort. Returns (matrix, columns, stats). ``binding_names`` defaults to the original B1 columns; the
    registry-aware B1r passes ``context_features.binding_registry.COLUMNS``."""
    data = frame[frame.eligible].reset_index(drop=True)
    cols = exporter.feature_columns(data.columns, ('event', 'graph', 'graphx', 'lin'))
    x = data[cols].to_numpy(np.float32)
    if binding_cols is not None:
        if binding_names is None:
            from context_features.binding import COLUMNS as binding_names
        x = np.concatenate([x, binding_cols.astype(np.float32)], 1)
        cols = list(cols) + list(binding_names)
    if lineage_cols is not None:
        x = np.concatenate([x, lineage_cols.astype(np.float32)], 1)
        cols = list(cols) + list(lineage_names)
    if stats is None:
        train = (data.partition == 'train').to_numpy()
        stats = (x[train].mean(0), x[train].std(0))
    mean, std = stats
    return np.nan_to_num((x - mean) / np.where(std > 0, std, 1)).astype(np.float32), list(cols), stats


def prepare(frame, cache):
    """Karim's bookkeeping: eligible rows, by_graph (insertion order), partition of each graph, keys per partition."""
    from context_features import model as _  # noqa: F401  (keeps import order explicit)
    data = frame[frame.eligible].reset_index(drop=True)
    by_graph = {}
    for i, row in enumerate(data[KEYS].itertuples(index=False)):
        by_graph.setdefault((row.run_id, row.decision_step), []).append((row.resource_id, i))
    parts = data.groupby(['run_id', 'decision_step']).partition.first().to_dict()
    keys = {p: [k for k in by_graph if parts[k] == p] for p in set(parts.values())}
    rows_of = {k: [i for _, i in v] for k, v in by_graph.items()}
    targets_of = {k: [cache['graphs'][k[0]][k[1] - 1]['targets'][rid] for rid, _ in v] for k, v in by_graph.items()}
    return data, by_graph, keys, rows_of, targets_of


class Trainer:
    """One cohort's packed tensors, reused for every seed and arm that trains on that cohort."""

    def __init__(self, torch, rgcn, frame, cache, store, static, device):
        self.torch, self.rgcn, self.device = torch, rgcn, torch.device(device)
        started = time.perf_counter()
        self.data, self.by_graph, self.keys, rows_of, targets_of = prepare(frame, cache)
        self.order = list(self.by_graph)            # every graph, Karim's key order
        self.position = {k: j for j, k in enumerate(self.order)}
        self.packed = Packed(torch, rgcn, cache, store, self.order, rows_of, targets_of, self.device)
        dim = store['table'].shape[1] if store is not None else 1
        table = store['table'] if store is not None else np.zeros((1, dim), np.float32)
        self.ctx_dim = dim
        self.ctx_table = torch.from_numpy(np.ascontiguousarray(table, np.float32)).to(self.device)
        rtypes = {e['resource_id']: [float(e['resource_type'] == t) for t in rgcn.RTYPES] for e in cache['registry']}
        self.rtype = torch.tensor([rtypes[r] for r in self.data.resource_id], dtype=torch.float32, device=self.device)
        self.static = torch.from_numpy(static).to(self.device) if static is not None else None
        self.static_dim = static.shape[1] if static is not None else 0
        data = self.data
        y = np.nan_to_num(data[[f'y_{k}' for k in HORIZONS]].to_numpy(float))
        self.y = torch.tensor(y, dtype=torch.float32, device=self.device)
        self.known = torch.tensor(data[[f'y_{k}' for k in HORIZONS]].notna().to_numpy(), dtype=torch.float32,
                                  device=self.device)
        self.w = torch.tensor(1.0 / data.groupby('run_id').run_id.transform('size').to_numpy(), dtype=torch.float32,
                              device=self.device).unsqueeze(1)
        self.pack_seconds = time.perf_counter() - started

    def gidx(self, keys):
        return np.asarray([self.position[k] for k in keys], np.int64)

    def new_model(self, seed):
        torch = self.torch
        torch.manual_seed(seed)
        cls = context_model_class(self.rgcn, torch, self.ctx_dim, CTX_WIDTH, layers=4, static_dim=self.static_dim)
        return cls().to(self.device)

    def logits(self, model, keys, precision='fp32'):
        torch = self.torch
        out = torch.zeros((len(self.data), len(HORIZONS)), dtype=torch.float32, device=self.device)
        model.eval()
        with torch.no_grad(), self._autocast(precision):
            for i in range(0, len(keys), EVAL_GRAPHS):
                batch = self.packed.batch(self.gidx(keys[i:i + EVAL_GRAPHS]))
                out[batch['rows']] = fused_forward(model, batch, self.ctx_table, self.rtype, self.static,
                                                   torch).float()
        return out.cpu().numpy()

    def _autocast(self, precision):
        torch = self.torch
        if precision == 'bf16':
            return torch.autocast(device_type=self.device.type, dtype=torch.bfloat16)
        if precision == 'fp16':
            return torch.autocast(device_type=self.device.type, dtype=torch.float16)
        import contextlib
        return contextlib.nullcontext()

    def train(self, seed, epochs, precision='fp32', log=print, keep_epoch_logits=False):
        """Karim's training loop on the packed tensors. Returns (model, info)."""
        from sklearn.metrics import average_precision_score
        torch, data, keys = self.torch, self.data, self.keys
        pos = self.rgcn.positive_rate(self.y.cpu(), self.known.cpu(), torch.tensor((data.partition == 'train').to_numpy()))
        pos_weight = torch.tensor(((1 - pos) / max(pos, 1e-3)) ** 0.5, device=self.device)
        loss_fn = torch.nn.BCEWithLogitsLoss(reduction='none', pos_weight=pos_weight)
        model = self.new_model(seed)
        # fused Adam: the same update rule as Karim's Adam (lr 3e-3, weight decay 1e-4) in one kernel
        optimizer = torch.optim.Adam(model.parameters(), lr=3e-3, weight_decay=1e-4, fused=self.device.type == 'cuda')
        scaler = torch.amp.GradScaler('cuda') if precision == 'fp16' else None
        sel = ((data.partition == 'validation') & data.y_3.notna()).to_numpy()
        yval = data.y_3[sel].astype(int).to_numpy()
        train_g = self.gidx(keys['train'])
        best, best_state, history = -1, None, []
        rng = np.random.default_rng(seed)
        started = time.perf_counter()
        for epoch in range(epochs):
            t0 = time.perf_counter()
            model.train()
            order = rng.permutation(len(keys['train']))
            for i in range(0, len(order), BATCH_GRAPHS):
                batch = self.packed.batch(train_g[order[i:i + BATCH_GRAPHS]])
                rows = batch['rows']
                optimizer.zero_grad()
                with self._autocast(precision):
                    out = fused_forward(model, batch, self.ctx_table, self.rtype, self.static, torch)
                mask = self.known[rows] * self.w[rows]
                loss = (loss_fn(out.float(), self.y[rows]) * mask).sum() / mask.sum().clamp(min=1e-9)
                if scaler is not None:
                    scaler.scale(loss).backward(); scaler.step(optimizer); scaler.update()
                else:
                    loss.backward(); optimizer.step()
            if self.device.type == 'cuda':
                torch.cuda.synchronize()
            train_s = time.perf_counter() - t0
            val = self.logits(model, keys['validation'], precision)
            ap = average_precision_score(yval, val[sel, 1])
            history.append(dict(epoch=epoch + 1, val_ap_k3=float(ap), train_seconds=train_s,
                                epoch_seconds=time.perf_counter() - t0))
            log(f'epoch {epoch + 1}: validation AP(K=3) {ap:.3f} ({train_s:.1f}s train)')
            if ap > best:
                best, best_state = ap, {k: v.clone() for k, v in model.state_dict().items()}
        model.load_state_dict(best_state)
        fit_seconds = time.perf_counter() - started
        return model, dict(best_validation_ap_k3=float(best), epochs=epochs, history=history, fit_seconds=fit_seconds,
                           precision=precision, positive_rate=float(pos))

    def score(self, model, calibration=None, precision='fp32', *, timings=None):
        """Logits for every row, Platt per horizon on the calibration partition (or given coefficients), Karim's
        projection. Returns (scored frame, calibration coefficients, logits)."""
        from sklearn.linear_model import LogisticRegression
        from forecasting.projection import project
        data = self.data
        started = time.perf_counter()
        logits = np.zeros((len(data), len(HORIZONS)), np.float32)
        for split, keys in self.keys.items():
            part = self.logits(model, keys, precision)
            rows = (data.partition == split).to_numpy()
            logits[rows] = part[rows]
        if timings is not None:
            timings['ensemble_inference'] += time.perf_counter() - started
        started = time.perf_counter()
        scored = data[KEYS].copy()
        if calibration is None:
            cal = (data.partition == ('calibration' if (data.partition == 'calibration').any() else 'validation')).to_numpy()
            calibration = {}
            for j, k in enumerate(HORIZONS):
                sel = cal & data[f'y_{k}'].notna().to_numpy()
                platt = LogisticRegression(C=1e6, max_iter=1000).fit(logits[sel, j:j + 1], data[f'y_{k}'][sel].astype(int))
                calibration[k] = (float(platt.coef_[0, 0]), float(platt.intercept_[0]))
        for j, k in enumerate(HORIZONS):
            a, b = calibration[k]
            scored[f'raw_{k}'] = 1.0 / (1.0 + np.exp(-(a * logits[:, j].astype(np.float64) + b)))
        projected = project(scored[[f'raw_{k}' for k in HORIZONS]].to_numpy())
        for j, k in enumerate(HORIZONS):
            scored[f'p_{k}'] = projected[:, j]
        if timings is not None:
            timings['calibration_projection'] += time.perf_counter() - started
        return scored, calibration, logits

    def latency(self, model, repeats=100):
        """Single-graph forward latency (ms, p50 / p95) on a test graph, as Karim measures it."""
        torch = self.torch
        key = self.keys.get('test', self.order)[0] if self.keys.get('test') else self.order[0]
        batch = self.packed.batch(self.gidx([key]))
        times = []
        model.eval()
        with torch.no_grad():
            for _ in range(repeats + 10):
                if self.device.type == 'cuda':
                    torch.cuda.synchronize()
                t = time.perf_counter()
                fused_forward(model, batch, self.ctx_table, self.rtype, self.static, torch)
                if self.device.type == 'cuda':
                    torch.cuda.synchronize()
                times.append(time.perf_counter() - t)
        times = times[10:]
        return 1e3 * float(np.median(times)), 1e3 * float(np.quantile(times, .95))


# --------------------------------------------------------------------------------------------------------------------
# Loading a cohort for training


def load_cohort(cohort, method_name, karim, data, binding=False, frame=None, lineage=None, lineage_measure='value'):
    """(frame, cache, store, static matrix, static stats, Leen's modules) exactly as ``context_features.train``."""
    from context_features.methods import load as load_method
    from context_features.train import karim_provenance, leen_modules
    experiment, exporter, rgcn, static_matrix, epochs = leen_modules(karim)
    code = karim_provenance(karim)
    if getattr(rgcn, 'ENCODING', None) != 'rgcn-encoding/2' or code['karim_dirty']:
        raise SystemExit(f'needs the fixed, committed rgcn-encoding/2 graph code; got {code}')
    paths = stores.cohort_paths(cohort, data)
    frame = experiment.load(paths['samples'], transfer=False) if frame is None else frame
    cache = stores.load_cache(paths['graphs'])
    method = load_method(method_name)
    store = stores.load(data / 'context' / cohort / method_name, method, cohort, cache, karim)
    attaches = getattr(method, 'attaches', True)
    leen, _ = static_matrix(frame, exporter)
    bind = None
    if binding:
        from context_features import binding as B
        bind = B.load(cohort, data, frame)
    lin = None
    if lineage:  # tuple of B2 column names (context_features.lineage.tracker.COLUMNS or a subset)
        from context_features.lineage import features as L
        from context_features.lineage.tracker import columns as lcols
        names = lcols(lineage_measure)
        lin = L.load(cohort, data, frame, measure=lineage_measure)[:, [names.index(c) for c in lineage]]
    static, cols, stats = static_block(frame, exporter, bind, lineage_cols=lin, lineage_names=lineage)
    if not np.array_equal(static[:, :leen.shape[1]], leen):
        raise SystemExit("static block differs from Leen's static_matrix")
    return dict(frame=frame, cache=cache, store=store if attaches else None, static=static, static_cols=cols,
                static_stats=stats, experiment=experiment, exporter=exporter, rgcn=rgcn, code=code,
                epochs=epochs, method=method)


# --------------------------------------------------------------------------------------------------------------------
# Benchmark: the original recipe against this one, same cohort, seed and epochs


def bench(cohort, method_name, epochs, seed, karim, data, device, precisions=('fp32',)):
    """Original ``rgcn.train`` (via ``context_features.train``'s swap) vs this trainer: per-epoch time, validation AP
    per epoch, final predictions. Writes nothing to the experiment folders; prints a JSON report."""
    torch = setup_torch(deterministic=False)
    from context_features.train import context_collate
    c = load_cohort(cohort, method_name, karim, data)
    rgcn, frame, cache, store, static = c['rgcn'], c['frame'], c['cache'], c['store'], c['static']
    report = dict(cohort=cohort, method=method_name, epochs=epochs, seed=seed, device=device)
    # original
    full_store = stores.load(data / 'context' / cohort / method_name, c['method'], cohort, cache, karim)
    key_of = {id(g): (r, s) for r, graphs in cache['graphs'].items() for s, g in enumerate(graphs)}
    original_model, original_collate = rgcn.RGCN, rgcn.collate
    rgcn.RGCN = context_model_class(rgcn, torch, full_store['table'].shape[1], CTX_WIDTH, layers=4,
                                    static_dim=static.shape[1])
    rgcn.collate = context_collate(original_collate, full_store, key_of, static, torch)
    lines = []
    import builtins
    real_print = builtins.print
    stamp = [time.perf_counter()]

    def capture(*a, **k):
        now = time.perf_counter()
        lines.append((now - stamp[0], ' '.join(map(str, a))))
        stamp[0] = now
        real_print(*a, **k)
    builtins.print = capture
    try:
        if device == 'cuda':
            torch.cuda.reset_peak_memory_stats()
        t = time.perf_counter()
        scored_o, info_o = rgcn.train(frame, cache, epochs=epochs, seed=seed, device=device)
        original_s = time.perf_counter() - t
        original_peak = torch.cuda.max_memory_allocated() if device == 'cuda' else 0
    finally:
        builtins.print = real_print
        rgcn.RGCN, rgcn.collate = original_model, original_collate
    epoch_lines = [(dt, l) for dt, l in lines if l.startswith('epoch')]
    report['original'] = dict(total_seconds=original_s, fit_seconds=info_o['costs'][1]['fit_seconds'],
                              epoch_seconds=[dt for dt, _ in epoch_lines], val_ap=[l for _, l in epoch_lines],
                              peak_gpu_bytes=original_peak, best_val=info_o['best_validation_ap_k3'])
    for precision in precisions:
        torch.use_deterministic_algorithms(precision == 'fp32')
        if device == 'cuda':
            torch.cuda.reset_peak_memory_stats()
        trainer = Trainer(torch, rgcn, frame, cache, store, static, device)
        t = time.perf_counter()
        model, info = trainer.train(seed, epochs, precision)
        scored_f, _, _ = trainer.score(model)
        fast_s = time.perf_counter() - t
        both = scored_o.merge(scored_f, on=KEYS, suffixes=('_o', '_f'))
        report[f'fast_{precision}'] = dict(
            pack_seconds=trainer.pack_seconds, total_seconds=fast_s, fit_seconds=info['fit_seconds'],
            epoch_seconds=[h['epoch_seconds'] for h in info['history']],
            train_seconds=[h['train_seconds'] for h in info['history']],
            val_ap=[h['val_ap_k3'] for h in info['history']], best_val=info['best_validation_ap_k3'],
            peak_gpu_bytes=torch.cuda.max_memory_allocated() if device == 'cuda' else 0,
            packed_bytes=trainer.packed.nbytes(),
            max_abs_diff_p={k: float((both[f'p_{k}_o'] - both[f'p_{k}_f']).abs().max()) for k in HORIZONS},
            speedup_epoch=float(np.mean(report['original']['epoch_seconds']) / np.mean(
                [h['epoch_seconds'] for h in info['history']])))
    print(json.dumps(report, indent=1, default=float))
    return report


def verify(cohort, method_name, steps, seed, karim, data, device='cpu'):
    """Step-by-step equivalence on real data: from the same initial weights and the same first ``steps`` batches of
    Karim's epoch-1 order, the original collate + ``ContextRGCN.forward`` and this module's packed + fused path take
    the same optimizer steps. Reports the largest parameter and logit differences after each step."""
    torch = setup_torch(deterministic=device == 'cuda')
    from context_features.train import context_collate
    c = load_cohort(cohort, method_name, karim, data)
    rgcn, frame, cache, static = c['rgcn'], c['frame'], c['cache'], c['static']
    full_store = stores.load(data / 'context' / cohort / method_name, c['method'], cohort, cache, karim)
    key_of = {id(g): (r, s) for r, graphs in cache['graphs'].items() for s, g in enumerate(graphs)}
    collate = context_collate(rgcn.collate, full_store, key_of, static, torch)
    trainer = Trainer(torch, rgcn, frame, cache, c['store'], static, device)
    data_rows, by_graph, keys = trainer.data, trainer.by_graph, trainer.keys
    rtypes = {e['resource_id']: [float(e['resource_type'] == t) for t in rgcn.RTYPES] for e in cache['registry']}
    models = [trainer.new_model(seed), trainer.new_model(seed)]
    assert all(torch.equal(a, b) for a, b in zip(models[0].state_dict().values(), models[1].state_dict().values()))
    opts = [torch.optim.Adam(m.parameters(), lr=3e-3, weight_decay=1e-4) for m in models]  # same (non-fused) Adam
    pos = rgcn.positive_rate(trainer.y.cpu(), trainer.known.cpu(), torch.tensor((data_rows.partition == 'train').to_numpy()))
    loss_fn = torch.nn.BCEWithLogitsLoss(reduction='none', pos_weight=torch.tensor(((1 - pos) / max(pos, 1e-3)) ** 0.5,
                                                                                    device=trainer.device))
    order = np.random.default_rng(seed).permutation(len(keys['train']))
    train_g = trainer.gidx(keys['train'])
    out = []
    for step in range(steps):
        sl = order[step * BATCH_GRAPHS:(step + 1) * BATCH_GRAPHS]
        chunk = [keys['train'][j] for j in sl]
        batch, rows = collate([(cache['graphs'][r][s - 1], [(rid, rtypes[rid], i) for rid, i in by_graph[(r, s)]])
                               for r, s in chunk])
        batch = rgcn.to_device(batch, trainer.device)
        rows_t = torch.tensor(rows, device=trainer.device)
        fb = trainer.packed.batch(train_g[sl])
        assert torch.equal(torch.sort(fb['rows']).values, torch.sort(rows_t).values)
        logits = []
        for which, (model, opt) in enumerate(zip(models, opts)):
            opt.zero_grad()
            if which == 0:
                o, r = model(batch), rows_t
            else:
                o, r = fused_forward(model, fb, trainer.ctx_table, trainer.rtype, trainer.static, torch), fb['rows']
            mask = trainer.known[r] * trainer.w[r]
            loss = (loss_fn(o, trainer.y[r]) * mask).sum() / mask.sum().clamp(min=1e-9)
            loss.backward()
            opt.step()
            logits.append(dict(zip(r.tolist(), o.detach().cpu().numpy())))
        dl = max(float(np.abs(logits[0][i] - logits[1][i]).max()) for i in logits[0])
        dp = max(float((a - b).abs().max()) for a, b in zip(models[0].parameters(), models[1].parameters()))
        out.append(dict(step=step + 1, max_logit_diff=dl, max_param_diff=dp))
    val = trainer.logits(models[1], keys['validation'])
    ref = np.zeros_like(val)
    with torch.no_grad():
        models[0].eval()
        for i in range(0, len(keys['validation']), 256):
            chunk = keys['validation'][i:i + 256]
            batch, rows = collate([(cache['graphs'][r][s - 1], [(rid, rtypes[rid], j) for rid, j in by_graph[(r, s)]])
                                   for r, s in chunk])
            ref[rows] = models[0](rgcn.to_device(batch, trainer.device)).cpu().numpy()
    sel = (data_rows.partition == 'validation').to_numpy()
    report = dict(cohort=cohort, method=method_name, device=device, seed=seed, steps=out,
                  validation_max_logit_diff_after=float(np.abs(val[sel] - ref[sel]).max()))
    print(json.dumps(report, indent=1))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('bench')
    b.add_argument('--cohort', default='scripted')
    b.add_argument('--method', default='frozen_embedding')
    b.add_argument('--epochs', type=int, default=2)
    b.add_argument('--seed', type=int, default=7)
    b.add_argument('--device', default='cuda')
    b.add_argument('--precisions', nargs='+', default=['fp32'])
    b.add_argument('--out', type=Path)
    b.add_argument('--karim', type=Path, default=None)
    b.add_argument('--data', type=Path, default=stores.DATA)
    v = sub.add_parser('verify')
    v.add_argument('--cohort', default='scripted')
    v.add_argument('--method', default='frozen_embedding')
    v.add_argument('--steps', type=int, default=30)
    v.add_argument('--seed', type=int, default=7)
    v.add_argument('--device', default='cpu')
    v.add_argument('--out', type=Path)
    v.add_argument('--karim', type=Path, default=None)
    v.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    from context_features.train import default_karim
    karim = Path(args.karim or default_karim())
    sys.path.insert(0, str(karim))
    if args.command == 'verify':
        report = verify(args.cohort, args.method, args.steps, args.seed, karim, args.data, args.device)
    else:
        report = bench(args.cohort, args.method, args.epochs, args.seed, karim, args.data, args.device, args.precisions)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1, default=float))


if __name__ == '__main__':
    main()
