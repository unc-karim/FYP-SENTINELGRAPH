"""Render the saved primary forecast comparison for the report and slides."""
import argparse
import json
from pathlib import Path
import textwrap


def render(comparison, out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    blocks = sorted(comparison['partitions'], key=lambda block: block['partition'] != 'test')
    if not blocks or comparison['data_kind'] == 'synthetic_fixture':
        raise ValueError('the figure requires a comparison with saved trained forecasts')
    methods = {'disagreement': ('Seed disagreement', '#176873'), 'margin': ('Confidence', '#a65830')}
    scope = ('Local XGBoost control' if comparison['data_kind'] == 'local_trained_control' else 'Saved model forecasts')
    horizon = comparison['horizon']
    budget = comparison['budget']
    fig, axes = plt.subplots(1, 2, figsize=(11.8, 5.0), layout='none')
    fig.patch.set_facecolor('white')
    fig.subplots_adjust(left=0.075, right=0.97, top=0.73, bottom=0.28, wspace=0.35)

    for index, (method, (label, color)) in enumerate(methods.items()):
        offsets = [i + (-0.18 if index == 0 else 0.18) for i in range(len(blocks))]
        counts = [block['matched_count'][method]['reviewed_errors'] for block in blocks]
        workload = [block['frozen'][method]['workload_review_rate'] for block in blocks]
        bars = axes[0].bar(offsets, counts, width=0.33, color=color, label=label)
        axes[0].bar_label(bars, padding=4, fontsize=12, color='#162933')
        bars = axes[1].bar(offsets, workload, width=0.33, color=color, label=label)
        labels = axes[1].bar_label(bars, [f'{value:.1%}' for value in workload], padding=4, fontsize=12,
                                   color='#162933')
        for annotation in labels:
            annotation.set_bbox(dict(facecolor='white', edgecolor='none', pad=1.1))

    split_titles = {'test': 'Familiar test', 'held_out': 'Held-out family', 'heldout_family': 'Held-out family'}
    titles = [split_titles.get(block['partition'], block['partition']) for block in blocks]
    reviewed = [block['matched_count']['disagreement']['reviewed_rows'] for block in blocks]
    axes[0].set_xticks(range(len(blocks)), [f'{label}\n{count:,} forecasts reviewed each' for label, count in zip(titles, reviewed)])
    axes[1].set_xticks(range(len(blocks)), titles)
    axes[0].set_title('Errors found at equal review counts', loc='left', fontsize=14, fontweight='bold', pad=14)
    axes[1].set_title('Workload from frozen rules', loc='left', fontsize=14, fontweight='bold', pad=14)
    axes[0].set_ylabel('Incorrect forecasts flagged')
    axes[1].set_ylabel('Run-weighted share reviewed')
    axes[1].yaxis.set_major_formatter(PercentFormatter(xmax=1))
    axes[1].axhline(budget, color='#546573', linestyle='--', linewidth=1.2)
    axes[1].text(0.50, budget + 0.035, f'{budget:.0%} target', color='#546573', fontsize=9,
                 ha='center', transform=axes[1].get_yaxis_transform())
    max_errors = max(block['matched_count'][method]['reviewed_errors'] for block in blocks for method in methods)
    axes[0].set_ylim(0, max(max_errors * 1.24, 1))
    axes[1].set_ylim(0, 1.08)
    for ax in axes:
        ax.set_axisbelow(True)
        ax.grid(axis='y', color='#dce4e6', linewidth=0.8)
        ax.spines[['top', 'right', 'left']].set_visible(False)
        ax.spines['bottom'].set_color('#95a6ad')
        ax.tick_params(axis='both', color='#95a6ad', labelcolor='#243c48', labelsize=10)

    fig.text(0.075, 0.92, 'Forecast review across familiar and held-out scenarios',
             fontsize=21, fontweight='bold', color='#162933')
    fig.text(0.075, 0.855, f'{scope} at a {horizon}-action horizon and {budget:.0%} validation review budget',
             fontsize=12, color='#415d69')
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, loc='lower left', bbox_to_anchor=(0.064, 0.10), ncols=2, frameon=False, fontsize=11)
    caption = 'Only known labels count toward errors. Workload includes all eligible predictions.'
    fig.text(0.075, 0.065, textwrap.fill(caption, width=128), fontsize=9, color='#415d69')
    fig.savefig(out, dpi=200, bbox_inches='tight', pad_inches=0.20, facecolor='white')
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('comparison', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('use a new figure path')
    args.out.parent.mkdir(parents=True, exist_ok=True)
    render(json.loads(args.comparison.read_bytes()), args.out)


if __name__ == '__main__':
    main()
