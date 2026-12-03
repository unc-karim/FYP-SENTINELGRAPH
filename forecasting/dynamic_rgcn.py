"""Dynamic-graph inputs in place of the static features: the R-GCN with target-conditioned flow marks.

Baseline being replaced: Leen's E6-L4-static (``feature/dynamic-graph-input``, ``docs/models/DYNAMIC-GRAPH-INPUT.md``),
a 4-layer residual R-GCN that only matches the static XGBoost because the 117 static B-full features are concatenated
next to the graph embedding. Here the static block is dropped and the flow information it carried is given to the
graph as per-node marks (``forecasting.flow_labels``), conditioned on the target resource and computed from the prefix.

Protocol is identical to Leen's Phase 3 so the numbers are comparable: ``forecasting.rgcn.train`` (loss, pos_weight,
epochs, best epoch on validation AP at k = 3, Platt calibration, horizon projection) with only the model class and
``collate`` swapped for one run; ``forecasting.experiment.evaluate`` for scoring; seeds 7-11; the winner is chosen on
mean validation AP at k = 3, never on test or the held-out family.

Variants:
- L4                 4 layers, residual, mean readout, no static, no marks      (= Leen's E2-L4; reproduction check)
- L4-static          L4 + 117 static B-full features                            (= Leen's E6-L4-static; the bar)
- L4-flow            L4 + flow marks on the nodes, no static                     (the replacement)
- L4-flow-pool       L4-flow + a readout over the marked nodes (mean + log count)
- L2-flow            2 layers + flow marks (does marking remove the need for depth?)
- L4-flow-static     L4-flow + static (does the static block still add anything once the graph has the marks?)
- L4-flow-pool-static
- *-b1, *-b1b2r      the variant above plus Youssef's context columns (``forecasting.context_inputs``) in the readout:
                     B1 binding (permitted evidence) and, as a separately labelled ablation, B2R content lineage
                     (restricted payloads, under development). Each is also bootstrapped against its parent (``PARENT``).

Each graph is replicated once per target resource in a batch (at most 3 per step), because the marks differ per
target. Outputs go to ``.runtime/forecasting/dynamic/<cohort>/<variant>/<encoding>/`` only.

    python -m forecasting.dynamic_rgcn run --cohort native --variant L4-flow L4-flow-pool
    python -m forecasting.dynamic_rgcn compare --cohort native
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import pickle
import subprocess
import time
from pathlib import Path

import numpy as np
import pandas as pd

from common.config.settings import ROOT
from forecasting import experiment, exporter, rgcn, rgcn_train
from forecasting.flow_labels import FLOW_DIM, FLOW_ENCODING, cache_path, dense

HORIZONS = (1, 3, 5)
SEEDS = (7, 8, 9, 10, 11)
EPOCHS = {'native': 40, 'scripted': 25}  # Leen's Phase 3 protocol (experiments/dynamic_graph/baseline.py)
SAMPLES = {'native': ROOT / '.runtime/forecasting/native-samples', 'scripted': ROOT / '.runtime/forecasting/samples'}
# Results folder; SG_DYNAMIC_OUT points it elsewhere (e.g. Google Drive on Colab, so a disconnect loses nothing).
OUT = Path(os.environ.get('SG_DYNAMIC_OUT') or ROOT / '.runtime/forecasting/dynamic')

VARIANTS = {
    'L4': dict(layers=4),
    'L4-static': dict(layers=4, static=True),
    'L4-flow': dict(layers=4, flow=True),
    'L4-flow-pool': dict(layers=4, flow=True, flow_pool=True),
    'L2-flow': dict(layers=2, flow=True),
    'L4-flow-static': dict(layers=4, flow=True, static=True),
    'L4-flow-pool-static': dict(layers=4, flow=True, flow_pool=True, static=True),
    # Youssef's context (forecasting.context_inputs) as an extra readout block; each is bootstrapped against its parent.
    'L4-static-b1': dict(layers=4, static=True, context=('b1',)),
    'L4-flow-b1': dict(layers=4, flow=True, context=('b1',)),
    'L4-flow-pool-static-b1': dict(layers=4, flow=True, flow_pool=True, static=True, context=('b1',)),
    'L4-flow-pool-static-b1b2r': dict(layers=4, flow=True, flow_pool=True, static=True, context=('b1', 'b2r')),
}
# The same variant without the context block: the contrast that measures what the context adds.
PARENT = {'L4-static-b1': 'L4-static', 'L4-flow-b1': 'L4-flow', 'L4-flow-pool-static-b1': 'L4-flow-pool-static',
          'L4-flow-pool-static-b1b2r': 'L4-flow-pool-static-b1'}


def build_model_class(torch, layers=4, flow=False, flow_pool=False, static_dim=0, hidden=32, residual=True, dropout=0.0):
    """Leen's Variant layout (same modules in the same creation order); flow adds input columns and, optionally, a
    readout over marked nodes. With ``flow=False`` it is her E2-L4 / E6-L4-static model exactly. ``dropout`` (week 10)
    drops each layer's new message output while training; at 0 it is not applied at all (no extra RNG draws)."""
    relations = 2 * len(rgcn.RELATIONS)
    in_dim = rgcn.NODE_DIM + (FLOW_DIM if flow else 0)

    class Model(torch.nn.Module):
        def __init__(self):
            super().__init__()
            dims = [in_dim] + [hidden] * layers
            self.layers = torch.nn.ModuleList(rgcn.RGCNLayer(a, b, relations) for a, b in zip(dims, dims[1:]))
            extra = hidden + 1 if flow_pool else 0
            self.head = torch.nn.Sequential(
                torch.nn.Linear(2 * hidden + 1 + len(rgcn.RTYPES) + static_dim + extra, hidden), torch.nn.ReLU(),
                torch.nn.Linear(hidden, len(rgcn.HORIZONS)))

        def forward(self, batch):
            h, edges = batch['x'], batch['edges']
            for i, layer in enumerate(self.layers):
                new = layer(h, edges)
                if dropout:
                    new = torch.nn.functional.dropout(new, dropout, self.training)
                h = new if i == 0 or not residual else h + new
            t = batch['target']
            seen = (t >= 0).unsqueeze(1)
            emb = torch.where(seen, h[t.clamp(min=0)], h.new_zeros(len(t), h.shape[1]))
            graphs, graph_of = batch['graphs'], batch['graph_of']
            pooled = h.new_zeros(graphs, h.shape[1]).index_add_(0, graph_of, h)
            pooled = pooled / torch.bincount(graph_of, minlength=graphs).clamp(min=1).unsqueeze(1)
            parts = [emb, pooled[batch['sample_graph']], (~seen).float(), batch['rtype']]
            if static_dim:
                parts.append(batch['static'])
            if flow_pool:
                marked = (batch['marks'][:, 1:] != 0).any(1).float()  # any flow mark other than "is the target"
                count = h.new_zeros(graphs).index_add_(0, graph_of, marked)
                flow_mean = h.new_zeros(graphs, h.shape[1]).index_add_(0, graph_of, h * marked.unsqueeze(1))
                flow_mean = flow_mean / count.clamp(min=1).unsqueeze(1)
                parts += [flow_mean[batch['sample_graph']], torch.log1p(count)[batch['sample_graph']].unsqueeze(1)]
            return self.head(torch.cat(parts, 1))

    return Model


