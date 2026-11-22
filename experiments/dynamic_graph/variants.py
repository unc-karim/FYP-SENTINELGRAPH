"""Phase 3: one change at a time to the R-GCN, on Karim's exact rows, split and training protocol.

Every variant is trained by Karim's own ``forecasting.rgcn.train`` (same loss, pos_weight, epochs, best-epoch rule on
validation AP at k=3, Platt calibration and horizon projection) and scored by ``forecasting.experiment.evaluate``.
Only the model class (and, for E5, the extra per-row input) is swapped: ``train`` builds ``RGCN()`` and batches with
``collate`` by module-global name, so a variant replaces those two names for the duration of one run and restores them.

Variants (E0 is the fixed baseline, ``baseline.py``):
- E2-L2          2 layers with residual connections: the control for E2 (only the residual differs from E0)
- E2-L4 / E2-L6  depth 4 / 6 with residual connections (reach: leak evidence sits 3-5 hops from the target)
- E3-target      readout from the target node alone (no whole-graph mean)
- E3-attn        attention pooling over nodes with the target embedding as the query (instead of the mean)
- E4-decay       messages gated by the source node's recency at the cutoff (time-aware propagation)
- E5-static      Karim's static B-full features (event, graph, graphx, lin) next to the graph embedding
- E6-*           combinations of the validation winners (decided after E2-E5 on native validation only)
- E7-L4-static-policy  E6-L4-static plus the deployment-policy context of the target (meeting review)

Selection rule, fixed before any result: a variant wins on mean validation AP at k=3 over seeds; test and held-out
numbers are reported for every variant but never used to choose.

    python experiments/dynamic_graph/variants.py --cohort native --variant E2-L4
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from diagnostics import COHORTS, KARIM, ROOT, karim_modules, load_cache, provenance, tag
from baseline import EPOCHS

VARIANTS = {
    'E2-L2': dict(layers=2), 'E2-L4': dict(layers=4), 'E2-L6': dict(layers=6),
    'E3-target': dict(readout='target'), 'E3-attn': dict(readout='attention'),
    'E4-decay': dict(decay=True),
    'E5-static': dict(static=True),
    # E6, chosen on native VALIDATION AP at k=3 after E2-E5 (depth and static features won; attention, target-only
    # readout and recency gating did not beat the mean readout): the winners combined, at depth 6 and 4.
    'E6-L6-static': dict(layers=6, static=True),
    'E6-L4-static': dict(layers=4, static=True),
    # E7 (meeting review): the E6 winner plus the deployment-policy context of the target resource
    # (integration.policy_context, built by policy_features.py from the policy file and the event log only).
    'E7-L4-static-policy': dict(layers=4, static=True, policy=True),
}


def build_model_class(rgcn, torch, layers=2, readout='mean', decay=False, static_dim=0, hidden=32, residual=True):
    """An R-GCN with Karim's layer and head layout; only the named factor differs from his RGCN."""
    relations = 2 * len(rgcn.RELATIONS)

    class DecayLayer(rgcn.RGCNLayer):
        """Karim's layer with each message scaled by a learned gate of the source node's recency."""

        def __init__(self, dim_in, dim_out, relations):
            super().__init__(dim_in, dim_out, relations)
            self.gate = torch.nn.Linear(1, 1)

        def forward(self, h, edge_lists, recency=None):
            out = self.self_loop(h)
            for r, (src, dst) in enumerate(edge_lists):
                if len(src) == 0:
                    continue
                msg = (h[src] @ self.rel[r]) * torch.sigmoid(self.gate(recency[src]))
                agg = h.new_zeros(h.shape[0], msg.shape[1]).index_add_(0, dst, msg)
                deg = h.new_zeros(h.shape[0]).index_add_(0, dst, h.new_ones(len(dst))).clamp(min=1).unsqueeze(1)
                out = out + agg / deg
            return torch.relu(out)

    Layer = DecayLayer if decay else rgcn.RGCNLayer

    class Variant(torch.nn.Module):
        def __init__(self):
            super().__init__()
            dims = [rgcn.NODE_DIM] + [hidden] * layers
            self.layers = torch.nn.ModuleList(Layer(a, b, relations) for a, b in zip(dims, dims[1:]))
            pooled = 0 if readout == 'target' else hidden
            if readout == 'attention':
                self.query = torch.nn.Linear(hidden, hidden)
                self.key = torch.nn.Linear(hidden, hidden)
            self.head = torch.nn.Sequential(
                torch.nn.Linear(hidden + pooled + 1 + len(rgcn.RTYPES) + static_dim, hidden), torch.nn.ReLU(),
                torch.nn.Linear(hidden, len(rgcn.HORIZONS)))

        def forward(self, batch):
            h, edges = batch['x'], batch['edges']
            recency = batch['x'][:, rgcn.RECENCY:rgcn.RECENCY + 1]
            for i, layer in enumerate(self.layers):
                new = layer(h, edges, recency) if decay else layer(h, edges)
                h = new if i == 0 or not residual else h + new  # residual from the second layer on
            t = batch['target']
            seen = (t >= 0).unsqueeze(1)
            emb = torch.where(seen, h[t.clamp(min=0)], h.new_zeros(len(t), h.shape[1]))
            parts = [emb]
            graphs, graph_of = batch['graphs'], batch['graph_of']
            if readout == 'mean':
                pooled = h.new_zeros(graphs, h.shape[1]).index_add_(0, graph_of, h)
                pooled = pooled / torch.bincount(graph_of, minlength=graphs).clamp(min=1).unsqueeze(1)
                parts.append(pooled[batch['sample_graph']])
            elif readout == 'attention':
                # one pooled vector per (sample): softmax over the nodes of the sample's graph, query = target embedding
                sample_graph = batch['sample_graph']
                q = self.query(emb)                               # [samples, hidden]
                k = self.key(h)                                   # [nodes, hidden]
                node_sample = graph_of.unsqueeze(0) == sample_graph.unsqueeze(1)  # [samples, nodes]
                scores = (q @ k.T) / hidden ** 0.5
                scores = scores.masked_fill(~node_sample, float('-inf'))
                weights = torch.softmax(scores, dim=1)
                parts.append(weights @ h)
            parts += [(~seen).float(), batch['rtype']]
            if static_dim:
                parts.append(batch['static'])
            return self.head(torch.cat(parts, 1))

    return Variant


