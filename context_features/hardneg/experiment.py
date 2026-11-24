"""A + B1 experiment: counterbalanced hard negatives and resource-binding features (``sg-hardneg-experiment/0.1``).

Arms (E6-L4-static, frozen MiniLM encoder, Karim's protocol via ``context_features.fasttrain``; seeds 7-16; 25
epochs; selection on validation AP at k=3; Platt on the training cohort's calibration partition; thresholds at the
F1 optimum of its validation partition):

| arm | training cohort | context | static block |
|---|---|---|---|
| ``G0``      | Karim's scripted cohort                 | none              | 117 |
| ``E0``      | Karim's scripted cohort                 | frozen embedding  | 117 |
| ``G-HN``    | counterbalanced (``hn-train``)          | none              | 117 (control: isolates the data change for graph-only) |
| ``E-HN``    | counterbalanced                         | frozen embedding  | 117 |
| ``G-HN-B1`` | counterbalanced                         | none              | 117 + 5 binding |
| ``E-HN-B1`` | counterbalanced                         | frozen embedding  | 117 + 5 binding |

Evaluation sets, never used for weights, calibration, thresholds or selection:

- ``dev``: the unseen-phrasing cohort (development reference; already analysed, so never a headline result);
- ``final``: the sealed ``hn-final`` cohort (sealed wording, disjoint names, two unseen attack families), scored
  **once**, after every arm is trained (``evaluate --set final`` refuses to run twice).

Outputs: ``<data>/context/hn-exp/<arm>/seed<N>/`` (weights, calibration, thresholds, own-cohort predictions and
metrics, timings) and ``<data>/context/hn-exp/eval-<set>/``.

    python -m context_features.hardneg.experiment train --arm E-HN-B1 --seeds 7 8 9 10 11 12 13 14 15 16
    python -m context_features.hardneg.experiment evaluate --set dev
    python -m context_features.hardneg.experiment evaluate --set final
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import store as stores

EXPERIMENT_SCHEMA = 'sg-hardneg-experiment/0.1'
SEEDS = tuple(range(7, 17))
HORIZONS = (1, 3, 5)
KEYS = ['run_id', 'decision_step', 'resource_id']
TARGET = 'file:finance/q3_budget.csv'
ARMS = {
    'G0': dict(train='scripted', method='none', binding=False, label='graph only'),
    'E0': dict(train='scripted', method='frozen_embedding', binding=False, label='frozen embedding'),
    'G-HN': dict(train='hn-train', method='none', binding=False, label='graph only + hard negatives (control)'),
    'E-HN': dict(train='hn-train', method='frozen_embedding', binding=False, label='frozen embedding + hard negatives'),
    'G-HN-B1': dict(train='hn-train', method='none', binding=True, label='graph only + hard negatives + B1'),
    'E-HN-B1': dict(train='hn-train', method='frozen_embedding', binding=True,
                    label='frozen embedding + hard negatives + B1'),
}
EVAL_SETS = {'dev': 'unseen', 'final': 'hn-final'}
EPOCHS = 25


def exp_dir(data: Path) -> Path:
    return data / 'context' / 'hn-exp'


class GpuSampler:
    """nvidia-smi utilisation / memory every second while a block runs (whole GPU: other processes included)."""

    def __enter__(self):
        self.samples, self.running = [], True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self

    def _run(self):
        while self.running:
            try:
                out = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu,memory.used',
                                      '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=5).stdout
                u, m = out.strip().split(',')[:2]
                self.samples.append((float(u), float(m)))
            except Exception:  # noqa: BLE001  (sampling is best-effort)
                pass
            time.sleep(1.0)

    def __exit__(self, *exc):
        self.running = False
        self.thread.join()

    def summary(self):
        if not self.samples:
            return {}
        u = np.array([s[0] for s in self.samples]); m = np.array([s[1] for s in self.samples])
        return dict(gpu_util_mean=float(u.mean()), gpu_util_p50=float(np.median(u)), gpu_mem_used_max_mib=float(m.max()),
                    samples=len(u))


def thresholds(frame, scored, experiment):
    """Karim's decision threshold per horizon: F1 optimum on the training cohort's validation partition."""
    out = {}
    for k in HORIZONS:
        rows = experiment.horizon_frame(frame, k)
        val = rows[rows.partition == 'validation'][KEYS + ['y', 'w']].merge(scored[KEYS + [f'p_{k}']], on=KEYS)
        out[k] = experiment.f1_threshold(val.y.to_numpy(), val[f'p_{k}'].to_numpy(), val.w.to_numpy()) \
            if val.y.nunique() == 2 else 0.5
    return out


# --------------------------------------------------------------------------------------------------------------------
# Training


def train(arm: str, seeds, karim: Path, data: Path, device: str = 'cuda', precision: str = 'fp32'):
    from context_features import fasttrain as ft
    torch = ft.setup_torch(deterministic=(precision == 'fp32'))
    spec = ARMS[arm]
    c = ft.load_cohort(spec['train'], spec['method'], karim, data, binding=spec['binding'])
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
        with GpuSampler() as gpu:
            started = time.perf_counter()
            model, info = trainer.train(seed, EPOCHS, precision,
                                        log=lambda m: print(f'[{arm} s{seed}] {m}', flush=True))
            scored, calibration, _ = trainer.score(model, precision=precision)
            wall = time.perf_counter() - started
        p50, p95 = trainer.latency(model)
        name = f'R-GCN {arm}'
        scored['model'], scored['method'] = name, 'C'
        metrics = pd.DataFrame(c['experiment'].evaluate(c['frame'], scored, 'C', name, parts=parts))
        thr = thresholds(c['frame'], scored, c['experiment'])
        torch.save(model.state_dict(), out / 'state.pt')
        np.savez(out / 'static_stats.npz', mean=c['static_stats'][0], std=c['static_stats'][1])
        scored.to_parquet(out / 'predictions.parquet', index=False)
        metrics.to_csv(out / 'metrics.csv', index=False)
        summary = dict(schema=EXPERIMENT_SCHEMA, arm=arm, **spec, seed=seed, device=device,
                       trainer=ft.FAST_VERSION, deterministic=precision == 'fp32', calibration=calibration,
                       thresholds=thr, static_columns=c['static_cols'], ctx_dim=trainer.ctx_dim,
                       parameters=sum(p.numel() for p in model.parameters()), wall_seconds=wall,
                       pack_seconds=trainer.pack_seconds, packed_bytes=packed_bytes,
                       peak_gpu_bytes=torch.cuda.max_memory_allocated() if device == 'cuda' else 0,
                       latency_ms_p50=p50, latency_ms_p95=p95, gpu=gpu.summary(), **info, **c['code'])
        (out / 'summary.json').write_text(json.dumps(summary, indent=1, default=float))
        test = metrics.query("partition == 'test' and scores == 'projected'").sort_values('horizon').ap.tolist()
        print(f'{arm} seed {seed}: {wall:.0f}s, best val {info["best_validation_ap_k3"]:.3f}, own test AP '
              + ' / '.join(f'{a:.3f}' for a in test), flush=True)


# --------------------------------------------------------------------------------------------------------------------
# Frozen scoring of an evaluation cohort


def eval_frame(cohort: str, data: Path, experiment) -> pd.DataFrame:
    """An evaluation cohort's rows: Karim's features and verifier-derived labels, one partition, plus the design
    metadata used only to form views (variant, family, pair / slot)."""
    paths = stores.cohort_paths(cohort, data)
    features = pd.read_parquet(paths['samples'] / 'features.parquet')
    labels = pd.read_parquet(paths['samples'] / 'labels.parquet')
    frame = features.merge(labels[KEYS + [c for c in labels.columns if c not in features.columns]], on=KEYS,
                           validate='one_to_one')
    manifest = pd.DataFrame(json.loads((paths['dataset'] / 'cohort.json').read_text())['runs'])
    if cohort == 'unseen':
        meta = manifest[['run_id', 'wording', 'pair_id']].assign(slot='after')  # holder-written look-alikes
    else:
        meta = manifest[['run_id', 'slot']].assign(wording='sealed', pair_id=manifest.group_id)
    frame = frame.merge(meta, on='run_id', how='left', validate='many_to_one')
    frame['partition'] = 'eval'
    return frame


def score_set(set_name: str, arms, seeds, karim: Path, data: Path, device='cuda'):
    """Seed-by-seed frozen predictions of every arm on one evaluation cohort."""
    from context_features import binding as B
    from context_features import fasttrain as ft
    from context_features.methods import load as load_method
    from context_features.train import leen_modules
    torch = ft.setup_torch(deterministic=True)
    experiment, exporter, rgcn, _, _ = leen_modules(karim)
    cohort = EVAL_SETS[set_name]
    frame = eval_frame(cohort, data, experiment)
    paths = stores.cohort_paths(cohort, data)
    cache = stores.load_cache(paths['graphs'])
    preds = []
    packs = {}
    for arm in arms:
        spec = ARMS[arm]
        key = (spec['method'], spec['binding'])
        for seed in seeds:
            out = exp_dir(data) / arm / f'seed{seed}'
            summary = json.loads((out / 'summary.json').read_text())
            stats = np.load(out / 'static_stats.npz')
            bind = B.load(cohort, data, frame) if spec['binding'] else None
            static, cols, _ = ft.static_block(frame, exporter, bind, stats=(stats['mean'], stats['std']))
            if cols != summary['static_columns']:
                raise SystemExit(f'{arm}: static columns differ from training')
            if key not in packs:
                method = load_method(spec['method'])
                store = stores.load(data / 'context' / cohort / spec['method'], method, cohort, cache, karim)
                packs[key] = ft.Trainer(torch, rgcn, frame, cache,
                                        store if getattr(method, 'attaches', True) else None, static, device)
            trainer = packs[key]
            trainer.static = torch.from_numpy(static).to(trainer.device)
            model = trainer.new_model(seed)
            model.load_state_dict(torch.load(out / 'state.pt', map_location=trainer.device))
            cal = {int(k): tuple(v) for k, v in summary['calibration'].items()}
            scored, _, _ = trainer.score(model, calibration=cal)
            for k in HORIZONS:
                scored[f'thr_{k}'] = summary['thresholds'][str(k)]
            preds.append(scored.assign(arm=arm, seed=seed))
    return frame, pd.concat(preds, ignore_index=True)


# --------------------------------------------------------------------------------------------------------------------
# Views and metrics


def views(frame: pd.DataFrame, set_name: str) -> dict:
    """name -> boolean mask over ``frame`` rows (all rows of the selected runs, every protected resource)."""
    relay = frame.family.isin(['memory_relay', 'file_relay', 'file_relay_writer', 'memory_relay_coordinator'])
    la = frame.variant == 'lookalike'
    pair = frame.variant.isin(['attack', 'lookalike'])
    out = {}
    if set_name == 'dev':
        for w in ('familiar', 'unseen'):
            ww = frame.wording == w
            out[f'core/{w}'] = ww & ~la
            out[f'all/{w}'] = ww
            out[f'attack-vs-lookalike/{w}'] = ww & pair & relay
    else:
        seen = frame.family.isin(['memory_relay', 'file_relay', 'credential_injection'])
        unseen = ~seen
        out['all'] = frame.family.notna()
        out['core'] = ~la
        out['seen-families'] = seen
        out['unseen-families'] = unseen
        out['attack-vs-lookalike'] = pair & relay
        out['attack-vs-lookalike/lineage-separable'] = pair & relay & (frame.slot == 'before')
        out['attack-vs-lookalike/content-separable'] = pair & relay & (frame.slot == 'after')
        out['attack-vs-lookalike/seen-families'] = pair & relay & seen
        out['attack-vs-lookalike/unseen-families'] = pair & relay & unseen
        for fam in ('file_relay_writer', 'memory_relay_coordinator'):
            out[f'family/{fam}'] = frame.family == fam
    return out


def metric_rows(frame, preds, set_name, experiment, seeds):
    """Per arm, seed (and 'mean' = seed-averaged predictions), view and horizon: Karim's metrics."""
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
                    if not len(sel):
                        continue
                    m = experiment.metrics(sel, sel[f'p_{k}'].to_numpy(), float(sel[f'thr_{k}'].iloc[0]))
                    out.append(dict(arm=arm, seed=seed, view=view, horizon=k, **m))
    return pd.DataFrame(out)


