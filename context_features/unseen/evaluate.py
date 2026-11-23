"""Frozen-weight evaluation of the scripted R-GCN models on the unseen-phrasing cohort.

For each method (``none`` = graph only, ``frozen_embedding``) and seed, the weights kept by ``reproduce`` are loaded
and never updated. The original scripted rows and the new cohort's rows are scored in one pass with the same
collate, static block and context store layout as training:

- static features are standardised on the original train rows only (Leen's ``static_matrix``; new rows sit in their
  own partitions, so the original rows' values are unchanged, which is asserted);
- Platt calibration is refitted on the original calibration partition exactly as ``rgcn.train`` does (same model,
  same logits, so the original rows reproduce the re-run's archived predictions, which is asserted);
- decision thresholds come from the original validation partition (Karim's ``evaluate``);
- nothing from the new cohort is used for weights, calibration, thresholds or model choice.

New partitions: ``familiar_wording`` (new groups, Karim's wording) and ``unseen_wording`` (the same groups, held-out
wording). Each familiar/unseen pair is checked to have identical graphs and labels before scoring.

Outputs go to ``<data>/context/unseen/eval/``.

    python -m context_features.unseen.evaluate --seeds 7 8 9 10 11
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import store as stores
from context_features.model import CTX_WIDTH, context_model_class
from context_features.train import context_collate, default_karim, leen_modules
from context_features.unseen.reproduce import checkpoint_dir

KEYS = ['run_id', 'decision_step', 'resource_id']
HORIZONS = (1, 3, 5)
METHODS = ('none', 'frozen_embedding')
NEW_PARTS = ('familiar_wording', 'unseen_wording')
PARTS = ('validation', 'test') + NEW_PARTS


def load_new_frame(samples: Path, manifest: dict) -> pd.DataFrame:
    """The new cohort's rows (Karim's features joined with his verifier-derived labels), partition = wording."""
    features = pd.read_parquet(samples / 'features.parquet')
    labels = pd.read_parquet(samples / 'labels.parquet')
    frame = features.merge(labels[KEYS + [c for c in labels.columns if c not in features.columns]], on=KEYS,
                           validate='one_to_one')
    meta = pd.DataFrame(manifest['runs'])[['run_id', 'wording', 'naming', 'pair_id', 'variant', 'group_id', 'family']]
    frame = frame.drop(columns=[c for c in ('wording', 'naming', 'pair_id') if c in frame.columns])
    frame = frame.merge(meta[['run_id', 'wording', 'naming', 'pair_id']], on='run_id', validate='many_to_one')
    frame['partition'] = frame.wording + '_wording'
    return frame


def combine_stores(a: dict, b: dict) -> dict:
    offset = a['table'].shape[0]
    runs = dict(a['runs'])
    for run, steps in b['runs'].items():
        if run in runs:
            raise SystemExit(f'run {run} in both stores')
        runs[run] = [(n, nodes, trows + offset) for n, nodes, trows in steps]
    return dict(table=np.concatenate([a['table'], b['table']]), runs=runs, header=a['header'])


def canonical(graph) -> tuple:
    """Node-order-free form of one encoded graph: node feature rows, labelled edges and target rows, all sorted.

    Node ids differ between runs (they are minted per run), so two executions of the same actions list their nodes
    in different orders; the R-GCN is invariant to that order, so this is the equality that matters."""
    x = graph['x']
    rows = sorted(map(tuple, x.tolist()))
    edges = {r: sorted((tuple(x[a].tolist()), tuple(x[b].tolist())) for a, b in e) for r, e in graph['edges'].items()}
    targets = {k: tuple(x[i].tolist()) if i >= 0 else None for k, i in graph['targets'].items()}
    return rows, edges, targets


def pair_checks(frame: pd.DataFrame, new_cache: dict, new_store: dict) -> dict:
    """Familiar and unseen members of a pair: same graph (up to node order), labels and context attachment."""
    new = frame[frame.partition.isin(NEW_PARTS)]
    runs = new.drop_duplicates('run_id')[['run_id', 'pair_id', 'variant', 'wording']]
    pairs = runs.pivot_table(index=['pair_id', 'variant'], columns='wording', values='run_id', aggfunc='first').dropna()
    out = dict(pairs=len(pairs), graphs_identical_up_to_node_order=0, graphs_identical_arrays=0, labels_identical=0,
               context_attached_to_same_nodes=0, context_vectors_differ=0, steps=0)
    ycols = [f'y_{k}' for k in HORIZONS]
    for (pair, variant), row in pairs.iterrows():
        f, u = row['familiar'], row['unseen']
        gf, gu = new_cache['graphs'][f], new_cache['graphs'][u]
        out['graphs_identical_up_to_node_order'] += len(gf) == len(gu) and all(
            canonical(a) == canonical(b) for a, b in zip(gf, gu))
        out['graphs_identical_arrays'] += len(gf) == len(gu) and all(
            np.array_equal(a['x'], b['x']) for a, b in zip(gf, gu))
        lf = new[new.run_id == f].sort_values(KEYS[1:])[KEYS[1:] + ycols + ['eligible']].reset_index(drop=True)
        lu = new[new.run_id == u].sort_values(KEYS[1:])[KEYS[1:] + ycols + ['eligible']].reset_index(drop=True)
        out['labels_identical'] += lf.equals(lu)
        sf, su = new_store['runs'][f], new_store['runs'][u]
        # context sits on the same nodes: the multiset of feature rows of the nodes carrying context is equal
        out['context_attached_to_same_nodes'] += len(sf) == len(su) and all(
            sorted(map(tuple, a['x'][nf].tolist())) == sorted(map(tuple, b['x'][nu].tolist()))
            for a, b, (_, nf, _), (_, nu, _) in zip(gf, gu, sf, su))
        out['context_vectors_differ'] += not np.array_equal(new_store['table'][sf[-1][2]], new_store['table'][su[-1][2]])
        out['steps'] += len(gf)
    return out


def graph_only_pair_agreement(frame: pd.DataFrame, scored: pd.DataFrame) -> float:
    """Largest difference of graph-only scores between the two members of a pair (same row, same step)."""
    new = frame[frame.partition.isin(NEW_PARTS) & frame.eligible][KEYS + ['pair_id', 'variant', 'wording']]
    j = new.merge(scored, on=KEYS)
    wide = j.pivot_table(index=['pair_id', 'variant', 'decision_step', 'resource_id'], columns='wording',
                         values=[f'p_{k}' for k in HORIZONS])
    return float(max((wide[(f'p_{k}', 'familiar')] - wide[(f'p_{k}', 'unseen')]).abs().max() for k in HORIZONS))


class Scorer:
    """Frozen inference with the training collate, Platt on the original calibration rows, Karim's projection."""

    def __init__(self, rgcn, torch, frame, cache, store, static, device):
        self.rgcn, self.torch, self.device = rgcn, torch, device
        self.data = frame[frame.eligible].reset_index(drop=True)
        rtypes = {e['resource_id']: [float(e['resource_type'] == t) for t in rgcn.RTYPES] for e in cache['registry']}
        self.by_graph = {}
        for i, row in enumerate(self.data[KEYS].itertuples(index=False)):
            self.by_graph.setdefault((row.run_id, row.decision_step), []).append(
                (row.resource_id, rtypes[row.resource_id], i))
        parts = self.data.groupby(['run_id', 'decision_step']).partition.first().to_dict()
        self.keys = {p: [k for k in self.by_graph if parts[k] == p] for p in set(parts.values())}
        self.graphs = cache['graphs']
        key_of = {id(g): (r, s) for r, gs in cache['graphs'].items() for s, g in enumerate(gs)}
        self.collate = context_collate(rgcn.collate, store, key_of, static, torch)
        self.ctx_dim, self.static_dim = store['table'].shape[1], static.shape[1]

    def model(self, state):
        cls = context_model_class(self.rgcn, self.torch, self.ctx_dim, CTX_WIDTH, layers=4, static_dim=self.static_dim)
        model = cls().to(self.device)
        model.load_state_dict(state)
        model.eval()
        return model

    def logits(self, model):
        torch = self.torch
        out = np.zeros((len(self.data), len(HORIZONS)), np.float32)
        with torch.no_grad():
            for split, keys in self.keys.items():
                for i in range(0, len(keys), 256):
                    chunk = keys[i:i + 256]
                    batch, rows = self.collate([(self.graphs[r][s - 1], self.by_graph[(r, s)]) for r, s in chunk])
                    out[rows] = model(self.rgcn.to_device(batch, self.device)).cpu().numpy()
        return out

    def score(self, logits):
        from sklearn.linear_model import LogisticRegression
        data = self.data
        scored = data[KEYS].copy()
        cal = (data.partition == 'calibration').to_numpy()
        for j, k in enumerate(HORIZONS):
            sel = cal & data[f'y_{k}'].notna().to_numpy()
            platt = LogisticRegression(C=1e6, max_iter=1000).fit(logits[sel, j:j + 1], data[f'y_{k}'][sel].astype(int))
            scored[f'raw_{k}'] = platt.predict_proba(logits[:, j:j + 1])[:, 1]
        projected = self.rgcn.project(scored[[f'raw_{k}' for k in HORIZONS]].to_numpy())
        for j, k in enumerate(HORIZONS):
            scored[f'p_{k}'] = projected[:, j]
        return scored

    def latency(self, model, part='unseen_wording', repeats=100):
        torch = self.torch
        r, s = self.keys[part][0]
        one = self.rgcn.to_device(self.collate([(self.graphs[r][s - 1], self.by_graph[(r, s)])])[0], self.device)
        times = []
        with torch.no_grad():
            for _ in range(repeats):
                t = time.perf_counter()
                model(one)
                if self.device == 'cuda':
                    torch.cuda.synchronize()
                times.append(time.perf_counter() - t)
        return 1e3 * float(np.median(times))


