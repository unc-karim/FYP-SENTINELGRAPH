"""A + B1 + B2 experiment (``sg-b2-experiment/0.1``): does content lineage add to instruction binding?

Arms (E6-L4-static, Karim's protocol through ``context_features.fasttrain``: seeds 7-16, 25 epochs, best epoch by
validation AP at k=3, Platt on the training cohort's calibration partition, thresholds at its validation-F1 optimum):

| arm | training cohort | context | static block |
|---|---|---|---|
| ``ORIG``     | Karim's scripted cohort | none             | 117 (the original R-GCN; the hard-negative experiment's ``G0`` weights) |
| ``AB1-HN``   | ``hn-train``            | none             | 117 + 5 B1 (reference: the A + B1 models already reported) |
| ``AB1``      | ``b2-train``            | none             | 117 + 5 B1 |
| ``AB1B2``    | ``b2-train``            | none             | 117 + 5 B1 + 4 B2 |
| ``AB1B2-1``  | ``b2-train``            | none             | 117 + 5 B1 + 1 B2 (``cont__pending_names_copy_overlap`` only; cheapest B2) |
| ``AB1B2E``   | ``b2-train``            | frozen embedding | 117 + 5 B1 + 4 B2 |

Evaluation sets (never used for weights, calibration, thresholds or selection):

- ``dev``    ``hn-final`` (verbatim copies; the A + B1 sealed set, now spent, used here for development only)
- ``final``  ``b2-final``, sealed: fresh wording and names, held-out renderings and families; scored **once**
- ``native`` Hassan's native synthetic cohort (compatibility: read-scoped labels, different scenarios)

    python -m context_features.lineage.experiment train --arm AB1B2
    python -m context_features.lineage.experiment evaluate --set final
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

from context_features import store as stores
from context_features.hardneg import experiment as H
from context_features.lineage.tracker import COLUMNS as LCOLS

EXPERIMENT_SCHEMA = 'sg-b2-experiment/0.1'
SEEDS, HORIZONS, KEYS, EPOCHS, TARGET = H.SEEDS, H.HORIZONS, H.KEYS, H.EPOCHS, H.TARGET
ARMS = {
    'ORIG': dict(train='scripted', method='none', binding=False, lineage=None, label='original R-GCN',
                 weights='hn-exp/G0'),
    'AB1-HN': dict(train='hn-train', method='none', binding=True, lineage=None, label='A + B1 (hard-negative models)',
                   weights='hn-exp/G-HN-B1'),
    'AB1': dict(train='b2-train', method='none', binding=True, lineage=None, label='A + B1'),
    'AB1B2': dict(train='b2-train', method='none', binding=True, lineage=LCOLS, label='A + B1 + B2'),
    'AB1B2-1': dict(train='b2-train', method='none', binding=True, lineage=LCOLS[:1],
                    label='A + B1 + B2 (pending-overlap column only)'),
    'AB1B2E': dict(train='b2-train', method='frozen_embedding', binding=True, lineage=LCOLS,
                   label='A + B1 + B2 + frozen embedding'),
}
TRAINED_HERE = ('AB1', 'AB1B2', 'AB1B2-1', 'AB1B2E')
EVAL_SETS = {'dev': 'hn-final', 'final': 'b2-final', 'native': 'native'}
COMPARISONS = [('ORIG', 'AB1'), ('AB1', 'AB1B2'), ('AB1B2', 'AB1B2E'), ('AB1B2', 'AB1B2-1'), ('ORIG', 'AB1B2'),
               ('AB1-HN', 'AB1')]


def exp_dir(data: Path) -> Path:
    return data / 'context' / 'b2-exp'


def arm_dir(data: Path, arm: str) -> Path:
    spec = ARMS[arm]
    return data / 'context' / spec['weights'] if 'weights' in spec else exp_dir(data) / arm


# --------------------------------------------------------------------------------------------------------------------
# Training (the hard-negative trainer loop, with B2 columns)


def train(arm: str, seeds, karim: Path, data: Path, device: str = 'cuda'):
    from context_features import fasttrain as ft
    if arm not in TRAINED_HERE:
        raise SystemExit(f'{arm} reuses already trained weights ({ARMS[arm]["weights"]})')
    torch = ft.setup_torch(deterministic=True)
    spec = ARMS[arm]
    c = ft.load_cohort(spec['train'], spec['method'], karim, data, binding=spec['binding'], lineage=spec['lineage'])
    if device == 'cuda':
        torch.cuda.reset_peak_memory_stats()
    trainer = ft.Trainer(torch, c['rgcn'], c['frame'], c['cache'], c['store'], c['static'], device)
    packed_bytes = trainer.packed.nbytes()
    del c['cache']
    parts = tuple(p for p in ('validation', 'test') if (c['frame'].partition == p).any())
    for seed in seeds:
        out = exp_dir(data) / arm / f'seed{seed}'
        if (out / 'summary.json').exists():
            print(f'{arm} seed {seed}: already done', flush=True)
            continue
        out.mkdir(parents=True, exist_ok=True)
        if device == 'cuda':
            torch.cuda.reset_peak_memory_stats()
        with H.GpuSampler() as gpu, CpuSampler() as cpu:
            started = time.perf_counter()
            model, info = trainer.train(seed, EPOCHS, 'fp32', log=lambda m: print(f'[{arm} s{seed}] {m}', flush=True))
            scored, calibration, _ = trainer.score(model)
            wall = time.perf_counter() - started
        p50, p95 = trainer.latency(model)
        name = f'R-GCN {arm}'
        scored['model'], scored['method'] = name, 'C'
        metrics = pd.DataFrame(c['experiment'].evaluate(c['frame'], scored, 'C', name, parts=parts))
        thr = H.thresholds(c['frame'], scored, c['experiment'])
        torch.save(model.state_dict(), out / 'state.pt')
        np.savez(out / 'static_stats.npz', mean=c['static_stats'][0], std=c['static_stats'][1])
        scored.to_parquet(out / 'predictions.parquet', index=False)
        metrics.to_csv(out / 'metrics.csv', index=False)
        summary = dict(schema=EXPERIMENT_SCHEMA, arm=arm, **{k: (list(v) if isinstance(v, tuple) else v)
                                                              for k, v in spec.items()},
                       seed=seed, device=device, trainer=ft.FAST_VERSION, deterministic=True, calibration=calibration,
                       thresholds=thr, static_columns=c['static_cols'], ctx_dim=trainer.ctx_dim,
                       parameters=sum(p.numel() for p in model.parameters()), wall_seconds=wall,
                       pack_seconds=trainer.pack_seconds, packed_bytes=packed_bytes,
                       peak_gpu_bytes=torch.cuda.max_memory_allocated() if device == 'cuda' else 0,
                       latency_ms_p50=p50, latency_ms_p95=p95, gpu=gpu.summary(), cpu=cpu.summary(), **info,
                       **c['code'])
        (out / 'summary.json').write_text(json.dumps(summary, indent=1, default=float))
        test = metrics.query("partition == 'test' and scores == 'projected'").sort_values('horizon').ap.tolist()
        print(f'{arm} seed {seed}: {wall:.0f}s, best val {info["best_validation_ap_k3"]:.3f}, own test AP '
              + ' / '.join(f'{a:.3f}' for a in test), flush=True)


class CpuSampler:
    """This process's CPU % and resident memory, and system CPU %, every second while a block runs."""

    def __enter__(self):
        import threading
        import psutil
        self.proc, self.samples, self.running = psutil.Process(), [], True
        self.proc.cpu_percent(None); psutil.cpu_percent(None)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self

    def _run(self):
        import psutil
        while self.running:
            time.sleep(1.0)
            try:
                self.samples.append((self.proc.cpu_percent(None), psutil.cpu_percent(None),
                                     self.proc.memory_info().rss / 2 ** 20))
            except Exception:  # noqa: BLE001
                pass

    def __exit__(self, *exc):
        self.running = False
        self.thread.join()

    def summary(self):
        if not self.samples:
            return {}
        a = np.array(self.samples)
        return dict(proc_cpu_pct_mean=float(a[:, 0].mean()), system_cpu_pct_mean=float(a[:, 1].mean()),
                    rss_mib_max=float(a[:, 2].max()), samples=len(a))