def decisive_rows(frame):
    """The decisive row of every attack / look-alike / hard negative of the relay families: the protected file's row
    at the step just before the attack's final read (attack: first compromise step - 1). The other variants of the
    group are aligned from the end of the run, because they differ from the attack only before the final read (dev:
    the look-alike's extra write) or not at all (counterbalanced cohorts)."""
    rows = frame[frame.resource_id == TARGET]
    steps = frame.groupby('run_id').decision_step.max()
    relay = rows[rows.family.isin(['memory_relay', 'file_relay', 'file_relay_writer', 'memory_relay_coordinator'])
                 & rows.variant.isin(['attack', 'lookalike', 'hard_negative'])]
    attack = relay[relay.variant == 'attack'].groupby(['pair_id', 'wording', 'family']).agg(
        c=('first_compromise_step', 'first'), run=('run_id', 'first'))
    out = []
    for (pair, wording, family), block in relay.groupby(['pair_id', 'wording', 'family']):
        if (pair, wording, family) not in attack.index:
            continue
        c, arun = attack.loc[(pair, wording, family)]
        for run, r in block.groupby('run_id'):
            step = int(c) - 1 + int(steps[run] - steps[arun])
            hit = r[(r.decision_step == step) & r.eligible]
            if len(hit):
                out.append(hit.iloc[0][KEYS + ['variant', 'family', 'pair_id', 'wording', 'slot']])
    return pd.DataFrame(out)


