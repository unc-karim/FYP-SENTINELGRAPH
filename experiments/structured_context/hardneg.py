"""Look-alike robustness of the structured representations on Youssef's counterbalanced hard-negative cohorts.

Why: on the native and scripted cohorts a text representation can win by recognising templates that occur only in
attack runs. Youssef's counterbalanced cohorts remove that shortcut: attack, look-alike and hard-negative runs of a
group execute the same episodes and differ only in the final target (``context_features.hardneg.cohort``). The sealed
``hn-final`` set adds sealed wording, disjoint names and two attack families never seen in training.

The protocol is Youssef's (``context_features.hardneg.experiment``): Karim's training recipe (25 epochs, best epoch
on validation AP at k = 3, Platt on the calibration partition), validation-F1 thresholds, his views (all runs, core,
attack versus look-alike, unseen families), decisive-row risk, pairwise ranking and group bootstrap. The arm list is
extended and the trainer is Karim's original one (see "Trainer" below):

| arm        | training cohort | context                          | static block        |
|------------|-----------------|----------------------------------|---------------------|
| G-HN       | hn-train        | none                             | 117                 |
| E-HN       | hn-train        | Youssef's frozen embeddings      | 117                 |
| SH-HN      | hn-train        | sc_hash (structured, hashed)     | 117                 |
| SK-HN      | hn-train        | sc_kv (structured, MiniLM)       | 117                 |
| G-HN-B1    | hn-train        | none                             | 117 + 5 B1 binding  |
| SH-HN-B1   | hn-train        | sc_hash                          | 117 + 5 B1 binding  |

Trainer. Youssef's ``fast-train/1`` packs every batch for a GPU; on this study's CPU-only machine it took 971 s per
epoch (about 7 h per seed), which made 6 arms x 5 seeds infeasible. ``fasttrain verify`` (Youssef, step-by-step on
CPU) established that it is numerically equivalent to Karim's ``forecasting.rgcn.train``, so the arms here are trained
with **Karim's original trainer** on CPU, through the same model-class and batch swap as ``context_features.train``,
with Youssef's static block (117 B-full columns, + 5 B1 columns), 25 epochs and seeds 7-11. Platt coefficients are
recovered from the trained model's logits on the calibration partition, refitted exactly as Karim fits them, and
checked against Karim's own calibrated scores (``platt_max_abs_diff`` in every summary). Thresholds are Youssef's
(validation-F1 per horizon). Scoring of the sealed set uses the same frozen model, coefficients and thresholds.
Because the trainer differs from Youssef's GPU runs (and the regenerated ``hn-final`` is not byte-identical to the one
he scored), these numbers are compared only with each other, never with his published ones.

The sealed set is scored exactly once, after every arm and seed is trained (a marker refuses a second scoring).
Outputs: ``<data>/context/hn-exp-cpu/<arm>/seed<N>/`` and ``.runtime/structured-context/hardneg/``.

    python experiments/structured_context/hardneg.py train --arm SH-HN --threads 1
    python experiments/structured_context/hardneg.py evaluate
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from context_features import store as stores  # noqa: E402
from context_features.hardneg import experiment as X  # noqa: E402

SEEDS = (7, 8, 9, 10, 11)
X.ARMS.update({
    'SH-HN': dict(train='hn-train', method='sc_hash', binding=False, label='structured hash'),
    'SK-HN': dict(train='hn-train', method='sc_kv', binding=False, label='structured key-value'),
    'SH-HN-B1': dict(train='hn-train', method='sc_hash', binding=True, label='structured hash + B1'),
})
ARMS = ('G-HN', 'E-HN', 'SH-HN', 'SK-HN', 'G-HN-B1', 'SH-HN-B1')
COMPARISONS = [('G-HN', 'E-HN'), ('G-HN', 'SH-HN'), ('G-HN', 'SK-HN'), ('E-HN', 'SH-HN'), ('E-HN', 'SK-HN'),
               ('G-HN', 'G-HN-B1'), ('G-HN-B1', 'SH-HN-B1'), ('SH-HN', 'SH-HN-B1')]
OUT = ROOT / '.runtime/structured-context/hardneg'


TRAINER = 'karim-rgcn.train/cpu'


def exp_dir(data: Path, smoke: bool = False) -> Path:
    return data / 'context' / ('hn-exp-cpu-smoke' if smoke else 'hn-exp-cpu')


def _graph_keys(frame, rgcn, cache):
    """Karim's row bookkeeping: eligible rows, (run, step) -> [(resource, rtype, row)], keys per partition."""
    data = frame[frame.eligible].reset_index(drop=True)
    rtypes = {e['resource_id']: [float(e['resource_type'] == t) for t in rgcn.RTYPES] for e in cache['registry']}
    by_graph = {}
    for i, row in enumerate(data[X.KEYS].itertuples(index=False)):
        by_graph.setdefault((row.run_id, row.decision_step), []).append((row.resource_id, rtypes[row.resource_id], i))
    parts = data.groupby(['run_id', 'decision_step']).partition.first().to_dict()
    keys = {p: [k for k in by_graph if parts[k] == p] for p in dict.fromkeys(parts.values())}
    return data, by_graph, keys