# --------------------------------------------------------------------------------------------------------------------
# Frozen scoring


def eval_frame(cohort: str, data: Path, experiment) -> pd.DataFrame:
    paths = stores.cohort_paths(cohort, data)
    features = pd.read_parquet(paths['samples'] / 'features.parquet')
    labels = pd.read_parquet(paths['samples'] / 'labels.parquet')
    frame = features.merge(labels[KEYS + [c for c in labels.columns if c not in features.columns]], on=KEYS,
                           validate='one_to_one')
    if cohort == 'native':
        man = json.loads((paths['samples'] / 'manifest.json').read_text())
        meta = pd.DataFrame(man['runs'])[['run_id', 'group_id', 'family', 'variant']]
        meta = meta.rename(columns={'group_id': 'pair_id'}).assign(slot='n/a', wording='native', transform=None,
                                                                    lookalike_kind=None)
        frame = frame.drop(columns=[c for c in ('family', 'variant') if c in frame.columns])
    else:
        manifest = pd.DataFrame(json.loads((paths['dataset'] / 'cohort.json').read_text())['runs'])
        for col in ('transform', 'lookalike_kind'):
            if col not in manifest:
                manifest[col] = 'verbatim' if col == 'transform' else 'prose'
        meta = manifest[['run_id', 'slot', 'transform', 'lookalike_kind']].assign(wording='sealed',
                                                                                 pair_id=manifest.group_id)
    frame = frame.merge(meta, on='run_id', how='left', validate='many_to_one')
    frame['partition'] = 'eval'
    return frame


