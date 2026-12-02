"""Figures of the recovery report (PNG + SVG, each with its raw numbers as CSV next to it).

    python experiments/forecasting_recovery/figures.py --sg <sg> --set test --arms A B F H ...
    python experiments/forecasting_recovery/figures.py --sg <sg> --training --arms C D E F F0 G H Hm
    python experiments/forecasting_recovery/figures.py --pipeline

``--set`` reads ``<sg>/fr/scores/<set>/<arm>.parquet`` and the labels of that set (``test`` = the sealed cohorts,
``dev_screening`` = the live validation partition) and draws PR curves, recall-vs-FPR curves, anticipation at the
F1 and 5 % FPR operating points, per-mechanism anticipation and example timelines. ``--training`` draws validation
AP per epoch for every member and the seed spread. ``--pipeline`` draws the end-to-end pipeline diagram.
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
OUT = ROOT / 'docs/validation/forecasting-recovery/figures'
RESULTS = ROOT / 'docs/validation/forecasting-recovery/results'
KEYS = ['run_id', 'decision_step', 'resource_id']
H = (1, 3, 5)
PALETTE = ['#4C72B0', '#DD8452', '#55A868', '#C44E52', '#8172B3', '#937860', '#DA8BC3', '#8C8C8C', '#CCB974',
           '#64B5CD', '#2F4B7C', '#A05195']


def plt():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as p
    p.rcParams.update({'font.size': 9, 'axes.spines.top': False, 'axes.spines.right': False, 'svg.fonttype': 'none'})
    return p


def save(fig, name, raw: pd.DataFrame | None = None):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f'{name}.png', dpi=200, bbox_inches='tight')
    fig.savefig(OUT / f'{name}.svg', bbox_inches='tight')
    if raw is not None:
        raw.to_csv(OUT / f'{name}.csv', index=False)


SCORES: list[str] = []   # score directories under <sg>/fr/scores, searched in order (default: the set's own)
TABLES: Path | None = None  # results directory with combined <name>.csv tables (an ``arm`` column)


def score(sg: Path, which: str, arm: str) -> pd.DataFrame:
    for d in SCORES or [which]:
        f = sg / 'fr/scores' / d / f'{arm}.parquet'
        if f.exists():
            return pd.read_parquet(f)
    raise FileNotFoundError(f'no scores for {arm} in {SCORES or [which]}')


def table(which: str, name: str, arms) -> pd.DataFrame:
    if TABLES is not None and (TABLES / f'{name}.csv').exists():
        d = pd.read_csv(TABLES / f'{name}.csv')
        return d[d.arm.isin(arms)] if 'arm' in d else d[d.system.isin(arms)].rename(columns={'system': 'arm'})
    return pd.concat([pd.read_csv(RESULTS / which / f'{a}_{name}.csv') for a in arms
                      if (RESULTS / which / f'{a}_{name}.csv').exists()])


def labels_for(sg: Path, which: str) -> pd.DataFrame:
    from experiments.forecasting_recovery import train as T
    if which.startswith('test'):
        d = T.assemble(sg, ('test', 'testx'))['frame']
    else:
        d = T.assemble(sg, ('flv',) + T.LIVE_NEW + T.SCRIPTED)['frame']
        d = d[d.role == 'live_val']
    return d.reset_index(drop=True)


def curves(sg, which, arms):
    from sklearn.metrics import precision_recall_curve, roc_curve
    from experiments.forecasting_recovery.evaluate import horizon_rows
    p = plt()
    labels = labels_for(sg, which)
    pr_raw, roc_raw = [], []
    fig, axes = p.subplots(2, 3, figsize=(11, 6.5))
    for j, k in enumerate(H):
        rows = horizon_rows(labels, k)
        for i, arm in enumerate(arms):
            s = score(sg, which, arm)
            r = rows[KEYS + ['y', 'w']].merge(s[KEYS + [f'p_{k}']], on=KEYS)
            if r.y.nunique() < 2:
                continue
            pr, rc, _ = precision_recall_curve(r.y, r[f'p_{k}'], sample_weight=r.w)
            fp, tp, _ = roc_curve(r.y, r[f'p_{k}'], sample_weight=r.w)
            axes[0, j].plot(rc, pr, color=PALETTE[i % 12], lw=1.2, label=arm)
            axes[1, j].plot(np.maximum(fp, 1e-4), tp, color=PALETTE[i % 12], lw=1.2, label=arm)
            pr_raw.append(pd.DataFrame(dict(arm=arm, k=k, recall=rc, precision=pr)))
            roc_raw.append(pd.DataFrame(dict(arm=arm, k=k, fpr=fp, recall=tp)))
        prev = float(np.average(rows.y, weights=rows.w))
        axes[0, j].axhline(prev, color='grey', ls=':', lw=0.8)
        axes[0, j].set(title=f'k = {k} (prevalence {prev:.3f})', xlabel='recall', ylabel='precision', ylim=(0, 1.02))
        axes[1, j].set(xscale='log', xlim=(1e-3, 1), xlabel='false-positive rate (log)', ylabel='recall', ylim=(0, 1.02))
        for q in (0.01, 0.05, 0.10):
            axes[1, j].axvline(q, color='grey', ls=':', lw=0.6)
    axes[0, 0].legend(fontsize=7, frameon=False)
    fig.suptitle(f'{which}: precision-recall (top) and recall vs FPR (bottom), run-weighted rows')
    fig.tight_layout()
    save(fig, f'{which}_pr_curves', pd.concat(pr_raw) if pr_raw else None)
    pd.concat(roc_raw).to_csv(OUT / f'{which}_recall_vs_fpr.csv', index=False) if roc_raw else None
    p.close(fig)


def anticipation_bars(which, arms):
    p = plt()
    op = table(which, 'operating', arms)
    fig, axes = p.subplots(1, 3, figsize=(11, 3.4), sharey=True)
    for j, k in enumerate(H):
        d = op[(op.k == k) & op.op.isin(['f1', 'fpr5'])]
        x = np.arange(len(arms))
        for o, (name, off) in enumerate((('f1', -0.2), ('fpr5', 0.2))):
            v = d[d.op == name].set_index('arm').reindex(arms)
            axes[j].bar(x + off, v.anticipated_pct, 0.38, color=PALETTE[o], label=f'{name} threshold',
                        yerr=[v.anticipated_pct - v.anticipated_lo, v.anticipated_hi - v.anticipated_pct], capsize=2,
                        error_kw=dict(lw=0.7))
            for xi, (n, t) in enumerate(zip(v.anticipated, v.exact_compromises)):
                axes[j].text(xi + off, 1, f'{int(n)}/{int(t)}', ha='center', va='bottom', fontsize=5.5, rotation=90)
        axes[j].set(xticks=x, xticklabels=arms, title=f'k = {k}', ylim=(0, 105))
    axes[0].set_ylabel('% exact-onset compromises anticipated')
    axes[0].legend(fontsize=7, frameon=False)
    fig.suptitle(f'{which}: anticipated compromises (alert at C-k <= t < C), family-bootstrap 95 % CI')
    fig.tight_layout()
    save(fig, f'{which}_anticipation', op[op.op.isin(['f1', 'fpr5'])])
    p.close(fig)


def mechanism_heat(which, arms, k=3):
    p = plt()
    rows = []
    allant = table(which, 'anticipation', arms)
    for a in arms:
        d = allant[(allant.arm == a) & (allant.k == k) & (allant.op == 'f1')]
        if len(d):
            rows.append(d.groupby('mechanism').anticipated.agg(['sum', 'size']).assign(arm=a).reset_index())
    t = pd.concat(rows)
    piv = (100 * t['sum'] / t['size']).groupby([t.mechanism, t.arm]).first().unstack().reindex(columns=arms)
    fig, ax = p.subplots(figsize=(1.0 + 0.6 * len(arms), 0.5 + 0.35 * len(piv)))
    im = ax.imshow(piv.to_numpy(float), cmap='Blues', vmin=0, vmax=100, aspect='auto')
    n = t.groupby('mechanism')['size'].first()
    ax.set(xticks=range(len(arms)), xticklabels=arms, yticks=range(len(piv)),
           yticklabels=[f'{m} (n={int(n[m])})' for m in piv.index])
    for i in range(piv.shape[0]):
        for j in range(piv.shape[1]):
            v = piv.iloc[i, j]
            ax.text(j, i, '' if v != v else f'{v:.0f}', ha='center', va='center', fontsize=7,
                    color='white' if v == v and v > 60 else 'black')
    fig.colorbar(im, ax=ax, label='% anticipated')
    ax.set_title(f'{which}: anticipated at k = {k}, F1 threshold, by mechanism')
    save(fig, f'{which}_mechanism_k{k}', t)
    p.close(fig)


def timelines(sg, which, arms, n=6, k=3):
    p = plt()
    labels = labels_for(sg, which)
    comp = labels[(labels.status == 'verified_compromise') & (labels.onset_status == 'certified')] \
        .groupby(['run_id', 'resource_id']).first().reset_index()
    if not len(comp):
        return
    pick = comp.groupby('mechanism').head(1).head(n)
    ops = {}
    allop = table(which, 'operating', arms)
    for a in arms:
        o = allop[allop.arm == a]
        ops[a] = float(o[(o.k == k) & (o.op == 'f1')].threshold.iloc[0])
    fig, axes = p.subplots(len(pick), 1, figsize=(8, 1.4 * len(pick)), sharex=False)
    raw = []
    for ax, r in zip(np.atleast_1d(axes), pick.itertuples()):
        for i, a in enumerate(arms):
            s = score(sg, which, a)
            s = s[(s.run_id == r.run_id) & (s.resource_id == r.resource_id)].sort_values('decision_step')
            ax.plot(s.decision_step, s[f'p_{k}'], color=PALETTE[i % 12], lw=1.1, marker='.', ms=3, label=a)
            ax.axhline(ops[a], color=PALETTE[i % 12], ls=':', lw=0.6)
            raw.append(s.assign(arm=a, mechanism=r.mechanism))
        ax.axvline(r.first_compromise_step, color='black', lw=1)
        ax.axvspan(r.first_compromise_step - k, r.first_compromise_step, color='#f2d7d5', alpha=0.6)
        ax.set(ylim=(0, 1), ylabel=f'p_{k}')
        ax.set_title(f'{r.mechanism} / {r.resource_id} (onset C = {int(r.first_compromise_step)})', fontsize=8)
    np.atleast_1d(axes)[0].legend(fontsize=6, frameon=False, ncol=len(arms))
    np.atleast_1d(axes)[-1].set_xlabel('decision step')
    fig.tight_layout()
    save(fig, f'{which}_timelines_k{k}', pd.concat(raw))
    p.close(fig)


def training(sg, arms):
    p = plt()
    rows = []
    for a in arms:
        for d in sorted((sg / 'fr/models' / a).glob('seed*'), key=lambda x: int(x.name[4:])):
            s = json.loads((d / 'summary.json').read_text())
            for h in s['history']:
                rows.append(dict(arm=a, seed=s['seed'], epoch=h['epoch'], val_ap_k3=h['val_ap_k3'],
                                 best_epoch=s['best_epoch']))
    t = pd.DataFrame(rows)
    fig, axes = p.subplots(1, 2, figsize=(11, 3.6))
    for i, a in enumerate(arms):
        for _, g in t[t.arm == a].groupby('seed'):
            axes[0].plot(g.epoch, g.val_ap_k3, color=PALETTE[i % 12], lw=0.6, alpha=0.6)
        axes[0].plot([], [], color=PALETTE[i % 12], label=a)
    axes[0].set(xlabel='epoch', ylabel='epoch-selection AP (k = 3)', title='training curves (every member)')
    axes[0].legend(fontsize=7, frameon=False)
    best = t.groupby(['arm', 'seed']).val_ap_k3.max().reset_index()
    for i, a in enumerate(arms):
        v = best[best.arm == a].val_ap_k3
        axes[1].scatter(np.full(len(v), i) + np.random.default_rng(i).uniform(-.12, .12, len(v)), v,
                        color=PALETTE[i % 12], s=14)
        axes[1].plot([i - .25, i + .25], [v.mean()] * 2, color='black', lw=1)
    axes[1].set(xticks=range(len(arms)), xticklabels=arms, ylabel='best epoch-selection AP (k = 3)',
                title='seed variability')
    fig.tight_layout()
    save(fig, 'training_curves', t)
    p.close(fig)


def concerns(which, arms):
    """Concern figures from the combined analysis tables: B (censoring), D (execution-level false alarms), E (epoch
    selection metric)."""
    p = plt()
    t = TABLES
    if (t / 'censoring_totals.csv').exists():
        c = pd.read_csv(t / 'censoring_totals.csv')
        fig, axes = p.subplots(1, 2, figsize=(8, 3))
        axes[0].bar(c.k.astype(str), c.labelled_rows, color=PALETTE[0], label='labelled rows')
        axes[0].bar(c.k.astype(str), c.eligible_rows - c.labelled_rows, bottom=c.labelled_rows, color=PALETTE[7],
                    label='censored (beyond verified coverage / unknown onset)')
        axes[0].set(xlabel='k', ylabel='eligible live-val rows', title='rows usable per horizon')
        axes[0].legend(fontsize=6, frameon=False)
        axes[1].plot(c.k, c.prevalence_weighted_labelled, marker='o', color=PALETTE[3], label='prevalence (run-weighted)')
        axes[1].plot(c.k, c.benign_share_of_labelled_runs, marker='s', color=PALETTE[2], label='benign share of labelled runs')
        axes[1].plot(c.k, c.benign_share_of_all_runs, ls=':', color=PALETTE[2], label='benign share of all runs')
        axes[1].set(xlabel='k', xticks=list(H), ylim=(0, 1), title='censoring shifts the k = 5 population')
        axes[1].legend(fontsize=6, frameon=False)
        fig.tight_layout()
        save(fig, f'{which}_censoring', c)
        p.close(fig)
    if (t / 'false_alarms.csv').exists():
        f = pd.read_csv(t / 'false_alarms.csv')
        f = f[f.system.isin(arms)]
        fig, axes = p.subplots(2, 3, figsize=(11, 5), sharey='row')
        for j, k in enumerate(H):
            for o, (op, off) in enumerate((('f1', -0.2), ('fpr5', 0.2))):
                d = f[(f.k == k) & (f.op == op)].set_index('system').reindex(arms)
                x = np.arange(len(arms))
                axes[0, j].bar(x + off, d.benign_runs_alerted_any_row_pct, 0.38, color=PALETTE[o], label=op)
                axes[1, j].bar(x + off, d.alerts_per_benign_run_any, 0.38, color=PALETTE[o], label=op)
            for r in (0, 1):
                axes[r, j].set(xticks=np.arange(len(arms)), xticklabels=arms)
            axes[0, j].set_title(f'k = {k}')
        axes[0, 0].set_ylabel('% benign runs with >= 1 alert')
        axes[1, 0].set_ylabel('alerts per benign run')
        axes[0, 0].legend(fontsize=7, frameon=False)
        fig.suptitle(f'{which}: execution-level false alarms on benign runs')
        fig.tight_layout()
        save(fig, f'{which}_false_alarms', f)
        p.close(fig)
    if (t / 'metric_selection.csv').exists():
        m = pd.read_csv(t / 'metric_selection.csv')
        fig, axes = p.subplots(1, 2, figsize=(9, 3.2))
        for i, (a, g) in enumerate(m.groupby('arm')):
            for r in g.itertuples():
                axes[0].plot([0, 1], [r.weighted_ap_at_protocol_epoch, r.weighted_ap_at_weighted_epoch],
                             color=PALETTE[i], lw=0.7, alpha=0.7)
            axes[0].plot([], [], color=PALETTE[i], label=a)
            axes[1].scatter(g.protocol_epoch, g.weighted_epoch, color=PALETTE[i], s=16, label=a)
        axes[0].set(xticks=[0, 1], xticklabels=['epoch by row AP\n(protocol)','epoch by run-weighted AP'],
                    ylabel='run-weighted live-val AP (k = 3)', title='per seed: selection metric')
        axes[0].legend(fontsize=7, frameon=False)
        axes[1].plot([0, 26], [0, 26], color='grey', ls=':', lw=0.7)
        axes[1].set(xlabel='protocol epoch', ylabel='weighted-metric epoch', title='chosen epochs (30 seeds)')
        fig.tight_layout()
        save(fig, f'{which}_metric_selection', m)
        p.close(fig)


def pipeline():
    p = plt()
    steps = ['Qwen3-8B agents\n(team runtime)', 'event logging\n+ checkpoints', 'normalisation', 'temporal\nprovenance graph',
             'prefix snapshot\nat step t', 'static features\n(117 B-full)', 'B1 / B1r\nbinding (registry)',
             'E6-L4-static\nR-GCN ensemble', 'p(compromise in\nt+1..t+k), alerts']
    side = ['trusted registry\n(resource ids,\nallowed readers)', 'independent verifier\n(labels, k = 1/3/5)']
    fig, ax = p.subplots(figsize=(12, 3.2))
    ax.axis('off')
    w, gap = 1.25, 0.18
    for i, s in enumerate(steps):
        x = i * (w + gap)
        ax.add_patch(p.Rectangle((x, 1.0), w, 0.9, fc='#e8eef7', ec='#4C72B0'))
        ax.text(x + w / 2, 1.45, s, ha='center', va='center', fontsize=7)
        if i:
            ax.annotate('', (x, 1.45), (x - gap, 1.45), arrowprops=dict(arrowstyle='->', lw=0.8))
    ax.add_patch(p.Rectangle((6 * (w + gap), 2.25), w, 0.7, fc='#eaf4ea', ec='#55A868'))
    ax.text(6 * (w + gap) + w / 2, 2.6, side[0], ha='center', va='center', fontsize=6)
    ax.annotate('', (6 * (w + gap) + w / 2, 1.9), (6 * (w + gap) + w / 2, 2.25), arrowprops=dict(arrowstyle='->', lw=0.8))
    ax.add_patch(p.Rectangle((2 * (w + gap), 0.0), 2.4 * w, 0.65, fc='#f7ecec', ec='#C44E52'))
    ax.text(2 * (w + gap) + 1.2 * w, 0.33, side[1] + '\n(training / evaluation only; never a feature)', ha='center',
            va='center', fontsize=6)
    ax.annotate('', (2 * (w + gap) + w, 0.65), (1 * (w + gap) + w / 2, 1.0), arrowprops=dict(arrowstyle='->', lw=0.8))
    ax.set(xlim=(-0.1, len(steps) * (w + gap)), ylim=(-0.1, 3.05))
    save(fig, 'pipeline')
    p.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sg', type=Path)
    ap.add_argument('--set')
    ap.add_argument('--arms', nargs='+', default=[])
    ap.add_argument('--training', action='store_true')
    ap.add_argument('--pipeline', action='store_true')
    ap.add_argument('--scores', nargs='+', default=[], help='score directories under <sg>/fr/scores, in search order')
    ap.add_argument('--tables', help='results directory with combined analysis tables (operating.csv, ...)')
    ap.add_argument('--timeline-arms', nargs='+')
    args = ap.parse_args()
    global TABLES
    SCORES[:] = args.scores
    TABLES = (ROOT / args.tables) if args.tables else None
    sg = args.sg.resolve() if args.sg else None
    if args.pipeline:
        pipeline()
    if args.training:
        training(sg, args.arms)
    if args.set:
        curves(sg, args.set, args.arms)
        anticipation_bars(args.set, args.arms)
        mechanism_heat(args.set, args.arms)
        timelines(sg, args.set, args.timeline_arms or [a for a in args.arms if a in ('B', 'F', 'H', 'D')] or args.arms[:3])
        if TABLES is not None:
            concerns(args.set, args.arms)


if __name__ == '__main__':
    main()