def paired_bootstrap(frame, a: pd.DataFrame, b: pd.DataFrame, k: int, repeats=1000, seed=7) -> dict:
    """Gain of b over a on unseen wording minus the gain on familiar wording, resampling whole pairs of groups."""
    from sklearn.metrics import average_precision_score as ap_score
    from forecasting.experiment import horizon_frame
    rows = horizon_frame(frame, k)
    rows = rows[rows.partition.isin(NEW_PARTS)][KEYS + ['y', 'w', 'partition', 'pair_id']]
    rows = rows.merge(a[KEYS + [f'p_{k}']], on=KEYS).merge(b[KEYS + [f'p_{k}']], on=KEYS, suffixes=('_a', '_b'))
    y, w, pa, pb = rows.y.to_numpy(), rows.w.to_numpy(), rows[f'p_{k}_a'].to_numpy(), rows[f'p_{k}_b'].to_numpy()
    unseen = (rows.partition == 'unseen_wording').to_numpy()
    index = {g: np.flatnonzero(rows.pair_id.to_numpy() == g) for g in rows.pair_id.unique()}
    names = list(index)

    def gain(take):
        out = []
        for mask in (~unseen[take], unseen[take]):
            t = take[mask]
            if len(np.unique(y[t])) < 2:
                return None
            out.append(ap_score(y[t], pb[t], sample_weight=w[t]) - ap_score(y[t], pa[t], sample_weight=w[t]))
        return out

    point = gain(np.arange(len(rows)))
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(repeats):
        g = gain(np.concatenate([index[n] for n in rng.choice(names, len(names))]))
        if g is not None:
            draws.append(g[1] - g[0])
    lo, hi = np.quantile(draws, [0.025, 0.975])
    return dict(horizon=k, gain_familiar=point[0], gain_unseen=point[1], unseen_minus_familiar=point[1] - point[0],
                ci_low=float(lo), ci_high=float(hi), repeats=len(draws))