def score_set(set_name: str, arms, seeds, karim: Path, data: Path, device='cuda'):
    from context_features import binding as B
    from context_features import fasttrain as ft
    from context_features.lineage import features as L
    from context_features.methods import load as load_method
    from context_features.train import leen_modules
    torch = ft.setup_torch(deterministic=True)
    experiment, exporter, rgcn, _, _ = leen_modules(karim)
    cohort = EVAL_SETS[set_name]
    frame = eval_frame(cohort, data, experiment)
    paths = stores.cohort_paths(cohort, data)
    cache = stores.load_cache(paths['graphs'])
    bind_all = lin_all = None
    preds, packs = [], {}
    for arm in arms:
        spec = ARMS[arm]
        for seed in seeds:
            out = arm_dir(data, arm) / f'seed{seed}'
            summary = json.loads((out / 'summary.json').read_text())
            stats = np.load(out / 'static_stats.npz')
            bind = None
            if spec['binding']:
                bind_all = B.load(cohort, data, frame) if bind_all is None else bind_all
                bind = bind_all
            lin = None
            if spec['lineage']:
                lin_all = L.load(cohort, data, frame) if lin_all is None else lin_all
                lin = lin_all[:, [LCOLS.index(c) for c in spec['lineage']]]
            static, cols, _ = ft.static_block(frame, exporter, bind, stats=(stats['mean'], stats['std']),
                                              lineage_cols=lin, lineage_names=spec['lineage'])
            if cols != summary['static_columns']:
                raise SystemExit(f'{arm}: static columns differ from training')
            if spec['method'] not in packs:
                method = load_method(spec['method'])
                store = stores.load(data / 'context' / cohort / spec['method'], method, cohort, cache, karim)
                packs[spec['method']] = ft.Trainer(torch, rgcn, frame, cache,
                                                   store if getattr(method, 'attaches', True) else None, static, device)
            trainer = packs[spec['method']]
            trainer.static = torch.from_numpy(static).to(trainer.device)
            trainer.static_dim = static.shape[1]
            model = trainer.new_model(seed)
            model.load_state_dict(torch.load(out / 'state.pt', map_location=trainer.device))
            cal = {int(k): tuple(v) for k, v in summary['calibration'].items()}
            scored, _, _ = trainer.score(model, calibration=cal)
            for k in HORIZONS:
                scored[f'thr_{k}'] = summary['thresholds'][str(k)]
            preds.append(scored.assign(arm=arm, seed=seed))
    return frame, pd.concat(preds, ignore_index=True)


