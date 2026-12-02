"""Concern E: epoch selection by unweighted row AP (the trainer, protocol) vs run-weighted AP (the evaluation metric).

    python experiments/forecasting_recovery/metric_selection.py --sg <sg> --arms F H Hm --seeds 7 ... 16

Sensitivity analysis only; the protocol is unchanged. Re-runs the deterministic training of each arm as arm ``<arm>w``
(saved beside the protocol models under ``fr/models/<arm>w``) with one difference: the per-epoch validation metric
returned to the trainer is the run-weighted AP at k = 3 (weights 1 / rows of the run among the validation rows with a
known k = 3 label, as in ``evaluate.horizon_rows``). Both metrics are recorded at every epoch in
``epoch_metrics.json``. The trainer code is not edited: ``sklearn.metrics.average_precision_score`` is wrapped for the
duration of the call. Determinism check: the recorded unweighted history must equal the protocol model's history.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from experiments.forecasting_recovery import train as T  # noqa: E402

STATE = {}
RECORD = {}


def install():
    import sklearn.metrics as M
    from context_features import fasttrain as ft
    original_ap = M.average_precision_score
    original_train = ft.Trainer.train

    def ap(y_true, y_score, *a, **kw):
        w = STATE.get('w')
        if w is None or a or kw or len(y_true) != len(w):
            return original_ap(y_true, y_score, *a, **kw)
        un = float(original_ap(y_true, y_score))
        wt = float(original_ap(y_true, y_score, sample_weight=w))
        STATE['epochs'].append(dict(epoch=len(STATE['epochs']) + 1, ap_rows=un, ap_weighted=wt))
        return wt

    def train(self, seed, epochs, *a, **kw):
        d = self.data
        sel = ((d.partition == 'validation') & d.y_3.notna()).to_numpy()
        runs = d.run_id[sel]
        STATE['w'] = (1.0 / runs.map(runs.value_counts())).to_numpy()
        STATE['epochs'] = RECORD.setdefault((STATE['arm'], seed), [])
        STATE['epochs'].clear()
        try:
            return original_train(self, seed, epochs, *a, **kw)
        finally:
            STATE['w'] = None

    M.average_precision_score = ap
    ft.Trainer.train = train


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sg', type=Path, required=True)
    ap.add_argument('--arms', nargs='+', default=['F', 'H', 'Hm'])
    ap.add_argument('--seeds', nargs='+', type=int, default=list(range(7, 17)))
    args = ap.parse_args()
    sg = args.sg.resolve()
    install()
    for arm in args.arms:
        T.ARMS[arm + 'w'] = dict(T.ARMS[arm])
    arm_frame = T.arm_frame

    def tagged(data, arm, *a, **kw):  # T.train builds each arm's frame once, right before its seeds
        STATE['arm'] = arm
        return arm_frame(data, arm, *a, **kw)
    T.arm_frame = tagged
    T.train(sg, [arm + 'w' for arm in args.arms], args.seeds)  # skips seeds already trained
    for arm in args.arms:
        for seed in args.seeds:
            out = sg / 'fr/models' / (arm + 'w') / f'seed{seed}'
            if (out / 'epoch_metrics.json').exists():
                continue
            rows = RECORD.get((arm + 'w', seed))
            if rows is None:
                raise SystemExit(f'{out}: trained earlier without the metric recorder; delete it and rerun')
            ref = json.loads((sg / 'fr/models' / arm / f'seed{seed}' / 'summary.json').read_text())
            ref_hist = [h['val_ap_k3'] for h in ref['history']]
            same = bool(np.allclose(ref_hist, [r['ap_rows'] for r in rows], atol=1e-9))
            best_w = int(np.argmax([r['ap_weighted'] for r in rows]) + 1)
            (out / 'epoch_metrics.json').write_text(json.dumps(dict(
                arm=arm, seed=seed, epochs=rows, protocol_best_epoch=ref['best_epoch'], weighted_best_epoch=best_w,
                unweighted_history_matches_protocol_model=same), indent=1), encoding='utf-8')
            print(f'{arm}w seed {seed}: protocol epoch {ref["best_epoch"]}, weighted epoch {best_w}, '
                  f'deterministic match {same}', flush=True)


if __name__ == '__main__':
    main()
