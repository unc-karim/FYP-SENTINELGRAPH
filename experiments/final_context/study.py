"""Week 10: the final context-handling experiment (``sg-w10-final-context/0.1``).

Question: does explicit training augmentation with diverse paraphrases make the strongest neural candidate (frozen
UniXcoder on Leen's structured key-value context, ``enc_unix_kv``) add reliable value on top of B1 resource binding
under unfamiliar wording, look-alikes, hard negatives and unseen attack families?

Everything except the arm's context and training cohort is held fixed: Karim's rows, labels, grouped splits and graph
cache (5aacfc0, ``rgcn-encoding/2``); the E6-L4-static R-GCN with the 16-wide context adapter; Leen's 117 B-full
static columns + the 5 B1 columns; Karim's recipe executed by ``context_features.fasttrain`` (deterministic fp32, best
epoch on validation AP at k = 3, Platt on the calibration partition, horizon projection); thresholds at the
validation-F1 optimum; 25 epochs (counterbalanced cohorts) / 40 (native); seeds 7-16 for every arm.

| config | arm | training cohort | context | B1 |
|---|---|---|---|---|
| 1 | ``G``        | ``hn-train`` | none | - |
| 2 | ``G-B1``     | ``hn-train`` | none | yes |
| 3 | ``G-B1-P``   | ``hn-para``  | none (identical features: the steps-only control of augmentation) | yes |
| 4 | ``SK-B1-P``  | ``hn-para``  | MiniLM, structured key-value (``sc_kv``) | yes |
| 4c | ``SK-B1``   | ``hn-train`` | MiniLM, structured key-value (unaugmented control) | yes |
| 5 | ``CSK-B1``   | ``hn-train`` | UniXcoder, structured key-value (``enc_unix_kv``) | yes |
| 6 | ``CSK-B1-P`` | ``hn-para``  | UniXcoder, structured key-value | yes |

``hn-para`` = ``hn-train``'s groups in Karim's wording plus two paraphrase copies (``context_features.paraphrase``).
Native (Hassan's cohort): ``G``, ``G-B1``, ``SK-B1``, ``CSK-B1`` (native runs cannot be paraphrased without being
re-executed, so augmentation does not apply; B1 is zero on every native row).

Evaluation (frozen weights, calibration and thresholds): ``final`` = the fresh sealed ``w10-final`` cohort (sealed
wording ``SEALED10`` + a familiar-wording twin, new names, new seed, two unseen attack families), scored **once**,
after ``PREREGISTRATION.json`` is committed; ``internal`` = ``hn-para``'s test partition (development view only).

    set SG_CONTEXT_DATA=<repo>/.runtime/sg
    python experiments/final_context/study.py build --cohorts hn-para w10-final --workers 10
    python experiments/final_context/study.py train --cohort hn-train --arms G G-B1 SK-B1 CSK-B1
    python experiments/final_context/study.py train --cohort hn-para --arms G-B1-P SK-B1-P CSK-B1-P
    python experiments/final_context/study.py train --cohort native --arms G G-B1 SK-B1 CSK-B1
    python experiments/final_context/study.py score --set internal
    python experiments/final_context/study.py score --set final        # once
    python experiments/final_context/report.py
"""
from __future__ import annotations

import argparse
import contextlib
import gc
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
if os.environ.get('SG_KARIM'):  # spawn workers of the store build re-execute this top level: pinned graph code first
    sys.path.insert(0, os.environ['SG_KARIM'])

from context_features import store as stores  # noqa: E402

