"""Presentation figures from measured results only (docs/evidence/forecasting-integration/figures/).

    python -m forecasting.figures
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from common.config.settings import ROOT
from forecasting.experiment import HORIZONS, KEYS, horizon_frame, load

EVIDENCE = ROOT / 'docs/evidence/forecasting-integration'
SAMPLES = ROOT / '.runtime/forecasting/samples'
# Reference palette (dataviz skill, light mode): categorical slots in fixed order; one sequential hue.
SERIES = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4']
SEQ = ['#9ec5f4', '#4f93e3', '#1a4f99']  # blue ramp, light -> dark, for K = 1, 3, 5
INK, MUTED, GRID, SURFACE, VERIFY = '#0b0b0b', '#52514e', '#e4e3df', '#fcfcfb', '#008300'

plt.rcParams.update({'font.family': 'sans-serif', 'font.size': 10, 'axes.edgecolor': GRID, 'axes.labelcolor': MUTED,
                     'xtick.color': MUTED, 'ytick.color': MUTED, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': 0.8, 'figure.facecolor': SURFACE,
                     'axes.facecolor': SURFACE, 'savefig.facecolor': SURFACE, 'legend.frameon': False})

MODELS = [('prevalence', 'prevalence', 'Prevalence'), ('A', 'LR', 'A · LR'), ('A', 'XGBoost', 'A · XGBoost'),
          ('A-seq', 'GRU', 'A · GRU'), ('B-struct', 'XGBoost', 'B-struct · XGB'), ('B-temp', 'XGBoost', 'B-temp · XGB'),
          ('B-full', 'LR', 'B-full · LR'), ('B-full', 'XGBoost', 'B-full · XGB'), ('C', 'R-GCN', 'C · R-GCN')]


def _metrics():
    m = pd.read_csv(EVIDENCE / 'metrics.csv')
    if (EVIDENCE / 'metrics_rgcn.csv').exists():
        m = pd.concat([m, pd.read_csv(EVIDENCE / 'metrics_rgcn.csv')])
    return m


def model_comparison(out):
    m = _metrics()
    t = m[(m.partition == 'test') & (m.scores == 'projected')]
    rows = [(label, [t[(t.method == a) & (t.model == b) & (t.horizon == k)].ap.squeeze() for k in HORIZONS])
            for a, b, label in MODELS if ((t.method == a) & (t.model == b)).any()]
    fig, ax = plt.subplots(figsize=(10, 4.2))
    x = np.arange(len(rows))
    for i, k in enumerate(HORIZONS):
        vals = [r[1][i] for r in rows]
        ax.bar(x + (i - 1) * 0.26, vals, 0.24, color=SEQ[i], label=f'K = {k}', edgecolor=SURFACE, linewidth=2)
    ax.set_xticks(x, [r[0] for r in rows], rotation=20, ha='right')
    ax.set_ylabel('Average precision (test, run-weighted)')
    ax.set_title('Model comparison on held-out test groups', loc='left', color=INK, fontsize=12)
    ax.legend(ncol=3, loc='upper left')
    ax.grid(axis='x', visible=False)
    fig.tight_layout()
    fig.savefig(out / 'model_comparison.png', dpi=200)
    plt.close(fig)


def ablation(out):
    b = pd.read_csv(EVIDENCE / 'bootstrap_ap_diff.csv')
    b = b[b.model == 'XGBoost']
    order = ['B-struct - A', 'A+lin - A', 'B-full - B-temp', 'B-full - B-full-no-memory', 'B-full - A']
    labels = {'B-struct - A': '+ graph structure', 'A+lin - A': '+ lineage only', 'B-full - B-temp': '+ lineage on graph',
              'B-full - B-full-no-memory': '+ memory features', 'B-full - A': 'all graph features'}
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True, gridspec_kw={'width_ratios': [3, 1.2]})
    for i, k in enumerate(HORIZONS):
        block = b[(b.evaluation == 'test') & (b.horizon == k)].set_index('comparison').loc[order]
        y = np.arange(len(order)) + (i - 1) * 0.22
        axes[0].errorbar(block['diff'], y, xerr=[block['diff'] - block.ci_low, block.ci_high - block['diff']],
                         fmt='o', color=SEQ[i], ms=6, capsize=0, lw=2, label=f'K = {k}')
        h = b[(b.evaluation == 'held-out family') & (b.horizon == k)]
        axes[1].errorbar(h['diff'], [len(order) - 1 + (i - 1) * 0.22], xerr=[h['diff'] - h.ci_low, h.ci_high - h['diff']],
                         fmt='o', color=SEQ[i], ms=6, lw=2)
    for ax in axes:
        ax.axvline(0, color=MUTED, lw=1)
        ax.grid(axis='y', visible=False)
    axes[0].set_yticks(range(len(order)), [labels[o] for o in order])
    axes[0].set_xlabel('ΔAP vs. reference, 95% group bootstrap (test)')
    axes[1].set_xlabel('ΔAP, held-out family')
    axes[0].set_title('What each feature block adds (XGBoost)', loc='left', color=INK, fontsize=12)
    axes[0].legend(loc='lower right')
    fig.tight_layout()
    fig.savefig(out / 'ablation.png', dpi=200)
    plt.close(fig)


def collisions(out):
    c = pd.read_csv(EVIDENCE / 'collisions.csv')
    c = c[c.horizon == 3]
    fig, ax = plt.subplots(figsize=(7, 3.4))
    y = np.arange(len(c))
    ax.barh(y, c.structurally_identical, color='#b9b8b2', label='identical prefixes (irreducible)', edgecolor=SURFACE, linewidth=2)
    ax.barh(y, c.structurally_different, left=c.structurally_identical, color=SERIES[0],
            label='different prefixes (lost by features)', edgecolor=SURFACE, linewidth=2)
    for i, row in enumerate(c.itertuples()):
        ax.text(row.conflicting_pairs + 40, i, f'{row.structurally_different:,} lost / {row.dimension} features', va='center', color=INK, fontsize=9)
    ax.set_yticks(y, c.representation)
    ax.invert_yaxis()
    ax.set_xlabel('Conflicting K=3 label pairs with identical feature vectors')
    ax.set_xlim(0, c.conflicting_pairs.max() * 1.45)
    ax.set_title('Feature collisions', loc='left', color=INK, fontsize=12)
    ax.legend(loc='lower right', fontsize=8)
    ax.grid(axis='y', visible=False)
    fig.tight_layout()
    fig.savefig(out / 'collisions.png', dpi=200)
    plt.close(fig)


def reliability(out, frame):
    fig, ax = plt.subplots(figsize=(4.6, 4.2))
    ax.plot([0, 0.5], [0, 0.5], color=MUTED, lw=1, ls='--')
    for color, name, label in ((SERIES[0], 'A_XGBoost', 'A · XGBoost'), (SERIES[2], 'B-full_XGBoost', 'B-full · XGBoost')):
        p = pd.read_parquet(SAMPLES / 'predictions' / f'{name}.parquet')
        rows = horizon_frame(frame, 3)
        d = rows[rows.partition == 'test'][KEYS + ['y', 'w']].merge(p[KEYS + ['p_3']], on=KEYS)
        bins = pd.qcut(d.p_3.rank(method='first'), 10, labels=False)
        g = d.groupby(bins).apply(lambda b: pd.Series({'p': np.average(b.p_3, weights=b.w), 'y': np.average(b.y, weights=b.w)}),
                                  include_groups=False)
        ax.plot(g.p, g.y, 'o-', color=color, lw=2, ms=6, label=label)
    ax.set_xlabel('Predicted P3 (decile mean)')
    ax.set_ylabel('Observed compromise rate')
    ax.set_title('Calibration, K=3 test', loc='left', color=INK, fontsize=12)
    ax.legend(loc='upper left')
    fig.tight_layout()
    fig.savefig(out / 'reliability_k3.png', dpi=200)
    plt.close(fig)


def early_warning(out):
    e = pd.read_csv(EVIDENCE / 'early_warning.csv')
    e = e[(e.horizon == 5) & (e.model == 'XGBoost') & e.method.isin(['A', 'B-full'])]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharey=True)
    for ax, evaluation in zip(axes, ('in-distribution', 'held-out family')):
        for color, method in ((SERIES[0], 'A'), (SERIES[2], 'B-full')):
            d = e[(e.evaluation == evaluation) & (e.method == method)].sort_values('budget')
            ax.plot(d.clean_runs_alarmed_share, d.catch_rate, 'o-', color=color, lw=2, ms=7, label=f'{method} · XGBoost')
            for row in d.itertuples():
                ax.annotate(f'{int(row.budget * 100)}%', (row.clean_runs_alarmed_share, row.catch_rate), textcoords='offset points',
                            xytext=(5, -10), fontsize=8, color=MUTED)
        n = int(d.with_opportunity.iloc[0])
        ax.set_title(f'{evaluation} ({n} compromises)', loc='left', color=INK, fontsize=11)
        ax.set_xlabel('Clean test runs that ever alarm')
        ax.set_xlim(0, 1)
    axes[0].set_ylabel('Compromises warned 1–5 actions ahead')
    axes[0].legend(loc='lower right')
    fig.tight_layout()
    fig.savefig(out / 'early_warning.png', dpi=200)
    plt.close(fig)


def trajectories(out, frame, picks, threshold):
    p = pd.read_parquet(SAMPLES / 'predictions' / 'B-full_XGBoost.parquet')
    fig, axes = plt.subplots(len(picks), 1, figsize=(9, 2.1 * len(picks)), sharex=False)
    for ax, (title, run_id) in zip(np.atleast_1d(axes), picks):
        rid = 'file:finance/q3_budget.csv'
        d = p[(p.run_id == run_id) & (p.resource_id == rid)].sort_values('decision_step')
        lab = frame[(frame.run_id == run_id) & (frame.resource_id == rid)]
        steps = int(lab.decision_step.max())
        for i, k in enumerate(HORIZONS):
            ax.plot(d.decision_step, d[f'p_{k}'], color=SEQ[i], lw=2 if k == 5 else 1.6, label=f'P{k}')
        ax.axhline(threshold, color=MUTED, ls='--', lw=1)
        first = lab.first_compromise_step.dropna()
        if len(first):
            ax.axvline(first.iloc[0], color=VERIFY, lw=2)
            ax.text(first.iloc[0] + 0.2, 0.9, 'verified compromise', color=VERIFY, fontsize=8, va='top')
        alert = d[d.p_5 >= threshold]
        if len(alert):
            ax.plot(alert.decision_step.iloc[0], alert.p_5.iloc[0], 'o', ms=9, mfc='none', mec=SERIES[1], mew=2)
        ax.set_xlim(1, steps)
        ax.set_ylim(0, 1)
        ax.set_title(title, loc='left', color=INK, fontsize=10)
        ax.set_ylabel('risk')
    np.atleast_1d(axes)[0].legend(ncol=3, loc='upper left', fontsize=8)
    np.atleast_1d(axes)[-1].set_xlabel('completed actions (decision step)')
    fig.tight_layout()
    fig.savefig(out / 'trajectories.png', dpi=200)
    plt.close(fig)


def per_resource(frame):
    """Test metrics restricted to the resource that has positives (pooled metrics include easy negatives)."""
    out = []
    for name in ('A_XGBoost', 'B-full_XGBoost', 'A-seq_GRU', 'C_RGCN'):
        path = SAMPLES / 'predictions' / f'{name}.parquet'
        if not path.exists():
            continue
        p = pd.read_parquet(path)
        for k in HORIZONS:
            rows = horizon_frame(frame, k)
            d = rows[(rows.partition == 'test') & (rows.resource_id == 'file:finance/q3_budget.csv')][KEYS + ['y', 'w']]
            d = d.merge(p[KEYS + [f'p_{k}']], on=KEYS)
            out.append(dict(model=name, horizon=k, rows=len(d), positives=int(d.y.sum()),
                            prevalence=float(np.average(d.y, weights=d.w)),
                            ap=float(average_precision_score(d.y, d[f'p_{k}'], sample_weight=d.w)),
                            auroc=float(roc_auc_score(d.y, d[f'p_{k}'], sample_weight=d.w))))
    return pd.DataFrame(out)


def main():
    out = EVIDENCE / 'figures'
    out.mkdir(parents=True, exist_ok=True)
    frame = load(SAMPLES, transfer=False)
    model_comparison(out)
    ablation(out)
    collisions(out)
    reliability(out, frame)
    early_warning(out)
    per_resource(frame).to_csv(EVIDENCE / 'metrics_q3_resource.csv', index=False)
    picks = json.loads((EVIDENCE / 'trajectory_picks.json').read_text())
    from forecasting.predict import load_model
    trajectories(out, frame, [(p['title'], p['run_id']) for p in picks], load_model()['alert_threshold_p5_budget20'])
    print('figures ->', out)


if __name__ == '__main__':
    main()
