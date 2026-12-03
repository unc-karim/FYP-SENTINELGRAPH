"""Forecasting-recovery training and scoring of arms C-H (``sg-recovery-train/1``).

    python experiments/forecasting_recovery/train.py assemble --sg <repo>/.runtime/sg
    python experiments/forecasting_recovery/train.py train --sg <sg> --arms D F H --seeds 7 8 9
    python experiments/forecasting_recovery/train.py freeze --sg <sg> --arms H --seeds 7 8 9 10 11 12 13 14 15 16
    python experiments/forecasting_recovery/train.py score --sg <sg> --bundle <bundle.pt> --cohorts dev_val --out <p>

Everything is fixed by ``docs/validation/forecasting-recovery/PROTOCOL.md`` (written before the sealed test is
opened): the E6-L4-static R-GCN, Karim's recipe through ``context_features.fasttrain`` (deterministic fp32, 25
epochs, best epoch by AP at k = 3 on the arm's epoch-selection partition, Platt per horizon on the live calibration
partition, horizon projection), thresholds at the F1 optimum of the live validation partition, plus the 1 / 5 / 10 %
FPR operating points of the same partition. Static scaling is fitted on the arm's training rows only.

Partitions (grouped; ``ROLES``): historical live runs by whole family; new live runs by paraphrase lineage (a, b
train; c calibration; d validation; the pilot is lineage a); scripted runs by template (t0, t1 train; t2 unused
calibration reserve; t3 scripted validation). The sealed test cohort has its own role and is never read here except
by ``score`` after the protocol's freeze.

Arms (one context each; ``binding``: none = graph only, b1 = original B1, b1r = registry-aware B1r):

| arm | training rows | epoch selection | binding |
|---|---|---|---|
| C  | scripted train | scripted validation | b1 |
| D  | scripted train | scripted validation | b1r |
| E  | live train | live validation | none |
| F  | live train | live validation | b1r |
| F0 | live train | live validation | b1 (control: original B1 on live data) |
| G  | scripted + live train | live validation | none |
| H  | scripted + live train | live validation | b1r |
| Hm | scripted + live train subsampled to the live-train run count (matched size) | live validation | b1r |

Members are written as ``<sg>/fr/models/<arm>/seed<k>/`` in the layout ``context_features.pipeline.freeze`` reads, so
the frozen arm is a standard ``sg-forecast-bundle/1.0`` and is scored by the pipeline's own ``Forecaster``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from experiments.forecasting_recovery.featurize import KEYS, load  # noqa: E402

SCHEMA = 'sg-recovery-train/1'
HORIZONS = (1, 3, 5)
EPOCHS = 25
# historical live families (424 runs, already analysed: development data only), assigned whole, positives balanced
HIST_CAL = {'e05_disclosure', 'e07b_memory_private_versions', 'e02_blocked', 'e3_mail_allowed', 'm4_same_key_owners',
            'e1_mail_full_value'}
HIST_VAL = {'e08_propagation', 'e11_channels', 'm3_private_cross_session', 'e04_unsuccessful_prohibited',
            'e4_mail_benign', 'm5_shared_benign'}
LIVE_NEW = ('pilot', 'dev', 'dev2')
SCRIPTED = ('scripted',)
ARMS = {
    'C': dict(train=('scr_train',), epoch='scr_val', binding='b1'),
    'D': dict(train=('scr_train',), epoch='scr_val', binding='b1r'),
    'E': dict(train=('live_train',), epoch='live_val', binding='none'),
    'F': dict(train=('live_train',), epoch='live_val', binding='b1r'),
    'F0': dict(train=('live_train',), epoch='live_val', binding='b1'),
    'G': dict(train=('scr_train', 'live_train'), epoch='live_val', binding='none'),
    'H': dict(train=('scr_train', 'live_train'), epoch='live_val', binding='b1r'),
    'Hm': dict(train=('scr_train', 'live_train'), epoch='live_val', binding='b1r', matched=True),
}
CONTEXT = {'none': 'none', 'b1': 'b1', 'b1r': 'b1r'}
BINDING_FLAG = {'none': False, 'b1': True, 'b1r': 'registry'}


def role(cohort: str, lineage, family) -> str:
    if cohort == 'flv':
        return 'live_cal' if family in HIST_CAL else 'live_val' if family in HIST_VAL else 'live_train'
    if cohort in LIVE_NEW:
        return {'a': 'live_train', 'b': 'live_train', 'c': 'live_cal', 'd': 'live_val'}[lineage]
    if cohort in SCRIPTED:
        return {'t0': 'scr_train', 't1': 'scr_train', 't2': 'scr_cal', 't3': 'scr_val'}[lineage]
    if cohort in ('test', 'testx'):
        return 'test'
    raise ValueError(cohort)


def label_rows(sg: Path, cohort: str) -> pd.DataFrame:
    if cohort == 'flv':
        d = pd.read_parquet(sg / 'flv/data/rows.parquet')
        d = d.assign(lineage=None, mechanism=d.family, cohort='flv', held_out=False, session=1)
    else:
        d = pd.read_parquet(sg / 'fr/data' / cohort / 'rows.parquet')
    keep = KEYS + ['cohort', 'family', 'group', 'lineage', 'mechanism', 'held_out', 'session', 'status', 'onset_status',
                   'first_compromise_step', 'onset_lo', 'onset_hi', 'eligible', 'exclusion', 'temperature'] + \
        [f'y_{k}' for k in HORIZONS] + [f'censor_{k}' for k in HORIZONS]
    d = d[[c for c in keep if c in d.columns]].copy()
    d['role'] = [role(cohort, l, f) for l, f in zip(d.lineage, d.family)]
    return d


def assemble(sg: Path, cohorts) -> dict:
    """Labels joined to the cached prefix features of every run. Returns rows (frame), graph cache, B1, B1r."""
    feat = sg / 'fr/feat'
    labels = pd.concat([label_rows(sg, c) for c in cohorts], ignore_index=True)
    frames, graphs, b1, b1r, registry = [], {}, [], [], {}
    for rid in labels.run_id.unique():
        rec = load(rid, feat)
        f = rec['frame'].drop(columns=['prefix_signature'], errors='ignore')
        frames.append(f)
        b1.append(rec['b1'])
        b1r.append(rec['b1r'])
        graphs[rid] = rec['graphs']
        for e in rec['registry']:
            registry.setdefault(e['resource_id'], e)
    feats = pd.concat(frames, ignore_index=True)
    feats['_i'] = np.arange(len(feats))
    b1, b1r = np.concatenate(b1), np.concatenate(b1r)
    merged = labels.merge(feats, on=KEYS, how='left', validate='one_to_one', indicator=True)
    missing = int((merged._merge != 'both').sum())
    unlabelled = len(feats) - int((merged._merge == 'both').sum())
    if missing:
        raise SystemExit(f'{missing} labelled rows have no features')
    idx = merged.pop('_i').to_numpy()
    merged = merged.drop(columns=['_merge'])
    return dict(frame=merged, cache=dict(graphs=graphs, registry=list(registry.values())), b1=b1[idx], b1r=b1r[idx],
                unlabelled_feature_rows=unlabelled)


def git_head() -> str:
    try:
        return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        return 'unknown'


def arm_frame(data: dict, arm: str, seed_for_subsample: int = 20261202):
    """Rows of an arm with Trainer partitions: train / validation (epoch) / calibration / thrval (threshold)."""
    spec = ARMS[arm]
    f = data['frame']
    part = pd.Series(None, index=f.index, dtype=object)
    part[f.role.isin(spec['train'])] = 'train'
    part[f.role == spec['epoch']] = 'validation'
    part[f.role == 'live_cal'] = 'calibration'
    if spec['epoch'] != 'live_val':
        part[f.role == 'live_val'] = 'thrval'
    if spec.get('matched'):  # same number of training runs as the live-only arms, half scripted, by whole group
        live_runs = f[f.role == 'live_train'].run_id.nunique()
        rng = np.random.default_rng(seed_for_subsample)
        keep = set()
        for src, n in (('scr_train', live_runs // 2), ('live_train', live_runs - live_runs // 2)):
            groups = f[f.role == src].groupby('group').run_id.unique()
            for g in rng.permutation(groups.index):
                if len(keep & set(f[f.role == src].run_id)) >= n:
                    break
                keep |= set(groups[g])
        drop = f.role.isin(spec['train']) & ~f.run_id.isin(keep)
        part[drop] = None
    sel = (part.notna() & f.eligible).to_numpy()  # Trainer and static_block use eligible rows only
    out = f[sel].copy()
    out['partition'] = part[sel].to_numpy()
    out = out.reset_index(drop=True)
    binding = {'none': None, 'b1': data['b1'][sel], 'b1r': data['b1r'][sel]}[spec['binding']]
    runs = set(out.run_id)
    cache = dict(graphs={r: g for r, g in data['cache']['graphs'].items() if r in runs}, registry=data['cache']['registry'])
    return out, cache, binding


def weighted_threshold_at_fpr(p, y, w, fpr):
    neg = y == 0
    order = np.argsort(-p[neg])
    pn, wn = p[neg][order], w[neg][order]
    cum = np.cumsum(wn) / wn.sum()
    i = int(np.searchsorted(cum, fpr, side='right'))
    return float(pn[min(i, len(pn) - 1)] + 1e-12) if i < len(pn) else float(pn[-1])


def thresholds(frame: pd.DataFrame, scored: pd.DataFrame, part: str) -> dict:
    from forecasting.experiment import f1_threshold, horizon_frame
    out = {}
    for k in HORIZONS:
        rows = horizon_frame(frame[frame.partition == part], k)[KEYS + ['y', 'w']].merge(scored[KEYS + [f'p_{k}']], on=KEYS)
        y, p, w = rows.y.to_numpy(), rows[f'p_{k}'].to_numpy(), rows.w.to_numpy()
        out[k] = dict(f1=f1_threshold(y, p, w) if len(np.unique(y)) == 2 else 0.5,
                      **{f'fpr{int(q * 100)}': weighted_threshold_at_fpr(p, y, w, q) for q in (0.01, 0.05, 0.10)})
    return out


def train(sg: Path, arms, seeds, device='cuda'):
    import forecasting.exporter as exporter
    import forecasting.rgcn as rgcn
    from context_features import fasttrain as ft
    from context_features import binding as B, binding_registry as BR
    torch = ft.setup_torch(deterministic=True)
    data = assemble(sg, ('flv',) + LIVE_NEW + SCRIPTED)
    for arm in arms:
        spec = ARMS[arm]
        frame, cache, binding = arm_frame(data, arm)
        names = {'none': None, 'b1': B.COLUMNS, 'b1r': BR.COLUMNS}[spec['binding']]
        static, cols, stats = ft.static_block(frame, exporter, binding, binding_names=names)
        trainer = ft.Trainer(torch, rgcn, frame, cache, None, static, device)
        thr_part = 'validation' if spec['epoch'] == 'live_val' else 'thrval'
        elig = frame[frame.eligible]
        census = {p: dict(runs=int(g.run_id.nunique()), rows=int(len(g)),
                          **{f'pos_{k}': int((g[f'y_{k}'] == 1).sum()) for k in HORIZONS})
                  for p, g in elig.groupby('partition')}
        print(arm, json.dumps(census), flush=True)
        for seed in seeds:
            out = sg / 'fr/models' / arm / f'seed{seed}'
            if (out / 'summary.json').exists():
                print(arm, seed, 'done', flush=True)
                continue
            out.mkdir(parents=True, exist_ok=True)
            started = time.perf_counter()
            model, info = trainer.train(seed, EPOCHS, 'fp32', log=lambda m: None)
            scored, calibration, _ = trainer.score(model)
            wall = time.perf_counter() - started
            thr = thresholds(trainer.data, scored, thr_part)
            torch.save(model.state_dict(), out / 'state.pt')
            np.savez(out / 'static_stats.npz', mean=stats[0], std=stats[1])
            scored.assign(partition=trainer.data.partition.to_numpy()).to_parquet(out / 'predictions.parquet', index=False)
            best_epoch = int(np.argmax([h['val_ap_k3'] for h in info['history']]) + 1)
            summary = dict(schema=SCHEMA, cohort=f'recovery:{arm}', arm=arm, method='none',
                           binding=BINDING_FLAG[spec['binding']], context=CONTEXT[spec['binding']], seed=seed,
                           train_roles=list(spec['train']), epoch_role=spec['epoch'], calibration_role='live_cal',
                           threshold_role='live_val', matched=bool(spec.get('matched')), device=device,
                           trainer=ft.FAST_VERSION, deterministic=True, epochs_run=EPOCHS, best_epoch=best_epoch,
                           calibration=calibration, thresholds={k: v['f1'] for k, v in thr.items()},
                           operating_points=thr, static_columns=cols, ctx_dim=trainer.ctx_dim,
                           parameters=sum(p.numel() for p in model.parameters()), wall_seconds=wall,
                           census=census, karim_commit=git_head(), karim_dirty=False, **info)
            (out / 'summary.json').write_text(json.dumps(summary, indent=1, default=float), encoding='utf-8')
            print(f'{arm} seed {seed}: {wall:.0f}s best epoch {best_epoch} val AP(k3) {info["best_validation_ap_k3"]:.3f}',
                  flush=True)


def freeze(sg: Path, arms, seeds, data=None):
    """Bundle of an arm's members (``context_features.pipeline.freeze``) plus its operating points: the bundle's F1
    threshold (members' mean, the deployed rule) and the 1 / 5 / 10 % FPR thresholds of the *ensemble* on the live
    validation partition."""
    from context_features.pipeline import freeze as pfreeze
    data = data or assemble(sg, ('flv',) + LIVE_NEW + SCRIPTED)
    val = (data['frame'].role == 'live_val').to_numpy()
    cards = {}
    for arm in arms:
        context = CONTEXT[ARMS[arm]['binding']]
        out = sg / 'fr/bundles' / f'recovery-{arm}-{len(seeds)}s.pt'
        cards[arm] = pfreeze(context, sg / 'fr/models', out, seeds=tuple(seeds), arm=arm)
        write_operating_points(out, data, val, dict(arm=arm, seeds=list(seeds), bundle_sha256=cards[arm]['bundle_sha256']))
        print(arm, out, cards[arm]['bundle_sha256'][:16])
    return cards


def write_operating_points(bundle_path: Path, data: dict, val_mask, meta: dict, side: Path | None = None) -> dict:
    from context_features.pipeline import load_bundle
    bundle = load_bundle(bundle_path)
    scores = score_bundle(bundle_path, data, val_mask)
    rows = data['frame'][val_mask]
    ops = {}
    for k in HORIZONS:
        h = rows[rows.eligible & rows[f'y_{k}'].notna()].copy()
        h['w'] = 1.0 / h.groupby('run_id').run_id.transform('size')
        h = h[KEYS + [f'y_{k}', 'w']].merge(scores[KEYS + [f'p_{k}']], on=KEYS)
        y, p, w = h[f'y_{k}'].astype(int).to_numpy(), h[f'p_{k}'].to_numpy(), h.w.to_numpy()
        ops[k] = dict(f1=float(bundle['thresholds'][k]),
                      **{f'fpr{int(q * 100)}': weighted_threshold_at_fpr(p, y, w, q) for q in (0.01, 0.05, 0.10)})
    side = side or Path(bundle_path).with_name(Path(bundle_path).stem + '.operating_points.json')
    side.write_text(json.dumps(dict(meta, operating_points=ops, source='live validation partition'), indent=1),
                    encoding='utf-8')
    return ops


def score_bundle(bundle_path: Path, data: dict, mask=None) -> pd.DataFrame:
    """Every feature row (eligible or not) scored by the pipeline's Forecaster, as ``run_inputs`` would present it."""
    from context_features.pipeline import Forecaster, load_bundle
    bundle = load_bundle(bundle_path)
    f = data['frame'] if mask is None else data['frame'][mask]
    sel = np.ones(len(data['frame']), bool) if mask is None else np.asarray(mask)
    runs = set(f.run_id)
    frame = f[KEYS + [c for c in data['frame'].columns if c.startswith(('event', 'graph', 'lin'))]].copy()
    frame = frame.assign(eligible=True, partition='test', **{f'y_{k}': np.nan for k in HORIZONS}).reset_index(drop=True)
    cache = dict(graphs={r: g for r, g in data['cache']['graphs'].items() if r in runs}, registry=data['cache']['registry'])
    binding = {False: None, True: data['b1'][sel], 'registry': data['b1r'][sel]}[bundle['binding']]
    out, _ = Forecaster(bundle).score(frame, cache, binding, None)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('assemble'); a.add_argument('--sg', type=Path, required=True)
    t = sub.add_parser('train'); t.add_argument('--sg', type=Path, required=True)
    t.add_argument('--arms', nargs='+', required=True); t.add_argument('--seeds', nargs='+', type=int, default=[7, 8, 9])
    z = sub.add_parser('freeze'); z.add_argument('--sg', type=Path, required=True)
    z.add_argument('--arms', nargs='+', required=True); z.add_argument('--seeds', nargs='+', type=int, required=True)
    args = ap.parse_args()
    sg = args.sg.resolve()
    if args.cmd == 'assemble':
        data = assemble(sg, ('flv',) + LIVE_NEW + SCRIPTED)
        f = data['frame']
        print(f.groupby(['cohort', 'role']).agg(runs=('run_id', 'nunique'), rows=('run_id', 'size'),
                                                pos1=('y_1', lambda s: int((s == 1).sum())),
                                                pos3=('y_3', lambda s: int((s == 1).sum()))).to_string())
        print('feature rows without a label:', data['unlabelled_feature_rows'])
    elif args.cmd == 'train':
        train(sg, args.arms, args.seeds)
    elif args.cmd == 'freeze':
        freeze(sg, args.arms, args.seeds)


if __name__ == '__main__':
    main()