SCHEMA = 'sg-w10-final-context/0.1'
HORIZONS = (1, 3, 5)
KEYS = ['run_id', 'decision_step', 'resource_id']
SEEDS = tuple(range(7, 17))
EPOCHS = {'hn-train': 25, 'hn-para': 25, 'native': 40}
METHODS = ('none', 'sc_kv', 'enc_unix_kv')
ARMS = {
    'G': dict(config='1', cohort='hn-train', method='none', binding=False, label='graph only'),
    'G-B1': dict(config='2', cohort='hn-train', method='none', binding=True, label='graph + B1'),
    'G-B1-P': dict(config='3', cohort='hn-para', method='none', binding=True, label='graph + B1 + paraphrase augmentation'),
    'SK-B1-P': dict(config='4', cohort='hn-para', method='sc_kv', binding=True,
                    label='graph + B1 + MiniLM structured + paraphrase augmentation'),
    'SK-B1': dict(config='4c', cohort='hn-train', method='sc_kv', binding=True,
                  label='graph + B1 + MiniLM structured (unaugmented control)'),
    'CSK-B1': dict(config='5', cohort='hn-train', method='enc_unix_kv', binding=True,
                   label='graph + B1 + UniXcoder structured'),
    'CSK-B1-P': dict(config='6', cohort='hn-para', method='enc_unix_kv', binding=True,
                     label='graph + B1 + UniXcoder structured + paraphrase augmentation'),
}
NATIVE_ARMS = ('G', 'G-B1', 'SK-B1', 'CSK-B1')
EVAL_SETS = {'final': 'w10-final', 'internal': 'hn-para'}
PREREG = Path(__file__).with_name('PREREGISTRATION.json')
# config pairs every evaluation reports (b - a)
COMPARISONS = [('G', 'G-B1'), ('G-B1', 'G-B1-P'), ('G-B1', 'CSK-B1-P'), ('G-B1', 'CSK-B1'), ('CSK-B1', 'CSK-B1-P'),
               ('SK-B1', 'SK-B1-P'), ('G-B1', 'SK-B1-P'), ('G-B1', 'SK-B1'), ('SK-B1-P', 'CSK-B1-P'),
               ('SK-B1', 'CSK-B1'), ('G', 'CSK-B1-P')]


def out_dir(data: Path) -> Path:
    return data / 'context' / 'w10'


def run_dir(data: Path, cohort: str, arm: str, seed: int) -> Path:
    return out_dir(data) / 'train' / cohort / arm / f'seed{seed}'


def arm_cohort(arm: str, cohort: str | None = None) -> str:
    return cohort or ARMS[arm]['cohort']


def default_karim() -> Path:
    for p in (ROOT.parent / 'worktrees' / 'karim', ROOT / '.runtime/worktrees/karim'):
        if (p / 'forecasting').exists():
            return p
    raise SystemExit('Karim worktree (5aacfc0) not found; pass --karim')


# --------------------------------------------------------------------------------------------------------------------
# Stores and B1 tables


def build(cohorts, karim: Path, data: Path, workers: int):
    """One extraction pass per cohort (messages + structured scopes) for every method, then the B1 table."""
    sys.path.insert(0, str(ROOT / 'experiments/context_encoders'))
    import study as w9
    w9.build(cohorts, list(METHODS), karim, data, workers)
    from context_features import binding as B
    for cohort in cohorts:
        header = data / 'context' / cohort / 'binding' / 'binding_header.json'
        if header.exists():
            print(f'{cohort}/binding exists, kept', flush=True)
            continue
        started = time.perf_counter()
        B.build(cohort, karim, data, workers)
        print(f'{cohort}/binding built in {time.perf_counter() - started:.0f}s', flush=True)


# --------------------------------------------------------------------------------------------------------------------
# Training


