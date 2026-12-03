"""Training-vs-runtime parity and latency on real live Qwen traces.

    python experiments/forecasting_recovery/parity.py --sg <sg> --cohort dev2 --scores fr/scores/dev_final \
        --systems F10=fr/bundles/recovery-F-10s.pt B=<repo>/.runtime/forecasting/models/sg-default-b1.pt --runs 12

For sampled runs of the cohort and each frozen bundle: (1) the in-loop pipeline (``context_features.pipeline.
forecast_run``: events -> graph -> features -> binding -> model, from the run directory alone) against the offline
scores the evaluation used (same rows, max |delta p|, alert agreement at the bundle threshold); (2) prefix-only
calls (``upto_step = t``: the run is cut at step t, as it would be live) at the first, middle and last step: step t's
forecast must equal the full-run forecast at step t (nothing after t is used); (3) per-step latency.
Writes ``results/parity/<cohort>_parity.csv``, ``<cohort>_latency.csv`` and ``<cohort>_summary.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
KEYS = ['run_id', 'decision_step', 'resource_id']
H = (1, 3, 5)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sg', type=Path, required=True)
    ap.add_argument('--cohort', required=True)
    ap.add_argument('--scores', required=True, help='directory of <system>.parquet, relative to --sg')
    ap.add_argument('--systems', nargs='+', required=True, help='name=bundle path (relative to --sg or absolute)')
    ap.add_argument('--runs', type=int, default=12)
    ap.add_argument('--seed', type=int, default=20261202)
    ap.add_argument('--tag', default='', help='suffix of the output files (one call per scores directory)')
    args = ap.parse_args()
    from context_features.pipeline import Forecaster, forecast_run, load_bundle
    from context_features.binding_registry import registry_with_policy
    sg = args.sg.resolve()
    sessions = json.loads((sg / 'fr/data' / args.cohort / 'sessions.json').read_text())
    registry = registry_with_policy(str(sg / 'fr/trusted' / f'approved-{args.cohort}.json'))
    first = args.systems[0].split('=', 1)[0]
    scored = set(pd.read_parquet(sg / args.scores / f'{first}.parquet', columns=['run_id']).run_id)
    sessions = [s for s in sessions if s['run_id'] in scored]  # runs the offline evaluation scored
    rng = np.random.default_rng(args.seed)
    pick = [sessions[i] for i in rng.choice(len(sessions), min(args.runs, len(sessions)), replace=False)]
    rows, lat = [], []
    for spec in args.systems:
        name, path = spec.split('=', 1)
        path = Path(path) if Path(path).is_absolute() else sg / path
        bundle = load_bundle(path)
        fc = Forecaster(bundle)
        offline = pd.read_parquet(sg / args.scores / f'{name}.parquet')
        thr = {int(k): v for k, v in bundle['thresholds'].items()}
        for s in pick:
            run_dir = (ROOT / s['run_dir']).resolve()
            res = forecast_run(run_dir, forecaster=fc, registry=registry)
            on = res['forecast'][KEYS + [f'p_{k}' for k in H]]
            off = offline[offline.run_id == res['run_id']]
            m = on.merge(off, on=KEYS, suffixes=('_on', '_off'), how='outer', indicator=True)
            both = m[m._merge == 'both']
            r = dict(system=name, run_id=res['run_id'], steps=res['steps_scored'], rows_online=len(on), rows_offline=len(off),
                     rows_matched=len(both))
            for k in H:
                d = (both[f'p_{k}_on'] - both[f'p_{k}_off']).abs()
                r[f'max_abs_dp_{k}'] = float(d.max()) if len(d) else np.nan
                r[f'alert_disagree_{k}'] = int(((both[f'p_{k}_on'] >= thr[k]) != (both[f'p_{k}_off'] >= thr[k])).sum())
            # prefix-only (live) calls
            steps = sorted({1, max(1, res['steps_scored'] // 2), res['steps_scored']})
            worst = 0.0
            for t in steps:
                pre = forecast_run(run_dir, forecaster=fc, registry=registry, upto_step=t)['forecast']
                full_t = on[on.decision_step == t]
                pre_t = pre[pre.decision_step == t][KEYS + [f'p_{k}' for k in H]]
                mm = full_t.merge(pre_t, on=KEYS, suffixes=('_full', '_prefix'))
                if len(mm) != len(full_t):
                    worst = float('inf')
                    break
                worst = max(worst, max(float((mm[f'p_{k}_full'] - mm[f'p_{k}_prefix']).abs().max()) for k in H))
            r['prefix_steps_checked'] = len(steps)
            r['prefix_max_abs_dp'] = worst
            rows.append(r)
            tm = res['timings']
            lat.append(dict(system=name, run_id=res['run_id'], steps=res['steps_scored'], per_step_ms=tm['per_step_ms'],
                            graph_s=tm['graph'], features_s=tm['features'], binding_s=tm['binding'], model_s=tm['model'],
                            inputs_s=tm['inputs']))
            print(name, res['run_id'][:8], r['rows_matched'], '/', r['rows_online'],
                  max(r[f'max_abs_dp_{k}'] for k in H), 'prefix', worst, f"{tm['per_step_ms']:.1f} ms/step", flush=True)
    out = ROOT / 'docs/validation/forecasting-recovery/results/parity'
    out.mkdir(parents=True, exist_ok=True)
    stem = args.cohort + (f'_{args.tag}' if args.tag else '')
    p, l = pd.DataFrame(rows), pd.DataFrame(lat)
    p.to_csv(out / f'{stem}_parity.csv', index=False)
    l.to_csv(out / f'{stem}_latency.csv', index=False)
    dp = p[[f'max_abs_dp_{k}' for k in H]].max(axis=1)
    summary = dict(cohort=args.cohort, runs=len(pick), systems=[s.split('=')[0] for s in args.systems],
                   rows_all_matched=bool((p.rows_matched == p.rows_online).all() and (p.rows_online == p.rows_offline).all()),
                   max_abs_dp=float(dp.max()), within_1e_6=bool((dp <= 1e-6).all()),
                   alert_disagreements=int(p[[f'alert_disagree_{k}' for k in H]].sum().sum()),
                   prefix_max_abs_dp=float(p.prefix_max_abs_dp.max()),
                   latency_ms_per_step=l.groupby('system').per_step_ms.describe()[['mean', '50%', 'max']].round(2).to_dict('index'))
    (out / f'{stem}_summary.json').write_text(json.dumps(summary, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