def flow_collate(torch, static=None):
    """One graph copy per (step, target) with that target's marks appended to the node inputs."""
    def collate(items):
        replicas = []
        for graph, samples in items:
            n = len(graph['x'])
            for sample in samples:
                x = np.concatenate([graph['x'].astype(np.float32), dense(graph['flow'][sample[0]], n)], 1)
                replicas.append((dict(x=x, edges=graph['edges'], targets=graph['targets']), [sample]))
        batch, rows = _base_collate(replicas)
        batch['marks'] = batch['x'][:, rgcn.NODE_DIM:]
        if static is not None:
            batch['static'] = torch.from_numpy(static[np.asarray(rows, dtype=int)])
        return batch, rows
    return collate


def static_collate(torch, static):
    def collate(items):
        batch, rows = _base_collate(items)
        batch['static'] = torch.from_numpy(static[np.asarray(rows, dtype=int)])
        return batch, rows
    return collate


_base_collate = rgcn.collate  # the unmodified collate, captured before any swap


def static_matrix(frame):
    """117 static B-full features of the rows ``train`` iterates (frame[eligible], same order), standardized on train."""
    data = frame[frame.eligible].reset_index(drop=True)
    cols = exporter.feature_columns(data.columns, ('event', 'graph', 'graphx', 'lin'))
    x = data[cols].to_numpy(np.float32)
    train = (data.partition == 'train').to_numpy()
    mean, std = x[train].mean(0), x[train].std(0)
    return np.nan_to_num((x - mean) / np.where(std > 0, std, 1)).astype(np.float32)


