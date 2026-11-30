"""Render the report tables of the Week 9 encoder study from ``results/`` (no number is typed by hand).

    python experiments/context_encoders/tables.py      # writes docs/week9/context-encoders/results/tables.md
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / 'docs' / 'week9' / 'context-encoders' / 'results'
NAME = {'G': 'Graph only (G)', 'M': 'MiniLM, messages (M)', 'SH': 'Structured hashing (SH)',
        'SK': 'MiniLM, structured KV (SK)', 'CM': 'UniXcoder, messages (CM)', 'CSK': 'UniXcoder, structured KV (CSK)',
        'LSK': 'ModernLogBERT, structured KV (LSK)', 'CSJ': 'UniXcoder, structured JSON (CSJ)',
        'LSJ': 'ModernLogBERT, structured JSON (LSJ)', 'PSK': 'mpnet, structured KV (PSK)',
        'G-B1': 'Graph only + B1', 'SH-B1': 'Structured hashing + B1', 'LSK-B1': 'ModernLogBERT KV + B1',
        'CSK-B1': 'UniXcoder KV + B1', 'CM-B1': 'UniXcoder messages + B1'}
ORDER = ['G', 'M', 'SH', 'SK', 'CM', 'CSK', 'LSK', 'G-B1', 'SH-B1', 'CSK-B1', 'LSK-B1']


def f(x, d=3):
    return '—' if x is None or (isinstance(x, float) and np.isnan(x)) else f'{x:.{d}f}'


def own_table(m, cohort, part):
    d = m[(m.cohort == cohort) & (m.partition == part)]
    rows = ['| Representation | AP k=1 | AP k=3 | AP k=5 | AUROC k=3 | Precision k=3 | Recall k=3 | FPR k=3 | Seeds |',
            '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for a in [a for a in ORDER if a in set(d.arm)]:
        r = d[d.arm == a].set_index('horizon')
        ap = ' | '.join(f"{f(r.loc[k, 'ap_mean'])} ± {f(r.loc[k, 'ap_std'])}" for k in (1, 3, 5))
        rows.append(f"| {NAME.get(a, a)} | {ap} | {f(r.loc[3, 'auroc_mean'])} | {f(r.loc[3, 'precision_mean'])} | "
                    f"{f(r.loc[3, 'recall_mean'])} | {f(r.loc[3, 'fpr_mean'])} | {int(r.loc[3, 'seeds'])} |")
    return '\n'.join(rows)


def boot_table(b, cohort, part, versus):
    d = b[(b.cohort == cohort) & (b.partition == part) & (b.versus == versus)]
    rows = [f'| Arm − {versus} | k=1 | k=3 | k=5 |', '|---|---|---|---|']
    for a in [a for a in ORDER if a in set(d.arm)]:
        r = d[d.arm == a].set_index('horizon')
        rows.append(f'| {a} | ' + ' | '.join(
            f"{r.loc[k, 'diff']:+.3f} [{r.loc[k, 'ci_low']:+.3f}, {r.loc[k, 'ci_high']:+.3f}]{'*' if r.loc[k, 'sign'] != '0' else ''}"
            for k in (1, 3, 5)) + ' |')
    return '\n'.join(rows)


def paired_table(p, cohort, part, k=1):
    d = p[(p.cohort == cohort) & (p.partition == part) & (p.horizon == k)]
    rows = [f'| Arm | − G | − M | − SH | − SK | − CM | − G-B1 |', '|---|---|---|---|---|---|---|']
    for a in [a for a in ORDER if a in set(d.arm)]:
        cells = []
        for ref in ('G', 'M', 'SH', 'SK', 'CM', 'G-B1'):
            r = d[(d.arm == a) & (d.versus == ref)]
            cells.append('—' if not len(r) else
                         f"{r.iloc[0].diff_mean:+.3f} [{r.iloc[0].ci_low:+.3f}, {r.iloc[0].ci_high:+.3f}], {int(r.iloc[0].wins)}/{int(r.iloc[0].seeds)}")
        rows.append(f'| {a} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(rows)


def eval_table(name, views):
    p = RES / f'eval_{name}_metrics.csv'
    if not p.exists():
        return f'_({name} not scored yet)_'
    m = pd.read_csv(p)
    out = []
    per = m[m.seed != 'mean']
    for view in views:
        d = m[(m.view == view) & (m.seed == 'mean')]
        s = per[per.view == view]
        rows = [f'**{view}** (AP of seed-averaged predictions; seed SD in brackets)', '',
                '| Arm | AP k=1 | AP k=3 | AP k=5 | AUROC k=1 | FPR k=1 |', '|---|---:|---:|---:|---:|---:|']
        for a in [a for a in ORDER + sorted(set(d.arm) - set(ORDER)) if a in set(d.arm)]:
            r = d[d.arm == a].set_index('horizon')
            sd = s[s.arm == a].groupby('horizon').ap.std()
            rows.append(f"| {NAME.get(a, a)} | " + ' | '.join(f"{f(r.loc[k, 'ap'])} ({f(sd.get(k), 3)})" for k in (1, 3, 5))
                        + f" | {f(r.loc[1, 'auroc'])} | {f(r.loc[1, 'fpr'])} |")
        out.append('\n'.join(rows))
    return '\n\n'.join(out)


def eval_boot(name, view, pairs):
    p = RES / f'eval_{name}_bootstrap.csv'
    if not p.exists():
        return ''
    b = pd.read_csv(p)
    extra = RES / f'eval_{name}_bootstrap_extra.csv'
    if extra.exists():
        b = pd.concat([b, pd.read_csv(extra)])
    b = b[(b.view == view) & b.contrast.notna() & (b.contrast != '')].drop_duplicates(['view', 'horizon', 'contrast'])
    rows = [f'| Contrast ({view}) | k=1 | k=3 | k=5 |', '|---|---|---|---|']
    for c in pairs:
        r = b[b.contrast == c].set_index('horizon')
        if not len(r):
            continue
        rows.append(f'| {c} | ' + ' | '.join(
            f"{r.loc[k, 'ap']:+.3f} [{r.loc[k, 'ci_low']:+.3f}, {r.loc[k, 'ci_high']:+.3f}]"
            f"{'*' if r.loc[k, 'ci_low'] > 0 or r.loc[k, 'ci_high'] < 0 else ''}" for k in (1, 3, 5)) + ' |')
    return '\n'.join(rows)


def pairwise_table():
    p = RES / 'eval_final_pairwise.csv'
    if not p.exists():
        return ''
    w = pd.read_csv(p)
    g = w.groupby(['arm', 'slot']).attack_beats_lookalike.mean().unstack()
    cols = [c for c in ('all', 'before', 'after', 'family:memory_relay_coordinator', 'family:file_relay_writer') if c in g]
    rows = ['| Arm | ' + ' | '.join(cols) + ' |', '|---|' + '---:|' * len(cols)]
    for a in [a for a in ORDER if a in g.index]:
        rows.append(f'| {a} | ' + ' | '.join(f(g.loc[a, c]) for c in cols) + ' |')
    return '\n'.join(rows)


def cost_tables():
    out = []
    be = RES / 'bench_encoders.json'
    if be.exists():
        rows = ['| Encoder | Params (M) | Dim | Load (s) | Throughput, texts/s (batch 32 / 128 / 512) | bf16 texts/s | Latency 1 input p50 / p95 (ms) | Peak GPU (MiB) | max cosine dev. bf16 |',
                '|---|---:|---:|---:|---|---:|---|---:|---:|']
        for r in json.loads(be.read_text()):
            t = r['throughput']
            thr = ' / '.join(f"{t[k]:.0f}" for k in ('32', '128', '512')) if '32' in t else f"{t['all']:.0f} (CPU)"
            rows.append(f"| {r['encoder']} | {r['parameters'] / 1e6:.1f} | {r['dim']} | {r['load_seconds']:.1f} | {thr} | "
                        f"{t.get('bf16_128', float('nan')):.0f} | {r['latency_ms_p50']:.2f} / {r['latency_ms_p95']:.2f} | "
                        f"{r['peak_gpu_mib']:.0f} | {f(r['bf16_max_cos_dev'], 5) if r['bf16_max_cos_dev'] is not None else '—'} |")
        out.append('\n'.join(rows))
    c = pd.read_csv(RES / 'costs.csv')
    rows = ['| Cohort | Arm | Train s/seed (mean ± SD) | Peak GPU (MiB) | GPU util. (%) | Model params | Context dim |',
            '|---|---|---:|---:|---:|---:|---:|']
    for _, r in c.iterrows():
        rows.append(f"| {r.cohort} | {r.arm} | {r.train_seconds_mean:.0f} ± {r.train_seconds_sd:.0f} | {r.peak_gpu_mib_max:.0f} | "
                    f"{r.gpu_util_mean:.0f} | {int(r.parameters):,} | {int(r.ctx_dim)} |")
    out.append('\n'.join(rows))
    bi = RES / 'bench_inference.json'
    if bi.exists():
        rows = ['| Arm | Single-graph latency p50 / p95 (ms) | Batched (ms per graph) |', '|---|---|---:|']
        for r in json.loads(bi.read_text()):
            rows.append(f"| {r['arm']} | {r['latency_ms_p50']:.2f} / {r['latency_ms_p95']:.2f} | {r['batch_ms_per_graph']:.3f} |")
        out.append('\n'.join(rows))
    return '\n\n'.join(out)


def main():
    m = pd.read_csv(RES / 'own_cohort_metrics.csv')
    b = pd.read_csv(RES / 'group_bootstrap.csv')
    p = pd.read_csv(RES / 'paired_seed_diffs.csv')
    s = []
    for cohort, part in (('native', 'test'), ('native', 'heldout_family'), ('scripted', 'test'), ('hn-train', 'test')):
        if not len(m[(m.cohort == cohort) & (m.partition == part)]):
            continue
        s.append(f'### {cohort} · {part} (mean ± SD over seeds 7–16)\n\n' + own_table(m, cohort, part))
        for ref in ('G', 'M', 'SH', 'SK', 'CM'):
            if len(b[(b.cohort == cohort) & (b.partition == part) & (b.versus == ref)]):
                s.append(f'Group bootstrap, seed-averaged predictions, {cohort} {part} (* = 95 % interval excludes 0):\n\n'
                         + boot_table(b, cohort, part, ref))
        s.append(f'Paired per-seed AP difference at k = 1, {cohort} {part} (mean [95 % t-interval], seeds won):\n\n'
                 + paired_table(p, cohort, part))
    s.append('### Unseen wording (scripted-trained models, frozen)\n\n' + eval_table('unseen', ['all/familiar', 'all/unseen', 'attack-vs-lookalike/unseen']))
    for view in ('all/familiar', 'all/unseen'):
        s.append(eval_boot('unseen', view, ['M - G', 'SH - G', 'SK - G', 'CM - G', 'CSK - G', 'LSK - G', 'CM - M', 'CSK - M',
                                            'CSK - SH', 'LSK - SH', 'SH - M', 'CSK - SK', 'CSK - CM', 'LSK - SK']))
    s.append('### Sealed counterbalanced hard negatives (hn-train models, frozen, scored once)\n\n'
             + eval_table('final', ['all', 'attack-vs-lookalike', 'unseen-families', 'family/memory_relay_coordinator']))
    for view in ('all', 'attack-vs-lookalike', 'unseen-families'):
        s.append(eval_boot('final', view, ['M - G', 'SH - G', 'SK - G', 'CM - G', 'CSK - G', 'LSK - G', 'CSK - M', 'CSK - SH',
                                           'CSK - SK', 'CSK - CM', 'CM - M', 'G-B1 - G', 'SH-B1 - G-B1', 'LSK-B1 - G-B1',
                                           'CSK-B1 - G-B1', 'LSK-B1 - LSK', 'CSK-B1 - CSK', 'SH-B1 - SH']))
    s.append('Attack ranked above its own look-alike at the decisive step (0.5 = chance; mean over seeds):\n\n' + pairwise_table())
    s.append('### Costs\n\n' + cost_tables())
    (RES / 'tables.md').write_text('\n\n'.join(x for x in s if x) + '\n', encoding='utf-8')
    print(f'wrote {RES / "tables.md"}')


if __name__ == '__main__':
    main()