def logits_of(model, rgcn, torch, frame, cache, store, static):
    """Logits of every eligible row, computed partition by partition in chunks of 256 graphs as Karim's train does."""
    from context_features.train import context_collate
    data, by_graph, keys = _graph_keys(frame, rgcn, cache)
    key_of = {id(g): (r, s) for r, graphs in cache['graphs'].items() for s, g in enumerate(graphs)}
    collate = context_collate(rgcn.collate, store, key_of, static, torch)
    out = np.zeros((len(data), len(X.HORIZONS)), np.float32)
    model.eval()
    with torch.no_grad():
        for split, ks in keys.items():
            for i in range(0, len(ks), 256):
                batch, rows = collate([(cache['graphs'][r][s - 1], by_graph[(r, s)]) for r, s in ks[i:i + 256]])
                out[rows] = model(rgcn.to_device(batch, torch.device('cpu'))).numpy()
    return data, out


def calibrated(data, logits, calibration):
    """Karim's scored frame from logits and per-horizon Platt coefficients (raw_k, then the horizon projection)."""
    from forecasting.projection import project
    scored = data[X.KEYS].copy()
    for j, k in enumerate(X.HORIZONS):
        a, b = calibration[k]
        scored[f'raw_{k}'] = 1.0 / (1.0 + np.exp(-(a * logits[:, j].astype(np.float64) + b)))
    projected = project(scored[[f'raw_{k}' for k in X.HORIZONS]].to_numpy())
    for j, k in enumerate(X.HORIZONS):
        scored[f'p_{k}'] = projected[:, j]
    return scored


def _store(cohort, method_name, cache, karim, data):
    from context_features.methods import load as load_method
    return stores.load(data / 'context' / cohort / method_name, load_method(method_name), cohort, cache, karim)


def _model_class(rgcn, torch, ctx_dim, static_dim):
    from context_features.model import CTX_WIDTH, context_model_class
    return context_model_class(rgcn, torch, ctx_dim, CTX_WIDTH, layers=4, static_dim=static_dim)