def code_digest():
    """sha256 over forecasting/*.py, so a result names its exact code even outside git (Colab bundle)."""
    import hashlib
    h = hashlib.sha256()
    for path in sorted((ROOT / 'forecasting').glob('*.py')):
        h.update(path.name.encode()); h.update(path.read_bytes())
    return h.hexdigest()[:16]


def provenance():
    code = dict(encoding=rgcn.ENCODING, flow_encoding=FLOW_ENCODING, code_sha=code_digest())
    bundle = ROOT / 'BUNDLE.json'
    if bundle.exists():  # Colab: no git; the bundle records the commit it was cut from
        info = json.loads(bundle.read_text())
        return dict(commit=info['commit'], dirty=info['dirty'], bundle=True, **code)
    git = lambda *a: subprocess.run(['git', '-C', str(ROOT), *a], capture_output=True, text=True, check=True).stdout.strip()
    return dict(commit=git('rev-parse', '--short', 'HEAD'), dirty=bool(git('status', '--porcelain', '--', 'forecasting')),
                **code)


def load_cache(cohort):
    with gzip.open(cache_path(cohort), 'rb') as stream:
        cache = pickle.load(stream)
    if cache.get('encoding') != rgcn.ENCODING or cache.get('flow_encoding') != FLOW_ENCODING:
        raise SystemExit(f'cache {cache_path(cohort)} has {cache.get("encoding")}/{cache.get("flow_encoding")}; rebuild it')
    return cache


MODEL_KEYS = ('layers', 'flow', 'flow_pool', 'hidden', 'residual', 'dropout')  # build_model_class arguments


def given_context(frame, blocks, columns):
    """Context columns supplied by the caller (aligned to every row of ``frame``), restricted to the rows ``train``
    iterates and standardized on train rows, exactly like ``context_inputs.context_matrix`` does for stored tables."""
    x = np.concatenate([np.asarray(columns[b], np.float32) for b in blocks], 1)
    if len(x) != len(frame):
        raise ValueError(f'context has {len(x)} rows, the frame {len(frame)}')
    eligible = frame.eligible.to_numpy(bool)
    x = x[eligible]
    train = (frame.partition[eligible] == 'train').to_numpy()
    mean, std = x[train].mean(0), x[train].std(0)
    return np.nan_to_num((x - mean) / np.where(std > 0, std, 1)).astype(np.float32)


def prepare(frame, cohort, config, samples=None, context_columns=None):
    """The inputs one variant needs on these rows: model arguments, the readout block (static B-full, standardized on
    the frame's train rows, then any context columns) and the context provenance. ``config`` is a VARIANTS entry,
    optionally with extra model keys (``hidden``, ``dropout``). ``context_columns`` ({block: matrix aligned to every
    frame row}) supplies the context directly (live cohorts: B1r from the featurizer cache) instead of stored tables."""
    config = dict(config)
    static = static_matrix(frame) if config.pop('static', False) else None
    blocks = config.pop('context', ())
    context = None
    if blocks and context_columns is not None:
        ctx = given_context(frame, blocks, context_columns)
        static = ctx if static is None else np.concatenate([static, ctx], 1)
        context = dict(blocks=list(blocks), source='given by the caller', columns=int(ctx.shape[1]))
    elif blocks:  # appended after the static block (or alone), through the same readout input
        from forecasting import context_inputs
        ctx = context_inputs.context_matrix(frame, cohort, blocks, samples or SAMPLES[cohort])
        static = ctx if static is None else np.concatenate([static, ctx], 1)
        context = context_inputs.provenance(cohort, blocks)
    model = {k: v for k, v in config.items() if k in MODEL_KEYS}
    if static is not None:
        model['static_dim'] = static.shape[1]
    return dict(model=model, static=static, context=context)


