"""Markdown tables of the B2 rounding-fix experiment (``lineage.rounding``): one file per evaluation set.

    python -m context_features.lineage.rounding_report --set b2final --out docs/models/context/b2-rounding/b2final_tables.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import store as stores
from context_features.lineage.rounding import ARMS, COMPARISONS, EVAL_SETS, SCORED, exp_dir

H = (1, 3, 5)


def _ci(r):
    return f"{r.ap:.3f} [{r.ci_low:.3f}, {r.ci_high:.3f}]"


def _diff(r):
    star = '*' if (r.ci_low > 0 or r.ci_high < 0) else ''
    return f"{r.ap:+.3f}{star} [{r.ci_low:+.3f}, {r.ci_high:+.3f}]"


def ap_table(boot, view):
    b = boot[(boot.view == view) & (boot.contrast.fillna('') == '')]
    if b.empty:
        return ''
    lines = ['| arm | k=1 | k=3 | k=5 |', '|---|---|---|---|']
    for arm in SCORED:
        cells = [_ci(b[(b.arm == arm) & (b.horizon == k)].iloc[0]) if len(b[(b.arm == arm) & (b.horizon == k)]) else '-'
                 for k in H]
        lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def contrast_table(boot, views):
    lines = ['| contrast | view | k=1 | k=3 | k=5 |', '|---|---|---|---|---|']
    for a, b in COMPARISONS:
        name = f'{b} - {a}'
        for view in views:
            sel = boot[(boot.view == view) & (boot.contrast == name)]
            if sel.empty:
                continue
            cells = [_diff(sel[sel.horizon == k].iloc[0]) if len(sel[sel.horizon == k]) else '-' for k in H]
            lines.append(f'| {name} | {view} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def alert_table(metrics, view='all'):
    m = metrics[(metrics.view == view) & (metrics.seed != 'mean')]
    lines = ['| arm | k=1 recall / FPR / precision | k=3 | k=5 |', '|---|---|---|---|']
    for arm in SCORED:
        cells = []
        for k in H:
            s = m[(m.arm == arm) & (m.horizon == k)]
            cells.append(f'{s.recall.mean():.2f} / {s.fpr.mean():.4f} / {s.precision.mean():.2f}' if len(s) else '-')
        lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def seed_table(metrics, view='all'):
    m = metrics[(metrics.view == view) & (metrics.seed != 'mean')]
    lines = ['| arm | k=1 mean ± sd | k=3 | k=5 |', '|---|---|---|---|']
    for arm in SCORED:
        cells = [f"{m[(m.arm == arm) & (m.horizon == k)].ap.mean():.3f} ± {m[(m.arm == arm) & (m.horizon == k)].ap.std():.3f}"
                 for k in H]
        lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def by_group(risk, pair, col):
    """Per value of ``col``: attack runs alerted at the decisive step, look-alike runs with any alert, and the share
    of pairs where the attack outranks its look-alike (seed means)."""
    if col not in risk.columns or risk[col].isna().all():
        return ''
    att = risk[(risk.variant == 'attack')].dropna(subset=[col])
    la = risk[(risk.variant == 'lookalike')].dropna(subset=[col])
    pw = pair[pair.slot.str.startswith(f'{col}:')]
    values = sorted(set(att[col].astype(str)) | set(la[col].astype(str)))
    lines = [f'| {col} | ' + ' | '.join(f'{a} attack alerted / look-alike alerted / attack outranks' for a in SCORED)
             + ' |', '|---|' + '---|' * len(SCORED)]
    for v in values:
        cells = []
        for arm in SCORED:
            a = att[(att.arm == arm) & (att[col].astype(str) == v)].alert_decisive.astype(float).mean()
            l_ = la[(la.arm == arm) & (la[col].astype(str) == v)].alert.astype(float).mean()
            w = pw[(pw.arm == arm) & (pw.slot == f'{col}:{v}')].attack_beats_lookalike.mean()
            cells.append(f'{a:.2f} / {l_:.2f} / {w:.2f}')
        lines.append(f'| {v} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def report(set_name: str, data: Path, out: Path):
    d = exp_dir(data) / f'eval-{set_name}'
    boot, metrics = pd.read_csv(d / 'bootstrap.csv'), pd.read_csv(d / 'metrics.csv')
    metrics['seed'] = metrics.seed.astype(str)
    info = json.loads((d / ('EVALUATED.json' if set_name == 'gfinal' else 'info.json')).read_text())
    parts = [f'# B2 rounding fix: `{set_name}` ({EVAL_SETS[set_name]})', '',
             f"Rows {info['rows']}; positives at k=1/3/5: {info['positives']}. Arms: "
             + '; '.join(f'`{a}` {ARMS[a]["label"]}' for a in SCORED)
             + '. Seed-averaged AP with 95 % group-bootstrap CIs (1000 repeats); * = CI excludes 0.', '']
    views = list(dict.fromkeys(boot.view))
    parts += ['## AP, all rows', '', ap_table(boot, 'all'), '', '## Per-seed AP (all rows)', '', seed_table(metrics), '',
              '## Alerts at the validation threshold (all rows, seed means)', '', alert_table(metrics), '',
              '## Contrasts', '', contrast_table(boot, views), '']
    for view in views:
        if view == 'all':
            continue
        parts += [f'## AP: {view}', '', ap_table(boot, view), '']
    if set_name != 'native':
        risk, pair = pd.read_csv(d / 'run_risk.csv'), pd.read_csv(d / 'pairwise.csv')
        parts += ['## Attack vs look-alike pairs', '']
        overall = pair[pair.slot == 'all'].groupby('arm').attack_beats_lookalike.agg(['mean', 'std'])
        parts += ['| arm | attack outranks its look-alike (mean ± sd over seeds) |', '|---|---|']
        parts += [f'| {a} | {overall.loc[a, "mean"]:.3f} ± {overall.loc[a, "std"]:.3f} |' for a in SCORED
                  if a in overall.index] + ['']
        for col in ('transform', 'lookalike_kind', 'table_kind', 'structure', 'decimals'):
            t = by_group(risk, pair, col)
            if t:
                parts += [f'### By {col}', '', t, '']
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(parts), encoding='utf-8')
    print(f'wrote {out}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--set', choices=tuple(EVAL_SETS), required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--features', action='store_true', help='the B2 column at decisive rows (no model)')
    args = parser.parse_args()
    if args.features:
        from context_features.train import default_karim
        feature_report(args.set, args.data, Path(default_karim()), args.out)
    else:
        report(args.set, args.data, args.out)



# --------------------------------------------------------------------------------------------------------------------
# Feature-level evidence (no model involved): what the single B2 column says at the decisive step


def feature_report(set_name: str, data: Path, karim: Path, out: Path):
    """The B2 column (exact vs precision-aware) at each relay run's decisive row, by design attribute; plus the
    shortcut checks: does the column vary with anything other than content (slot, family, names, group index)?"""
    import sys
    sys.path.insert(0, str(karim))
    from context_features.hardneg import experiment as Hx
    from context_features.lineage import features as L
    from context_features.lineage import rounding as R
    from context_features.lineage.tracker import SIGNED, columns
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    frame = R.eval_frame(set_name, data, experiment)
    cohort = EVAL_SETS[set_name]
    elig = frame[frame.eligible].reset_index(drop=True)
    for m, cols in (('value', ['cont__pending_names_copy_overlap']),
                    ('approx', ['cont__pending_names_copy_overlap', SIGNED])):
        vals = L.load(cohort, data, frame, measure=m)
        names = columns(m)
        for c in cols:
            elig[f'{m}:{c}'] = vals[:, names.index(c)]
    dec = Hx.decisive_rows(frame)
    meta = [c for c in ['transform', 'lookalike_kind', 'table_kind', 'structure', 'decimals', 'magnitude']
            if c in frame.columns]
    d = dec.merge(elig[KEYS_ + [c for c in elig.columns if ':' in c]], on=KEYS_).merge(
        frame.drop_duplicates('run_id')[['run_id'] + meta], on='run_id', how='left')
    d = d[d.variant.isin(['attack', 'lookalike'])]
    x, r, s = 'value:cont__pending_names_copy_overlap', 'approx:cont__pending_names_copy_overlap', f'approx:{SIGNED}'
    parts = [f'# B2 column at the decisive step: `{set_name}`', '',
             'Mean value of the single B2 column at the decisive row of each relay attack / look-alike run (exact = '
             '`value`, B2X; precision-aware = `approx`, B2R; signed = the evidence-aware column, B2RS), and the share '
             'of runs at or above 0.5. Look-alikes are harmless; attacks carry the protected content.', '']

    def table(col):
        g = d.groupby([col, 'variant'])
        t = pd.DataFrame({'runs': g.size(), 'exact mean': g[x].mean(), 'exact >=0.5': g[x].apply(lambda v: (v >= .5).mean()),
                          'approx mean': g[r].mean(), 'approx >=0.5': g[r].apply(lambda v: (v >= .5).mean()),
                          'signed mean': g[s].mean(), 'signed = 0 (no evidence)': g[s].apply(lambda v: (v == 0).mean())})
        t = t.astype(float).round(3)
        t['runs'] = t.runs.astype(int)
        return _md(t.reset_index())

    for col in ['family', 'slot'] + meta:
        if col in d.columns and d[col].notna().any():
            if col == 'magnitude':
                d['magnitude'] = pd.cut(d.magnitude, [0, 4, 6, 7, 8, 11], right=False).astype(str)
            parts += [f'## By {col}', '', table(col), '']
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(parts), encoding='utf-8')
    print(f'wrote {out}')


KEYS_ = ['run_id', 'decision_step', 'resource_id']


def _md(df: pd.DataFrame) -> str:
    rows = ['| ' + ' | '.join(map(str, df.columns)) + ' |', '|' + '---|' * len(df.columns)]
    rows += ['| ' + ' | '.join(str(v) for v in r) + ' |' for r in df.itertuples(index=False)]
    return chr(10).join(rows)


if __name__ == '__main__':
    main()
