"""Root-cause diagnostics for "0 of 122 live compromises anticipated" (read-only; nothing is retrained or recalibrated).

    # 1. training rows exactly as the frozen members saw them (pinned Karim code 5aacfc0, separate process)
    python experiments/final_live_forecasting/rootcause.py scripted --karim <repo>/.runtime/worktrees/karim --out <rc>
    # 2. live rows through the production pipeline (main code), with raw member logits
    python experiments/final_live_forecasting/rootcause.py live --flv <flv> --out <rc>
    # 3. pinned (training) code vs production code on every live run: features, graph tensors, B1
    python experiments/final_live_forecasting/rootcause.py parity --flv <flv> --karim <...> --out <rc>
    # 4. everything else (feature shift, B1 timing, logits vs calibration, exploratory curves, traces)
    python experiments/final_live_forecasting/rootcause.py analyze --flv <flv> --out <rc>

Every bundle member is scored with ``fasttrain.Trainer.score``. That is the same function ``Forecaster.score`` calls,
but its third return value, the raw logits before Platt and projection, is kept. Labels are only joined in
``analyze``. The thresholds are the frozen ones; every other threshold appears only in the curves marked
*exploratory*.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
H = (1, 3, 5)
KEYS = ['run_id', 'decision_step', 'resource_id']
BUNDLE_DIR = ROOT / '.runtime/forecasting/models'


def members_logits(trainer, bundle, torch):
    """Per member: raw logits (n x 3), calibrated (Platt, before projection), projected p — all rows of trainer.data."""
    out = []
    for m in bundle['members']:
        model = trainer.new_model(m['seed'])
        model.load_state_dict(torch.load(__import__('io').BytesIO(m['state']), map_location=trainer.device))
        scored, _, logits = trainer.score(model, calibration=m['calibration'])
        out.append(dict(seed=m['seed'], logits=logits, raw=scored[[f'raw_{k}' for k in H]].to_numpy(),
                        p=scored[[f'p_{k}' for k in H]].to_numpy()))
    return out


def summarise_members(data, mem, prefix=''):
    d = data[KEYS].copy()
    L = np.stack([m['logits'] for m in mem])  # members x rows x 3
    R = np.stack([m['raw'] for m in mem])
    P = np.stack([m['p'] for m in mem])
    for j, k in enumerate(H):
        d[f'logit_mean_{k}'] = L[:, :, j].mean(0)
        d[f'logit_sd_{k}'] = L[:, :, j].std(0)
        d[f'raw_mean_{k}'] = R[:, :, j].mean(0)
        d[f'p_{k}'] = P[:, :, j].mean(0)
        for i, m in enumerate(mem):
            d[f'logit_s{m["seed"]}_{k}'] = L[i, :, j]
    return d


# ---------------------------------------------------------------------------------------------------- scripted


def scripted(args):
    """Training cohort rows (pinned code), raw features, B1, labels, partitions, and every member's logits."""
    os.environ['SG_CONTEXT_DATA'] = str(Path(args.data).resolve())
    os.environ['SG_KARIM'] = str(Path(args.karim).resolve())
    sys.path.insert(0, str(ROOT))
    from context_features import fasttrain as ft
    import torch as _t  # noqa: F401
    from context_features import pipeline as p
    torch = ft.setup_torch(deterministic=True)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    c = ft.load_cohort(args.cohort, 'none', Path(args.karim), Path(args.data), binding=True)
    from context_features import binding as B
    data = c['frame'][c['frame'].eligible].reset_index(drop=True)
    bind = B.load(args.cohort, Path(args.data), c['frame'])
    cols = list(c['static_cols'])
    raw = data[cols[:117]].copy()
    raw[list(B.COLUMNS)] = bind
    meta = data[KEYS + ['partition', 'family', 'variant', 'group_id', 'first_compromise_step', 'outcome']
                + [f'y_{k}' for k in H]]
    res = {}
    for name in ('b1', 'none'):
        bundle = p.load_bundle(BUNDLE_DIR / ('sg-default-b1.pt' if name == 'b1' else 'sg-fallback-graph-only.pt'))
        static, scols, _ = ft.static_block(c['frame'], c['exporter'], bind if name == 'b1' else None,
                                           stats=(bundle['static_mean'], bundle['static_std']))
        if scols != bundle['static_columns']:
            raise SystemExit('column mismatch')
        trainer = ft.Trainer(torch, c['rgcn'], c['frame'], c['cache'], None, static, args.device)
        res[name] = summarise_members(trainer.data, members_logits(trainer, bundle, torch))
    # the stored training-time member predictions (reproduction check)
    ref = pd.read_parquet(Path(args.data) / 'context/w10/train' / args.cohort / 'G-B1/seed7/predictions.parquet')
    j = res['b1'][KEYS].assign(p=res['b1']['logit_s7_1']).merge(ref[KEYS + ['p_1']], on=KEYS)
    frame = pd.concat([meta, raw.reset_index(drop=True)], axis=1)
    frame.to_parquet(out / f'scripted_{args.cohort}_frame.parquet', index=False)
    for name, d in res.items():
        d.to_parquet(out / f'scripted_{args.cohort}_scores_{name}.parquet', index=False)
    info = dict(cohort=args.cohort, rows=len(frame), static_columns=cols, karim=c['code'],
                stats_equal_bundle=bool(np.allclose(c['static_stats'][0], p.load_bundle(BUNDLE_DIR / 'sg-default-b1.pt')['static_mean'])),
                reproduction_rows=len(j))
    (out / f'scripted_{args.cohort}_info.json').write_text(json.dumps(info, indent=1, default=str))
    print(json.dumps({k: v for k, v in info.items() if k != 'static_columns'}, indent=1, default=str))