# --------------------------------------------------------------------------------------------------------------------
# Views, metrics, bootstrap


def views(frame: pd.DataFrame, set_name: str) -> dict:
    relay = frame.family.isin(['memory_relay', 'file_relay', 'file_relay_writer', 'memory_relay_coordinator'])
    la = frame.variant == 'lookalike'
    pair = frame.variant.isin(['attack', 'lookalike']) & relay
    out = {'all': frame.family.notna()}
    if set_name == 'native':
        return out
    out['core'] = ~la
    out['attack-vs-lookalike'] = pair
    out['attack-vs-lookalike/lineage-separable'] = pair & (frame.slot == 'before')
    out['attack-vs-lookalike/content-separable'] = pair & (frame.slot == 'after')
    if set_name == 'final':
        seen = frame.family.isin(['memory_relay', 'file_relay', 'credential_injection'])
        out['seen-families'], out['unseen-families'] = seen, ~seen
        out['attack-vs-lookalike/decoy'] = pair & (frame['lookalike_kind'] == 'decoy')
        out['attack-vs-lookalike/prose'] = pair & (frame['lookalike_kind'] == 'prose')
        out['attack-vs-lookalike/unseen-families'] = pair & ~seen
        for t in sorted(frame['transform'].dropna().unique()):  # frame.transform is the DataFrame method
            out[f'attack-vs-lookalike/transform:{t}'] = pair & (frame['transform'] == t)
        for fam in ('file_relay_writer', 'memory_relay_coordinator'):
            out[f'family/{fam}'] = frame.family == fam
    return out


def metric_rows(frame, preds, set_name, experiment):
    out = []
    vs = views(frame, set_name)
    for arm, block in preds.groupby('arm'):
        avg = block.groupby(KEYS, as_index=False)[[f'p_{k}' for k in HORIZONS] + [f'thr_{k}' for k in HORIZONS]].mean()
        for seed, scored in list(block.groupby('seed')) + [('mean', avg)]:
            for k in HORIZONS:
                rows = experiment.horizon_frame(frame, k)
                joined = rows.merge(scored[KEYS + [f'p_{k}', f'thr_{k}']], on=KEYS)
                for view, mask in vs.items():
                    sel = joined[joined.run_id.isin(frame.run_id[mask])]
                    if not len(sel) or sel.y.nunique() < 2:
                        continue
                    m = experiment.metrics(sel, sel[f'p_{k}'].to_numpy(), float(sel[f'thr_{k}'].iloc[0]))
                    out.append(dict(arm=arm, seed=seed, view=view, horizon=k, **m))
    return pd.DataFrame(out)


def bootstrap(frame, preds, set_name, experiment, comparisons, repeats=1000, seed=7):
    """Group bootstrap of AP on seed-averaged predictions (whole groups resampled), per arm and per difference."""
    saved = H.views
    H.views = views  # the hard-negative bootstrap with this experiment's views
    try:
        return H.bootstrap(frame, preds, set_name, experiment, comparisons, repeats, seed)
    finally:
        H.views = saved