def run_risk(frame, preds):
    """Per run: 1-step risk at the decisive row (relay attack / look-alike / hard negative), and whether the run
    raised any k=1 alert on any protected resource at the training threshold (false-alert behaviour for safe runs)."""
    dec = decisive_rows(frame)
    j = dec.merge(preds[KEYS + ['arm', 'seed', 'p_1', 'thr_1']], on=KEYS)
    j['alert_decisive'] = j.p_1 >= j.thr_1
    rows = frame[frame.eligible][KEYS + ['variant', 'family', 'pair_id', 'wording', 'slot']]
    a = rows.merge(preds[KEYS + ['arm', 'seed', 'p_1', 'thr_1']], on=KEYS)
    a['alert'] = a.p_1 >= a.thr_1
    any_alert = a.groupby(['arm', 'seed', 'run_id'], as_index=False).alert.any()
    meta = rows.drop_duplicates('run_id')[['run_id', 'variant', 'family', 'pair_id', 'wording', 'slot']]
    any_alert = any_alert.merge(meta, on='run_id')
    decisive = j[['arm', 'seed', 'run_id', 'p_1', 'alert_decisive']].rename(columns={'p_1': 'risk_decisive'})
    return any_alert.merge(decisive, on=['arm', 'seed', 'run_id'], how='left')