def static_matrix(frame, exporter):
    """Karim's B-full static features of the rows train() iterates (frame[eligible], same order), standardized on train."""
    data = frame[frame.eligible].reset_index(drop=True)
    cols = exporter.feature_columns(data.columns, ('event', 'graph', 'graphx', 'lin'))
    x = data[cols].to_numpy(np.float32)
    train = (data.partition == 'train').to_numpy()
    mean, std = x[train].mean(0), x[train].std(0)
    return np.nan_to_num((x - mean) / np.where(std > 0, std, 1)).astype(np.float32), cols


def policy_matrix(frame, cohort):
    """The policy context of the rows train() iterates (frame[eligible], same order), standardized on train."""
    data = frame[frame.eligible].reset_index(drop=True)
    table = pd.read_parquet(ROOT / '.runtime/dynamic-graph' / cohort / 'policy_context.parquet')
    keys = ['run_id', 'decision_step', 'resource_id']
    joined = data[keys + ['partition']].merge(table, on=keys, how='left', validate='one_to_one')
    cols = [c for c in table.columns if c.startswith('pol__')]
    if len(joined) != len(data) or joined[cols].isna().any().any():
        raise SystemExit('policy context does not cover every eligible row; run policy_features.py first')
    x = joined[cols].to_numpy(np.float32)
    train = (joined.partition == 'train').to_numpy()
    mean, std = x[train].mean(0), x[train].std(0)
    return np.nan_to_num((x - mean) / np.where(std > 0, std, 1)).astype(np.float32), cols


def run_variant(name, cohort, seeds, threads, karim=KARIM, smoke=False):
    import torch
    torch.set_num_threads(threads)
    experiment, exporter, rgcn = karim_modules(karim)
    code = provenance(karim, rgcn)
    if code['encoding'] != 'rgcn-encoding/2' or code['karim_dirty']:
        raise SystemExit(f'variants need the fixed, committed encoding; got {code}')
    samples, cache_path = (karim / p for p in COHORTS[cohort])
    frame = experiment.load(samples, transfer=False)
    cache = load_cache(cache_path)
    config = dict(VARIANTS[name])
    static = None
    if config.pop('static', False):
        static, cols = static_matrix(frame, exporter)
        if config.pop('policy', False):
            policy, _ = policy_matrix(frame, cohort)
            static = np.concatenate([static, policy], axis=1)
        config['static_dim'] = static.shape[1]
    out = ROOT / '.runtime/dynamic-graph' / cohort / ('phase3-smoke' if smoke else 'phase3') / name / tag(code)
    out.mkdir(parents=True, exist_ok=True)
    parts = tuple(p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any())
    original_model, original_collate = rgcn.RGCN, rgcn.collate

    def collate_with_static(items):
        batch, rows = original_collate(items)
        batch['static'] = torch.from_numpy(static[np.asarray(rows, dtype=int)])
        return batch, rows

    for seed in seeds:
        if (out / f'metrics_seed{seed}.csv').exists():
            print(f'{name} seed {seed}: already done', flush=True)
            continue
        rgcn.RGCN = build_model_class(rgcn, torch, **config)
        if static is not None:
            rgcn.collate = collate_with_static
        try:
            started = time.perf_counter()
            scored, info = rgcn.train(frame, cache, epochs=1 if smoke else EPOCHS[cohort], seed=seed, device='cpu')
            seconds = time.perf_counter() - started
        finally:
            rgcn.RGCN, rgcn.collate = original_model, original_collate
        scored['model'] = f'R-GCN {name}'
        metrics = pd.DataFrame(experiment.evaluate(frame, scored, 'C', f'R-GCN {name}', parts=parts))
        scored.to_parquet(out / f'predictions_seed{seed}.parquet', index=False)
        metrics.to_csv(out / f'metrics_seed{seed}.csv', index=False)
        (out / f'summary_seed{seed}.json').write_text(json.dumps(
            dict(info, variant=name, config=VARIANTS[name], seed=seed, wall_seconds=seconds, threads=threads, **code),
            default=float, indent=1))
        val = metrics.query("partition == 'validation' and scores == 'projected'").sort_values('horizon').ap
        test = metrics.query("partition == 'test' and scores == 'projected'").sort_values('horizon').ap
        print(f'{name} seed {seed}: {seconds:.0f}s, params {info["parameters"]}, val AP ' + ' / '.join(f'{a:.3f}' for a in val)
              + ' | test AP ' + ' / '.join(f'{a:.3f}' for a in test), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=tuple(COHORTS), required=True)
    parser.add_argument('--variant', choices=tuple(VARIANTS), nargs='+', required=True)
    parser.add_argument('--seeds', type=int, nargs='+', default=[7, 8, 9, 10, 11])
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--smoke', action='store_true', help='1 epoch, separate output folder: checks the code path only')
    args = parser.parse_args()
    for name in args.variant:
        run_variant(name, args.cohort, args.seeds, args.threads, smoke=args.smoke)


if __name__ == '__main__':
    main()