def fit_seed(frame, cache, prepared, seed, epochs, device='cpu', **train_options):
    """One training run (``rgcn_train.train``: ``rgcn.train`` plus the week-10 options, which leave ``rgcn.py``
    byte-identical to main) with the variant's model class and collate swapped in on ``rgcn``, restored afterwards."""
    import torch
    original_model, original_collate = rgcn.RGCN, rgcn.collate
    static = prepared['static']
    rgcn.RGCN = build_model_class(torch, **prepared['model'])
    rgcn.collate = flow_collate(torch, static) if prepared['model'].get('flow') else \
        static_collate(torch, static) if static is not None else original_collate
    try:
        started = time.perf_counter()
        scored, info = rgcn_train.train(frame, cache, epochs=epochs, seed=seed, device=device, **train_options)
        return scored, info, time.perf_counter() - started
    finally:
        rgcn.RGCN, rgcn.collate = original_model, original_collate


def run_variant(name, cohort, seeds=SEEDS, threads=4, smoke=False, allow_dirty=False, device='cpu', epochs=None):
    import torch
    torch.set_num_threads(threads)
    epochs = 1 if smoke else epochs or EPOCHS[cohort]
    code = provenance()
    if code['dirty'] and not (smoke or allow_dirty):
        raise SystemExit('forecasting/ has uncommitted changes; commit first so every result names its code')
    frame = experiment.load(SAMPLES[cohort], transfer=False)
    cache = load_cache(cohort)
    prepared = prepare(frame, cohort, VARIANTS[name])
    context = prepared['context']
    run_tag = f'{code["encoding"]}+{FLOW_ENCODING}'.replace('/', '-') + f'_e{epochs}_{device.split(":")[0]}'
    out = OUT / cohort / ('smoke' if smoke else 'runs') / name / run_tag
    out.mkdir(parents=True, exist_ok=True)
    parts = tuple(p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any())
    for seed in seeds:
        if (out / f'metrics_seed{seed}.csv').exists() and not smoke:
            print(f'{name} seed {seed}: already done', flush=True)
            continue
        scored, info, seconds = fit_seed(frame, cache, prepared, seed, epochs, device)
        scored['model'] = f'R-GCN {name}'
        metrics = pd.DataFrame(experiment.evaluate(frame, scored, 'C', f'R-GCN {name}', parts=parts))
        scored.to_parquet(out / f'predictions_seed{seed}.parquet', index=False)
        metrics.to_csv(out / f'metrics_seed{seed}.csv', index=False)
        (out / f'summary_seed{seed}.json').write_text(json.dumps(
            dict(info, variant=name, config=VARIANTS[name], seed=seed, wall_seconds=seconds, threads=threads,
                 cohort=cohort, epochs=epochs, device=device, **code, **(dict(context=context) if context else {})),
            default=float, indent=1))
        line = lambda part: ' / '.join(f'{a:.3f}' for a in metrics.query(
            "partition == @part and scores == 'projected'").sort_values('horizon').ap)
        print(f'{name} seed {seed}: {seconds:.0f}s, params {info["parameters"]}, val AP {line("validation")} '
              f'| test AP {line("test")}', flush=True)


def static_reference(cohort):
    """Karim's XGBoost on the 117 B-full features, on the same rows and evaluation (cached once per cohort)."""
    out = OUT / cohort / 'static-reference'
    if (out / 'predictions.parquet').exists():
        return pd.read_parquet(out / 'predictions.parquet')
    frame = experiment.load(SAMPLES[cohort], transfer=False)
    cols = exporter.feature_columns(frame.columns, ('event', 'graph', 'graphx', 'lin'))
    scored, _ = experiment.score_all(frame, 'B', 'XGBoost', cols)
    parts = tuple(p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any())
    out.mkdir(parents=True, exist_ok=True)
    keep = scored[experiment.KEYS + [f'{c}_{k}' for c in ('p', 'raw') for k in HORIZONS]]
    keep.to_parquet(out / 'predictions.parquet', index=False)
    pd.DataFrame(experiment.evaluate(frame, scored, 'B', 'XGBoost B-full', parts=parts)).to_csv(out / 'metrics.csv', index=False)
    return keep


