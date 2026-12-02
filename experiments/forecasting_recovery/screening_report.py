"""Screening report (live validation, development data): per-horizon tables, seed variability and the protocol shortlist.

    python experiments/forecasting_recovery/screening_report.py --sg <sg> --seeds 7 8 9

Reads ``results/dev_screening/ALL_summary.csv`` / ``ALL_operating.csv`` (written by ``run_eval.py screen``) and each
seed's ``predictions.parquet``; writes ``results/dev_screening/SCREENING.md``, ``seed_variability.csv`` and
``shortlist.json``. Nothing is fitted; the sealed test is not read.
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
from experiments.forecasting_recovery import evaluate as EV  # noqa: E402
from experiments.forecasting_recovery import train as T  # noqa: E402

OUT = ROOT / 'docs/validation/forecasting-recovery/results/dev_screening'
BASELINES = ('A', 'B', 'rule', 'XGB')
NAMES = {'A': 'A frozen graph-only', 'B': 'B frozen B1 (current default)', 'C': 'C scripted + B1',
         'D': 'D scripted + B1r', 'E': 'E live, graph only', 'F': 'F live + B1r', 'F0': 'F0 live + B1 (control)',
         'G': 'G scripted+live, graph only', 'H': 'H scripted+live + B1r', 'Hm': 'Hm H matched size',
         'rule': 'registry rule', 'XGB': 'XGBoost static + B1r'}


def seed_table(sg: Path, arms, seeds) -> pd.DataFrame:
    labels = pd.concat([T.label_rows(sg, c) for c in ('flv',) + T.LIVE_NEW], ignore_index=True)
    val = labels[labels.role == 'live_val']
    rows = []
    for arm in arms:
        for seed in seeds:
            d = sg / 'fr/models' / arm / f'seed{seed}'
            s = json.loads((d / 'summary.json').read_text())
            p = pd.read_parquet(d / 'predictions.parquet')
            row = dict(arm=arm, seed=seed, best_epoch=s['best_epoch'], train_runs=s['census']['train']['runs'],
                       fit_seconds=round(s['fit_seconds'], 1))
            for k in EV.HORIZONS:
                h = EV.horizon_rows(val, k).merge(p[EV.KEYS + [f'p_{k}']], on=EV.KEYS)
                row[f'ap_{k}'] = EV._ap(h.y.to_numpy(), h[f'p_{k}'].to_numpy(), h.w.to_numpy())
            rows.append(row)
    return pd.DataFrame(rows)


def fmt(x, d=3):
    return '—' if x != x else f'{x:.{d}f}'


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sg', type=Path, required=True)
    ap.add_argument('--seeds', nargs='+', type=int, default=[7, 8, 9])
    args = ap.parse_args()
    sg = args.sg.resolve()
    summ = pd.read_csv(OUT / 'ALL_summary.csv')
    op = pd.read_csv(OUT / 'ALL_operating.csv')
    arms = [a for a in summ.arm.unique() if a not in BASELINES]
    seeds = seed_table(sg, arms, args.seeds)
    seeds.to_csv(OUT / 'seed_variability.csv', index=False)
    order = [a for a in ('B', 'A', 'rule', 'XGB', 'C', 'D', 'E', 'F0', 'F', 'G', 'H', 'Hm') if a in set(summ.arm)]

    lines = ['# Development screening (live validation partition)', '',
             'Development result, not a generalisation estimate: the live validation partition (lineage d of the new '
             'live cohorts + the historical validation families) selects the epoch of arms E–Hm and every arm\'s '
             'thresholds, so these numbers are optimistic for all arms alike. The sealed test is not captured yet. '
             'Arms trained with 3 seeds (ensemble = seed-mean probability); frozen bundles A and B are the 1 Dec '
             'artefacts unchanged, with operating points re-derived on the same partition (same protocol for all).',
             '', 'Forecast rows: eligible rows with a known label (interval / unknown onsets censored), run-equal '
             'weights (each run sums to 1; "AP rows" = unweighted row-level AP, the metric the trainer uses to pick '
             'the epoch). At k = 5 the coverage requirement censors most rows of benign runs, so the weighted '
             'prevalence is high and AP must be read against it. AP 95 % CI: bootstrap over whole families. Precision / recall / FPR at the F1-optimal threshold '
             'and at the 5 % and 1 % FPR operating points. "Anticipated" = exact-onset compromises with an alert in '
             '[C − k, C); post-compromise alerts are never counted. The F1 threshold is the bundle\'s own (mean of '
             'the members\' validation F1 thresholds); for A and B that is the threshold deployed on 1 Dec, so their '
             'F1 column is the shipped behaviour. The FPR thresholds are re-derived on this partition for every arm. '
             'XGBoost: not run (xgboost is not installed in the experiment environment).', '']
    for k in EV.HORIZONS:
        s = summ[summ.k == k].set_index('arm')
        o = op[op.k == k].set_index(['arm', 'op'])
        lines += [f'## k = {k}  (positives {int(s.positives.iloc[0])}, prevalence {s.prevalence.iloc[0]:.3f}, '
                  f'{int(s.runs.iloc[0])} runs)', '',
                  '| arm | AP [95 % CI] | AP rows | AUROC | F1-thr P / R / FPR | 5 % FPR: P / R / FPR | '
                  '1 % FPR: P / R / FPR | anticipated @5 % FPR |', '|---|---|---|---|---|---|---|---|']
        for a in order:
            r = s.loc[a]
            cell = lambda name: ' / '.join(fmt(o.loc[(a, name)][m], 2) for m in ('precision', 'recall', 'fpr'))
            q = o.loc[(a, 'fpr5')]
            lines.append(f'| {NAMES.get(a, a)} | {fmt(r.ap)} [{fmt(r.ap_lo)}, {fmt(r.ap_hi)}] | {fmt(r.ap_unweighted)} | '
                         f'{fmt(r.auroc)} | '
                         f'{cell("f1")} | {cell("fpr5")} | {cell("fpr1")} | '
                         f'{int(q.anticipated)}/{int(q.exact_compromises)} ({fmt(q.anticipated_pct, 0)} %) |')
        lines.append('')
    g = seeds.groupby('arm')
    lines += ['## Seed variability (single seeds, live validation AP)', '',
              '| arm | train runs | AP k=1 mean ± sd | AP k=3 mean ± sd | AP k=3 range | AP k=5 mean ± sd | best epochs |',
              '|---|---|---|---|---|---|---|']
    for a in [x for x in order if x in g.groups]:
        d = g.get_group(a)
        ms = lambda c: f'{d[c].mean():.3f} ± {d[c].std(ddof=1):.3f}'
        lines.append(f'| {a} | {int(d.train_runs.iloc[0])} | {ms("ap_1")} | {ms("ap_3")} | '
                     f'{d.ap_3.min():.3f}–{d.ap_3.max():.3f} | {ms("ap_5")} | {", ".join(map(str, d.best_epoch))} |')
    s3 = summ[summ.k == 3].set_index('arm').ap
    others = [a for a in arms if a not in ('F', 'H')]
    best_other = max(others, key=lambda a: s3[a]) if others else None
    shortlist = [a for a in ('F', 'H') if a in arms] + ([best_other] if best_other else [])
    base = s3.get('B', float('nan'))
    lines += ['', '## Shortlist (PROTOCOL.md section 3, rule 2)', '',
              f'Screening metric = ensemble live-validation AP at k = 3. Main hypotheses F and H, plus the best other '
              f'trained arm: **{best_other}** ({fmt(s3[best_other])}). Shortlist: {", ".join(shortlist)} — retrained '
              f'with seeds 7–16 before the recommended system is chosen (rule 3).', '',
              f'Against the current default B (AP k=3 {fmt(base)}): ' +
              ', '.join(f'{a} {s3[a] - base:+.3f}' for a in order if a != 'B') + '.', '',
              'No change is promoted from this screening: the production default remains B until the sealed test.']
    (OUT / 'SCREENING.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (OUT / 'shortlist.json').write_text(json.dumps(dict(shortlist=shortlist, best_other=best_other,
                                                        screening_ap_k3={a: float(s3[a]) for a in order}), indent=1) + '\n',
                                        encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
