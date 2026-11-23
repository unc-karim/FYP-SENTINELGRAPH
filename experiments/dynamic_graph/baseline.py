"""Phase 2 D5: Karim's R-GCN, unchanged, over several seeds (the baseline every Phase 3 change is compared against).

Imports ``forecasting.rgcn.train`` and ``forecasting.experiment.evaluate`` read-only from Karim's worktree. His
``rgcn.main()`` is never called (it writes into his committed evidence folder); predictions and metrics go to
``.runtime/dynamic-graph/<cohort>/baseline/`` only. Epochs follow his references: 25 scripted, 40 native.

    python experiments/dynamic_graph/baseline.py --cohort native --seeds 7 8 9 10 11
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd

from diagnostics import COHORTS, KARIM, ROOT, karim_modules, load_cache, provenance, tag

EPOCHS = {'scripted': 25, 'native': 40}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=tuple(COHORTS), required=True)
    parser.add_argument('--seeds', type=int, nargs='+', default=[7, 8, 9, 10, 11])
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--karim', type=Path, default=KARIM)
    args = parser.parse_args()
    import torch
    torch.set_num_threads(args.threads)
    experiment, _, rgcn = karim_modules(args.karim)
    samples, cache_path = (args.karim / p for p in COHORTS[args.cohort])
    code = provenance(args.karim, rgcn)
    out = ROOT / '.runtime/dynamic-graph' / args.cohort / 'baseline' / tag(code)
    out.mkdir(parents=True, exist_ok=True)
    frame = experiment.load(samples, transfer=False)
    cache = load_cache(cache_path)
    parts = tuple(p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any())
    for seed in args.seeds:
        if (out / f'metrics_seed{seed}.csv').exists():
            print(f'seed {seed}: already done', flush=True)
            continue
        started = time.perf_counter()
        scored, info = rgcn.train(frame, cache, epochs=EPOCHS[args.cohort], seed=seed, device='cpu')
        seconds = time.perf_counter() - started
        metrics = pd.DataFrame(experiment.evaluate(frame, scored, 'C', 'R-GCN', parts=parts))
        scored.to_parquet(out / f'predictions_seed{seed}.parquet', index=False)
        metrics.to_csv(out / f'metrics_seed{seed}.csv', index=False)
        (out / f'summary_seed{seed}.json').write_text(json.dumps(dict(info, seed=seed, wall_seconds=seconds,
                                                                      threads=args.threads, **code), default=float, indent=1))
        test = metrics.query("partition == 'test' and scores == 'projected'")[['horizon', 'ap']]
        print(f'seed {seed}: {seconds:.0f}s, best val AP(k=3) {info["best_validation_ap_k3"]:.3f}, test AP '
              + ' / '.join(f'{a:.3f}' for a in test.sort_values('horizon').ap), flush=True)


if __name__ == '__main__':
    main()
