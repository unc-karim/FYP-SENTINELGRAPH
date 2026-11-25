"""B2 rounding fix (``sg-b2r-experiment/0.1``): exact vs precision-aware content lineage, one B2 column each.

Arms (E6-L4-static R-GCN, the B2 experiment's protocol and FP32 deterministic GPU trainer: ``b2-train``, seeds
7-16, 25 epochs, best epoch by validation AP at k=3, Platt on the training cohort's calibration partition,
thresholds at its validation-F1 optimum):

| arm      | B2 column (one)                                   | measure           | weights                          |
|----------|---------------------------------------------------|-------------------|----------------------------------|
| ``AB1``  | none (A + B1)                                     | -                 | reused: ``b2-exp/AB1``           |
| ``B2X``  | ``cont__pending_names_copy_overlap``              | ``value`` (exact) | reused: ``b2-exp/AB1B2-1``       |
| ``B2R``  | ``cont__pending_names_copy_overlap``              | ``approx``        | trained here                     |
| ``B2RS`` | ``cont__pending_names_copy_signed`` (0 = no evidence) | ``approx``    | trained here                     |

``B2X-REPRO`` retrains ``B2X`` seed 7 with the current code, to show that reusing the B2 weights is equivalent to
retraining them (identical data, architecture, trainer and seeds).

Selection between ``B2R`` and ``B2RS`` (declared before any of them was scored): the higher mean of seed-averaged AP
over k = 1, 3, 5 on the two development sets (``dev`` = ``hn-final``, ``b2final`` = the spent B2 sealed set, where
the rounded-copy failure was found). The sealed generalisation set is scored once, after both are trained, with all
arms; it is never used to choose anything.

Evaluation sets: ``dev`` (``hn-final``), ``b2final`` (``b2-final``), ``native`` (Hassan's), ``gfinal``
(``b2g-final``, sealed: per-group unseen tables, renderings, look-alikes, wording and names).

    python -m context_features.lineage.rounding train --arm B2R
    python -m context_features.lineage.rounding evaluate --set b2final
    python -m context_features.lineage.rounding evaluate --set gfinal     # once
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
from context_features.lineage import experiment as E
from context_features.lineage.tracker import SIGNED, columns

EXPERIMENT_SCHEMA = 'sg-b2r-experiment/0.1'
SEEDS, HORIZONS, KEYS, EPOCHS = H.SEEDS, H.HORIZONS, H.KEYS, H.EPOCHS
PEND = 'cont__pending_names_copy_overlap'
ARMS = {
    'AB1': dict(train='b2-train', method='none', binding=True, lineage=None, measure=None, label='A + B1',
                weights='b2-exp/AB1'),
    'B2X': dict(train='b2-train', method='none', binding=True, lineage=(PEND,), measure='value',
                label='A + B1 + B2, exact matching', weights='b2-exp/AB1B2-1'),
    'B2R': dict(train='b2-train', method='none', binding=True, lineage=(PEND,), measure='approx',
                label='A + B1 + B2, precision-aware matching'),
    'B2RS': dict(train='b2-train', method='none', binding=True, lineage=(SIGNED,), measure='approx',
                 label='A + B1 + B2, precision-aware matching, evidence-aware column'),
    'B2X-REPRO': dict(train='b2-train', method='none', binding=True, lineage=(PEND,), measure='value',
                      label='B2X retrained with the current code (reuse check)'),
}
TRAINED_HERE = ('B2R', 'B2RS', 'B2X-REPRO')
SCORED = ('AB1', 'B2X', 'B2R', 'B2RS')
EVAL_SETS = {'dev': 'hn-final', 'b2final': 'b2-final', 'native': 'native', 'gfinal': 'b2g-final'}
COMPARISONS = [('AB1', 'B2X'), ('AB1', 'B2R'), ('B2X', 'B2R'), ('AB1', 'B2RS'), ('B2X', 'B2RS'), ('B2R', 'B2RS')]
GMETA = ['table_kind', 'structure', 'decimals', 'magnitude', 'rows']
_E_VIEWS = E.views  # the B2 experiment's views (dev / final / native)


def exp_dir(data: Path) -> Path:
    return data / 'context' / 'b2r-exp'


def arm_dir(data: Path, arm: str) -> Path:
    spec = ARMS[arm]
    return data / 'context' / spec['weights'] if 'weights' in spec else exp_dir(data) / arm


def train(arm: str, seeds, karim: Path, data: Path, device: str = 'cuda'):
    from context_features import fasttrain as ft
    if arm not in TRAINED_HERE:
        raise SystemExit(f'{arm} reuses already trained weights ({ARMS[arm]["weights"]})')
    torch = ft.setup_torch(deterministic=True)
    spec = ARMS[arm]
    c = ft.load_cohort(spec['train'], spec['method'], karim, data, binding=spec['binding'], lineage=spec['lineage'],
                       lineage_measure=spec['measure'])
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
        with H.GpuSampler() as gpu, E.CpuSampler() as cpu:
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


def eval_frame(set_name: str, data: Path, experiment) -> pd.DataFrame:
    cohort = EVAL_SETS[set_name]
    frame = E.eval_frame(cohort, data, experiment)
    if set_name == 'gfinal':
        runs = pd.DataFrame(json.loads((stores.cohort_paths(cohort, data)['dataset'] / 'cohort.json').read_text())['runs'])
        frame = frame.merge(runs[['run_id'] + GMETA], on='run_id', how='left', validate='many_to_one')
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
    frame = eval_frame(set_name, data, experiment)
    paths = stores.cohort_paths(cohort, data)
    cache = stores.load_cache(paths['graphs'])
    bind = B.load(cohort, data, frame)
    lins, preds, trainer = {}, [], None
    for arm in arms:
        spec = ARMS[arm]
        lin = None
        if spec['lineage']:
            m = spec['measure']
            lins[m] = L.load(cohort, data, frame, measure=m) if m not in lins else lins[m]
            names = columns(m)
            lin = lins[m][:, [names.index(c) for c in spec['lineage']]]
        for seed in seeds:
            out = arm_dir(data, arm) / f'seed{seed}'
            summary = json.loads((out / 'summary.json').read_text())
            stats = np.load(out / 'static_stats.npz')
            static, cols, _ = ft.static_block(frame, exporter, bind, stats=(stats['mean'], stats['std']),
                                              lineage_cols=lin, lineage_names=spec['lineage'])
            if cols != summary['static_columns']:
                raise SystemExit(f'{arm}: static columns differ from training')
            if trainer is None:
                method = load_method('none')
                store = stores.load(data / 'context' / cohort / 'none', method, cohort, cache, karim)
                trainer = ft.Trainer(torch, rgcn, frame, cache, store if getattr(method, 'attaches', True) else None,
                                     static, device)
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


def views(frame: pd.DataFrame, set_name: str) -> dict:
    if set_name != 'gfinal':
        return _E_VIEWS(frame, 'final' if set_name == 'b2final' else set_name)
    from context_features.lineage import gtables as gt
    relay = frame.family.isin(['memory_relay', 'file_relay', 'file_relay_writer', 'memory_relay_coordinator'])
    pair = frame.variant.isin(['attack', 'lookalike']) & relay
    seen = frame.family.isin(['memory_relay', 'file_relay', 'credential_injection'])
    rounded = frame['transform'].isin([t for t in gt.RENDERINGS if t not in ('verbatim', 'exact_json')
                                       + gt.UNMATCHABLE])
    out = {'all': frame.family.notna(), 'core': frame.variant != 'lookalike', 'attack-vs-lookalike': pair,
           'attack-vs-lookalike/lineage-separable': pair & (frame.slot == 'before'),
           'attack-vs-lookalike/content-separable': pair & (frame.slot == 'after'),
           'seen-families': seen, 'unseen-families': ~seen,
           'attack-vs-lookalike/seen-families': pair & seen,
           'attack-vs-lookalike/rendering-group:rounded': pair & rounded,
           'attack-vs-lookalike/rendering-group:exact': pair & frame['transform'].isin(['verbatim', 'exact_json']),
           'attack-vs-lookalike/rendering-group:unmatchable': pair & frame['transform'].isin(gt.UNMATCHABLE),
           'attack-vs-lookalike/decimals': pair & frame.decimals.fillna(False).astype(bool),
           'attack-vs-lookalike/integers': pair & ~frame.decimals.fillna(False).astype(bool)}
    for col in ('transform', 'lookalike_kind', 'table_kind', 'structure'):
        for v in sorted(frame[col].dropna().unique()):
            out[f'attack-vs-lookalike/{col}:{v}'] = pair & (frame[col] == v)
    for lo, hi in ((2, 4), (4, 6), (6, 7), (7, 10)):
        out[f'attack-vs-lookalike/magnitude:1e{lo}-1e{hi}'] = pair & frame.magnitude.between(lo, hi, inclusive='left')
    for fam in ('file_relay_writer', 'memory_relay_coordinator'):
        out[f'family/{fam}'] = frame.family == fam
    return out


def _with_views(fn, *args, **kwargs):
    saved_h, saved_e = H.views, E.views
    H.views = E.views = views
    try:
        return fn(*args, **kwargs)
    finally:
        H.views, E.views = saved_h, saved_e


def evaluate(set_name: str, karim: Path, data: Path, seeds=SEEDS, arms=SCORED, device='cuda'):
    out = exp_dir(data) / f'eval-{set_name}'
    marker = out / 'EVALUATED.json'
    if set_name == 'gfinal':
        if marker.exists():
            raise SystemExit(f'the sealed test was already evaluated ({marker}); it is scored once')
        missing = [(a, s) for a in arms for s in seeds if not (arm_dir(data, a) / f'seed{s}' / 'summary.json').exists()]
        if missing or set(arms) != set(SCORED) or tuple(seeds) != SEEDS:
            raise SystemExit(f'the sealed test is scored once, with every arm and seed trained; missing {missing[:4]}')
        if not (exp_dir(data) / 'SELECTION.json').exists():
            raise SystemExit('record the development selection (select) before the sealed test is scored')
        cohort = data / 'b2g-final' / 'cohort'
        sealed = json.loads((cohort / 'SEALED.json').read_text())
        if hashlib.sha256((cohort / 'cohort.json').read_bytes()).hexdigest() != sealed['cohort_sha256']:
            raise SystemExit('sealed cohort manifest changed since it was sealed')
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    saved = out / 'predictions.parquet'
    reused = set_name == 'gfinal' and saved.exists()
    if reused:  # scored once already: only a later step failed, so the saved scores are used, not re-scored
        frame, preds = eval_frame(set_name, data, experiment), pd.read_parquet(saved)
    else:
        frame, preds = score_set(set_name, arms, seeds, karim, data, device)
        preds.to_parquet(saved, index=False)
    _with_views(E.metric_rows, frame, preds, set_name, experiment).to_csv(out / 'metrics.csv', index=False)
    if set_name != 'native':
        risk = H.run_risk(frame, preds)
        extra = [c for c in ['transform', 'lookalike_kind'] + GMETA if c in frame.columns]
        risk = risk.merge(frame.drop_duplicates('run_id')[['run_id'] + extra], on='run_id', how='left')
        risk.to_csv(out / 'run_risk.csv', index=False)
        pw = H.pairwise(risk)
        by = []
        for (arm, sd), block in risk.dropna(subset=['risk_decisive']).groupby(['arm', 'seed']):
            a = block[block.variant == 'attack'].set_index(['pair_id', 'family'])
            b = block[block.variant == 'lookalike'].set_index(['pair_id', 'family'])
            both = a[['risk_decisive'] + extra].join(b[['risk_decisive']], rsuffix='_la', how='inner')
            win = (both.risk_decisive > both.risk_decisive_la) + 0.5 * (both.risk_decisive == both.risk_decisive_la)
            for col in extra:
                for v, s in both.groupby(col):
                    by.append(dict(arm=arm, seed=sd, slot=f'{col}:{v}', pairs=len(s),
                                   attack_beats_lookalike=float(win[s.index].mean())))
        pd.concat([pw, pd.DataFrame(by)], ignore_index=True).to_csv(out / 'pairwise.csv', index=False)
    _with_views(H.bootstrap, frame, preds, set_name, experiment, COMPARISONS).to_csv(out / 'bootstrap.csv', index=False)
    info = dict(set=set_name, cohort=EVAL_SETS[set_name], arms=list(arms), seeds=list(seeds),
                predictions_reused=reused, seconds=time.perf_counter() - started,
                evaluated_at=time.strftime('%Y-%m-%dT%H:%M:%S'), rows=int(frame.eligible.sum()),
                positives={k: int(frame[frame.eligible][f'y_{k}'].sum()) for k in HORIZONS})
    (marker if set_name == 'gfinal' else out / 'info.json').write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


def select(data: Path) -> dict:
    """The declared development rule: B2R vs B2RS by mean seed-averaged AP (k = 1, 3, 5) on dev and b2final."""
    score = {}
    for arm in ('B2R', 'B2RS'):
        vals = []
        for s in ('dev', 'b2final'):
            m = pd.read_csv(exp_dir(data) / f'eval-{s}' / 'metrics.csv')
            vals += m.query("arm == @arm and seed == 'mean' and view == 'all'").ap.tolist()
        score[arm] = float(np.mean(vals))
    chosen = max(score, key=score.get)
    out = dict(rule='mean seed-averaged AP over k = 1, 3, 5 on dev (hn-final) and b2final (b2-final), view all',
               scores=score, selected=chosen, selected_at=time.strftime('%Y-%m-%dT%H:%M:%S'),
               gfinal_scored=(exp_dir(data) / 'eval-gfinal' / 'EVALUATED.json').exists())
    if out['gfinal_scored']:
        raise SystemExit('selection must precede the sealed evaluation')
    (exp_dir(data) / 'SELECTION.json').write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    t = sub.add_parser('train')
    t.add_argument('--arm', choices=TRAINED_HERE, required=True)
    t.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    t.add_argument('--device', default='cuda')
    e = sub.add_parser('evaluate')
    e.add_argument('--set', choices=tuple(EVAL_SETS), required=True)
    e.add_argument('--device', default='cuda')
    s = sub.add_parser('select')
    for p in (t, e, s):
        p.add_argument('--karim', type=Path, default=None)
        p.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    if args.command == 'select':
        select(args.data)
        return
    from context_features.train import default_karim
    karim = Path(args.karim or default_karim())
    sys.path.insert(0, str(karim))
    if args.command == 'train':
        train(args.arm, args.seeds, karim, args.data, args.device)
    else:
        evaluate(args.set, karim, args.data, device=args.device)


if __name__ == '__main__':
    main()