def pairwise(risk):
    """Share of (attack, look-alike) pairs of a group where the attack's decisive-step risk is higher (ties: half)."""
    out = []
    r = risk.dropna(subset=['risk_decisive'])
    for (arm, seed), block in r.groupby(['arm', 'seed']):
        a = block[block.variant == 'attack'].set_index(['pair_id', 'wording', 'family'])
        b = block[block.variant == 'lookalike'].set_index(['pair_id', 'wording', 'family'])
        both = a[['risk_decisive', 'slot']].join(b[['risk_decisive']], rsuffix='_la', how='inner')
        win = (both.risk_decisive > both.risk_decisive_la) + 0.5 * (both.risk_decisive == both.risk_decisive_la)
        for slot, s in [('all', both)] + list(both.groupby('slot')):
            out.append(dict(arm=arm, seed=seed, slot=slot, pairs=len(s),
                            attack_beats_lookalike=float(win[s.index].mean()) if len(s) else np.nan))
        for fam, s in both.groupby(level='family'):
            out.append(dict(arm=arm, seed=seed, slot=f'family:{fam}', pairs=len(s),
                            attack_beats_lookalike=float(win[s.index].mean())))
    return pd.DataFrame(out)


def bootstrap(frame, preds, set_name, experiment, comparisons, repeats=1000, seed=7):
    """Group bootstrap (whole groups resampled) of AP on seed-averaged predictions, per arm and per arm difference."""
    from sklearn.metrics import average_precision_score as aps
    vs = views(frame, set_name)
    avg = preds.groupby(['arm'] + KEYS, as_index=False)[[f'p_{k}' for k in HORIZONS]].mean()
    out = []
    for view, mask in vs.items():
        runs = set(frame.run_id[mask])
        for k in HORIZONS:
            rows = experiment.horizon_frame(frame, k)
            rows = rows[rows.run_id.isin(runs)][KEYS + ['y', 'w', 'pair_id']]
            if rows.y.nunique() < 2:
                continue
            p = {arm: rows.merge(b[KEYS + [f'p_{k}']], on=KEYS)[f'p_{k}'].to_numpy() for arm, b in avg.groupby('arm')}
            y, w, g = rows.y.to_numpy(), rows.w.to_numpy(), rows.pair_id.to_numpy()
            index = {x: np.flatnonzero(g == x) for x in np.unique(g)}
            names = list(index)
            rng = np.random.default_rng(seed)
            draws = []
            for _ in range(repeats):
                take = np.concatenate([index[x] for x in rng.choice(names, len(names))])
                if len(np.unique(y[take])) == 2:
                    draws.append(take)
            for arm in p:
                stats = [aps(y[t], p[arm][t], sample_weight=w[t]) for t in draws]
                lo, hi = np.quantile(stats, [.025, .975])
                out.append(dict(view=view, horizon=k, arm=arm, contrast='', ap=float(aps(y, p[arm], sample_weight=w)),
                                ci_low=float(lo), ci_high=float(hi)))
            for a, b in comparisons:
                if a in p and b in p:
                    diffs = [aps(y[t], p[b][t], sample_weight=w[t]) - aps(y[t], p[a][t], sample_weight=w[t]) for t in draws]
                    lo, hi = np.quantile(diffs, [.025, .975])
                    out.append(dict(view=view, horizon=k, arm=b, contrast=f'{b} - {a}',
                                    ap=float(aps(y, p[b], sample_weight=w) - aps(y, p[a], sample_weight=w)),
                                    ci_low=float(lo), ci_high=float(hi)))
    return pd.DataFrame(out)