def compare(cohort, device='cpu', epochs=None):
    """Mean AP over seeds per variant; seed-averaged predictions bootstrapped against L4-static and XGBoost.
    Only runs of one device and epoch count are pooled (CPU and GPU runs are never averaged together)."""
    frame = experiment.load(SAMPLES[cohort], transfer=False)
    parts = [p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any()]
    pattern = f'*_e{epochs or EPOCHS[cohort]}_{device.split(":")[0]}'
    rows, preds = [], {}
    for name in VARIANTS:
        found = sorted((OUT / cohort / 'runs' / name).glob(f'{pattern}/metrics_seed*.csv'))
        if not found:
            continue
        m = pd.concat(pd.read_csv(f) for f in found)
        m = m[(m.scores == 'projected') & m.partition.isin(parts)]
        summary = m.groupby(['partition', 'horizon']).ap.agg(['mean', 'std']).reset_index()
        row = dict(variant=name, seeds=len(found))
        for _, r in summary.iterrows():
            row[f'{r.partition}_k{r.horizon}'] = r['mean']
            row[f'{r.partition}_k{r.horizon}_sd'] = r['std']
        rows.append(row)
        p = pd.concat(pd.read_parquet(f) for f in sorted((OUT / cohort / 'runs' / name).glob(f'{pattern}/predictions_seed*.parquet')))
        preds[name] = p.groupby(experiment.KEYS, as_index=False)[[f'p_{k}' for k in HORIZONS]].mean()
    table = pd.DataFrame(rows).sort_values('validation_k3', ascending=False)
    preds['XGBoost B-full'] = static_reference(cohort)
    boot = []
    for name in preds:
        for ref in ('L4-static', 'XGBoost B-full') + ((PARENT[name],) if PARENT.get(name) not in (None, 'L4-static') else ()):
            if name == ref or ref not in preds:
                continue
            for part in [p for p in parts if p != 'validation']:
                for k in HORIZONS:
                    boot.append(dict(variant=name, reference=ref,
                                     **experiment.bootstrap_diff(frame, preds[ref], preds[name], k, part=part)))
    boot = pd.DataFrame(boot)
    out = OUT / cohort
    suffix = pattern.lstrip('*_')
    table.to_csv(out / f'comparison_{suffix}.csv', index=False)
    boot.to_csv(out / f'bootstrap_{suffix}.csv', index=False)
    cols = ['variant', 'seeds'] + [f'{p}_k{k}' for p in parts for k in HORIZONS]
    print(table[cols].round(3).to_string(index=False))
    sign = lambda r: '+' if r.ci_low > 0 else '-' if r.ci_high < 0 else '0'
    if len(boot):
        boot['sig'] = boot.apply(sign, axis=1)
        print(boot.groupby(['variant', 'reference', 'partition']).sig.sum().unstack().to_string())
    return table, boot


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('run', 'compare'))
    parser.add_argument('--cohort', choices=tuple(SAMPLES), required=True)
    parser.add_argument('--variant', choices=tuple(VARIANTS), nargs='+', default=list(VARIANTS))
    parser.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--smoke', action='store_true', help='1 epoch into a separate folder: checks the code path only')
    parser.add_argument('--allow-dirty', action='store_true', help='run on uncommitted code (recorded as dirty=true)')
    parser.add_argument('--device', default='cpu', help="'cpu' (Leen's reference runs) or 'cuda' (Colab GPU)")
    parser.add_argument('--epochs', type=int, help='override the cohort default (native 40, scripted 25)')
    args = parser.parse_args()
    if args.command == 'compare':
        compare(args.cohort, args.device, args.epochs)
        return
    for name in args.variant:
        run_variant(name, args.cohort, args.seeds, args.threads, smoke=args.smoke, allow_dirty=args.allow_dirty,
                    device=args.device, epochs=args.epochs)


if __name__ == '__main__':
    main()
