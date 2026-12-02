"""Screening (live validation) and sealed-test evaluation of every arm (PROTOCOL.md sections 3-4).

    python experiments/forecasting_recovery/run_eval.py screen --sg <sg> --arms C D E F F0 G H Hm --seeds 7 8 9
    python experiments/forecasting_recovery/run_eval.py test --sg <sg> --bundles <name>=<bundle.pt> ...   # once

``screen`` freezes the 3-seed bundles, derives their operating points on the live validation partition, scores that
partition and writes ``results/dev_screening/``. The frozen bundles A and B, the rule and XGBoost are scored the same
way. ``test`` reads the sealed cohorts (``test``, ``testx``) and nothing else, scores each frozen bundle with its
recorded operating points and writes ``results/test/``; it refuses to run twice into the same directory.
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from experiments.forecasting_recovery import baselines as BL  # noqa: E402
from experiments.forecasting_recovery import evaluate as EV  # noqa: E402
from experiments.forecasting_recovery import train as T  # noqa: E402

RESULTS = ROOT / 'docs/validation/forecasting-recovery/results'
FROZEN = {'A': ROOT / '.runtime/forecasting/models/sg-fallback-graph-only.pt',
          'B': ROOT / '.runtime/forecasting/models/sg-default-b1.pt'}


def write(res: dict, out: Path, name: str):
    out.mkdir(parents=True, exist_ok=True)
    for key in ('summary', 'operating', 'breakdown', 'anticipation'):
        if len(res[key]):
            res[key].to_csv(out / f'{name}_{key}.csv', index=False)
    (out / f'{name}_coverage.json').write_text(json.dumps(res['coverage'], indent=1), encoding='utf-8')


def screen(sg: Path, arms, seeds, reps=300):
    data = T.assemble(sg, ('flv',) + T.LIVE_NEW + T.SCRIPTED)
    f = data['frame']
    val = (f.role == 'live_val').to_numpy()
    labels = f[val].reset_index(drop=True)
    out = RESULTS / 'dev_screening'
    scores_dir = sg / 'fr/scores/dev_screening'
    scores_dir.mkdir(parents=True, exist_ok=True)
    allsum, allop = [], []

    def run(name, scores, ops):
        scores.to_parquet(scores_dir / f'{name}.parquet', index=False)
        res = EV.evaluate(labels, scores, ops, name, reps=reps)
        write(res, out, name)
        allsum.append(res['summary']); allop.append(res['operating'])
        s = res['summary'].set_index('k')
        print(f'{name}: val AP k1 {s.ap[1]:.3f} k3 {s.ap[3]:.3f} k5 {s.ap[5]:.3f}', flush=True)

    for name, path in FROZEN.items():
        side = sg / 'fr/bundles' / f'frozen-{name}.operating_points.json'
        side.parent.mkdir(parents=True, exist_ok=True)
        ops = T.write_operating_points(path, data, val, dict(arm=name, frozen=str(path)), side=side)
        run(name, T.score_bundle(path, data, val), ops)
    for arm in arms:
        cards = T.freeze(sg, [arm], seeds, data)
        bundle = sg / 'fr/bundles' / f'recovery-{arm}-{len(seeds)}s.pt'
        ops = json.loads(bundle.with_name(bundle.stem + '.operating_points.json').read_text())['operating_points']
        run(arm, T.score_bundle(bundle, data, val), {int(k): v for k, v in ops.items()})
    rule = BL.rule_scores(data, val)
    ops = BL.operating_points(data, rule, val)
    BL.save_ops(sg / 'fr/bundles/rule.operating_points.json', ops, dict(arm='rule'))
    run('rule', rule, ops)
    try:
        import xgboost  # noqa: F401
    except ImportError:  # not installed in the experiment environment: recorded, not substituted
        (out / 'XGB_not_run.txt').write_text('xgboost is not installed in this environment; the XGBoost arm was not run
',
                                             encoding='utf-8')
        print('XGB: not run (xgboost not installed)', flush=True)
    else:
        xgb_dir = sg / 'fr/models/XGB'
        models = pickle.loads((xgb_dir / 'xgb.pkl').read_bytes()) if (xgb_dir / 'xgb.pkl').exists()             else BL.xgb_train(data, xgb_dir)
        xs = BL.xgb_scores(models, data, val)
        ops = BL.operating_points(data, xs, val)
        BL.save_ops(xgb_dir / 'operating_points.json', ops, dict(arm='XGB'))
        run('XGB', xs, ops)
    pd.concat(allsum).to_csv(out / 'ALL_summary.csv', index=False)
    pd.concat(allop).to_csv(out / 'ALL_operating.csv', index=False)


def test(sg: Path, bundles: dict, out_name='test', reps=1000):
    out = RESULTS / out_name
    if (out / 'ALL_summary.csv').exists():
        raise SystemExit(f'{out} already holds a sealed-test evaluation; the test is scored once')
    data = T.assemble(sg, ('test', 'testx'))
    labels = data['frame'].reset_index(drop=True)
    scores_dir = sg / 'fr/scores' / out_name
    scores_dir.mkdir(parents=True, exist_ok=True)
    allsum, allop = [], []
    for name, spec in bundles.items():
        t0 = time.perf_counter()
        if spec == 'rule':
            scores = BL.rule_scores(data)
            ops = json.loads((sg / 'fr/bundles/rule.operating_points.json').read_text())['operating_points']
        elif spec == 'XGB':
            models = pickle.loads((sg / 'fr/models/XGB/xgb.pkl').read_bytes())
            scores = BL.xgb_scores(models, data)
            ops = json.loads((sg / 'fr/models/XGB/operating_points.json').read_text())['operating_points']
        else:
            path = Path(spec)
            scores = T.score_bundle(path, data)
            side = path.with_name(path.stem + '.operating_points.json')
            if not side.exists():
                side = sg / 'fr/bundles' / f'frozen-{name}.operating_points.json'
            ops = json.loads(side.read_text())['operating_points']
        ops = {int(k): v for k, v in ops.items()}
        scores.to_parquet(scores_dir / f'{name}.parquet', index=False)
        res = EV.evaluate(labels, scores, ops, name, reps=reps)
        write(res, out, name)
        allsum.append(res['summary']); allop.append(res['operating'])
        s = res['summary'].set_index('k')
        print(f'{name}: test AP k1 {s.ap[1]:.3f} k3 {s.ap[3]:.3f} k5 {s.ap[5]:.3f} ({time.perf_counter() - t0:.0f}s)',
              flush=True)
    pd.concat(allsum).to_csv(out / 'ALL_summary.csv', index=False)
    pd.concat(allop).to_csv(out / 'ALL_operating.csv', index=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('screen'); s.add_argument('--sg', type=Path, required=True)
    s.add_argument('--arms', nargs='+', required=True); s.add_argument('--seeds', nargs='+', type=int, default=[7, 8, 9])
    s.add_argument('--reps', type=int, default=300)
    t = sub.add_parser('test'); t.add_argument('--sg', type=Path, required=True)
    t.add_argument('--bundles', nargs='+', required=True, help='name=path, name=rule or name=XGB')
    t.add_argument('--out', default='test')
    args = ap.parse_args()
    sg = args.sg.resolve()
    if args.cmd == 'screen':
        screen(sg, args.arms, args.seeds, args.reps)
    else:
        test(sg, dict(b.split('=', 1) for b in args.bundles), args.out)


if __name__ == '__main__':
    main()
