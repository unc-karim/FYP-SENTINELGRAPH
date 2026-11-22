"""Phase 3 comparison: every finished variant against the fixed baseline (E0), on Karim's rows and metrics.

Per variant: mean +- sd over seeds of validation, test and held-out AP (projected scores); and the group-bootstrap
difference to E0 (``forecasting.experiment.bootstrap_diff``) on predictions averaged over seeds. The ranking column is
VALIDATION AP at k=3 (the pre-registered selection rule); test and held-out are reported, never used to choose.

    python experiments/dynamic_graph/compare.py --cohort native
"""
from __future__ import annotations

import argparse
import glob
from pathlib import Path

import numpy as np
import pandas as pd

from diagnostics import COHORTS, KARIM, ROOT, karim_modules

ENC = 'rgcn-encoding-2'


def runs(cohort):
    base = ROOT / '.runtime/dynamic-graph' / cohort
    found = {'E0 (Karim, fixed)': base / 'baseline' / ENC}
    found.update({Path(p).parent.name: Path(p) for p in sorted(glob.glob(str(base / 'phase3' / '*' / ENC)))})
    return {k: v for k, v in found.items() if len(glob.glob(str(v / 'metrics_seed*.csv'))) >= 1}


def averaged(path):
    preds = [pd.read_parquet(f) for f in sorted(glob.glob(str(path / 'predictions_seed*.parquet')))]
    out = preds[0][['run_id', 'decision_step', 'resource_id']].copy()
    for k in (1, 3, 5):
        out[f'p_{k}'] = np.mean([p[f'p_{k}'].to_numpy() for p in preds], axis=0)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=tuple(COHORTS), required=True)
    parser.add_argument('--repeats', type=int, default=1000)
    args = parser.parse_args()
    experiment, _, _ = karim_modules(KARIM)
    frame = experiment.load(KARIM / COHORTS[args.cohort][0], transfer=False)
    parts = [p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any()]
    found = runs(args.cohort)
    base = averaged(found['E0 (Karim, fixed)'])
    table, boot = [], []
    for name, path in found.items():
        m = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(str(path / 'metrics_seed*.csv')))])
        m = m[m.scores == 'projected']
        row = dict(variant=name, seeds=int(m.query("partition == 'validation' and horizon == 3").shape[0]))
        for part in parts:
            g = m[m.partition == part].groupby('horizon').ap
            for k in (1, 3, 5):
                row[f'{part}_k{k}'] = f'{g.mean()[k]:.3f}±{g.std()[k]:.3f}'
        row['_rank'] = m.query("partition == 'validation' and horizon == 3").ap.mean()
        table.append(row)
        if name.startswith('E0'):
            continue
        avg = averaged(path)
        for part in ('test', 'heldout_family'):
            if part not in parts:
                continue
            for k in (1, 3, 5):
                d = experiment.bootstrap_diff(frame, base, avg, k, part=part, repeats=args.repeats)
                sig = '+' if d['ci_low'] > 0 else '-' if d['ci_high'] < 0 else '0'
                boot.append(dict(variant=name, partition=part, horizon=k, diff=round(d['diff'], 3),
                                 ci=f"[{d['ci_low']:+.3f}, {d['ci_high']:+.3f}]", vs_E0=sig))
    # Like-for-like static reference (static_reference.py): Karim's XGBoost B-full, one deterministic fit.
    static_dir = ROOT / '.runtime/dynamic-graph' / args.cohort / 'static-reference'
    versus_static = []
    if (static_dir / 'metrics.csv').exists():
        sm = pd.read_csv(static_dir / 'metrics.csv')
        sm = sm[sm.scores == 'projected']
        row = dict(variant='Static XGBoost B-full (reference)', seeds=1)
        for part in parts:
            g = sm[sm.partition == part].set_index('horizon').ap
            for k in (1, 3, 5):
                row[f'{part}_k{k}'] = f'{g[k]:.3f}'
        row['_rank'] = float(sm.query("partition == 'validation' and horizon == 3").ap.iloc[0])
        table.append(row)
        static = pd.read_parquet(static_dir / 'predictions.parquet')
        for name in [n for n in found if n.startswith(('E0', 'E5', 'E6', 'E7'))]:
            avg = averaged(found[name])
            for part in ('test', 'heldout_family'):
                if part not in parts:
                    continue
                for k in (1, 3, 5):
                    d = experiment.bootstrap_diff(frame, static, avg, k, part=part, repeats=args.repeats)
                    sig = '+' if d['ci_low'] > 0 else '-' if d['ci_high'] < 0 else '0'
                    versus_static.append(dict(variant=name, partition=part, horizon=k, diff=round(d['diff'], 3),
                                              ci=f"[{d['ci_low']:+.3f}, {d['ci_high']:+.3f}]", vs_static=sig))
    # Does the deployment-policy context help? Same model with and without it (E7 vs E6-L4-static; XGBoost + policy
    # vs XGBoost), on the seed-averaged / deterministic predictions.
    policy_dir = ROOT / '.runtime/dynamic-graph' / args.cohort / 'static-reference-policy'
    policy_effect = []
    pairs = []
    if 'E7-L4-static-policy' in found and 'E6-L4-static' in found:
        pairs.append(('R-GCN E7 vs E6-L4-static', averaged(found['E6-L4-static']), averaged(found['E7-L4-static-policy'])))
    if (policy_dir / 'metrics.csv').exists() and (static_dir / 'metrics.csv').exists():
        pm = pd.read_csv(policy_dir / 'metrics.csv')
        pm = pm[pm.scores == 'projected']
        row = dict(variant='Static XGBoost B-full + policy (reference)', seeds=1)
        for part in parts:
            g = pm[pm.partition == part].set_index('horizon').ap
            for k in (1, 3, 5):
                row[f'{part}_k{k}'] = f'{g[k]:.3f}'
        row['_rank'] = float(pm.query("partition == 'validation' and horizon == 3").ap.iloc[0])
        table.append(row)
        pairs.append(('XGBoost + policy vs XGBoost', pd.read_parquet(static_dir / 'predictions.parquet'),
                      pd.read_parquet(policy_dir / 'predictions.parquet')))
    for label, without, with_policy in pairs:
        for part in ('test', 'heldout_family'):
            if part not in parts:
                continue
            for k in (1, 3, 5):
                d = experiment.bootstrap_diff(frame, without, with_policy, k, part=part, repeats=args.repeats)
                sig = '+' if d['ci_low'] > 0 else '-' if d['ci_high'] < 0 else '0'
                policy_effect.append(dict(comparison=label, partition=part, horizon=k, diff=round(d['diff'], 3),
                                          ci=f"[{d['ci_low']:+.3f}, {d['ci_high']:+.3f}]", policy_helps=sig))
    table = pd.DataFrame(table).sort_values('_rank', ascending=False).drop(columns='_rank')
    out = ROOT / '.runtime/dynamic-graph' / args.cohort / 'phase3-comparison'
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / 'ap.csv', index=False)
    pd.DataFrame(boot).to_csv(out / 'bootstrap_vs_E0.csv', index=False)
    pd.DataFrame(versus_static).to_csv(out / 'bootstrap_vs_static.csv', index=False)
    pd.DataFrame(policy_effect).to_csv(out / 'bootstrap_policy_effect.csv', index=False)
    pd.set_option('display.width', 250)
    pd.set_option('display.max_columns', 30)
    print('AP mean±sd over seeds, ranked by VALIDATION k=3 (selection rule):')
    print(table.to_string(index=False))
    if boot:
        print('\nGroup bootstrap vs E0 on seed-averaged predictions (+ better, - worse, 0 no clear difference):')
        print(pd.DataFrame(boot).pivot_table(index='variant', columns=['partition', 'horizon'], values='vs_E0', aggfunc='first').to_string())
        print('\n' + pd.DataFrame(boot).to_string(index=False))
    if versus_static:
        print('\nGraph variant minus static XGBoost (+ graph better, - static better, 0 no clear difference):')
        print(pd.DataFrame(versus_static).to_string(index=False))
    if policy_effect:
        print('\nWith minus without the policy context (+ policy helps, - hurts, 0 no clear difference):')
        print(pd.DataFrame(policy_effect).to_string(index=False))


if __name__ == '__main__':
    main()