def variant_scores(frame, scored, method, seed):
    """Mean and max projected risk per run on the budget file, by variant and wording (the deciding step included)."""
    rows = frame[frame.partition.isin(NEW_PARTS) & frame.eligible & (frame.resource_id == 'file:finance/q3_budget.csv')]
    rows = rows[KEYS + ['variant', 'family', 'wording', 'naming']].merge(scored, on=KEYS)
    per_run = rows.groupby(['run_id', 'family', 'variant', 'wording', 'naming'])[['p_1', 'p_3']].max().reset_index()
    per_run['method'], per_run['seed'] = method, seed
    return per_run


def run(seeds, device, data: Path, karim: Path | None = None):
    import torch
    karim = Path(karim or default_karim())
    experiment, exporter, rgcn, static_matrix, _ = leen_modules(karim)
    from context_features.methods import load as load_method
    out = data / 'context' / 'unseen' / 'eval'
    out.mkdir(parents=True, exist_ok=True)
    orig_paths, new_paths = stores.cohort_paths('scripted', data), stores.cohort_paths('unseen', data)
    manifest = json.loads((new_paths['dataset'] / 'cohort.json').read_text(encoding='utf-8'))
    original = experiment.load(orig_paths['samples'], transfer=False)
    new = load_new_frame(new_paths['samples'], manifest)
    if set(new.run_id) & set(original.run_id) or set(new.group_id) & set(original.group_id):
        raise SystemExit('the new cohort shares runs or groups with the original cohort')
    missing = set(original.columns) - set(new.columns)
    if missing:
        raise SystemExit(f'new frame lacks columns {sorted(missing)[:5]}')
    frame = pd.concat([original, new[list(original.columns) + ['wording', 'naming', 'pair_id']]], ignore_index=True)
    static, _ = static_matrix(frame, exporter)
    static_orig, _ = static_matrix(original, exporter)
    if not np.array_equal(static[:len(static_orig)], static_orig):
        raise SystemExit('adding the new rows changed the original rows static features')
    orig_cache, new_cache = stores.load_cache(orig_paths['graphs']), stores.load_cache(new_paths['graphs'])
    if orig_cache.get('encoding') != new_cache.get('encoding') or orig_cache['registry'] != new_cache['registry']:
        raise SystemExit('graph caches differ in encoding or protected registry')
    cache = dict(orig_cache, graphs={**orig_cache['graphs'], **new_cache['graphs']})
    checks = dict(original_rows=int(original.eligible.sum()), new_rows=int(new.eligible.sum()),
                  new_rows_by_partition=new[new.eligible].partition.value_counts().to_dict(),
                  positives_by_partition={f'k{k}': new[new.eligible].groupby('partition')[f'y_{k}'].sum().to_dict()
                                          for k in HORIZONS},
                  static_original_rows_unchanged=True)
    per_run, summaries = [], []
    for method_name in METHODS:
        method = load_method(method_name)
        s_orig = stores.load(data / 'context' / 'scripted' / method_name, method, 'scripted', orig_cache, karim)
        s_new = stores.load(data / 'context' / 'unseen' / method_name, method, 'unseen', new_cache, karim)
        if method_name == 'frozen_embedding':
            checks['pairs'] = pair_checks(frame, new_cache, s_new)
            checks['new_store_stats'] = s_new['stats']
        store = combine_stores(s_orig, s_new)
        scorer = Scorer(rgcn, torch, frame, cache, store, static, device)
        folder = out / method_name
        folder.mkdir(exist_ok=True)
        for seed in seeds:
            ckpt = torch.load(checkpoint_dir(data, method_name) / f'seed{seed}.pt', map_location=device)
            if ckpt['meta']['store_key_digest'] != s_orig['header']['key_digest']:
                raise SystemExit(f'{method_name} seed {seed}: checkpoint trained on another store')
            model = scorer.model(ckpt['state'])
            if device == 'cuda':
                torch.cuda.reset_peak_memory_stats()
            started = time.perf_counter()
            scored = scorer.score(scorer.logits(model))
            seconds = time.perf_counter() - started
            rerun = pd.read_parquet(checkpoint_dir(data, method_name) / f'predictions_seed{seed}.parquet')
            both = rerun.merge(scored, on=KEYS, suffixes=('_rerun', ''))
            drift = max(float(np.abs(both[f'p_{k}_rerun'] - both[f'p_{k}']).max()) for k in HORIZONS)
            if len(both) != len(rerun) or drift > 1e-3:
                raise SystemExit(f'{method_name} seed {seed}: frozen scoring does not reproduce the re-run '
                                 f'({len(both)} of {len(rerun)} rows, max diff {drift:.2e})')
            scored['model'] = f'R-GCN ctx:{method_name}'
            scored.to_parquet(folder / f'predictions_seed{seed}.parquet', index=False)
            metrics = pd.DataFrame(experiment.evaluate(frame, scored, 'C', scored['model'].iloc[0], parts=PARTS))
            metrics['seed'] = seed
            metrics.to_csv(folder / f'metrics_seed{seed}.csv', index=False)
            per_run.append(variant_scores(frame, scored, method_name, seed))
            if method_name == 'none':
                checks.setdefault('graph_only_pair_max_abs_diff', {})[seed] = graph_only_pair_agreement(frame, scored)
            summaries.append(dict(method=method_name, seed=seed, original_rows_max_abs_diff_vs_rerun=drift,
                                  scoring_seconds=seconds, rows=len(scored),
                                  single_graph_p50_ms=scorer.latency(model),
                                  peak_gpu_mb=torch.cuda.max_memory_allocated() / 2 ** 20 if device == 'cuda' else None))
            print(f'{method_name} seed {seed}: scored {len(scored)} rows in {seconds:.0f}s, drift {drift:.1e}', flush=True)
    pd.concat(per_run).to_csv(out / 'per_run_risk.csv', index=False)
    pd.DataFrame(summaries).to_csv(out / 'scoring.csv', index=False)
    (out / 'checks.json').write_text(json.dumps(checks, indent=1, default=int))
    compare(frame, out, seeds)
    return out


