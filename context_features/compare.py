"""Compare context methods against the graph-only control on one cohort (same rows, split, seeds and protocol).

Reads every ``<data>/context/<cohort>/runs/<method>/`` that exists (methods trained on other branches included, since
the data folder is shared), and writes to ``<data>/context/<cohort>/comparison/``:

- ``metrics.csv``    mean and standard deviation over seeds: AP, AUROC, recall, precision, FPR, false alerts, Brier,
                     ECE, per partition (validation, test, held-out family) and horizon (projected probabilities);
- ``bootstrap.csv``  Karim's group bootstrap (1,000 resamples of scenario groups) of AP(method) - AP(none) on
                     seed-averaged predictions, test and held-out family;
- ``costs.csv``      preprocessing (extraction, LLM / encoder time, calls, tokens), training time, parameters,
                     single-row inference latency and peak memory;
- ``report.md``      the three tables.

Selection rule, fixed before any result (as in Phase 3): a method wins on mean validation AP at k = 3 over seeds.

    python -m context_features.compare --cohort native
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import store as stores
from context_features.train import default_karim, leen_modules

KEYS = ['run_id', 'decision_step', 'resource_id']
METRICS = ('ap', 'auroc', 'recall', 'precision', 'fpr', 'false_alerts_per_decision', 'brier', 'ece')


def markdown(df: pd.DataFrame, index=True) -> str:
    """A pipe table without optional dependencies."""
    df = df.reset_index() if index else df
    cols = [' / '.join(map(str, c)) if isinstance(c, tuple) else str(c) for c in df.columns]
    cell = lambda v: f'{v:.3f}' if isinstance(v, float) else str(v)
    rows = ['| ' + ' | '.join(cols) + ' |', '|' + '---|' * len(cols)]
    rows += ['| ' + ' | '.join(cell(v) for v in r) + ' |' for r in df.itertuples(index=False)]
    return '\n'.join(rows)


def seed_runs(folder: Path):
    seeds = sorted(int(p.stem.split('seed')[1]) for p in folder.glob('metrics_seed*.csv'))
    return seeds


def averaged_predictions(folder: Path, seeds):
    frames = [pd.read_parquet(folder / f'predictions_seed{s}.parquet') for s in seeds]
    cols = [c for c in frames[0].columns if c.startswith(('p_', 'raw_'))]
    avg = frames[0][KEYS].copy()
    for c in cols:
        avg[c] = np.mean([f[c].to_numpy() for f in frames], axis=0)
    return avg


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=('native', 'scripted'), required=True)
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--karim', type=Path, default=None)
    args = parser.parse_args()
    karim = args.karim or default_karim()
    experiment, _, _, _, _ = leen_modules(karim)
    base = args.data / 'context' / args.cohort
    frame = experiment.load(stores.cohort_paths(args.cohort, args.data)['samples'], transfer=False)
    folders = {p.name: p for p in sorted((base / 'runs').iterdir()) if seed_runs(p)}
    devices = {n: {json.loads(p.read_text())['device'] for p in f.glob('summary_seed*.json')} for n, f in folders.items()}
    if len(set().union(*devices.values())) > 1:
        raise SystemExit(f'methods were trained on different devices: {devices}; compare within one device')
    if 'none' not in folders:
        raise SystemExit('train the graph-only control first: python -m context_features.train --method none')
    common = sorted(set.intersection(*(set(seed_runs(f)) for f in folders.values())))
    rows, costs, preds = [], [], {}
    for name, folder in folders.items():
        metrics = pd.concat([pd.read_csv(folder / f'metrics_seed{s}.csv').assign(seed=s) for s in common])
        metrics = metrics[metrics.scores == 'projected']
        agg = metrics.groupby(['partition', 'horizon'])[list(METRICS)].agg(['mean', 'std'])
        agg.columns = [f'{m}_{s}' for m, s in agg.columns]
        rows.append(agg.reset_index().assign(method=name, seeds=len(common)))
        summaries = [json.loads((folder / f'summary_seed{s}.json').read_text()) for s in common]
        st = summaries[0]['store_stats']
        mc = st.get('method_cost') or {}
        costs.append(dict(method=name, ctx_dim=summaries[0]['ctx_dim'], parameters=summaries[0]['parameters'],
                          context_items=st['items'], unique_encoder_inputs=st['method_stats'].get('unique_inputs'),
                          attached_node_slots=st['attached_node_slots'], extract_seconds=st['extract_seconds'],
                          method_seconds=st['method_seconds'], method_ms_per_item=1e3 * st['method_seconds_per_item'],
                          **{k: v for k, v in mc.items() if not isinstance(v, (dict, list))},
                          train_seconds_mean=float(np.mean([s['wall_seconds'] for s in summaries])),
                          single_row_p50_ms=float(np.mean([s['costs']['1']['single_row_p50_ms'] for s in summaries])),
                          batch_us_per_row=float(np.mean([s['costs']['1']['batch_inference_us_per_row'] for s in summaries])),
                          peak_rss_mb=float(np.max([s['peak_rss_bytes'] for s in summaries]) / 2 ** 20)))
        preds[name] = averaged_predictions(folder, common)
    table = pd.concat(rows, ignore_index=True)
    parts = [p for p in ('test', 'heldout_family') if (frame.partition == p).any()]
    boot = []
    for name in folders:
        if name == 'none':
            continue
        for part in parts:
            for k in (1, 3, 5):
                boot.append(dict(method=name, **experiment.bootstrap_diff(frame, preds['none'], preds[name], k, part=part)))
    boot = pd.DataFrame(boot)
    out = base / 'comparison'
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / 'metrics.csv', index=False)
    boot.to_csv(out / 'bootstrap.csv', index=False)
    pd.DataFrame(costs).to_csv(out / 'costs.csv', index=False)
    ap = table[table.partition.isin(['validation', *parts])].pivot_table(index='method', columns=['partition', 'horizon'],
                                                                           values='ap_mean')
    rank = ap[('validation', 3)].sort_values(ascending=False)
    lines = [f'# Context methods, {args.cohort} cohort ({len(common)} seeds: {common})', '',
             'Mean AP over seeds (projected). Selection rule: validation AP at k = 3.', '',
             markdown(ap.loc[rank.index]), '',
             'Test operating point (validation-F1 threshold), mean over seeds:', '',
             markdown(table[table.partition == 'test'].pivot_table(
                 index='method', columns='horizon', values=['recall_mean', 'fpr_mean', 'brier_mean', 'ece_mean'])),
             '', 'Group bootstrap of AP(method) - AP(none), seed-averaged predictions:', '',
             (markdown(boot, index=False) if len(boot) else '(no context method trained yet)'), '',
             'Costs:', '', markdown(pd.DataFrame(costs), index=False)]
    (out / 'report.md').write_text('\n'.join(lines), encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
