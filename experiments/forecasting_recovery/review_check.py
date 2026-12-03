"""Hassan's review tool on genuine trained bundles and sealed live traces (integration check only; no decision uses it).

    python experiments/forecasting_recovery/review_check.py --sg <sg> --systems F10=fr/bundles/recovery-F-10s.pt --runs 30

For sampled sealed runs: the in-loop pipeline's per-member predictions are exported with
``context_features.pipeline.export_review_input`` (``sg-forecast-review-input/0.1``), read back by
``forecasting.review.read_inputs`` (identity, provenance and schema checks of the review tool) and aggregated by
``forecasting.review.aggregate``; the aggregate must equal the offline ensemble scores of the sealed evaluation.
Writes ``docs/validation/forecasting-recovery/results/review_check.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
KEYS = ['run_id', 'decision_step', 'resource_id']


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sg', type=Path, required=True)
    ap.add_argument('--systems', nargs='+', required=True)
    ap.add_argument('--runs', type=int, default=30)
    ap.add_argument('--seed', type=int, default=20261203)
    args = ap.parse_args()
    from context_features import pipeline as P
    from context_features.binding_registry import registry_with_policy
    from forecasting import review as R
    sg = args.sg.resolve()
    out = {}
    for spec in args.systems:
        name, path = spec.split('=', 1)
        path = Path(path) if Path(path).is_absolute() else sg / path
        fc = P.Forecaster(P.load_bundle(path))
        offline = pd.read_parquet(sg / 'fr/scores/test' / f'{name}.parquet')
        res = []
        for cohort in ('test', 'testx'):
            sessions = json.loads((sg / 'fr/data' / cohort / 'sessions.json').read_text())
            reg = registry_with_policy(str(sg / 'fr/trusted' / f'approved-{cohort}.json'))
            rng = np.random.default_rng(args.seed)
            for i in rng.choice(len(sessions), min(args.runs // 2, len(sessions)), replace=False):
                res.append(P.forecast_run(Path(sessions[i]['run_dir']), forecaster=fc, registry=reg))
        members = pd.concat([r['members'] for r in res], ignore_index=True)
        forecast = pd.concat([r['forecast'] for r in res], ignore_index=True)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            features = tmp / 'features.parquet'
            forecast[KEYS].assign(eligible=True, group_id=forecast.run_id, partition='test').to_parquet(features,
                                                                                                    index=False)
            manifest = P.export_review_input(members, tmp / 'review', fc.bundle, 'fr-sealed-test', features)
            frame, mem, provenance = R.read_inputs(manifest, features)
            scored = R.aggregate(frame, mem)
        m = scored[KEYS + [f'p_{k}' for k in (1, 3, 5)]].merge(offline[KEYS + [f'p_{k}' for k in (1, 3, 5)]], on=KEYS,
                                                                suffixes=('_review', '_offline'))
        dp = max(float((m[f'p_{k}_review'] - m[f'p_{k}_offline']).abs().max()) for k in (1, 3, 5))
        out[name] = dict(bundle=str(path), runs=len(res), members=sorted(int(s) for s in mem), rows=len(scored),
                         rows_matched_offline=len(m), max_abs_dp_review_vs_offline=dp, within_1e_6=bool(dp <= 1e-6))
        print(name, json.dumps(out[name]))
    p = ROOT / 'docs/validation/forecasting-recovery/results/review_check.json'
    p.write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