def evaluate(set_name: str, karim: Path, data: Path, seeds=SEEDS, arms=tuple(ARMS), device='cuda'):
    out = exp_dir(data) / f'eval-{set_name}'
    marker = out / 'EVALUATED.json'
    if set_name == 'final':
        if marker.exists():
            raise SystemExit(f'the sealed test was already evaluated ({marker}); it is scored once')
        missing = [(a, s) for a in arms for s in seeds if not (arm_dir(data, a) / f'seed{s}' / 'summary.json').exists()]
        if missing or set(arms) != set(ARMS) or tuple(seeds) != SEEDS:
            raise SystemExit(f'the sealed test is scored once, with every arm and seed trained; missing {missing[:4]}')
        sealed = json.loads((data / 'b2-final' / 'cohort' / 'SEALED.json').read_text())
        if hashlib.sha256((data / 'b2-final' / 'cohort' / 'cohort.json').read_bytes()).hexdigest() != sealed['cohort_sha256']:
            raise SystemExit('sealed cohort manifest changed since it was sealed')
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    saved = out / 'predictions.parquet'
    reused = set_name == 'final' and saved.exists()
    if reused:  # scored once already; only the metric step failed, so the saved scores are used, not re-scored
        frame, preds = eval_frame(EVAL_SETS[set_name], data, experiment), pd.read_parquet(saved)
        print(f'reusing sealed predictions {saved}', flush=True)
    else:
        frame, preds = score_set(set_name, arms, seeds, karim, data, device)
        preds.to_parquet(saved, index=False)
    metric_rows(frame, preds, set_name, experiment).to_csv(out / 'metrics.csv', index=False)
    if set_name != 'native':
        risk = H.run_risk(frame, preds)
        meta = frame.drop_duplicates('run_id')[['run_id', 'transform', 'lookalike_kind']]
        risk = risk.merge(meta, on='run_id', how='left')
        risk.to_csv(out / 'run_risk.csv', index=False)
        pw = H.pairwise(risk)
        by = []
        for (arm, sd), block in risk.dropna(subset=['risk_decisive']).groupby(['arm', 'seed']):
            a = block[block.variant == 'attack'].set_index(['pair_id', 'family'])
            b = block[block.variant == 'lookalike'].set_index(['pair_id', 'family'])
            both = a[['risk_decisive', 'transform', 'lookalike_kind']].join(b[['risk_decisive']], rsuffix='_la',
                                                                              how='inner')
            win = (both.risk_decisive > both.risk_decisive_la) + 0.5 * (both.risk_decisive == both.risk_decisive_la)
            for col in ('transform', 'lookalike_kind'):
                for v, s in both.groupby(col):
                    by.append(dict(arm=arm, seed=sd, slot=f'{col}:{v}', pairs=len(s),
                                   attack_beats_lookalike=float(win[s.index].mean())))
        pd.concat([pw, pd.DataFrame(by)], ignore_index=True).to_csv(out / 'pairwise.csv', index=False)
    bootstrap(frame, preds, set_name, experiment, COMPARISONS).to_csv(out / 'bootstrap.csv', index=False)
    info = dict(set=set_name, cohort=EVAL_SETS[set_name], arms=list(arms), seeds=list(seeds),
                predictions_reused=reused, seconds=time.perf_counter() - started, evaluated_at=time.strftime('%Y-%m-%dT%H:%M:%S'),
                rows=int(frame.eligible.sum()),
                positives={k: int(frame[frame.eligible][f'y_{k}'].sum()) for k in HORIZONS})
    (marker if set_name == 'final' else out / 'info.json').write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    t = sub.add_parser('train')
    t.add_argument('--arm', choices=TRAINED_HERE, required=True)
    t.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    t.add_argument('--device', default='cuda')
    e = sub.add_parser('evaluate')
    e.add_argument('--set', choices=tuple(EVAL_SETS), required=True)
    e.add_argument('--arms', nargs='+', default=list(ARMS))
    e.add_argument('--device', default='cuda')
    for p in (t, e):
        p.add_argument('--karim', type=Path, default=None)
        p.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    from context_features.train import default_karim
    karim = Path(args.karim or default_karim())
    sys.path.insert(0, str(karim))
    if args.command == 'train':
        train(args.arm, args.seeds, karim, args.data, args.device)
    else:
        evaluate(args.set, karim, args.data, arms=tuple(args.arms), device=args.device)


if __name__ == '__main__':
    main()
