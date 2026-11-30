"""Tables, the pre-registered decision and machine-readable results of the final context experiment.

Reads ``<data>/context/w10/`` (training summaries and metrics, ``eval-final``, ``eval-internal``, ``integration``) and
writes ``docs/week10/final-context/results/`` (CSV + JSON) and ``tables.md``. The decision is computed from
``PREREGISTRATION.json``'s rules, mechanically, and written to ``results/decision.json``.

    python experiments/final_context/report.py --karim <repo>/.runtime/worktrees/karim
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

import study as S  # noqa: E402
from context_features import store as stores  # noqa: E402

H = S.HORIZONS
OUT = ROOT / 'docs/week10/final-context/results'
CFG = {a: s['config'] for a, s in S.ARMS.items()}
ORDER = ['G', 'G-B1', 'G-B1-P', 'SK-B1', 'SK-B1-P', 'CSK-B1', 'CSK-B1-P']


def fmt(x, d=3):
    return '–' if x is None or (isinstance(x, float) and np.isnan(x)) else f'{x:.{d}f}'


def ci(row):
    return f"{row['ap']:+.3f} [{row['ci_low']:+.3f}, {row['ci_high']:+.3f}]" + ('*' if row['ci_low'] > 0 or row['ci_high'] < 0 else '')


# --------------------------------------------------------------------------------------------------------------------
# Training-side numbers


def training_table(data: Path) -> pd.DataFrame:
    rows = []
    for cohort in ('hn-train', 'hn-para', 'native'):
        base = S.out_dir(data) / 'train' / cohort
        if not base.exists():
            continue
        for arm_dir in sorted(base.iterdir()):
            for d in sorted(arm_dir.glob('seed*')):
                if not (d / 'summary.json').exists():
                    continue
                s = json.loads((d / 'summary.json').read_text())
                m = pd.read_csv(d / 'metrics.csv')
                m = m[m.scores == 'projected']
                row = dict(cohort=cohort, arm=arm_dir.name, seed=s['seed'], wall_seconds=s['wall_seconds'],
                           peak_gpu_gib=s['peak_gpu_bytes'] / 2 ** 30, parameters=s['parameters'],
                           latency_ms_p50=s['latency_ms_p50'], train_rows=s.get('train_rows'),
                           best_epoch=s.get('best_epoch'))
                for _, r in m.iterrows():
                    row[f"{r.partition}_ap_{r.horizon}"] = r.ap
                rows.append(row)
    return pd.DataFrame(rows)


def native_bootstrap(data: Path, karim: Path, pairs, repeats=1000) -> pd.DataFrame:
    """Group bootstrap on seed-averaged native predictions (test and held-out family partitions)."""
    from sklearn.metrics import average_precision_score as aps
    sys.path.insert(0, str(karim))
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    frame = experiment.load(stores.cohort_paths('native', data)['samples'], transfer=False)
    preds = {}
    for arm in S.NATIVE_ARMS:
        ps = [pd.read_parquet(S.run_dir(data, 'native', arm, s) / 'predictions.parquet') for s in S.SEEDS
              if (S.run_dir(data, 'native', arm, s) / 'predictions.parquet').exists()]
        if len(ps) == len(S.SEEDS):
            preds[arm] = pd.concat(ps).groupby(S.KEYS, as_index=False)[[f'p_{k}' for k in H]].mean()
    out = []
    for part in sorted(set(frame.partition) & {'test', 'held_out', 'heldout_family'}):
        for k in H:
            rows = experiment.horizon_frame(frame, k)
            rows = rows[rows.partition == part][S.KEYS + ['y', 'w', 'group_id']]
            p = {a: rows.merge(b[S.KEYS + [f'p_{k}']], on=S.KEYS)[f'p_{k}'].to_numpy() for a, b in preds.items()}
            y, w, g = rows.y.to_numpy(), rows.w.to_numpy(), rows.group_id.to_numpy()
            idx = {x: np.flatnonzero(g == x) for x in np.unique(g)}
            names = list(idx)
            rng = np.random.default_rng(7)
            draws = [t for t in (np.concatenate([idx[x] for x in rng.choice(names, len(names))]) for _ in range(repeats))
                     if len(np.unique(y[t])) == 2]
            for a in p:
                out.append(dict(partition=part, horizon=k, arm=a, contrast='', ap=aps(y, p[a], sample_weight=w),
                                ci_low=np.nan, ci_high=np.nan))
            for a, b in pairs:
                if a in p and b in p:
                    d = [aps(y[t], p[b][t], sample_weight=w[t]) - aps(y[t], p[a][t], sample_weight=w[t]) for t in draws]
                    lo, hi = np.quantile(d, [.025, .975])
                    out.append(dict(partition=part, horizon=k, arm=b, contrast=f'{b} - {a}',
                                    ap=aps(y, p[b], sample_weight=w) - aps(y, p[a], sample_weight=w), ci_low=lo, ci_high=hi))
    return pd.DataFrame(out)


# --------------------------------------------------------------------------------------------------------------------
# Decision (pre-registered rules, applied mechanically)


def decide(boot, metrics, pair, native, latency) -> dict:
    def diff(a, b, view, k):
        r = boot[(boot.view == view) & (boot.horizon == k) & (boot.contrast == f'{b} - {a}')]
        return r.iloc[0].to_dict() if len(r) else None

    def seed_wins(a, b, view, k):
        m = metrics[(metrics.view == view) & (metrics.horizon == k) & (metrics.seed != 'mean')]
        pa = m[m.arm == a].set_index('seed').ap
        pb = m[m.arm == b].set_index('seed').ap
        return int(((pb - pa) > 0).sum()), int(len(pb))

    def fpr(a, view='all/sealed10', k=1):
        m = metrics[(metrics.view == view) & (metrics.horizon == k) & (metrics.seed != 'mean') & (metrics.arm == a)]
        return float(m.fpr.mean())

    def lookalike(a):
        x = pair[(pair.arm == a) & (pair.other == 'lookalike') & (pair.wording == 'sealed10') & (pair.subset == 'all')]
        return float(x.attack_beats_other.mean())

    def native_ok(a, b):
        if native is None or not len(native):
            return None
        r = native[native.contrast == f'{b} - {a}']
        return bool(len(r)) and bool((r.ci_high > 0).all())

    v = 'all/sealed10'
    out = {}
    d1 = diff('G', 'G-B1', v, 1)
    out['R1'] = dict(b1_minus_graph_k1=d1, criterion_a=bool(d1 and d1['ci_low'] > 0),
                     criterion_b_native=native_ok('G', 'G-B1'))
    p = diff('G-B1', 'G-B1-P', v, 1)
    out['R1']['augmented_b1_training'] = dict(diff=p, use_hn_para=bool(p and p['ci_low'] > 0))
    out['R1']['passed_experiment_part'] = bool(out['R1']['criterion_a'] and out['R1']['criterion_b_native'] is not False)
    cands = {}
    for c in ('CSK-B1-P', 'CSK-B1'):
        k1, k3, k5 = (diff('G-B1', c, v, k) for k in H)
        un = diff('G-B1', c, 'unseen-families/sealed10', 1)
        wins, n = seed_wins('G-B1', c, v, 1)
        crit = dict(
            a=bool(k1 and k1['ci_low'] > 0 and k1['ap'] >= 0.02),
            b=bool(k3 and k5 and k3['ci_high'] > 0 and k5['ci_high'] > 0),
            c=bool(wins >= 7), d=bool(un and un['ci_high'] > 0),
            e=bool(fpr(c) <= fpr('G-B1') + 0.005 and lookalike(c) >= lookalike('G-B1') - 0.02),
            f=native_ok('G-B1', 'CSK-B1'),
            g=None if latency is None else bool(latency.get('b1+unixcoder', {}).get('p95_over_b1_ms', 1e9) <= 100))
        cands[c] = dict(k1=k1, k3=k3, k5=k5, unseen_k1=un, seed_wins=f'{wins}/{n}', fpr=fpr(c), fpr_b1=fpr('G-B1'),
                        lookalike=lookalike(c), lookalike_b1=lookalike('G-B1'), criteria=crit,
                        passed=all(x is not False and x is not None for x in crit.values()) if crit['g'] is not None
                        else all(x is True for k, x in crit.items() if k != 'g') and 'pending g')
    out['R2'] = cands
    adopted = next((c for c in ('CSK-B1-P', 'CSK-B1') if cands[c]['passed'] is True), None)
    out['selected'] = dict(context='b1+unixcoder' if adopted else 'b1', encoder_arm=adopted,
                           b1_training_cohort='hn-para' if out['R1']['augmented_b1_training']['use_hn_para'] else 'hn-train')
    return out


# --------------------------------------------------------------------------------------------------------------------
# Tables


def main_tables(data: Path, karim: Path):
    OUT.mkdir(parents=True, exist_ok=True)
    lines = ['# Final context experiment: result tables', '',
             'Generated by `experiments/final_context/report.py`. AP of seed-averaged predictions (10 seeds); '
             'differences: group bootstrap, 95 % interval, * = excludes 0.', '']
    tr = training_table(data)
    tr.to_csv(OUT / 'training.csv', index=False)
    ev = S.out_dir(data) / 'eval-final'
    res = {}
    if (ev / 'metrics.csv').exists():
        m = pd.read_csv(ev / 'metrics.csv')
        b = pd.read_csv(ev / 'bootstrap.csv')
        pw = pd.read_csv(ev / 'pairwise.csv')
        m.to_csv(OUT / 'final_metrics.csv', index=False)
        b.to_csv(OUT / 'final_bootstrap.csv', index=False)
        pw.to_csv(OUT / 'final_pairwise.csv', index=False)
        mean = m[m.seed == 'mean']
        for title, views in [('Sealed wording (primary)', 'sealed10'), ('Familiar wording, same groups', 'familiar')]:
            lines += [f'## {title}: AP k = 1 / 3 / 5', '',
                      '| config | arm | all | core (no look-alikes) | attack vs look-alike | attack vs hard negative | seen families | unseen families |',
                      '|---|---|---|---|---|---|---|---|']
            for arm in ORDER:
                cells = []
                for view in ('all', 'core', 'attack-vs-lookalike', 'attack-vs-hard-negative', 'seen-families',
                             'unseen-families'):
                    x = mean[(mean.arm == arm) & (mean.view == f'{view}/{views}')].set_index('horizon').ap
                    cells.append(' / '.join(fmt(x.get(k)) for k in H))
                lines.append(f'| {CFG[arm]} | {arm} | ' + ' | '.join(cells) + ' |')
            lines.append('')
        lines += ['## Alerts at the frozen thresholds, all/sealed10 (seed mean): recall / precision / FPR', '',
                  '| arm | k = 1 | k = 3 | k = 5 |', '|---|---|---|---|']
        per = m[m.seed != 'mean']
        for arm in ORDER:
            cells = []
            for k in H:
                x = per[(per.arm == arm) & (per.view == 'all/sealed10') & (per.horizon == k)]
                cells.append(f'{x.recall.mean():.2f} / {x.precision.mean():.2f} / {x.fpr.mean():.4f}')
            lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
        lines += ['', '## Seed stability, all/sealed10, per-seed AP (mean ± SD; min)', '', '| arm | k = 1 | k = 3 | k = 5 |',
                  '|---|---|---|---|']
        for arm in ORDER:
            cells = []
            for k in H:
                x = per[(per.arm == arm) & (per.view == 'all/sealed10') & (per.horizon == k)].ap
                cells.append(f'{x.mean():.3f} ± {x.std():.3f}; {x.min():.3f}')
            lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
        lines += ['', '## Contrasts, all/sealed10 (b − a)', '', '| contrast | k = 1 | k = 3 | k = 5 |', '|---|---|---|---|']
        for a, bb in S.COMPARISONS:
            r = b[(b.view == 'all/sealed10') & (b.contrast == f'{bb} - {a}')].set_index('horizon')
            if len(r):
                lines.append(f'| {bb} − {a} | ' + ' | '.join(ci(r.loc[k]) for k in H if k in r.index) + ' |')
        lines += ['', '## Contrasts on other views, k = 1', '', '| contrast | ' + ' | '.join(
            ['sealed unseen families', 'sealed attack vs look-alike', 'sealed attack vs hard negative', 'familiar all'])
            + ' |', '|---|---|---|---|---|']
        for a, bb in S.COMPARISONS:
            cells = []
            for view in ('unseen-families/sealed10', 'attack-vs-lookalike/sealed10', 'attack-vs-hard-negative/sealed10',
                         'all/familiar'):
                r = b[(b.view == view) & (b.contrast == f'{bb} - {a}') & (b.horizon == 1)]
                cells.append(ci(r.iloc[0]) if len(r) else '–')
            lines.append(f'| {bb} − {a} | ' + ' | '.join(cells) + ' |')
        # wording gap
        lines += ['', '## Wording gap: AP(familiar) − AP(sealed) on the same groups', '', '| arm | k = 1 | k = 3 | k = 5 |',
                  '|---|---|---|---|']
        gap = []
        for arm in ORDER:
            f = mean[(mean.arm == arm) & (mean.view == 'all/familiar')].set_index('horizon').ap
            s = mean[(mean.arm == arm) & (mean.view == 'all/sealed10')].set_index('horizon').ap
            gap.append(dict(arm=arm, **{f'gap_{k}': f.get(k) - s.get(k) for k in H}))
            lines.append(f'| {arm} | ' + ' | '.join(f'{f.get(k) - s.get(k):+.3f}' for k in H) + ' |')
        pd.DataFrame(gap).to_csv(OUT / 'wording_gap.csv', index=False)
        # augmentation difference in differences
        lines += ['', '## Augmentation effect (k = 1 / 3 / 5, all/sealed10, seed-averaged AP)', '',
                  '| quantity | k = 1 | k = 3 | k = 5 |', '|---|---|---|---|']
        ap = lambda arm, k: float(mean[(mean.arm == arm) & (mean.view == 'all/sealed10') & (mean.horizon == k)].ap.iloc[0])
        for name, f in [('UniXcoder: CSK-B1-P − CSK-B1', lambda k: ap('CSK-B1-P', k) - ap('CSK-B1', k)),
                        ('MiniLM: SK-B1-P − SK-B1', lambda k: ap('SK-B1-P', k) - ap('SK-B1', k)),
                        ('steps-only control: G-B1-P − G-B1', lambda k: ap('G-B1-P', k) - ap('G-B1', k)),
                        ('UniXcoder diff-in-diff', lambda k: (ap('CSK-B1-P', k) - ap('CSK-B1', k)) - (ap('G-B1-P', k) - ap('G-B1', k))),
                        ('MiniLM diff-in-diff', lambda k: (ap('SK-B1-P', k) - ap('SK-B1', k)) - (ap('G-B1-P', k) - ap('G-B1', k)))]:
            lines.append(f'| {name} | ' + ' | '.join(f'{f(k):+.3f}' for k in H) + ' |')
        # pairwise discrimination
        lines += ['', '## Decisive-step discrimination: share of pairs where the attack scores higher (seed mean)', '',
                  '| arm | look-alike (sealed) | lineage-separable | content-separable | hard negative (sealed) | look-alike (familiar) |',
                  '|---|---|---|---|---|---|']
        for arm in ORDER:
            g = lambda other, wording, subset: pw[(pw.arm == arm) & (pw.other == other) & (pw.wording == wording)
                                                   & (pw.subset == subset)].attack_beats_other.mean()
            lines.append(f"| {arm} | {fmt(g('lookalike', 'sealed10', 'all'), 2)} | {fmt(g('lookalike', 'sealed10', 'before'), 2)} | "
                         f"{fmt(g('lookalike', 'sealed10', 'after'), 2)} | {fmt(g('hard_negative', 'sealed10', 'all'), 2)} | "
                         f"{fmt(g('lookalike', 'familiar', 'all'), 2)} |")
        res.update(metrics=m, boot=b, pair=pw)
        # the research line in order (earlier milestones from their reports; their cohorts differ from w10-final)
        earlier = [('W7', 'graph only, scripted-trained (hn-final)', 0.034), ('W8', 'frozen MiniLM messages (hn-final)', 0.063),
                   ('W8', 'A + B1: hard negatives + binding (hn-final)', 0.566),
                   ('W9', 'B1 + UniXcoder structured (hn-final, scored twice)', 0.582)]
        jrows = [dict(week=w, label=l, ap_k1=a, color='#8f8e8a') for w, l, a in earlier]
        for arm in ('G', 'G-B1', 'CSK-B1', 'CSK-B1-P'):
            x = mean[(mean.arm == arm) & (mean.view == 'all/sealed10') & (mean.horizon == 1)]
            if len(x):
                jrows.append(dict(week='W10', label=f'{arm} (fresh sealed w10-final, sealed wording)',
                                  ap_k1=float(x.ap.iloc[0]), color='#2a78d6'))
        pd.DataFrame(jrows).to_csv(OUT / 'journey.csv', index=False)
    # internal (development view)
    iv = S.out_dir(data) / 'eval-internal'
    if (iv / 'metrics.csv').exists():
        mi = pd.read_csv(iv / 'metrics.csv')
        mi.to_csv(OUT / 'internal_metrics.csv', index=False)
        mm = mi[mi.seed == 'mean']
        lines += ['', '## Internal view (hn-para test partition; development only), AP k = 1 / 3 / 5', '',
                  '| arm | familiar | paraphrase bank B |', '|---|---|---|']
        for arm in ORDER:
            cells = [' / '.join(fmt(mm[(mm.arm == arm) & (mm.view == f'all/{w}')].set_index('horizon').ap.get(k)) for k in H)
                     for w in ('familiar', 'paraphrase-B')]
            lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
    # native
    nat = None
    if all((S.run_dir(data, 'native', a, 16) / 'summary.json').exists() for a in S.NATIVE_ARMS):
        nat = native_bootstrap(data, karim, [('G', 'G-B1'), ('G-B1', 'CSK-B1'), ('G-B1', 'SK-B1'), ('G', 'CSK-B1')])
        nat.to_csv(OUT / 'native_bootstrap.csv', index=False)
        lines += ['', '## Native cohort (Hassan): AP k = 1 / 3 / 5 (augmentation not applicable; B1 is zero on every row)', '',
                  '| arm | test | held-out family |', '|---|---|---|']
        for arm in S.NATIVE_ARMS:
            cells = []
            for part in ('test', 'heldout_family'):
                x = nat[(nat.arm == arm) & (nat.contrast == '') & (nat.partition == part)].set_index('horizon').ap
                cells.append(' / '.join(fmt(x.get(k)) for k in H))
            lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
        lines += ['', '| contrast | partition | k = 1 | k = 3 | k = 5 |', '|---|---|---|---|---|']
        for c in nat[nat.contrast != ''].contrast.unique():
            for part in ('test', 'heldout_family'):
                r = nat[(nat.contrast == c) & (nat.partition == part)].set_index('horizon')
                if len(r):
                    lines.append(f'| {c} | {part} | ' + ' | '.join(ci(r.loc[k]) for k in H) + ' |')
    # costs
    if len(tr):
        lines += ['', '## Training cost per seed (10 seeds)', '', '| cohort | arm | seconds (mean) | peak GPU GiB | parameters | train rows |',
                  '|---|---|---|---|---|---|']
        for (c, a), g in tr.groupby(['cohort', 'arm']):
            lines.append(f'| {c} | {a} | {g.wall_seconds.mean():.0f} | {g.peak_gpu_gib.max():.2f} | {int(g.parameters.iloc[0]):,} | '
                         f'{int(g.train_rows.iloc[0]) if g.train_rows.notna().all() else "–"} |')
    latency = None
    lat = S.out_dir(data) / 'integration' / 'latency.json'
    if lat.exists():
        latency = json.loads(lat.read_text())['contexts']
        (OUT / 'latency.json').write_text(lat.read_text())
        lines += ['', '## End-to-end pipeline latency per decision step (ms)', '',
                  '| context | median | p95 | p95 over B1 | peak extra GPU MiB | time share (graph / features / B1 / context / model) |',
                  '|---|---|---|---|---|---|']
        for c, v in latency.items():
            s = v['share']
            lines.append(f"| {c} | {v['per_step_ms_median']:.1f} | {v['per_step_ms_p95']:.1f} | {fmt(v['p95_over_b1_ms'], 1)} | "
                         f"{v['peak_gpu_mib']:.0f} | {s.get('graph', 0):.2f} / {s.get('features', 0):.2f} / "
                         f"{s.get('binding', 0):.2f} / {s.get('context', 0):.2f} / {s.get('model', 0):.2f} |")
    if 'boot' in res:
        decision = decide(res['boot'], res['metrics'], res['pair'], nat, latency)
        (OUT / 'decision.json').write_text(json.dumps(decision, indent=1, default=float))
        lines += ['', '## Pre-registered decision', '', '```json', json.dumps(decision['selected'], indent=1), '```']
        for c, v in decision['R2'].items():
            lines.append(f"- {c}: criteria {v['criteria']}, seed wins {v['seed_wins']}, passed: {v['passed']}")
    (OUT.parent / 'tables.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--karim', type=Path, default=None)
    parser.add_argument('--data', type=Path, default=stores.DATA)
    a = parser.parse_args()
    main_tables(a.data, Path(a.karim or S.default_karim()).resolve())
