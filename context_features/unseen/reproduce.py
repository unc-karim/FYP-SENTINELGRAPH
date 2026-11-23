"""Re-run the original scripted training recipe and keep the selected weights.

The original scripted runs (``<data>/context/scripted/runs/<method>/``) archived predictions and metrics but no
weights, so a frozen model cannot be applied to new runs. This re-runs exactly the same recipe as
``context_features.train`` (Karim's ``rgcn.train`` on the original rows only, same store, seeds, epochs and device)
and saves the weights the recipe selects, then compares the re-run's predictions with the archived ones.

Nothing from the unseen-phrasing cohort exists in this process: it is trained, selected (validation AP at k=3) and
calibrated on the original partitions only. GPU scatter-adds are not bit-reproducible, so the re-run is a
reproduction of the recipe, not a bit copy of the archived model; ``reproduction_seed<N>.json`` measures how close.

    python -m context_features.unseen.reproduce --method frozen_embedding --seeds 7 8 9 10 11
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
from context_features.train import (PeakMemory, SEEDS, context_collate, default_karim, karim_provenance,
                                    leen_modules)

COHORT = 'scripted'
HORIZONS = (1, 3, 5)


def checkpoint_dir(data: Path, method: str) -> Path:
    return data / 'context' / COHORT / 'checkpoints' / method


def setup(method_name: str, karim: Path, data: Path):
    """Exactly ``context_features.train.run``'s inputs for the scripted cohort."""
    from context_features.methods import load as load_method
    experiment, exporter, rgcn, static_matrix, epochs = leen_modules(karim)
    code = karim_provenance(karim)
    if getattr(rgcn, 'ENCODING', None) != 'rgcn-encoding/2' or code['karim_dirty']:
        raise SystemExit(f'needs the fixed, committed rgcn-encoding/2 graph code; got {code}')
    paths = stores.cohort_paths(COHORT, data)
    frame = experiment.load(paths['samples'], transfer=False)
    cache = stores.load_cache(paths['graphs'])
    store = stores.load(data / 'context' / COHORT / method_name, load_method(method_name), COHORT, cache, karim)
    return dict(experiment=experiment, exporter=exporter, rgcn=rgcn, static_matrix=static_matrix, epochs=epochs,
                code=code, frame=frame, cache=cache, store=store)


def agreement(new: pd.DataFrame, old: pd.DataFrame, frame: pd.DataFrame, experiment) -> dict:
    """How close the re-run is to the archived run: per partition and horizon AP of both, and score correlation."""
    keys = ['run_id', 'decision_step', 'resource_id']
    both = new.merge(old, on=keys, suffixes=('', '_archived'), validate='one_to_one')
    if len(both) != len(old) or len(both) != len(new):
        raise SystemExit('re-run and archived predictions cover different rows')
    out = {}
    for k in HORIZONS:
        a, b = both[f'p_{k}'].to_numpy(), both[f'p_{k}_archived'].to_numpy()
        out[f'k{k}'] = dict(pearson=float(np.corrcoef(a, b)[0, 1]),
                            spearman=float(pd.Series(a).rank().corr(pd.Series(b).rank())),
                            max_abs_diff=float(np.abs(a - b).max()))
    return out


def reproduce(method_name: str, seeds=SEEDS, device='cuda', threads=4, karim: Path | None = None,
              data: Path = stores.DATA):
    import torch
    torch.set_num_threads(threads)
    karim = Path(karim or default_karim())
    s = setup(method_name, karim, data)
    rgcn, frame, cache, store, experiment = s['rgcn'], s['frame'], s['cache'], s['store'], s['experiment']
    static, cols = s['static_matrix'](frame, s['exporter'])
    key_of = {id(g): (r, i) for r, graphs in cache['graphs'].items() for i, g in enumerate(graphs)}
    archived = data / 'context' / COHORT / 'runs' / method_name
    out = checkpoint_dir(data, method_name)
    out.mkdir(parents=True, exist_ok=True)
    parts = ('validation', 'test')
    original_model, original_collate = rgcn.RGCN, rgcn.collate
    for seed in seeds:
        if (out / f'seed{seed}.pt').exists():
            print(f'{method_name} seed {seed}: checkpoint exists', flush=True)
            continue
        base = context_model_class(rgcn, torch, store['table'].shape[1], CTX_WIDTH, layers=4, static_dim=static.shape[1])
        made = []

        class Kept(base):
            def __init__(self):
                super().__init__()
                made.append(self)

        rgcn.RGCN = Kept
        rgcn.collate = context_collate(original_collate, store, key_of, static, torch)
        try:
            with PeakMemory() as memory:
                started = time.perf_counter()
                scored, info = rgcn.train(frame, cache, epochs=s['epochs'][COHORT], seed=seed, device=device)
                seconds = time.perf_counter() - started
        finally:
            rgcn.RGCN, rgcn.collate = original_model, original_collate
        if len(made) != 1:
            raise SystemExit(f'expected one model instance, got {len(made)}')
        model = made[0]
        state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
        meta = dict(method=method_name, cohort=COHORT, seed=seed, device=info['device'], epochs=info['epochs'],
                    best_validation_ap_k3=info['best_validation_ap_k3'], parameters=info['parameters'],
                    ctx_dim=int(store['table'].shape[1]), ctx_width=CTX_WIDTH, static_dim=int(static.shape[1]),
                    static_columns=list(cols), store_key_digest=store['header']['key_digest'],
                    trained_on='original scripted partitions only (train; best epoch on validation; Platt on calibration)',
                    wall_seconds=seconds, peak_rss_bytes=memory.peak, **s['code'])
        torch.save(dict(state=state, meta=meta), out / f'seed{seed}.pt')
        scored['model'] = f'R-GCN ctx:{method_name} (re-run)'
        scored.to_parquet(out / f'predictions_seed{seed}.parquet', index=False)
        metrics = pd.DataFrame(experiment.evaluate(frame, scored, 'C', scored['model'].iloc[0], parts=parts))
        metrics.to_csv(out / f'metrics_seed{seed}.csv', index=False)
        report = dict(meta)
        if (archived / f'predictions_seed{seed}.parquet').exists():
            old = pd.read_parquet(archived / f'predictions_seed{seed}.parquet')
            report['agreement'] = agreement(scored, old, frame, experiment)
            old_metrics = pd.read_csv(archived / f'metrics_seed{seed}.csv')
            pick = lambda m: m[(m.scores == 'projected') & m.partition.isin(parts)].set_index(['partition', 'horizon']).ap
            report['ap'] = {f'{p}:k{h}': dict(rerun=float(a), archived=float(pick(old_metrics)[(p, h)]))
                            for (p, h), a in pick(metrics).items()}
        (out / f'reproduction_seed{seed}.json').write_text(json.dumps(report, indent=1, default=float))
        test = metrics.query("partition == 'test' and scores == 'projected'").sort_values('horizon').ap
        print(f'{method_name} seed {seed}: {seconds:.0f}s, test AP ' + ' / '.join(f'{a:.3f}' for a in test), flush=True)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--method', required=True)
    parser.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    parser.add_argument('--device', default='cuda')
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--karim', type=Path, default=None)
    parser.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    reproduce(args.method, args.seeds, args.device, args.threads, args.karim, args.data)


if __name__ == '__main__':
    main()