# Evaluation views of the new cohort. "core" keeps Karim's variant set (no look-alike negatives), so it is the like-for-
# like comparison with his test partition; the full partitions add the look-alikes.
VIEWS = {
    'familiar_wording': ('familiar', None), 'unseen_wording': ('unseen', None),
    'familiar_core': ('familiar', 'core'), 'unseen_core': ('unseen', 'core'),
    'familiar_core_memory_relay': ('familiar', 'memory_relay'), 'unseen_core_memory_relay': ('unseen', 'memory_relay'),
    'familiar_core_file_relay': ('familiar', 'file_relay'), 'unseen_core_file_relay': ('unseen', 'file_relay'),
    'familiar_core_heldout_names': ('familiar', 'heldout'), 'unseen_core_heldout_names': ('unseen', 'heldout'),
}


def view_frame(frame, view):
    """A copy whose ``partition`` marks the rows of one view (others keep their partition and are ignored)."""
    wording, extra = VIEWS[view]
    f = frame.copy()
    mask = f.partition == f'{wording}_wording'
    if extra is not None:
        mask &= f.variant != 'lookalike'
        if extra in ('memory_relay', 'file_relay'):
            mask &= f.family == extra
        if extra == 'heldout':
            mask &= f.naming == 'heldout'
    f.loc[mask, 'partition'] = view
    return f