def train(arm: str, seeds, karim: Path, data: Path, threads: int = 1, smoke: bool = False):
    import torch
    from sklearn.linear_model import LogisticRegression
    from context_features import fasttrain as ft
    from context_features.train import PeakMemory, context_collate
    torch.set_num_threads(threads)
    spec = X.ARMS[arm]
    c = ft.load_cohort(spec['train'], spec['method'], karim, data, binding=spec['binding'])
    rgcn, frame, cache, static, experiment = c['rgcn'], c['frame'], c['cache'], c['static'], c['experiment']
    store = _store(spec['train'], spec['method'], cache, karim, data)  # 'none' attaches an all-zero, masked context
    key_of = {id(g): (r, s) for r, graphs in cache['graphs'].items() for s, g in enumerate(graphs)}
    parts = tuple(p for p in ('validation', 'test') if (frame.partition == p).any())
    for seed in seeds:
        out = exp_dir(data, smoke) / arm / f'seed{seed}'
        if (out / 'summary.json').exists():
            print(f'{arm} seed {seed}: already done', flush=True)
            continue
        made = []
        base = _model_class(rgcn, torch, store['table'].shape[1], static.shape[1])

        class Captured(base):  # records the instance Karim's train builds; its best-epoch weights are loaded at the end
            def __init__(self):
                super().__init__()
                made.append(self)

        original_model, original_collate = rgcn.RGCN, rgcn.collate
        rgcn.RGCN, rgcn.collate = Captured, context_collate(original_collate, store, key_of, static, torch)
        try:
            with PeakMemory() as memory:
                started = time.perf_counter()
                scored, info = rgcn.train(frame, cache, epochs=1 if smoke else X.EPOCHS, seed=seed, device='cpu')
                wall = time.perf_counter() - started
        finally:
            rgcn.RGCN, rgcn.collate = original_model, original_collate
        if len(made) != 1:
            raise SystemExit(f'expected one model instance, got {len(made)}')
        model = made[0]
        rows, logits = logits_of(model, rgcn, torch, frame, cache, store, static)
        cal = (rows.partition == ('calibration' if (rows.partition == 'calibration').any() else 'validation')).to_numpy()
        calibration = {}
        for j, k in enumerate(X.HORIZONS):
            sel = cal & rows[f'y_{k}'].notna().to_numpy()
            platt = LogisticRegression(C=1e6, max_iter=1000).fit(logits[sel, j:j + 1], rows[f'y_{k}'][sel].astype(int))
            calibration[k] = (float(platt.coef_[0, 0]), float(platt.intercept_[0]))
        again = calibrated(rows, logits, calibration)
        diff = max(float(np.abs(again[f'raw_{k}'].to_numpy() - scored[f'raw_{k}'].to_numpy()).max()) for k in X.HORIZONS)
        if diff > 1e-6:
            raise SystemExit(f'{arm} seed {seed}: recovered Platt scores differ from Karim\'s by {diff}')
        name = f'R-GCN {arm}'
        scored['model'], scored['method'] = name, 'C'
        metrics = pd.DataFrame(experiment.evaluate(frame, scored, 'C', name, parts=parts))
        thr = X.thresholds(frame, scored, experiment)
        out.mkdir(parents=True, exist_ok=True)
        torch.save(model.state_dict(), out / 'state.pt')
        np.savez(out / 'static_stats.npz', mean=c['static_stats'][0], std=c['static_stats'][1])
        scored.to_parquet(out / 'predictions.parquet', index=False)
        metrics.to_csv(out / 'metrics.csv', index=False)
        summary = dict(arm=arm, **spec, seed=seed, device='cpu', threads=threads, trainer=TRAINER, epochs=1 if smoke else X.EPOCHS,
                       calibration=calibration, platt_max_abs_diff=diff, thresholds=thr, static_columns=c['static_cols'],
                       ctx_dim=int(store['table'].shape[1]), store_key_digest=store['header']['key_digest'],
                       wall_seconds=wall, peak_rss_bytes=memory.peak, **info, **c['code'])
        (out / 'summary.json').write_text(json.dumps(summary, indent=1, default=float))
        test = metrics.query("partition == 'test' and scores == 'projected'").sort_values('horizon').ap.tolist()
        print(f'{arm} seed {seed}: {wall:.0f}s, best val {info["best_validation_ap_k3"]:.3f}, own test AP '
              + ' / '.join(f'{a:.3f}' for a in test), flush=True)


