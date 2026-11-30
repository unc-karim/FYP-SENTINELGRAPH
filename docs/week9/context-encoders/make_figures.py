"""Figures of the Week 9 encoder study, from ``results/`` (written by experiments/context_encoders/report.py).

    python docs/week9/context-encoders/make_figures.py

1. ``fig_forest_vs_graph.png``  — AP difference to graph only with 95 % group-bootstrap intervals (dot-and-whisker),
   native test / native held-out family / scripted test, k = 1, 3, 5.
2. ``fig_encoder_input_grid.png`` — validation AP at k = 3 (screening seeds) as an encoder × input grid per cohort.
3. ``fig_seed_strips.png``     — every seed's test AP at k = 1 per arm (stability, not just the mean).
4. ``fig_cost_accuracy.png``   — encode time per unique input (log scale) against native held-out AP at k = 1.
5. ``fig_hardneg.png``         — sealed hard-negative cohort: AP at k = 1 (all runs) and attack-over-look-alike rate.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = Path(__file__).resolve().parent
RES = HERE / 'results'
FIG = HERE / 'figures'
ORDER = ['G', 'M', 'SH', 'SK', 'CM', 'CSJ', 'CSK', 'LSJ', 'LSK', 'PSK', 'G-B1', 'SH-B1']
LABEL = {'G': 'graph only', 'M': 'MiniLM · msg', 'SH': 'hashing · struct', 'SK': 'MiniLM · struct KV',
         'CM': 'UniXcoder · msg', 'CSJ': 'UniXcoder · JSON', 'CSK': 'UniXcoder · KV', 'LSJ': 'LogBERT · JSON',
         'LSK': 'LogBERT · KV', 'PSK': 'mpnet · KV', 'G-B1': 'graph + B1', 'SH-B1': 'hashing + B1'}
COLOR = {'G': '#7f7f7f', 'M': '#4c72b0', 'SH': '#dd8452', 'SK': '#64b5cd', 'CM': '#55a868', 'CSJ': '#2e7d32',
         'CSK': '#81c784', 'LSJ': '#8172b3', 'LSK': '#b39ddb', 'PSK': '#c44e52'}


def label(a):
    if a in LABEL:
        return LABEL[a]
    return LABEL.get(a[:-3], a[:-3]) + ' + B1' if a.endswith('-B1') else a


def color(a):
    return COLOR.get(a.replace('-B1', ''), '#333333')


def forest():
    b = pd.read_csv(RES / 'group_bootstrap.csv')
    b = b[b.versus == 'G']
    panels = [('native', 'test'), ('native', 'heldout_family'), ('scripted', 'test'), ('hn-train', 'test')]
    panels = [p for p in panels if len(b[(b.cohort == p[0]) & (b.partition == p[1])])]
    fig, axes = plt.subplots(1, len(panels), figsize=(4.2 * len(panels), 4.6), sharey=True)
    axes = np.atleast_1d(axes)
    arms = [a for a in ORDER if a in set(b.arm)]
    for ax, (cohort, part) in zip(axes, panels):
        d = b[(b.cohort == cohort) & (b.partition == part)]
        for i, arm in enumerate(arms):
            for j, k in enumerate((1, 3, 5)):
                r = d[(d.arm == arm) & (d.horizon == k)]
                if not len(r):
                    continue
                r = r.iloc[0]
                y = i + (j - 1) * 0.22
                ax.plot([r.ci_low, r.ci_high], [y, y], color=color(arm), lw=1.6, alpha=0.4 + 0.3 * j)
                ax.plot(r['diff'], y, 'o', color=color(arm), ms=3 + 1.5 * j)
        ax.axvline(0, color='k', lw=0.8)
        ax.set_title(f'{cohort} · {part.replace("_", " ")}', fontsize=10)
        ax.set_xlabel('AP difference to graph only')
        ax.grid(axis='x', alpha=0.3)
    axes[0].set_yticks(range(len(arms)), [label(a) for a in arms])
    axes[0].invert_yaxis()
    fig.suptitle('AP gain over graph only (dots: k = 1, 3, 5 top to bottom; bars: 95 % group bootstrap)', fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / 'fig_forest_vs_graph.png', dpi=160)


def grid():
    s = json.loads((RES / 'results.json').read_text())['screening']
    if not s:
        return
    v = pd.DataFrame(s['validation_ap_k3']).set_index('arm')
    cells = {('MiniLM', 'messages'): 'M', ('MiniLM', 'KV'): 'SK', ('hashing', 'structure'): 'SH',
             ('UniXcoder', 'messages'): 'CM', ('UniXcoder', 'JSON'): 'CSJ', ('UniXcoder', 'KV'): 'CSK',
             ('LogBERT', 'JSON'): 'LSJ', ('LogBERT', 'KV'): 'LSK', ('mpnet', 'KV'): 'PSK', ('none', '—'): 'G'}
    encs = ['none', 'hashing', 'MiniLM', 'mpnet', 'UniXcoder', 'LogBERT']
    inputs = ['—', 'messages', 'structure', 'JSON', 'KV']
    cohorts = [c for c in ('native', 'scripted', 'hn-train') if c in v]
    fig, axes = plt.subplots(1, len(cohorts), figsize=(4.4 * len(cohorts), 3.8))
    for ax, c in zip(np.atleast_1d(axes), cohorts):
        m = np.full((len(encs), len(inputs)), np.nan)
        for (e, i), arm in cells.items():
            if arm in v.index:
                m[encs.index(e), inputs.index(i)] = v.loc[arm, c]
        im = ax.imshow(m, cmap='viridis', aspect='auto')
        for (r, q), val in np.ndenumerate(m):
            if not np.isnan(val):
                ax.text(q, r, f'{val:.3f}', ha='center', va='center', color='w' if val < np.nanmean(m) else 'k', fontsize=8)
        ax.set_xticks(range(len(inputs)), inputs, fontsize=8)
        ax.set_yticks(range(len(encs)), encs, fontsize=8)
        ax.set_title(f'{c}: validation AP, k = 3', fontsize=10)
        fig.colorbar(im, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(FIG / 'fig_encoder_input_grid.png', dpi=160)


def strips():
    m = pd.read_csv(RES / 'own_cohort_per_seed.csv')
    panels = [('native', 'test'), ('native', 'heldout_family'), ('scripted', 'test')]
    fig, axes = plt.subplots(1, len(panels), figsize=(13, 4.2), sharey=False)
    for ax, (c, p) in zip(axes, panels):
        d = m[(m.cohort == c) & (m.partition == p) & (m.horizon == 1)]
        arms = [a for a in ORDER if a in set(d.arm) and not a.endswith('-B1')]
        for i, a in enumerate(arms):
            x = d[d.arm == a].ap.to_numpy()
            ax.scatter(np.full(len(x), i) + np.linspace(-0.15, 0.15, len(x)), x, s=14, color=color(a), alpha=0.8)
            ax.plot([i - 0.25, i + 0.25], [x.mean()] * 2, color='k', lw=1.5)
        ax.set_xticks(range(len(arms)), [label(a) for a in arms], rotation=60, ha='right', fontsize=8)
        ax.set_title(f'{c} · {p.replace("_", " ")} · AP k = 1, every seed', fontsize=10)
        ax.grid(axis='y', alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG / 'fig_seed_strips.png', dpi=160)


def cost_accuracy():
    c = pd.read_csv(RES / 'costs.csv')
    o = pd.read_csv(RES / 'own_cohort_metrics.csv')
    enc = pd.read_csv(RES / 'encoder_costs.csv') if (RES / 'encoder_costs.csv').exists() else None
    if enc is None:
        return
    o = o[(o.cohort == 'native') & (o.partition == 'heldout_family') & (o.horizon == 1)].set_index('arm')
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    for _, r in enc.iterrows():
        if r.arm in o.index and r.ms_per_unique_input > 0:
            ax.scatter(r.ms_per_unique_input, o.loc[r.arm, 'ap_mean'], s=40 + r.encoder_mparams, color=color(r.arm),
                       alpha=0.85)
            ax.annotate(label(r.arm), (r.ms_per_unique_input, o.loc[r.arm, 'ap_mean']), fontsize=7,
                        xytext=(4, 3), textcoords='offset points')
    if 'G' in o.index:
        ax.axhline(o.loc['G', 'ap_mean'], color='#7f7f7f', ls='--', lw=1, label='graph only')
    ax.set_xscale('log')
    ax.set_xlabel('encoding time per unique input (ms, log scale; marker area ∝ encoder parameters)')
    ax.set_ylabel('native held-out family AP, k = 1 (10 seeds)')
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG / 'fig_cost_accuracy.png', dpi=160)


def hardneg():
    f = RES / 'eval_final_metrics.csv'
    p = RES / 'eval_final_pairwise.csv'
    if not f.exists():
        return
    m = pd.read_csv(f)
    m = m[(m.seed == 'mean') & (m.horizon == 1)]
    w = pd.read_csv(p)
    w = w[w.slot == 'all'].groupby('arm').attack_beats_lookalike.mean()
    arms = [a for a in ORDER + sorted(set(m.arm) - set(ORDER)) if a in set(m.arm)]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for view, mk in (('all', 'o'), ('attack-vs-lookalike', 's'), ('unseen-families', '^')):
        d = m[m.view == view].set_index('arm')
        axes[0].scatter([d.loc[a, 'ap'] if a in d.index else np.nan for a in arms], range(len(arms)), marker=mk,
                        label=view, s=30)
    axes[0].set_yticks(range(len(arms)), [label(a) for a in arms], fontsize=8)
    axes[0].invert_yaxis()
    axes[0].set_xlabel('AP at k = 1 (seed-averaged predictions)')
    axes[0].legend(fontsize=8)
    axes[0].grid(axis='x', alpha=0.3)
    axes[1].scatter([w.get(a, np.nan) for a in arms], range(len(arms)), color=[color(a) for a in arms], s=40)
    axes[1].axvline(0.5, color='k', lw=0.8, ls='--')
    axes[1].set_yticks(range(len(arms)), [label(a) for a in arms], fontsize=8)
    axes[1].invert_yaxis()
    axes[1].set_xlabel('attack scores above its look-alike (share of pairs; 0.5 = chance)')
    for ax in axes:
        ax.grid(alpha=0.3)
    fig.suptitle('Sealed counterbalanced hard negatives (hn-final), frozen models', fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / 'fig_hardneg.png', dpi=160)


def main():
    FIG.mkdir(exist_ok=True)
    for f in (forest, grid, strips, cost_accuracy, hardneg):
        try:
            f()
            print('ok', f.__name__)
        except Exception as e:  # noqa: BLE001  (a missing result file skips that figure)
            print('skipped', f.__name__, type(e).__name__, e)


if __name__ == '__main__':
    main()
