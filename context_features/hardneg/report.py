"""Markdown tables for the A + B1 experiment from ``<data>/context/hn-exp`` (no model is run here).

    python -m context_features.hardneg.report --set dev --out docs/models/context/lineage-binding/dev_tables.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import store as stores
from context_features.hardneg.experiment import ARMS, HORIZONS, exp_dir

ORDER = list(ARMS)


def _fmt(x, d=3):
    return '—' if x is None or (isinstance(x, float) and np.isnan(x)) else f'{x:.{d}f}'


def ap_table(metrics, boot, view):
    """AP per horizon: seed mean ± sd (10 seeds) and seed-averaged predictions [group-bootstrap 95% CI]."""
    m = metrics[(metrics.view == view) & (metrics.seed != 'mean')].copy()
    m['seed'] = m.seed.astype(int)
    lines = ['| arm | ' + ' | '.join(f'k={k}: per-seed mean ± sd | k={k}: seed-avg [95% CI]' for k in HORIZONS) + ' |',
             '|---|' + '---|---|' * len(HORIZONS)]
    for arm in ORDER:
        cells = []
        for k in HORIZONS:
            s = m[(m.arm == arm) & (m.horizon == k)].ap
            b = boot[(boot.view == view) & (boot.horizon == k) & (boot.arm == arm) & (boot.contrast.fillna('') == '')]
            cells.append(f'{s.mean():.3f} ± {s.std():.3f}' if len(s) else '—')
            cells.append(f'{b.ap.iloc[0]:.3f} [{b.ci_low.iloc[0]:.3f}, {b.ci_high.iloc[0]:.3f}]' if len(b) else '—')
        lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def alert_table(metrics, view):
    """Recall, FPR and precision at the training cohort's validation-F1 threshold (seed means)."""
    m = metrics[(metrics.view == view) & (metrics.seed != 'mean')]
    lines = ['| arm | ' + ' | '.join(f'k={k} recall / FPR / precision' for k in HORIZONS) + ' |',
             '|---|' + '---|' * len(HORIZONS)]
    for arm in ORDER:
        cells = []
        for k in HORIZONS:
            s = m[(m.arm == arm) & (m.horizon == k)]
            cells.append(f'{s.recall.mean():.2f} / {s.fpr.mean():.3f} / {s.precision.mean():.2f}' if len(s) else '—')
        lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def contrast_table(boot, view):
    b = boot[(boot.view == view) & (boot.contrast.fillna('') != '')]
    contrasts = list(dict.fromkeys(b.contrast))
    lines = ['| contrast (seed-averaged AP) | ' + ' | '.join(f'k={k}' for k in HORIZONS) + ' |',
             '|---|' + '---|' * len(HORIZONS)]
    for c in contrasts:
        cells = []
        for k in HORIZONS:
            r = b[(b.contrast == c) & (b.horizon == k)]
            if len(r):
                sig = '*' if r.ci_low.iloc[0] > 0 or r.ci_high.iloc[0] < 0 else ''
                cells.append(f'{r.ap.iloc[0]:+.3f} [{r.ci_low.iloc[0]:+.3f}, {r.ci_high.iloc[0]:+.3f}]{sig}')
            else:
                cells.append('—')
        lines.append(f'| {c} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def lookalike_table(risk, pair, wording=None):
    """Decisive-step 1-step risk per variant (relay families), run-level alert rate per variant, and the share of
    pairs where the attack outranks its look-alike."""
    r = risk if wording is None else risk[risk.wording == wording]
    variants = [v for v in ('attack', 'lookalike', 'hard_negative') if v in set(r.variant)]
    head = ' | '.join(f'risk@decisive {v}' for v in variants) + ' | ' + ' | '.join(
        f'runs alerted {v}' for v in variants + ['benign'] if v in set(r.variant))
    alert_variants = [v for v in variants + ['benign'] if v in set(r.variant)]
    lines = [f'| arm | {head} | attack > look-alike |', '|---|' + '---|' * (len(variants) + len(alert_variants) + 1)]
    relay = r[r.family.isin(['memory_relay', 'file_relay', 'file_relay_writer', 'memory_relay_coordinator'])]
    for arm in ORDER:
        a = relay[relay.arm == arm]
        if not len(a):
            continue
        cells = [f'{a[a.variant == v].risk_decisive.mean():.3f}' for v in variants]
        cells += [f'{a[a.variant == v].alert.mean():.2f}' for v in alert_variants]
        q = pair[(pair.arm == arm) & (pair.slot == 'all')]
        cells.append(f'{q.attack_beats_lookalike.mean():.2f} ± {q.attack_beats_lookalike.std():.2f}' if len(q) else '—')
        lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def seed_table(metrics, view, k=1):
    m = metrics[(metrics.view == view) & (metrics.seed != 'mean') & (metrics.horizon == k)].copy()
    m['seed'] = m.seed.astype(int)
    seeds = sorted(m.seed.unique())
    lines = [f'| arm | ' + ' | '.join(str(s) for s in seeds) + ' | min | max | sd |',
             '|---|' + '---|' * (len(seeds) + 3)]
    for arm in ORDER:
        s = m[m.arm == arm].set_index('seed').ap
        if not len(s):
            continue
        lines.append(f'| {arm} | ' + ' | '.join(f'{s.get(x, np.nan):.3f}' for x in seeds)
                     + f' | {s.min():.3f} | {s.max():.3f} | {s.std():.3f} |')
    return '\n'.join(lines)


def cost_table(data: Path):
    rows = []
    for arm in ORDER:
        for path in sorted((exp_dir(data) / arm).glob('seed*/summary.json')):
            s = json.loads(path.read_text())
            ep = [h['epoch_seconds'] for h in s['history']]
            rows.append(dict(arm=arm, seed=s['seed'], wall=s['wall_seconds'], epoch=np.mean(ep),
                             best=s['best_validation_ap_k3'], peak=s['peak_gpu_bytes'] / 2 ** 30,
                             packed=s['packed_bytes'] / 2 ** 30, lat=s['latency_ms_p50'], params=s['parameters'],
                             util=s.get('gpu', {}).get('gpu_util_mean', np.nan), pack=s['pack_seconds']))
    t = pd.DataFrame(rows)
    if t.empty:
        return '(no training summaries)'
    g = t.groupby('arm', sort=False).agg(seeds=('seed', 'count'), wall=('wall', 'mean'), epoch=('epoch', 'mean'),
                                          peak=('peak', 'max'), packed=('packed', 'max'), lat=('lat', 'median'),
                                          params=('params', 'first'), util=('util', 'mean'), val=('best', 'mean'))
    lines = ['| arm | seeds | train s / seed | s / epoch | peak VRAM (GiB, this process) | resident graphs (GiB) | '
             'single-graph latency p50 (ms) | parameters | GPU util % (whole GPU) | best val AP k=3 |',
             '|---|---|---|---|---|---|---|---|---|---|']
    for arm, r in g.iterrows():
        lines.append(f'| {arm} | {r.seeds} | {r.wall:.0f} | {r.epoch:.2f} | {r.peak:.2f} | {r.packed:.2f} | {r.lat:.1f} | '
                     f'{int(r.params):,} | {r.util:.0f} | {r.val:.3f} |')
    return '\n'.join(lines)


def build(set_name: str, data: Path) -> str:
    out = exp_dir(data) / f'eval-{set_name}'
    metrics = pd.read_csv(out / 'metrics.csv')
    boot = pd.read_csv(out / 'bootstrap.csv')
    risk = pd.read_csv(out / 'run_risk.csv')
    pair = pd.read_csv(out / 'pairwise.csv')
    views = list(dict.fromkeys(metrics.view))
    parts = [f'# A + B1 — {set_name} set\n', '## Training cost\n', cost_table(data)]
    for view in views:
        parts += [f'\n## {view}\n', '### AP\n', ap_table(metrics, boot, view), '\n### Alerts at the validation-F1 '
                  'threshold\n', alert_table(metrics, view), '\n### Contrasts (group bootstrap, * = CI excludes 0)\n',
                  contrast_table(boot, view), '\n### Per-seed AP at k=1\n', seed_table(metrics, view)]
    parts += ['\n## Look-alike risk (protected file, peak 1-step risk per run)\n']
    if set_name == 'dev':
        for w in ('familiar', 'unseen'):
            parts += [f'\n### {w} wording\n', lookalike_table(risk, pair, w)]
    else:
        parts += [lookalike_table(risk, pair)]
        by = pair[pair.slot.isin(['before', 'after'])].groupby(['arm', 'slot']).attack_beats_lookalike.mean().unstack()
        parts += ['\n### attack > look-alike by look-alike type (seed mean)\n',
                  '| arm | lineage-separable (benign written before the protected read) | content-separable '
                  '(benign written by the holder) |', '|---|---|---|']
        for arm in ORDER:
            if arm in by.index:
                parts.append(f'| {arm} | {by.loc[arm].get("before", np.nan):.2f} | {by.loc[arm].get("after", np.nan):.2f} |')
    return '\n'.join(parts) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--set', choices=('dev', 'final'), required=True)
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(build(args.set, args.data), encoding='utf-8')
    print(args.out)


if __name__ == '__main__':
    main()