def score_final(arms, seeds, karim: Path, data: Path):
    """Seed-by-seed frozen predictions of every arm on the sealed cohort (same columns as Youssef's score_set)."""
    import torch
    from context_features import binding as B
    from context_features import fasttrain as ft
    from context_features.train import leen_modules
    torch.set_num_threads(4)
    experiment, exporter, rgcn, _, _ = leen_modules(karim)
    cohort = X.EVAL_SETS['final']
    frame = X.eval_frame(cohort, data, experiment)
    cache = stores.load_cache(stores.cohort_paths(cohort, data)['graphs'])
    preds, store_of = [], {}
    for arm in arms:
        spec = X.ARMS[arm]
        if spec['method'] not in store_of:
            store_of[spec['method']] = _store(cohort, spec['method'], cache, karim, data)
        store = store_of[spec['method']]
        bind = B.load(cohort, data, frame) if spec['binding'] else None
        for seed in seeds:
            out = exp_dir(data) / arm / f'seed{seed}'
            summary = json.loads((out / 'summary.json').read_text())
            stats = np.load(out / 'static_stats.npz')
            static, cols, _ = ft.static_block(frame, exporter, bind, stats=(stats['mean'], stats['std']))
            if cols != summary['static_columns'] or summary['ctx_dim'] != store['table'].shape[1]:
                raise SystemExit(f'{arm} seed {seed}: inputs differ from training')
            model = _model_class(rgcn, torch, store['table'].shape[1], static.shape[1])()
            model.load_state_dict(torch.load(out / 'state.pt', map_location='cpu'))
            rows, logits = logits_of(model, rgcn, torch, frame, cache, store, static)
            scored = calibrated(rows, logits, {int(k): tuple(v) for k, v in summary['calibration'].items()})
            for k in X.HORIZONS:
                scored[f'thr_{k}'] = summary['thresholds'][str(k)]
            preds.append(scored.assign(arm=arm, seed=seed))
            print(f'scored {arm} seed {seed}', flush=True)
    return frame, pd.concat(preds, ignore_index=True)


def evaluate(karim: Path, data: Path):
    marker = OUT / 'EVALUATED.json'
    if marker.exists():
        raise SystemExit(f'the sealed set was already scored ({marker}); it is scored once')
    missing = [(a, s) for a in ARMS for s in SEEDS if not (exp_dir(data) / a / f'seed{s}' / 'summary.json').exists()]
    if missing:
        raise SystemExit(f'train every arm and seed first; missing {missing[:4]}')
    sealed = json.loads((data / 'hn-final' / 'cohort' / 'SEALED.json').read_text())
    if hashlib.sha256((data / 'hn-final' / 'cohort' / 'cohort.json').read_bytes()).hexdigest() != sealed['cohort_sha256']:
        raise SystemExit('the sealed cohort manifest changed since it was sealed')
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    OUT.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    frame, preds = score_final(ARMS, SEEDS, karim, data)
    preds.to_parquet(OUT / 'predictions.parquet', index=False)
    X.metric_rows(frame, preds, 'final', experiment, SEEDS).to_csv(OUT / 'metrics.csv', index=False)
    risk = X.run_risk(frame, preds)
    risk.to_csv(OUT / 'run_risk.csv', index=False)
    X.pairwise(risk).to_csv(OUT / 'pairwise.csv', index=False)
    X.bootstrap(frame, preds, 'final', experiment, COMPARISONS).to_csv(OUT / 'bootstrap.csv', index=False)
    info = dict(set='final', cohort='hn-final', cohort_sha256=sealed['cohort_sha256'], trainer=TRAINER, arms=list(ARMS),
                seeds=list(SEEDS), seconds=time.perf_counter() - started, evaluated_at=time.strftime('%Y-%m-%dT%H:%M:%S'),
                rows=int(frame.eligible.sum()),
                positives={k: int(frame[frame.eligible][f'y_{k}'].sum()) for k in X.HORIZONS})
    marker.write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    t = sub.add_parser('train')
    t.add_argument('--arm', choices=ARMS, required=True)
    t.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    t.add_argument('--threads', type=int, default=1)
    t.add_argument('--smoke', action='store_true', help='1 epoch, separate folder: checks the code path only')
    sub.add_parser('evaluate')
    for p in sub.choices.values():
        p.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    from context_features.train import default_karim
    karim = Path(default_karim())
    sys.path.insert(0, str(karim))
    if args.command == 'train':
        train(args.arm, args.seeds, karim, args.data, args.threads, args.smoke)
    else:
        evaluate(karim, args.data)


if __name__ == '__main__':
    main()