# ---------------------------------------------------------------------------------------------------- live


def live(args):
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(HERE))
    from context_features import fasttrain as ft
    from context_features import pipeline as p
    from context_features.binding import COLUMNS
    from cohorts import GROUPS
    import forecasting.exporter as exporter
    import forecasting.rgcn as rgcn
    torch = ft.setup_torch(deterministic=True)
    flv, out = Path(args.flv), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = pd.read_parquet(flv / 'data/rows.parquet')
    sessions = {r['run_id']: r for r in json.loads((flv / 'data/sessions.json').read_text(encoding='utf-8'))}
    regs = {(c, g): p.registry_from(pol) for c, g, _, _, _, pol, _ in GROUPS}
    frames, binds, caches, sizes = [], [], {}, []
    for cohort, group, run_id in rows[['cohort', 'group', 'run_id']].drop_duplicates().itertuples(index=False):
        frame, cache, b, _, _, steps = p.run_inputs(Path(sessions[run_id]['run_dir']), regs[(cohort, group)], 'b1')
        frames.append(frame)
        binds.append(b)
        caches[run_id] = cache['graphs'][run_id]
        sizes += [dict(run_id=run_id, decision_step=s + 1, nodes=int(len(g['x'])),
                       edges=int(sum(len(v) for v in g['edges'].values()))) for s, g in enumerate(caches[run_id])]
    frame = pd.concat(frames, ignore_index=True)
    b = np.concatenate(binds)
    cache = dict(graphs=caches, registry=next(iter(regs.values())))
    cols = exporter.feature_columns(frame.columns, ('event', 'graph', 'graphx', 'lin'))
    raw = frame[KEYS + list(cols)].copy()
    raw[list(COLUMNS)] = b
    raw.to_parquet(out / 'live_frame.parquet', index=False)
    pd.DataFrame(sizes).to_parquet(out / 'live_graph_sizes.parquet', index=False)
    for name in ('b1', 'none'):
        bundle = p.load_bundle(BUNDLE_DIR / ('sg-default-b1.pt' if name == 'b1' else 'sg-fallback-graph-only.pt'))
        static, scols, _ = ft.static_block(frame, exporter, b if name == 'b1' else None,
                                           stats=(bundle['static_mean'], bundle['static_std']))
        assert scols == bundle['static_columns']
        trainer = ft.Trainer(torch, rgcn, frame, cache, None, static, args.device)
        d = summarise_members(trainer.data, members_logits(trainer, bundle, torch))
        d.to_parquet(out / f'live_scores_{name}.parquet', index=False)
        pd.DataFrame(static, columns=scols).assign(**{k: trainer.data[k].to_numpy() for k in KEYS}).to_parquet(
            out / f'live_static_std_{name}.parquet', index=False)
    print('live rows', len(frame))


# ---------------------------------------------------------------------------------------------------- parity