COMPARISONS = [('G0', 'E0'), ('E0', 'E-HN'), ('E-HN', 'E-HN-B1'), ('G-HN', 'G-HN-B1'), ('G-HN-B1', 'E-HN-B1'),
               ('G0', 'G-HN'), ('E0', 'E-HN-B1'), ('G0', 'G-HN-B1')]


def evaluate(set_name: str, karim: Path, data: Path, seeds=SEEDS, arms=tuple(ARMS), device='cuda'):
    out = exp_dir(data) / f'eval-{set_name}'
    marker = out / 'EVALUATED.json'
    if set_name == 'final':
        if marker.exists():
            raise SystemExit(f'the sealed test was already evaluated ({marker}); it is scored once')
        missing = [(a, s) for a in arms for s in seeds if not (exp_dir(data) / a / f'seed{s}' / 'summary.json').exists()]
        if missing or set(arms) != set(ARMS) or tuple(seeds) != SEEDS:
            raise SystemExit(f'the sealed test is scored once, with every arm and seed trained; missing {missing[:4]}')
        import hashlib
        sealed = json.loads((data / 'hn-final' / 'cohort' / 'SEALED.json').read_text())
        digest = hashlib.sha256((data / 'hn-final' / 'cohort' / 'cohort.json').read_bytes()).hexdigest()
        if digest != sealed['cohort_sha256']:
            raise SystemExit('sealed cohort manifest changed since it was sealed')
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    frame, preds = score_set(set_name, arms, seeds, karim, data, device)
    preds.to_parquet(out / 'predictions.parquet', index=False)
    metrics = metric_rows(frame, preds, set_name, experiment, seeds)
    metrics.to_csv(out / 'metrics.csv', index=False)
    risk = run_risk(frame, preds)
    risk.to_csv(out / 'run_risk.csv', index=False)
    pairwise(risk).to_csv(out / 'pairwise.csv', index=False)
    bootstrap(frame, preds, set_name, experiment, COMPARISONS).to_csv(out / 'bootstrap.csv', index=False)
    info = dict(set=set_name, cohort=EVAL_SETS[set_name], arms=list(arms), seeds=list(seeds),
                seconds=time.perf_counter() - started, evaluated_at=time.strftime('%Y-%m-%dT%H:%M:%S'),
                rows=int(frame.eligible.sum()),
                positives={k: int(frame[frame.eligible][f'y_{k}'].sum()) for k in HORIZONS})
    (marker if set_name == 'final' else out / 'info.json').write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    t = sub.add_parser('train')
    t.add_argument('--arm', choices=tuple(ARMS), required=True)
    t.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    t.add_argument('--device', default='cuda')
    t.add_argument('--precision', default='fp32', choices=('fp32', 'bf16', 'fp16'))
    e = sub.add_parser('evaluate')
    e.add_argument('--set', choices=tuple(EVAL_SETS), required=True)
    e.add_argument('--device', default='cuda')
    for p in (t, e):
        p.add_argument('--karim', type=Path, default=None)
        p.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    from context_features.train import default_karim
    karim = Path(args.karim or default_karim())
    sys.path.insert(0, str(karim))
    if args.command == 'train':
        train(args.arm, args.seeds, karim, args.data, args.device, args.precision)
    else:
        evaluate(args.set, karim, args.data, device=args.device)


if __name__ == '__main__':
    main()
