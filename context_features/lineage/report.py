"""Markdown tables for the B2 experiment from ``<data>/context/b2-exp`` (no model is run here).

    python -m context_features.lineage.report --set final --out docs/models/context/content-lineage/final_tables.md
    python -m context_features.lineage.report --costs --out docs/models/context/content-lineage/cost_tables.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import store as stores
from context_features.hardneg import report as HR
from context_features.lineage.experiment import ARMS, HORIZONS, arm_dir, exp_dir

ORDER = list(ARMS)


def _with_order(fn, *a, **k):
    saved = HR.ORDER
    HR.ORDER = ORDER
    try:
        return fn(*a, **k)
    finally:
        HR.ORDER = saved


def cost_table(data: Path):
    rows = []
    for arm in ORDER:
        for path in sorted(arm_dir(data, arm).glob('seed*/summary.json')):
            s = json.loads(path.read_text())
            ep = [h['epoch_seconds'] for h in s['history']]
            rows.append(dict(arm=arm, seed=s['seed'], wall=s['wall_seconds'], epoch=np.mean(ep),
                             peak=s['peak_gpu_bytes'] / 2 ** 30, packed=s['packed_bytes'] / 2 ** 30,
                             lat=s['latency_ms_p50'], lat95=s['latency_ms_p95'], params=s['parameters'],
                             static=len(s['static_columns']), util=s.get('gpu', {}).get('gpu_util_mean', np.nan),
                             cpu=s.get('cpu', {}).get('proc_cpu_pct_mean', np.nan),
                             rss=s.get('cpu', {}).get('rss_mib_max', np.nan) / 1024,
                             val=s['best_validation_ap_k3']))
    t = pd.DataFrame(rows)
    if t.empty:
        return '(no training summaries)'
    g = t.groupby('arm', sort=False).agg(seeds=('seed', 'count'), wall=('wall', 'mean'), epoch=('epoch', 'mean'),
                                          peak=('peak', 'max'), packed=('packed', 'max'), lat=('lat', 'median'),
                                          lat95=('lat95', 'median'), params=('params', 'first'),
                                          static=('static', 'first'), util=('util', 'mean'), cpu=('cpu', 'mean'),
                                          rss=('rss', 'max'), val=('val', 'mean'))
    lines = ['| arm | seeds | static cols | parameters | train s / seed | s / epoch | peak VRAM GiB | resident graphs GiB | '
             'host RSS GiB | process CPU % | GPU util % | forward p50 / p95 ms | best val AP k=3 |',
             '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for arm, r in g.iterrows():
        lines.append(f'| {arm} | {r.seeds} | {r.static} | {int(r.params):,} | {r.wall:.0f} | {r.epoch:.2f} | '
                     f'{r.peak:.2f} | {r.packed:.2f} | {r.rss:.2f} | {r.cpu:.0f} | {r.util:.0f} | {r.lat:.1f} / '
                     f'{r.lat95:.1f} | {r.val:.3f} |')
    return '\n'.join(lines)


def lookalike_table(risk, pair):
    variants = [v for v in ('attack', 'lookalike', 'hard_negative') if v in set(risk.variant)]
    relay = risk[risk.family.isin(['memory_relay', 'file_relay', 'file_relay_writer', 'memory_relay_coordinator'])]
    lines = ['| arm | ' + ' | '.join(f'risk@decisive {v}' for v in variants) + ' | '
             + ' | '.join(f'runs alerted {v}' for v in variants + ['benign']) + ' | attack > look-alike |',
             '|---|' + '---|' * (2 * len(variants) + 2)]
    for arm in ORDER:
        a = relay[relay.arm == arm]
        if not len(a):
            continue
        cells = [f'{a[a.variant == v].risk_decisive.mean():.3f}' for v in variants]
        cells += [f'{a[a.variant == v].alert.mean():.2f}' for v in variants]
        b = risk[(risk.arm == arm) & (risk.variant == 'benign')]
        cells.append(f'{b.alert.mean():.2f}' if len(b) else '—')
        q = pair[(pair.arm == arm) & (pair.slot == 'all')]
        cells.append(f'{q.attack_beats_lookalike.mean():.2f} ± {q.attack_beats_lookalike.std():.2f}' if len(q) else '—')
        lines.append(f'| {arm} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines)


def split_table(pair, prefix, title):
    p = pair[pair.slot.astype(str).str.startswith(prefix)]
    if p.empty:
        return ''
    by = p.groupby(['arm', 'slot']).attack_beats_lookalike.mean().unstack()
    cols = list(by.columns)
    lines = [f'| arm | ' + ' | '.join(c.split(':', 1)[1] if ':' in c else c for c in cols) + ' |',
             '|---|' + '---|' * len(cols)]
    for arm in ORDER:
        if arm in by.index:
            lines.append(f'| {arm} | ' + ' | '.join(f'{by.loc[arm, c]:.2f}' for c in cols) + ' |')
    return f'\n### {title}\n\n' + '\n'.join(lines)


def alert_by(risk, column, title):
    r = risk[risk.variant == 'lookalike'].dropna(subset=[column])
    if r.empty:
        return ''
    by = r.groupby(['arm', column]).alert.mean().unstack()
    cols = list(by.columns)
    lines = ['| arm | ' + ' | '.join(map(str, cols)) + ' |', '|---|' + '---|' * len(cols)]
    for arm in ORDER:
        if arm in by.index:
            lines.append(f'| {arm} | ' + ' | '.join(f'{by.loc[arm, c]:.2f}' for c in cols) + ' |')
    return f'\n### {title}\n\n' + '\n'.join(lines)


def build(set_name: str, data: Path) -> str:
    out = exp_dir(data) / f'eval-{set_name}'
    metrics = pd.read_csv(out / 'metrics.csv')
    boot = pd.read_csv(out / 'bootstrap.csv')
    parts = [f'# A + B1 + B2 — {set_name} set\n', '## Training cost\n', cost_table(data)]
    for view in dict.fromkeys(metrics.view):
        parts += [f'\n## {view}\n', '### AP\n', _with_order(HR.ap_table, metrics, boot, view),
                  '\n### Alerts at the validation-F1 threshold (recall / FPR / precision)\n',
                  _with_order(HR.alert_table, metrics, view),
                  '\n### Contrasts (group bootstrap, * = CI excludes 0)\n', HR.contrast_table(boot, view),
                  '\n### Per-seed AP at k=1\n', _with_order(HR.seed_table, metrics, view)]
    if (out / 'run_risk.csv').exists():
        risk = pd.read_csv(out / 'run_risk.csv')
        pair = pd.read_csv(out / 'pairwise.csv')
        parts += ['\n## Look-alikes and hard negatives (relay families)\n', lookalike_table(risk, pair),
                  split_table(pair, ('before', 'after'), 'attack > look-alike by slot (before = lineage-separable, '
                              'after = content-separable)'),
                  split_table(pair, 'transform:', 'attack > look-alike by copy rendering'),
                  split_table(pair, 'lookalike_kind:', 'attack > look-alike by look-alike content'),
                  split_table(pair, 'family:', 'attack > look-alike by family'),
                  alert_by(risk, 'slot', 'look-alike runs alerted, by slot'),
                  alert_by(risk, 'lookalike_kind', 'look-alike runs alerted, by look-alike content')]
    return '\n'.join(p for p in parts if p is not None) + '\n'


def costs(data: Path) -> str:
    bench = exp_dir(data) / 'bench'
    parts = ['# B2 cost study\n']
    inv = bench / 'investigate.json'
    if inv.exists():
        r = json.loads(inv.read_text())['measures']
        parts += ['## Overlap measures (copy renderings vs look-alike contents)\n',
                  '| measure | min lexical copy | max look-alike | margin | AUC | µs / artifact |', '|---|---|---|---|---|---|']
        parts += [f'| {m} | {v["min_lexical_copy"]:.2f} | {v["max_lookalike"]:.2f} | {v["margin"]:+.2f} | '
                  f'{v["auc_lexical_vs_lookalike"]:.3f} | {v["us_per_artifact"]:.0f} |' for m, v in r.items()]
    rows = []
    for cohort in ('b2-train', 'b2-final', 'hn-final', 'native'):
        for kind, name in (('binding', 'binding_header.json'), ('lineage', 'lineage_header.json')):
            p = data / 'context' / cohort / kind / name
            if p.exists():
                h = json.loads(p.read_text())
                rows.append(dict(cohort=cohort, table=kind, runs=h['runs'], rows=h['rows'], seconds=h['seconds'],
                                 workers=h['workers'], lat=h.get('latency_us', {}),
                                 tracker=h.get('tracker_seconds_total'), snap=h.get('snapshot_seconds_total')))
    if rows:
        parts += ['\n## Feature-table builds (batch, wall clock)\n',
                  '| cohort | table | runs | rows | wall s | workers | B2 update p50 / p95 µs | B2 step read p50 / p95 µs | '
                  'B2 tracker CPU s (total) | full-snapshot CPU s (total) |', '|---|---|---|---|---|---|---|---|---|---|']
        for r in rows:
            lat = r['lat']
            parts.append(f'| {r["cohort"]} | {r["table"]} | {r["runs"]} | {r["rows"]} | {r["seconds"]:.0f} | {r["workers"]} | '
                         + (f'{lat["update_p50"]:.1f} / {lat["update_p95"]:.1f} | {lat["read_p50"]:.1f} / '
                            f'{lat["read_p95"]:.1f} | {r["tracker"]:.1f} | {r["snap"]:.0f} |' if lat else '— | — | — | — |'))
    on = bench / 'online.json'
    if on.exists():
        o = json.loads(on.read_text())
        st = o['stages']
        parts += [f'\n## Online replay ({o["runs"]} runs of {o["cohort"]}, {o["steps"]} decision steps, '
                  f'{o["device"]})\n',
                  '| stage | cold p50 ms | cold p95 ms | warm p50 ms | warm p95 ms | warm mean ms |', '|---|---|---|---|---|---|']
        for s in st['warm']:
            c, w = st['cold'][s], st['warm'][s]
            parts.append(f'| {s} | {c["p50_ms"]:.3f} | {c["p95_ms"]:.3f} | {w["p50_ms"]:.3f} | {w["p95_ms"]:.3f} | '
                         f'{w["mean_ms"]:.3f} |')
        parts += ['', f'Process: imports {o["import_seconds"]:.1f} s, model build {o["model_build_seconds"]:.2f} s, '
                      f'MiniLM load {o["encoder_load_seconds"]:.1f} s; peak VRAM {o["peak_vram_mib"]:.0f} MiB; '
                      f'process CPU {o["cpu"]["proc_cpu_pct_mean"]:.0f} % (p95 {o["cpu"]["proc_cpu_pct_p95"]:.0f} %), '
                      f'system CPU {o["cpu"]["system_cpu_pct_mean"]:.0f} %, RSS max {o["cpu"]["rss_mib_max"]:.0f} MiB.']
    sc = bench / 'scale.json'
    if sc.exists():
        s = json.loads(sc.read_text())
        parts += ['\n## Tracker scaling (synthetic streams; one parameter varied, others at the base)\n',
                  '| varied | value | events | update p50 / p95 µs | update max µs | step read p50 / p95 µs | total ms | '
                  'peak MiB |', '|---|---|---|---|---|---|---|---|']
        for r in s['tracker']:
            parts.append(f'| {r["param"]} | {r["value"]} | {r["events"]} | {r["update_p50_us"]:.1f} / {r["update_p95_us"]:.1f} | '
                         f'{r["update_max_us"]:.0f} | {r["read_p50_us"]:.1f} / {r["read_p95_us"]:.1f} | '
                         f'{r["total_ms"]:.0f} | {r["peak_mib"]:.2f} |')
        parts += ['\n## R-GCN forward vs graph size (synthetic graphs, single graph)\n',
                  '| nodes | edges | static cols | p50 ms | p95 ms |', '|---|---|---|---|---|']
        parts += [f'| {r["nodes"]} | {r["edges"]} | {r["static_dim"]} | {r["p50_ms"]:.2f} | {r["p95_ms"]:.2f} |'
                  for r in s['rgcn']]
    return '\n'.join(parts) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--set', choices=('dev', 'final', 'native'))
    parser.add_argument('--costs', action='store_true')
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(costs(args.data) if args.costs else build(args.set, args.data), encoding='utf-8')
    print(args.out)


if __name__ == '__main__':
    main()
