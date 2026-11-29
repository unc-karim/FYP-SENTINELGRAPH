"""Quality comparison of the structured-context study on one cohort (run after context_features.compare).

``python -m context_features.compare`` already reports every method against the graph-only control (AP and the
other metrics, group bootstrap, costs). This adds the comparisons the representation question needs, all with
Karim's group bootstrap (1,000 resamples of scenario groups) on seed-averaged predictions:

- each structured representation against Youssef's message-only frozen embeddings (does adding tool calls and
  results, as structure, help beyond the reference text representation?);
- ``sc_json`` against ``sc_rawjson`` (does canonical key order matter?), ``sc_kv`` against ``sc_json`` (does the
  key-value form read better than JSON for the same encoder?), ``sc_hash`` against ``sc_json`` (does a neural encoder
  beat deterministic hashing?).

Selection rule, fixed before any result: the best representation is the one with the highest mean validation AP at
k = 3 over seeds; test and held-out numbers are reported for every arm but never used to choose.

    python experiments/structured_context/compare.py --cohort native
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from context_features import store as stores  # noqa: E402
from context_features.compare import averaged_predictions, seed_runs  # noqa: E402
from context_features.train import default_karim, leen_modules  # noqa: E402

STUDY = ('none', 'frozen_embedding', 'sc_rawjson', 'sc_json', 'sc_kv', 'sc_hash', 'sc_typed')
PAIRS = ([(m, 'frozen_embedding') for m in STUDY[2:]] + [(m, 'none') for m in STUDY[1:]]
         + [('sc_json', 'sc_rawjson'), ('sc_kv', 'sc_json'), ('sc_hash', 'sc_json'), ('sc_typed', 'sc_hash')])
OUT = ROOT / '.runtime/structured-context'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=('native', 'scripted'), required=True)
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--repeats', type=int, default=1000)
    args = parser.parse_args()
    experiment, _, _, _, _ = leen_modules(default_karim())
    frame = experiment.load(stores.cohort_paths(args.cohort, args.data)['samples'], transfer=False)
    runs = args.data / 'context' / args.cohort / 'runs'
    folders = {m: runs / m for m in STUDY if (runs / m).exists() and seed_runs(runs / m)}
    missing = [m for m in STUDY if m not in folders]
    if missing:
        raise SystemExit(f'not trained yet: {missing}')
    seeds = sorted(set.intersection(*(set(seed_runs(f)) for f in folders.values())))
    rows = []
    for m, folder in folders.items():
        metrics = pd.concat([pd.read_csv(folder / f'metrics_seed{s}.csv').assign(seed=s) for s in seeds])
        metrics = metrics[metrics.scores == 'projected']
        g = metrics.groupby(['partition', 'horizon']).ap.agg(['mean', 'std']).reset_index()
        rows += [dict(method=m, partition=r.partition, horizon=int(r.horizon), ap_mean=r['mean'], ap_std=r['std'])
                 for _, r in g.iterrows()]
    ap = pd.DataFrame(rows)
    rank = ap.query("partition == 'validation' and horizon == 3").sort_values('ap_mean', ascending=False)
    preds = {m: averaged_predictions(f, seeds) for m, f in folders.items()}
    parts = [p for p in ('test', 'heldout_family') if (frame.partition == p).any()]
    boot = []
    for a, b in PAIRS:
        for part in parts:
            for k in (1, 3, 5):
                d = experiment.bootstrap_diff(frame, preds[b], preds[a], k, part=part, repeats=args.repeats)
                sig = '+' if d['ci_low'] > 0 else '-' if d['ci_high'] < 0 else '0'
                boot.append(dict(method=a, versus=b, partition=part, horizon=k, diff=round(d['diff'], 4),
                                 ci_low=round(d['ci_low'], 4), ci_high=round(d['ci_high'], 4), sign=sig))
    boot = pd.DataFrame(boot)
    out = OUT / args.cohort
    out.mkdir(parents=True, exist_ok=True)
    ap.to_csv(out / 'ap.csv', index=False)
    boot.to_csv(out / 'bootstrap.csv', index=False)
    (out / 'selection.json').write_text(json.dumps(dict(
        seeds=seeds, rule='mean validation AP at k=3', ranking=rank[['method', 'ap_mean']].to_dict('records')), indent=1))
    pd.set_option('display.width', 220)
    table = ap.pivot_table(index='method', columns=['partition', 'horizon'], values='ap_mean').loc[rank.method]
    print(f'{args.cohort}: mean AP over seeds {seeds}, ranked by validation k=3 (selection rule)')
    print(table.round(3).to_string())
    print('\nGroup bootstrap (method minus versus; + better, - worse, 0 no clear difference):')
    print(boot.pivot_table(index=['method', 'versus'], columns=['partition', 'horizon'], values='sign',
                           aggfunc='first').to_string())


if __name__ == '__main__':
    main()