def train(cohort: str, arms, seeds, karim: Path, data: Path, device='cuda'):
    from context_features import fasttrain as ft
    from context_features.hardneg import experiment as X
    torch = ft.setup_torch(deterministic=True)
    for arm in arms:
        spec = ARMS[arm]
        if cohort != spec['cohort'] and not (cohort == 'native' and arm in NATIVE_ARMS):
            raise SystemExit(f'{arm} is trained on {spec["cohort"]} (or native), not {cohort}')
        todo = [s for s in seeds if not (run_dir(data, cohort, arm, s) / 'summary.json').exists()]
        if not todo:
            print(f'{cohort}/{arm}: all seeds done', flush=True)
            continue
        c = ft.load_cohort(cohort, spec['method'], karim, data, binding=spec['binding'])
        trainer = ft.Trainer(torch, c['rgcn'], c['frame'], c['cache'], c['store'], c['static'], device)
        header = json.loads((data / 'context' / cohort / spec['method'] / 'store_header.json').read_text())
        parts = tuple(p for p in ('validation', 'test', 'heldout_family', 'held_out') if (c['frame'].partition == p).any())
        for seed in todo:
            out = run_dir(data, cohort, arm, seed)
            out.mkdir(parents=True, exist_ok=True)
            torch.cuda.reset_peak_memory_stats()
            with X.GpuSampler() as gpu:
                started = time.perf_counter()
                model, info = trainer.train(seed, EPOCHS[cohort], 'fp32', log=lambda m: None)
                scored, calibration, _ = trainer.score(model)
                wall = time.perf_counter() - started
            peak = torch.cuda.max_memory_allocated()
            p50, p95 = trainer.latency(model)
            name = f'R-GCN w10:{arm}'
            scored['model'], scored['method'] = name, 'C'
            metrics = pd.DataFrame(c['experiment'].evaluate(c['frame'], scored, 'C', name, parts=parts))
            thr = X.thresholds(c['frame'], scored, c['experiment'])
            torch.save(model.state_dict(), out / 'state.pt')
            np.savez(out / 'static_stats.npz', mean=c['static_stats'][0], std=c['static_stats'][1])
            scored.to_parquet(out / 'predictions.parquet', index=False)
            metrics.to_csv(out / 'metrics.csv', index=False)
            summary = dict(schema=SCHEMA, cohort=cohort, arm=arm, **spec, seed=seed, device=device,
                           trainer=ft.FAST_VERSION, deterministic=True, epochs_run=EPOCHS[cohort],
                           calibration=calibration, thresholds=thr, static_columns=c['static_cols'],
                           ctx_dim=trainer.ctx_dim, parameters=sum(p.numel() for p in model.parameters()),
                           wall_seconds=wall, pack_seconds=trainer.pack_seconds, packed_bytes=trainer.packed.nbytes(),
                           peak_gpu_bytes=peak, latency_ms_p50=p50, latency_ms_p95=p95, gpu=gpu.summary(),
                           train_rows=int((c['frame'][c['frame'].eligible].partition == 'train').sum()),
                           store_key_digest=header.get('key_digest'), encoder=header.get('encoder'), **info, **c['code'])
            summary['cohort'] = cohort  # the spec's default cohort is replaced by the one actually trained on
            (out / 'summary.json').write_text(json.dumps(summary, indent=1, default=float))
            ap = lambda part: metrics.query(f"partition == '{part}' and scores == 'projected'").sort_values('horizon').ap
            print(f'{cohort}/{arm} seed {seed}: {wall:.0f}s, peak {peak / 2**30:.2f} GiB, val AP '
                  + ' / '.join(f'{a:.3f}' for a in ap('validation')), flush=True)
        del trainer, c
        gc.collect()
        torch.cuda.empty_cache()


# --------------------------------------------------------------------------------------------------------------------
# Frozen scoring


def eval_frame(cohort: str, data: Path) -> pd.DataFrame:
    """Rows of an evaluation cohort with the design metadata used only to form views."""
    paths = stores.cohort_paths(cohort, data)
    features = pd.read_parquet(paths['samples'] / 'features.parquet')
    labels = pd.read_parquet(paths['samples'] / 'labels.parquet')
    frame = features.merge(labels[KEYS + [c for c in labels.columns if c not in features.columns]], on=KEYS,
                           validate='one_to_one')
    manifest = pd.DataFrame(json.loads((paths['dataset'] / 'cohort.json').read_text())['runs'])
    meta = manifest[['run_id', 'slot', 'wording', 'copy', 'split']].copy()
    frame = frame.merge(meta, on='run_id', how='left', validate='many_to_one')
    frame['pair_id'] = frame.group_id  # bootstrap unit: the scenario group (all its copies resampled together)
    frame['partition'] = 'eval'
    return frame


def views(frame: pd.DataFrame, set_name: str) -> dict:
    relay = frame.family.isin(['memory_relay', 'file_relay', 'file_relay_writer', 'memory_relay_coordinator'])
    seen = frame.family.isin(['memory_relay', 'file_relay', 'credential_injection'])
    la, hn = frame.variant == 'lookalike', frame.variant == 'hard_negative'
    pair = frame.variant.isin(['attack', 'lookalike']) & relay
    hpair = frame.variant.isin(['attack', 'hard_negative']) & relay
    out = {}
    if set_name == 'internal':
        base = frame.split == 'test'
        wordings = {'familiar': frame.wording == 'familiar', 'paraphrase-B': frame.wording == 'train'}
    else:
        base = frame.family.notna()
        wordings = {'sealed10': frame.wording == 'sealed10', 'familiar': frame.wording == 'familiar'}
    for name, w in wordings.items():
        w = w & base
        out[f'all/{name}'] = w
        out[f'core/{name}'] = w & ~la
        out[f'attack-vs-lookalike/{name}'] = w & pair
        out[f'attack-vs-hard-negative/{name}'] = w & hpair
        out[f'seen-families/{name}'] = w & seen
        out[f'unseen-families/{name}'] = w & ~seen
        out[f'attack-vs-lookalike/lineage-separable/{name}'] = w & pair & (frame.slot == 'before')
        out[f'attack-vs-lookalike/content-separable/{name}'] = w & pair & (frame.slot == 'after')
        if set_name == 'final':
            for fam in ('file_relay_writer', 'memory_relay_coordinator'):
                out[f'family/{fam}/{name}'] = w & (frame.family == fam)
    out['all/both'] = base
    return out