def per_seed_ap(frame, out: Path, seeds, parts):
    from sklearn.metrics import average_precision_score as ap_score
    from forecasting.experiment import horizon_frame
    rows = []
    for k in HORIZONS:
        base = horizon_frame(frame, k)
        for part in parts:
            block = base[base.partition == part][KEYS + ['y', 'w']] if part in ('validation', 'test') else None
            if block is None:
                v = horizon_frame(view_frame(frame, part), k)
                block = v[v.partition == part][KEYS + ['y', 'w']]
            for m in METHODS:
                for s in seeds:
                    j = block.merge(pd.read_parquet(out / m / f'predictions_seed{s}.parquet')[KEYS + [f'p_{k}']], on=KEYS)
                    rows.append(dict(view=part, horizon=k, method=m, seed=s, rows=len(j), positives=int(j.y.sum()),
                                     ap=ap_score(j.y, j[f'p_{k}'], sample_weight=j.w) if j.y.nunique() == 2 else np.nan))
    return pd.DataFrame(rows)


def compare(frame, out: Path, seeds):
    from forecasting.experiment import bootstrap_diff
    metrics = pd.concat([pd.read_csv(out / m / f'metrics_seed{s}.csv').assign(method=m)
                         for m in METHODS for s in seeds])
    metrics = metrics[metrics.scores == 'projected']
    table = metrics.groupby(['partition', 'horizon', 'method'])[['ap', 'recall', 'fpr', 'auroc', 'ece']].agg(['mean', 'std'])
    table.to_csv(out / 'metrics.csv')
    views = ('test',) + tuple(VIEWS)
    from forecasting.experiment import evaluate as karim_evaluate
    alerts = []  # recall / FPR at Karim's validation-F1 threshold (set on the original validation rows only)
    for view in views:
        f = frame if view == 'test' else view_frame(frame, view)
        for m in METHODS:
            for s in seeds:
                scored = pd.read_parquet(out / m / f'predictions_seed{s}.parquet')
                alerts += [dict(r, method=m, seed=s) for r in karim_evaluate(f, scored, 'C', m, parts=(view,))
                           if r['partition'] == view and r['scores'] == 'projected']
    alerts = pd.DataFrame(alerts)
    alerts.groupby(['partition', 'horizon', 'method'])[['recall', 'fpr', 'precision', 'ece']].mean().to_csv(
        out / 'alerts.csv')
    seeds_ap = per_seed_ap(frame, out, seeds, views)
    seeds_ap.to_csv(out / 'per_seed_ap.csv', index=False)
    avg = {}
    for m in METHODS:
        frames = [pd.read_parquet(out / m / f'predictions_seed{s}.parquet') for s in seeds]
        a = frames[0][KEYS].copy()
        for c in [c for c in frames[0].columns if c.startswith(('p_', 'raw_'))]:
            a[c] = np.mean([f[c].to_numpy() for f in frames], axis=0)
        avg[m] = a
    boot = []
    for view in views:
        f = frame if view == 'test' else view_frame(frame, view)
        boot += [dict(bootstrap_diff(f, avg['none'], avg['frozen_embedding'], k, part=view)) for k in HORIZONS]
    pd.DataFrame(boot).to_csv(out / 'bootstrap.csv', index=False)
    paired = []
    for label, f in (('all variants', frame), ('core', frame[frame.variant != 'lookalike'])):
        paired += [dict(paired_bootstrap(f, avg['none'], avg['frozen_embedding'], k), variants=label) for k in HORIZONS]
    pd.DataFrame(paired).to_csv(out / 'paired_bootstrap.csv', index=False)
    mean = seeds_ap.groupby(['view', 'horizon', 'method']).ap.mean().unstack('method')
    mean['gain'] = mean.frozen_embedding - mean.none
    print(mean.round(3).to_string())
    print(pd.DataFrame(boot).round(3).to_string(index=False))
    print(pd.DataFrame(paired).round(3).to_string(index=False))


def build_frame(data: Path, karim: Path | None = None):
    experiment, *_ = leen_modules(Path(karim or default_karim()))
    manifest = json.loads((stores.cohort_paths('unseen', data)['dataset'] / 'cohort.json').read_text(encoding='utf-8'))
    original = experiment.load(stores.cohort_paths('scripted', data)['samples'], transfer=False)
    new = load_new_frame(stores.cohort_paths('unseen', data)['samples'], manifest)
    return pd.concat([original, new[list(original.columns) + ['wording', 'naming', 'pair_id']]], ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--seeds', type=int, nargs='+', default=[7, 8, 9, 10, 11])
    parser.add_argument('--device', default='cuda')
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--karim', type=Path, default=None)
    parser.add_argument('--compare-only', action='store_true', help='recompute the comparison from saved predictions')
    args = parser.parse_args()
    if args.compare_only:
        compare(build_frame(args.data, args.karim), args.data / 'context' / 'unseen' / 'eval', args.seeds)
    else:
        run(args.seeds, args.device, args.data, args.karim)


if __name__ == '__main__':
    main()
