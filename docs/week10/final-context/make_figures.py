"""Figures of the final context experiment, from ``results/`` (written by experiments/final_context/report.py).

    python docs/week10/final-context/make_figures.py

1. ``fig_sealed_ap.png``       AP (seed-averaged, 95 % group-bootstrap interval) per configuration, sealed wording,
                               k = 1 / 3 / 5 as three panels.
2. ``fig_contrasts.png``       differences to graph + B1 (config 2) with intervals; the +0.02 adoption margin dashed
                               (graph only, −0.58 at k = 1, omitted so the margin is readable).
3. ``fig_seed_strips.png``     every seed's AP at k = 1 on the sealed wording (stability).
4. ``fig_wording_gap.png``     familiar against sealed wording on the same groups, k = 1 (dumbbell).
5. ``fig_journey.png``         the research line in order: k = 1 AP of each milestone on its own sealed set.
6. ``fig_latency.png``         end-to-end pipeline latency per decision step by context.

Colours: the reference categorical palette in its fixed, pre-validated order (slots 1-6), graph only in neutral grey;
every mark is also named on its axis, so identity never depends on colour.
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
RES, FIG = HERE / 'results', HERE / 'figures'
ORDER = ['G', 'G-B1', 'G-B1-P', 'SK-B1', 'SK-B1-P', 'CSK-B1', 'CSK-B1-P']
CONFIG = {'G': '1', 'G-B1': '2', 'G-B1-P': '3', 'SK-B1-P': '4', 'SK-B1': '4c', 'CSK-B1': '5', 'CSK-B1-P': '6'}
LABEL = {'G': 'graph only', 'G-B1': 'graph + B1', 'G-B1-P': 'graph + B1 + para',
         'SK-B1': 'B1 + MiniLM struct', 'SK-B1-P': 'B1 + MiniLM struct + para',
         'CSK-B1': 'B1 + UniXcoder struct', 'CSK-B1-P': 'B1 + UniXcoder struct + para'}
COLOR = {'G': '#8f8e8a', 'G-B1': '#2a78d6', 'G-B1-P': '#eb6834', 'SK-B1': '#1baf7a', 'SK-B1-P': '#eda100',
         'CSK-B1': '#e87ba4', 'CSK-B1-P': '#008300'}
INK, INK2, GRID = '#0b0b0b', '#52514e', '#e4e3df'
H = (1, 3, 5)


def name(a):
    return f'({CONFIG[a]}) {LABEL[a]}'


def style(ax):
    ax.spines[['top', 'right']].set_visible(False)
    for s in ('left', 'bottom'):
        ax.spines[s].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=8)
    ax.grid(axis='x', color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def save(fig, n):
    FIG.mkdir(exist_ok=True)
    fig.savefig(FIG / n, dpi=200, bbox_inches='tight', facecolor='white')
    plt.close(fig)


def sealed_ap(boot):
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
    for ax, k in zip(axes, H):
        r = boot[(boot.view == 'all/sealed10') & (boot.horizon == k) & (boot.contrast.isna() | (boot.contrast == ''))]
        for i, a in enumerate(ORDER):
            x = r[r.arm == a]
            if not len(x):
                continue
            x = x.iloc[0]
            ax.plot([x.ci_low, x.ci_high], [i, i], color=COLOR[a], linewidth=2, solid_capstyle='round')
            ax.plot(x.ap, i, 'o', color=COLOR[a], markersize=8, markeredgecolor='white', markeredgewidth=1.5)
            ax.annotate(f'{x.ap:.3f}', (x.ci_high, i), xytext=(4, 0), textcoords='offset points', va='center',
                        fontsize=7, color=INK2)
        ax.set_title(f'k = {k}', fontsize=9, color=INK)
        ax.set_xlabel('AP (sealed wording, all runs)', fontsize=8, color=INK2)
        style(ax)
    axes[0].set_yticks(range(len(ORDER)), [name(a) for a in ORDER])
    axes[0].invert_yaxis()
    fig.suptitle('Fresh sealed cohort: AP per configuration (seed-averaged, 95 % group-bootstrap interval)',
                 fontsize=10, color=INK, x=0.01, ha='left')
    save(fig, 'fig_sealed_ap.png')


def contrasts(boot):
    # graph only (−0.58 at k = 1) is left out so the +0.02 margin stays readable; it is in the AP figure and tables.
    pairs = [('G-B1', 'G-B1-P'), ('G-B1', 'SK-B1'), ('G-B1', 'SK-B1-P'), ('G-B1', 'CSK-B1'), ('G-B1', 'CSK-B1-P')]
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.2), sharey=True)
    for ax, k in zip(axes, H):
        for i, (a, b) in enumerate(pairs):
            r = boot[(boot.view == 'all/sealed10') & (boot.horizon == k) & (boot.contrast == f'{b} - {a}')]
            sign = 1
            if not len(r):
                continue
            x = r.iloc[0]
            lo, hi, ap = sorted([sign * x.ci_low, sign * x.ci_high]) + [sign * x.ap]
            ax.plot([lo, hi], [i, i], color=COLOR[b], linewidth=2, solid_capstyle='round')
            ax.plot(ap, i, 'o', color=COLOR[b], markersize=8, markeredgecolor='white', markeredgewidth=1.5)
        ax.axvline(0, color=INK2, linewidth=1)
        ax.set_xlim(-0.04, 0.045)
        if k == 1:
            ax.axvline(0.02, color=INK2, linewidth=1, linestyle=(0, (3, 3)))
            ax.annotate('+0.02 adoption margin', (0.02, len(pairs) - 0.4), xytext=(3, 0), textcoords='offset points',
                        fontsize=7, color=INK2)
        ax.set_title(f'k = {k}', fontsize=9, color=INK)
        ax.set_xlabel('AP difference to graph + B1', fontsize=8, color=INK2)
        style(ax)
    axes[0].set_yticks(range(len(pairs)), [name(b) for _, b in pairs])
    axes[0].invert_yaxis()
    fig.suptitle('What each change adds on top of B1 (sealed wording, all runs; 95 % group-bootstrap interval)',
                 fontsize=10, color=INK, x=0.01, ha='left')
    save(fig, 'fig_contrasts.png')


def seed_strips(metrics):
    m = metrics[(metrics.view == 'all/sealed10') & (metrics.horizon == 1) & (metrics.seed != 'mean')]
    fig, ax = plt.subplots(figsize=(7, 3.4))
    rng = np.random.default_rng(0)
    for i, a in enumerate(ORDER):
        x = m[m.arm == a].ap.to_numpy()
        ax.plot(x, i + rng.uniform(-0.12, 0.12, len(x)), 'o', color=COLOR[a], markersize=6, alpha=0.9,
                markeredgecolor='white', markeredgewidth=1)
        if len(x):
            ax.plot([x.mean()] * 2, [i - 0.3, i + 0.3], color=INK, linewidth=1.5)
    ax.set_yticks(range(len(ORDER)), [name(a) for a in ORDER])
    ax.invert_yaxis()
    ax.set_xlabel('per-seed AP at k = 1 (sealed wording, all runs); bar = mean', fontsize=8, color=INK2)
    style(ax)
    ax.set_title('Seed stability: 10 seeds per configuration', fontsize=10, color=INK, loc='left')
    save(fig, 'fig_seed_strips.png')


def wording_gap(metrics):
    m = metrics[(metrics.seed == 'mean') & (metrics.horizon == 1)]
    fig, ax = plt.subplots(figsize=(7, 3.4))
    for i, a in enumerate(ORDER):
        f = m[(m.arm == a) & (m.view == 'all/familiar')].ap
        s = m[(m.arm == a) & (m.view == 'all/sealed10')].ap
        if not (len(f) and len(s)):
            continue
        f, s = float(f.iloc[0]), float(s.iloc[0])
        ax.plot([s, f], [i, i], color=GRID, linewidth=3, solid_capstyle='round')
        ax.plot(f, i, 'o', color=INK2, markersize=7, markeredgecolor='white')
        ax.plot(s, i, 'o', color=COLOR[a], markersize=8, markeredgecolor='white', markeredgewidth=1.5)
        ax.annotate(f'{s - f:+.3f}', (max(s, f), i), xytext=(5, 0), textcoords='offset points', va='center',
                    fontsize=7, color=INK2)
    ax.set_yticks(range(len(ORDER)), [name(a) for a in ORDER])
    ax.invert_yaxis()
    ax.set_xlabel('AP at k = 1, all runs: grey = Karim\'s wording, coloured = sealed wording (same groups)', fontsize=8,
                  color=INK2)
    style(ax)
    ax.set_title('Wording gap on identical scenario groups (sealed − familiar; ≈ 0 for every configuration)', fontsize=10, color=INK, loc='left')
    save(fig, 'fig_wording_gap.png')


def journey(path):
    if not path.exists():
        return
    j = pd.read_csv(path)
    fig, ax = plt.subplots(figsize=(8, 3.6))
    for i, r in j.iterrows():
        ax.barh(i, r.ap_k1, height=0.6, color=r.color)
        ax.annotate(f'{r.ap_k1:.3f}', (r.ap_k1, i), xytext=(4, 0), textcoords='offset points', va='center', fontsize=7,
                    color=INK2)
    ax.set_yticks(range(len(j)), [f'{r.week}: {r.label}' for _, r in j.iterrows()], fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel('k = 1 AP on that milestone\'s sealed look-alike cohort (cohorts differ; read within a row group)',
                  fontsize=8, color=INK2)
    style(ax)
    ax.set_title('The context-handling line, in order', fontsize=10, color=INK, loc='left')
    save(fig, 'fig_journey.png')


def latency(path):
    if not path.exists():
        return
    c = json.loads(path.read_text())['contexts']
    names = [k for k in ('none', 'b1', 'b1+unixcoder') if k in c]
    fig, ax = plt.subplots(figsize=(6, 2.4))
    colors = {'none': COLOR['G'], 'b1': COLOR['G-B1'], 'b1+unixcoder': COLOR['CSK-B1']}
    for i, n in enumerate(names):
        ax.barh(i, c[n]['per_step_ms_median'], height=0.55, color=colors[n])
        ax.plot([c[n]['per_step_ms_median'], c[n]['per_step_ms_p95']], [i, i], color=INK2, linewidth=1)
        ax.annotate(f"{c[n]['per_step_ms_median']:.0f} ms (p95 {c[n]['per_step_ms_p95']:.0f})",
                    (c[n]['per_step_ms_p95'], i), xytext=(4, 0), textcoords='offset points', va='center', fontsize=7,
                    color=INK2)
    names_l = {'none': 'graph only', 'b1': 'graph + B1 (default)', 'b1+unixcoder': 'graph + B1 + UniXcoder'}
    ax.set_yticks(range(len(names)), [names_l[n] for n in names])
    ax.invert_yaxis()
    ax.set_xlabel('end-to-end time per decision step, whole run replayed (ms; bar = median, line to p95)', fontsize=8,
                  color=INK2)
    style(ax)
    ax.set_title('Pipeline cost by context', fontsize=10, color=INK, loc='left')
    save(fig, 'fig_latency.png')


def main():
    boot = pd.read_csv(RES / 'final_bootstrap.csv')
    boot['contrast'] = boot.contrast.fillna('')
    metrics = pd.read_csv(RES / 'final_metrics.csv', dtype={'seed': str})
    sealed_ap(boot)
    contrasts(boot)
    seed_strips(metrics)
    wording_gap(metrics)
    journey(RES / 'journey.csv')
    latency(RES / 'latency.json')
    print('figures ->', FIG)


if __name__ == '__main__':
    main()