WORKER = r'''
import json, sys, pickle
code_root, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, code_root)
import forecasting.exporter as ex, forecasting.rgcn as rg, integration.graph_representation as gr
import event_normalization.normalization as nz
sys.path.insert(1, sys.argv[3])
from context_features import binding as B
items = json.loads(sys.stdin.read())
res = {}
for path, reg in items:
    src = gr.open_source(path); run = gr.build_run(src)
    cut = [b['available_seq'] for b in run['clock']['boundaries']]
    f, g, b = [], [], []
    for s in range(1, len(cut) + 1):
        a = gr.audit_graph_at(src, run, s)
        f += ex.step_features(a, s, cut[:s], reg)
        e = rg.encode(a, s, cut[:s], reg)
        g.append((e['x'].tobytes(), sorted((k, list(map(tuple, v))) for k, v in e['edges'].items()), sorted(e['targets'].items())))
        b += B.step_rows(a, s, cut[:s], reg)
    res[path] = (cut, f, g, b)
pickle.dump(dict(files=[m.__file__ for m in (ex, rg, gr, nz)], res=res), open(out, 'wb'))
'''


def parity(args):
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(HERE))
    from cohorts import GROUPS
    flv, out = Path(args.flv), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = pd.read_parquet(flv / 'data/rows.parquet')
    sessions = {r['run_id']: r for r in json.loads((flv / 'data/sessions.json').read_text(encoding='utf-8'))}
    pol = {(c, g): json.loads(Path(p_).read_text(encoding='utf-8')) for c, g, _, _, _, p_, _ in GROUPS}
    items = []
    for cohort, group, run_id in rows[['cohort', 'group', 'run_id']].drop_duplicates().itertuples(index=False):
        from forecasting.exporter import protected_registry
        items.append((str(Path(sessions[run_id]['run_dir']) / 'events.jsonl'), protected_registry(pol[(cohort, group)])))
    tmp = Path(tempfile.mkdtemp())
    (tmp / 'w.py').write_text(WORKER)
    payload = json.dumps(items)
    procs = {}
    for name, root in (('pinned', Path(args.karim)), ('tree', ROOT)):
        procs[name] = subprocess.Popen([sys.executable, '-I', str(tmp / 'w.py'), str(root), str(tmp / f'{name}.pkl'), str(ROOT)],
                                       stdin=subprocess.PIPE, cwd=tmp, text=True)
        procs[name].stdin.write(payload)
        procs[name].stdin.close()
    import pickle
    res = {}
    for name, pr in procs.items():
        if pr.wait() != 0:
            raise SystemExit(f'{name} worker failed')
        res[name] = pickle.loads((tmp / f'{name}.pkl').read_bytes())
    stats = dict(runs=0, clock_differs=0, feature_rows=0, feature_rows_differing=0, graph_steps=0, graph_steps_differing=0,
                 b1_rows=0, b1_rows_differing=0, columns_differing={}, files=dict(pinned=res['pinned']['files'],
                                                                                  tree=res['tree']['files']))
    for path, _ in items:
        a, t = res['pinned']['res'][path], res['tree']['res'][path]
        stats['runs'] += 1
        stats['clock_differs'] += int(a[0] != t[0])
        stats['feature_rows'] += len(a[1])
        for x, y in zip(a[1], t[1]):
            diff = [c for c in x if c.startswith(('event__', 'graph__', 'graphx__', 'lin__')) and x[c] != y.get(c)]
            stats['feature_rows_differing'] += bool(diff)
            for c in diff:
                stats['columns_differing'][c] = stats['columns_differing'].get(c, 0) + 1
        stats['feature_rows_differing'] += abs(len(a[1]) - len(t[1]))
        stats['graph_steps'] += len(a[2])
        stats['graph_steps_differing'] += sum(x != y for x, y in zip(a[2], t[2])) + abs(len(a[2]) - len(t[2]))
        stats['b1_rows'] += len(a[3])
        stats['b1_rows_differing'] += sum(x != y for x, y in zip(a[3], t[3])) + abs(len(a[3]) - len(t[3]))
    stats['passed'] = not (stats['clock_differs'] or stats['feature_rows_differing'] or stats['graph_steps_differing']
                           or stats['b1_rows_differing'])
    (out / 'parity_live.json').write_text(json.dumps(stats, indent=1))
    print(json.dumps({k: v for k, v in stats.items() if k != 'files'}, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('command', choices=('scripted', 'live', 'parity', 'analyze'))
    ap.add_argument('--out', required=True)
    ap.add_argument('--flv')
    ap.add_argument('--karim')
    ap.add_argument('--data')
    ap.add_argument('--cohort', default='hn-train')
    ap.add_argument('--device', default='cuda')
    args = ap.parse_args()
    if args.command == 'analyze':
        sys.path.insert(0, str(HERE))
        import rootcause_analyze
        rootcause_analyze.main(args)
    else:
        {'scripted': scripted, 'live': live, 'parity': parity}[args.command](args)


if __name__ == '__main__':
    main()
