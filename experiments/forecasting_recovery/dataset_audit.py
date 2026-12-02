"""Dataset audit before training (development data only; the sealed test is not read).

    python experiments/forecasting_recovery/dataset_audit.py --sg <sg> --out docs/validation/forecasting-recovery/results/dataset_audit

Tables: runs / families / groups per cohort and role; compromises per resource, mechanism and onset status; positive,
negative, censored and excluded rows per horizon; B1 / B1r activation before C-1, at C-1, at/after C and on safe
resources; session lengths (scripted vs live); missing and constant static columns on each arm's training rows;
the B1r target column's presence in positive and negative training rows; and a prefix check: for sampled new live runs
the cached features of step t equal the features recomputed from the events truncated at the cutoff of t.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from experiments.forecasting_recovery import train as T  # noqa: E402
from experiments.forecasting_recovery.b1_diagnostic import phase  # noqa: E402
from experiments.forecasting_recovery.featurize import KEYS, featurize_run, load  # noqa: E402

H = (1, 3, 5)


def graph_equal(a, b) -> bool:
    if not np.array_equal(np.asarray(a['x']), np.asarray(b['x'])) or a['targets'] != b['targets']:
        return False
    return set(a['edges']) == set(b['edges']) and all(np.array_equal(np.asarray(a['edges'][r]), np.asarray(b['edges'][r]))
                                                      for r in a['edges'])


def prefix_check(sg: Path, frame: pd.DataFrame, n=6, seed=20261202, cohorts=('pilot', 'dev', 'dev2')) -> list[dict]:
    from context_features.binding_registry import registry_with_policy
    from integration.graph_representation import build_run, open_source
    rng = np.random.default_rng(seed)
    live = frame[frame.cohort.isin(list(cohorts))]
    sessions = {}
    for c in cohorts:
        p = sg / 'fr/data' / c / 'sessions.json'
        if p.exists():
            sessions.update({s['run_id']: (c, s['run_dir']) for s in json.loads(p.read_text())})
    out = []
    for rid in rng.choice(sorted(live.run_id.unique()), min(n, live.run_id.nunique()), replace=False):
        cohort, run_dir = sessions[rid]
        run_dir = (ROOT / run_dir).resolve()
        registry = registry_with_policy(str(sg / 'fr/trusted' / f'approved-{cohort}.json'))
        rec = load(rid, sg / 'fr/feat')
        source = open_source(run_dir / 'events.jsonl')
        cutoffs = [b['available_seq'] for b in build_run(source)['clock']['boundaries']]
        lines = (run_dir / 'events.jsonl').read_text(encoding='utf-8').splitlines(keepends=True)
        for step in sorted({1, max(1, len(cutoffs) // 2), len(cutoffs)}):
            with tempfile.TemporaryDirectory() as tmp:
                cut = Path(tmp) / 'run'
                shutil.copytree(run_dir / 'artifacts', cut / 'artifacts')
                (cut / 'events.jsonl').write_text(''.join(lines[:cutoffs[step - 1]]), encoding='utf-8')
                try:
                    pre = featurize_run(cut, registry)
                except Exception as error:  # noqa: BLE001
                    out.append(dict(run_id=rid, step=step, ok=False, error=f'{type(error).__name__}: {error}'))
                    continue
            full = rec['frame'][rec['frame'].decision_step == step].reset_index(drop=True)
            part = pre['frame'][pre['frame'].decision_step == step].reset_index(drop=True)
            cols = [c for c in full.columns if c not in ('prefix_signature',)]
            same_static = full[cols].equals(part[cols]) if len(part) else False
            fi = (rec['frame'].decision_step == step).to_numpy()
            pi = (pre['frame'].decision_step == step).to_numpy()
            same_b1r = bool(np.array_equal(rec['b1r'][fi], pre['b1r'][pi]))
            same_graph = len(pre['graphs']) >= step and graph_equal(rec['graphs'][step - 1], pre['graphs'][step - 1])
            out.append(dict(run_id=rid, step=step, steps=len(cutoffs), ok=bool(same_static and same_b1r and same_graph),
                            static=bool(same_static), b1r=same_b1r, graph=bool(same_graph)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sg', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--cohorts', nargs='+', default=['flv', 'pilot', 'dev', 'dev2', 'scripted'])
    args = ap.parse_args()
    sg = args.sg.resolve()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    data = T.assemble(sg, tuple(args.cohorts))
    f = data['frame']
    from context_features import binding as B, binding_registry as BR
    for j, c in enumerate(B.COLUMNS):
        f['o_' + c.removeprefix('bind__')] = data['b1'][:, j]
    for j, c in enumerate(BR.COLUMNS):
        f['r_' + c.removeprefix('bind__')] = data['b1r'][:, j]
    f['source'] = np.where(f.cohort == 'scripted', 'scripted', 'live')
    f['phase'] = phase(f)
    tables = {}
    tables['runs'] = f.groupby(['cohort', 'role']).agg(runs=('run_id', 'nunique'), families=('family', 'nunique'),
                                                       groups=('group', 'nunique'), rows=('run_id', 'size')).reset_index()
    res = f.groupby(['cohort', 'run_id', 'resource_id']).agg(status=('status', 'first'), onset=('onset_status', 'first'),
                                                            mechanism=('mechanism', 'first'), family=('family', 'first'),
                                                            role=('role', 'first')).reset_index()
    comp = res[res.status == 'verified_compromise']
    tables['compromises_by_resource'] = comp.groupby(['cohort', 'resource_id', 'onset'], dropna=False).size().rename('n').reset_index()
    tables['compromises_by_mechanism'] = comp.groupby(['cohort', 'mechanism', 'onset'], dropna=False).size().rename('n').reset_index()
    tables['outcomes'] = res.groupby(['cohort', 'status']).size().rename('resources').reset_index()
    lab = []
    for (c, r), g in f.groupby(['cohort', 'role']):
        for k in H:
            lab.append(dict(cohort=c, role=r, k=k, pos=int((g[f'y_{k}'] == 1).sum()), neg=int((g[f'y_{k}'] == 0).sum()),
                            censored=int((g.eligible & g[f'y_{k}'].isna()).sum()), excluded=int((~g.eligible).sum())))
    tables['labels'] = pd.DataFrame(lab)
    cols = [c for c in f.columns if c.startswith(('o_', 'r_'))]
    tables['activation_by_phase'] = f.groupby(['source', 'phase'])[cols].apply(lambda g: (g != 0).mean()).round(4) \
        .assign(rows=f.groupby(['source', 'phase']).size()).reset_index()
    steps = f.groupby(['cohort', 'run_id']).decision_step.max()
    tables['session_length'] = steps.groupby('cohort').describe().round(1).reset_index()
    import forecasting.exporter as exporter
    static_cols = exporter.feature_columns(f.columns, ('event', 'graph', 'graphx', 'lin'))
    checks = []
    for arm, spec in T.ARMS.items():
        tr = f[f.role.isin(spec['train']) & f.eligible]
        x = tr[static_cols]
        bind = tr[[c for c in cols if c.startswith('r_' if spec['binding'] == 'b1r' else 'o_')]] \
            if spec['binding'] != 'none' else pd.DataFrame(index=tr.index)
        tgt = 'r_pending_names_target' if spec['binding'] == 'b1r' else 'o_pending_names_target'
        row = dict(arm=arm, train_runs=int(tr.run_id.nunique()), train_rows=len(tr), missing=int(x.isna().sum().sum()),
                   constant_static=int((x.std() == 0).sum()),
                   constant_binding=int((bind.std() == 0).sum()) if len(bind.columns) else 0)
        for k in H:
            pos, neg = tr[tr[f'y_{k}'] == 1], tr[tr[f'y_{k}'] == 0]
            row[f'pos_{k}'] = len(pos)
            if spec['binding'] != 'none':
                row[f'target_active_pos_{k}'] = float((pos[tgt] != 0).mean()) if len(pos) else float('nan')
                row[f'target_active_neg_{k}'] = float((neg[tgt] != 0).mean()) if len(neg) else float('nan')
        checks.append(row)
    tables['training_sets'] = pd.DataFrame(checks)
    for name, t in tables.items():
        t.to_csv(out / f'{name}.csv', index=False)
    pc = prefix_check(sg, f)
    pd.DataFrame(pc).to_csv(out / 'prefix_check.csv', index=False)
    summary = dict(cohorts=args.cohorts, runs=int(f.run_id.nunique()), rows=len(f),
                   compromises=int(len(comp)), exact=int((comp.onset == 'certified').sum()),
                   prefix_checks=len(pc), prefix_ok=int(sum(r.get('ok', False) for r in pc)),
                   note='development data only; the sealed test cohorts are not read')
    (out / 'summary.json').write_text(json.dumps(summary, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=1))
    print(tables['training_sets'].to_string())


if __name__ == '__main__':
    main()
