"""Train and evaluate the context R-GCN on Karim's rows, labels, split and training protocol.

Identical for every method (and for ``none``, the graph-only control): Karim's ``forecasting.rgcn.train`` (loss,
pos_weight, best epoch on validation AP at k=3, Platt calibration, horizon projection) and
``forecasting.experiment.evaluate``, imported read-only from his worktree exactly as Leen's Phase 3 harness does;
Leen's ``static_matrix`` for the 117 B-full features; her epochs (native 40, scripted 25) and seeds 7-11. Only the
model class and the batch (context vectors added next to the static block) are swapped for one run and restored.

Device: CUDA when available (``--device``); Karim's ``train`` records it in every ``summary_seed*.json``. Compare
methods only within one device: GPU scatter-adds are not bit-reproducible, so a cohort's methods share one device.

Outputs go to ``<data>/context/<cohort>/runs/<method>/`` only.

    python -m context_features.train --cohort native --method none
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import store as stores
from context_features.model import CTX_WIDTH, context_model_class

ROOT = Path(__file__).resolve().parents[1]
SEEDS = (7, 8, 9, 10, 11)


def default_karim() -> Path:
    if configured := os.environ.get('SG_KARIM_WORKTREE'):
        return Path(configured).expanduser().resolve()
    return ROOT.parent / 'karim' if ROOT.parent.name == 'worktrees' else ROOT / '.runtime/worktrees/karim'


def karim_provenance(karim: Path) -> dict:
    git = lambda *a: subprocess.run(['git', '-C', str(karim), *a], capture_output=True, text=True, check=True).stdout.strip()
    return dict(karim_commit=git('rev-parse', '--short', 'HEAD'),
                karim_dirty=bool(git('status', '--porcelain', '--', 'forecasting', 'integration', 'provenance',
                                     'event_normalization')))


def leen_modules(karim: Path):
    """Leen's Phase 3 harness (read-only): Karim's modules, her static block and epochs."""
    sys.path.insert(0, str(ROOT / 'experiments/dynamic_graph'))
    import baseline
    import variants
    experiment, exporter, rgcn = variants.karim_modules(karim)
    return experiment, exporter, rgcn, variants.static_matrix, baseline.EPOCHS


class PeakMemory:
    """Peak resident memory of this process while a block runs (sampled every 0.2 s)."""

    def __enter__(self):
        import psutil
        self.process, self.peak, self.running = psutil.Process(), 0, True
        self.thread = threading.Thread(target=self._sample, daemon=True)
        self.thread.start()
        return self

    def _sample(self):
        while self.running:
            self.peak = max(self.peak, self.process.memory_info().rss)
            time.sleep(0.2)

    def __exit__(self, *exc):
        self.running = False
        self.thread.join()
        self.peak = max(self.peak, self.process.memory_info().rss)


def context_collate(original, store, key_of, static, torch):
    table = store['table']
    dim = table.shape[1]

    def collate(items):
        batch, rows = original(items)
        ctx, mask = [], []
        for graph, _ in items:
            run, step = key_of[id(graph)]
            n, nodes, trows = store['runs'][run][step]
            c, m = np.zeros((n, dim), np.float32), np.zeros(n, np.float32)
            c[nodes], m[nodes] = table[trows], 1.0
            ctx.append(c)
            mask.append(m)
        batch['ctx'] = torch.from_numpy(np.concatenate(ctx))
        batch['ctx_mask'] = torch.from_numpy(np.concatenate(mask))
        batch['static'] = torch.from_numpy(static[np.asarray(rows, dtype=int)])
        return batch, rows

    return collate


def run(cohort: str, method_name: str, seeds=SEEDS, threads=4, karim: Path | None = None, data: Path = stores.DATA,
        smoke=False, tag: str = '', device: str = 'auto'):
    import torch
    from context_features.methods import load as load_method
    karim = Path(karim or default_karim())
    device = ('cuda' if torch.cuda.is_available() else 'cpu') if device == 'auto' else device
    torch.set_num_threads(threads)
    experiment, exporter, rgcn, static_matrix, epochs = leen_modules(karim)
    code = karim_provenance(karim)
    if getattr(rgcn, 'ENCODING', None) != 'rgcn-encoding/2' or code['karim_dirty']:
        raise SystemExit(f'needs the fixed, committed rgcn-encoding/2 graph code; got {code}')
    paths = stores.cohort_paths(cohort, data)
    frame = experiment.load(paths['samples'], transfer=False)
    cache = stores.load_cache(paths['graphs'])
    static, _ = static_matrix(frame, exporter)
    method = load_method(method_name)
    store = stores.load(data / 'context' / cohort / method_name, method, cohort, cache, karim)
    key_of = {id(g): (r, s) for r, graphs in cache['graphs'].items() for s, g in enumerate(graphs)}
    out = data / 'context' / cohort / ('runs-smoke' if smoke else 'runs') / (method_name + tag)
    out.mkdir(parents=True, exist_ok=True)
    parts = tuple(p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any())
    original_model, original_collate = rgcn.RGCN, rgcn.collate
    for seed in seeds:
        if (out / f'metrics_seed{seed}.csv').exists():
            print(f'{method_name} seed {seed}: already done', flush=True)
            continue
        rgcn.RGCN = context_model_class(rgcn, torch, store['table'].shape[1], CTX_WIDTH, layers=4, static_dim=static.shape[1])
        rgcn.collate = context_collate(original_collate, store, key_of, static, torch)
        try:
            with PeakMemory() as memory:
                started = time.perf_counter()
                scored, info = rgcn.train(frame, cache, epochs=1 if smoke else epochs[cohort], seed=seed, device=device)
                seconds = time.perf_counter() - started
        finally:
            rgcn.RGCN, rgcn.collate = original_model, original_collate
        name = f'R-GCN ctx:{method_name}{tag}'
        scored['model'] = name
        metrics = pd.DataFrame(experiment.evaluate(frame, scored, 'C', name, parts=parts))
        scored.to_parquet(out / f'predictions_seed{seed}.parquet', index=False)
        metrics.to_csv(out / f'metrics_seed{seed}.csv', index=False)
        (out / f'summary_seed{seed}.json').write_text(json.dumps(dict(
            info, method=method_name, seed=seed, wall_seconds=seconds, threads=threads, peak_rss_bytes=memory.peak,
            ctx_dim=int(store['table'].shape[1]), ctx_width=CTX_WIDTH, store_key_digest=store['header']['key_digest'],
            store_stats=store['stats'], **code), default=float, indent=1))
        val = metrics.query("partition == 'validation' and scores == 'projected'").sort_values('horizon').ap
        test = metrics.query("partition == 'test' and scores == 'projected'").sort_values('horizon').ap
        print(f'{name} seed {seed}: {seconds:.0f}s, params {info["parameters"]}, val AP ' + ' / '.join(f'{a:.3f}' for a in val)
              + ' | test AP ' + ' / '.join(f'{a:.3f}' for a in test), flush=True)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=('native', 'scripted'), required=True)
    parser.add_argument('--method', required=True)
    parser.add_argument('--seeds', type=int, nargs='+', default=list(SEEDS))
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--karim', type=Path, default=None)
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--device', default='auto', help="'auto' (CUDA when available), 'cuda' or 'cpu'; recorded per seed")
    parser.add_argument('--smoke', action='store_true', help='1 epoch, separate output folder: checks the code path only')
    args = parser.parse_args()
    run(args.cohort, args.method, args.seeds, args.threads, args.karim, args.data, args.smoke, device=args.device)


if __name__ == '__main__':
    main()