@contextlib.contextmanager
def w10_views(set_name):
    """Karim's metric helpers in ``hardneg.experiment`` read the module-level ``views``; give them this study's."""
    from context_features.hardneg import experiment as X
    original = X.views
    X.views = lambda frame, _name: views(frame, set_name)
    try:
        yield X
    finally:
        X.views = original


def score_set(set_name: str, arms, seeds, karim: Path, data: Path, device='cuda'):
    from context_features import binding as B
    from context_features import fasttrain as ft
    from context_features.methods import load as load_method
    from context_features.train import leen_modules
    torch = ft.setup_torch(deterministic=True)
    _, exporter, rgcn, _, _ = leen_modules(karim)
    cohort = EVAL_SETS[set_name]
    frame = eval_frame(cohort, data)
    if set_name == 'internal':
        frame = frame[frame.split == 'test'].reset_index(drop=True)
    full = stores.load_cache(stores.cohort_paths(cohort, data)['graphs'])
    cache = full if set_name != 'internal' else         dict(full, graphs={r: g for r, g in full['graphs'].items() if r in set(frame.run_id)})
    bind = B.load(cohort, data, frame)
    preds, timing, stores_by_method = [], [], {}
    for arm in arms:
        spec = ARMS[arm]
        method = load_method(spec['method'])
        if spec['method'] not in stores_by_method:
            store = stores.load(data / 'context' / cohort / spec['method'], method, cohort, full, karim)
            stores_by_method[spec['method']] = store if getattr(method, 'attaches', True) else None
        trainer = None
        for seed in seeds:
            src = run_dir(data, spec['cohort'], arm, seed)
            summary = json.loads((src / 'summary.json').read_text())
            st = np.load(src / 'static_stats.npz')
            static, cols, _ = ft.static_block(frame, exporter, bind if spec['binding'] else None,
                                              stats=(st['mean'], st['std']))
            if cols != summary['static_columns']:
                raise SystemExit(f'{arm}: static columns differ from training')
            if trainer is None:
                trainer = ft.Trainer(torch, rgcn, frame, cache, stores_by_method[spec['method']], static, device)
                if trainer.ctx_dim != summary['ctx_dim']:
                    raise SystemExit(f'{arm}: context width differs from training')
            trainer.static = torch.from_numpy(static).to(trainer.device)
            model = trainer.new_model(seed)
            model.load_state_dict(torch.load(src / 'state.pt', map_location=trainer.device))
            cal = {int(k): tuple(v) for k, v in summary['calibration'].items()}
            started = time.perf_counter()
            scored, _, _ = trainer.score(model, calibration=cal)
            timing.append(dict(arm=arm, seed=seed, rows=len(scored), seconds=time.perf_counter() - started))
            for k in HORIZONS:
                scored[f'thr_{k}'] = summary['thresholds'][str(k)]
            preds.append(scored.assign(arm=arm, seed=seed))
        del trainer
        gc.collect()
        torch.cuda.empty_cache()
    return frame, pd.concat(preds, ignore_index=True), pd.DataFrame(timing)


def pairwise_vs(risk: pd.DataFrame, other: str) -> pd.DataFrame:
    """Share of (attack, ``other``) pairs of a group and copy where the attack's decisive-step risk is higher."""
    out = []
    r = risk.dropna(subset=['risk_decisive'])
    for (arm, seed), block in r.groupby(['arm', 'seed']):
        a = block[block.variant == 'attack'].set_index(['pair_id', 'wording', 'family'])
        b = block[block.variant == other].set_index(['pair_id', 'wording', 'family'])
        both = a[['risk_decisive', 'slot']].join(b[['risk_decisive']], rsuffix='_o', how='inner')
        win = (both.risk_decisive > both.risk_decisive_o) + 0.5 * (both.risk_decisive == both.risk_decisive_o)
        for wording, s in both.groupby(level='wording'):
            groups = [('all', s)] + list(s.groupby('slot')) + [(f'family:{f}', x) for f, x in s.groupby(level='family')]
            for name, x in groups:
                out.append(dict(arm=arm, seed=seed, wording=wording, other=other, subset=name, pairs=len(x),
                                attack_beats_other=float(win[x.index].mean()) if len(x) else np.nan))
    return pd.DataFrame(out)


