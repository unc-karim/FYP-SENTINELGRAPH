"""Tables and plots of the unseen-phrasing evaluation (reads ``<data>/context/unseen/``, writes a figure folder).

    python -m context_features.unseen.report --figures docs/models/context/unseen-phrasing
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import store as stores
from context_features.compare import markdown

LABEL = {'test': 'original test',
         'familiar_core': 'new groups\nKarim wording',
         'unseen_core': 'new groups\nheld-out wording',
         'familiar_wording': 'new groups + look-alikes\nKarim wording',
         'unseen_wording': 'new groups + look-alikes\nheld-out wording'}
NAME = {'none': 'Graph only', 'frozen_embedding': 'Frozen embedding'}
PARTS = ('test', 'familiar_core', 'unseen_core', 'familiar_wording', 'unseen_wording')
GREY, BLUE = '#8a8a8a', '#2f6db3'


def ap_table(out: Path) -> pd.DataFrame:
    seeds = pd.read_csv(out / 'per_seed_ap.csv')
    alerts = pd.read_csv(out / 'alerts.csv').rename(columns={'partition': 'view'})
    t = seeds[seeds.view.isin(PARTS)].groupby(['view', 'horizon', 'method']).ap.agg(['mean', 'std']).reset_index()
    t = t.rename(columns={'view': 'partition', 'mean': 'ap', 'std': 'ap_sd'})
    return t.merge(alerts.rename(columns={'view': 'partition'}), on=['partition', 'horizon', 'method'], how='left')


def plot_ap(table: pd.DataFrame, path: Path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, 1, figsize=(10, 9.5), sharey=True)
    for ax, k in zip(axes, (1, 3, 5)):
        x = np.arange(len(PARTS))
        for i, method in enumerate(('none', 'frozen_embedding')):
            t = table[(table.horizon == k) & (table.method == method)].set_index('partition').reindex(PARTS)
            ax.bar(x + (i - 0.5) * 0.38, t.ap, 0.38, yerr=t.ap_sd, capsize=3, color=GREY if i == 0 else BLUE,
                   label=NAME[method])
            for xi, v in zip(x, t.ap):
                ax.text(xi + (i - 0.5) * 0.38, v + 0.02, f'{v:.2f}', ha='center', fontsize=8)
        ax.set_xticks(x, [LABEL[p] for p in PARTS], fontsize=8)
        ax.set_title(f'k = {k}', fontsize=9, loc='left')
        ax.spines[['top', 'right']].set_visible(False)
    axes[1].set_ylabel('AP (mean of 5 seeds; line = seed sd)')
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle('Average precision by evaluation set (frozen weights, no retraining on the new cohort)', fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_gain(boot: pd.DataFrame, path: Path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(9, 6))
    y = 0
    ticks = []
    for part in PARTS:
        for k in (1, 3, 5):
            r = boot[(boot.partition == part) & (boot.horizon == k)].iloc[0]
            color = '#2e8540' if r.ci_low > 0 else '#c0392b' if r.ci_high < 0 else GREY
            ax.plot([r.ci_low, r.ci_high], [y, y], color=color, lw=2)
            ax.plot(r['diff'], y, 'o', color=color)
            ax.text(max(r.ci_high, r['diff']) + 0.01, y, f"{r['diff']:+.3f}", va='center', fontsize=8)
            ticks.append((y, f"{LABEL[part].replace(chr(10), ' ')}, k={k}"))
            y -= 1
        y -= 0.6
    ax.axvline(0, color='black', lw=0.8)
    ax.set_yticks([t for t, _ in ticks], [l for _, l in ticks], fontsize=7.5)
    ax.set_xlabel('AP(frozen embedding) - AP(graph only), seed-averaged, 95% group bootstrap')
    ax.spines[['top', 'right']].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_variants(per_run: pd.DataFrame, path: Path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    order = ['attack', 'hard_negative', 'lookalike', 'authorized', 'blocked', 'benign']
    rel = per_run[per_run.family.isin(['memory_relay', 'file_relay'])]
    avg = rel.groupby(['run_id', 'variant', 'wording', 'method']).p_1.mean().reset_index()
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6), sharey=True)
    for ax, method in zip(axes, ('none', 'frozen_embedding')):
        x = np.arange(len(order))
        for i, wording in enumerate(('familiar', 'unseen')):
            t = avg[(avg.method == method) & (avg.wording == wording)].groupby('variant').p_1.mean().reindex(order)
            ax.bar(x + (i - 0.5) * 0.38, t, 0.38, color=GREY if i == 0 else BLUE, label=f'{wording} wording')
        ax.set_xticks(x, order, fontsize=8, rotation=15)
        ax.set_title(NAME[method])
        ax.spines[['top', 'right']].set_visible(False)
    axes[0].set_ylabel('peak k=1 risk per run, mean')
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle('Relay families: highest predicted 1-step risk on the budget file, by run variant', fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def run(data: Path, figures: Path) -> str:
    out = data / 'context' / 'unseen' / 'eval'
    figures.mkdir(parents=True, exist_ok=True)
    table = ap_table(out)
    boot = pd.read_csv(out / 'bootstrap.csv')
    boot = boot[boot.partition.isin(PARTS)]
    paired = pd.read_csv(out / 'paired_bootstrap.csv')
    per_run = pd.read_csv(out / 'per_run_risk.csv')
    plot_ap(table, figures / 'ap_by_set.png')
    plot_gain(boot, figures / 'gain_by_set.png')
    plot_variants(per_run, figures / 'risk_by_variant.png')
    wide = table.pivot_table(index=['partition', 'horizon'], columns='method', values=['ap', 'recall', 'fpr'])
    wide = wide.reindex(PARTS, level=0)
    var = (per_run[per_run.family.isin(['memory_relay', 'file_relay'])]
           .groupby(['method', 'wording', 'variant']).p_1.mean().unstack('variant').round(3))
    text = '\n\n'.join(['## AP, recall, FPR (5-seed means)', markdown(wide.round(3)),
                        '## Gain over graph only (group bootstrap, seed-averaged)', markdown(boot.round(3), index=False),
                        '## Unseen minus familiar gain (paired bootstrap over pairs of groups)',
                        markdown(paired.round(3), index=False),
                        '## Mean peak k=1 risk per relay run', markdown(var)])
    (out / 'report_tables.md').write_text(text, encoding='utf-8')
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--figures', type=Path, required=True)
    args = parser.parse_args()
    print(run(args.data, args.figures))


if __name__ == '__main__':
    main()