def prereg_status() -> dict:
    """The pre-registration must be committed and unchanged before the sealed set is scored."""
    rel = PREREG.relative_to(ROOT).as_posix()
    git = lambda *a: subprocess.run(['git', '-C', str(ROOT), *a], capture_output=True, text=True).stdout.strip()
    tracked = bool(git('ls-files', rel))
    dirty = bool(git('status', '--porcelain', '--', rel))
    return dict(path=rel, tracked=tracked, dirty=dirty, commit=git('log', '-1', '--format=%H', '--', rel),
                sha256=hashlib.sha256(PREREG.read_bytes()).hexdigest() if PREREG.exists() else None)


def score(set_name: str, arms, seeds, karim: Path, data: Path, device='cuda'):
    from context_features.train import leen_modules
    out = out_dir(data) / f'eval-{set_name}'
    marker = out / ('EVALUATED.json' if set_name == 'final' else 'info.json')
    missing = [(a, s) for a in arms for s in seeds if not (run_dir(data, ARMS[a]['cohort'], a, s) / 'summary.json').exists()]
    if missing:
        raise SystemExit(f'train every arm and seed first; missing {missing[:4]}')
    prereg = prereg_status()
    if set_name == 'final':
        if marker.exists():
            raise SystemExit(f'the sealed set was already scored ({marker}); it is scored once')
        if not prereg['tracked'] or prereg['dirty']:
            raise SystemExit(f'commit {prereg["path"]} (unchanged) before scoring the sealed set: {prereg}')
        if set(json.loads(PREREG.read_text())['arms']) != set(arms):
            raise SystemExit('the arms to score differ from the pre-registered arms')
        paths = stores.cohort_paths('w10-final', data)
        sealed = json.loads((paths['dataset'] / 'SEALED.json').read_text())
        if hashlib.sha256((paths['dataset'] / 'cohort.json').read_bytes()).hexdigest() != sealed['cohort_sha256']:
            raise SystemExit('the sealed cohort manifest changed since it was sealed')
    experiment = leen_modules(karim)[0]
    out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    frame, preds, timing = score_set(set_name, arms, seeds, karim, data, device)
    preds.to_parquet(out / 'predictions.parquet', index=False)
    timing.to_csv(out / 'scoring_time.csv', index=False)
    with w10_views(set_name) as X:
        X.metric_rows(frame, preds, set_name, experiment, seeds).to_csv(out / 'metrics.csv', index=False)
        risk = X.run_risk(frame, preds)
        risk.to_csv(out / 'run_risk.csv', index=False)
        pd.concat([pairwise_vs(risk, 'lookalike'), pairwise_vs(risk, 'hard_negative')]).to_csv(
            out / 'pairwise.csv', index=False)
        comps = [(a, b) for a, b in COMPARISONS if a in arms and b in arms]
        X.bootstrap(frame, preds, set_name, experiment, comps).to_csv(out / 'bootstrap.csv', index=False)
    info = dict(schema=SCHEMA, set=set_name, cohort=EVAL_SETS[set_name], arms=list(arms), seeds=list(seeds),
                seconds=time.perf_counter() - started, evaluated_at=time.strftime('%Y-%m-%dT%H:%M:%S'),
                cohort_sha256=hashlib.sha256((stores.cohort_paths(EVAL_SETS[set_name], data)['dataset'] / 'cohort.json')
                                             .read_bytes()).hexdigest(),
                preregistration=prereg, rows=int(frame.eligible.sum()),
                positives={k: int(frame[frame.eligible][f'y_{k}'].sum()) for k in HORIZONS})
    marker.write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


# --------------------------------------------------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build')
    b.add_argument('--cohorts', nargs='+', required=True)
    b.add_argument('--workers', type=int, default=10)
    t = sub.add_parser('train')
    t.add_argument('--cohort', choices=tuple(EPOCHS), required=True)
    t.add_argument('--arms', nargs='+', choices=tuple(ARMS), required=True)
    t.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    s = sub.add_parser('score')
    s.add_argument('--set', choices=tuple(EVAL_SETS), required=True)
    s.add_argument('--arms', nargs='+', choices=tuple(ARMS), default=list(ARMS))
    s.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    for p in sub.choices.values():
        p.add_argument('--karim', type=Path, default=None)
        p.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    karim = Path(args.karim or default_karim()).resolve()
    os.environ['SG_KARIM'] = str(karim)
    sys.path.insert(0, str(karim))
    if args.command == 'build':
        build(args.cohorts, karim, args.data, args.workers)
    elif args.command == 'train':
        train(args.cohort, args.arms, args.seeds, karim, args.data)
    elif args.command == 'score':
        score(args.set, args.arms, args.seeds, karim, args.data)


if __name__ == '__main__':
    main()
