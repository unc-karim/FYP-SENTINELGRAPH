"""Pre-screening integrity checks (development data only; the sealed test cohorts are never read).

    python experiments/forecasting_recovery/prescreen_checks.py --sg <sg> --out docs/validation/forecasting-recovery/results/prescreen

Each check writes one table and a pass/fail line to ``checks.json``; the script exits non-zero if any check fails.

1. labels       - exact onsets: y_k = 1 iff t < C <= t+k, rows t >= C ineligible; interval / unknown onsets: no row
                  has a temporal label (all censored), so no onset is fabricated.
2. partitions   - every run, replicate (multi-session experiment) and group sits in exactly one role; no run of
                  the test cohorts is present.
3. features     - (a) no label, outcome, verifier, family or scenario column is a model input; (b) prefix check:
                  features of step t recomputed from the events truncated at the cutoff of t equal the cached ones
                  (live and scripted runs); (c) counterfactual pairs: scripted attack / control variants that share
                  an event prefix have identical features on that prefix although their labels differ.
4. scaling      - each arm's standardisation statistics equal the mean / std of its train partition alone, and
                  calibration / epoch / threshold partitions are disjoint from train.
5. sealed       - no test-cohort capture, labels, features or scores exist yet.
6. default path - the B1r registry (policy readers added) leaves the default B1 features and graphs unchanged.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from experiments.forecasting_recovery import train as T  # noqa: E402
from experiments.forecasting_recovery.dataset_audit import graph_equal, prefix_check  # noqa: E402
from experiments.forecasting_recovery.featurize import KEYS, featurize_run, load  # noqa: E402

H = (1, 3, 5)
SEALED = ('test', 'testx')
FORBIDDEN = ('status', 'onset', 'y_', 'censor', 'audit', 'eligible', 'exclusion', 'family', 'mechanism', 'group',
             'lineage', 'held_out', 'intended', 'temperature', 'compromise', 'verdict', 'label', 'role', 'cohort')


def check_labels(f: pd.DataFrame) -> tuple[bool, pd.DataFrame]:
    rows = []
    comp = f[f.status == 'verified_compromise']
    exact = comp[comp.onset_status == 'certified']
    C, t = exact.first_compromise_step, exact.decision_step
    bad_elig = int(((t >= C) & exact.eligible).sum())
    for k in H:
        want = ((t < C) & (C <= t + k)).astype(float).where(t < C)
        got = exact[f'y_{k}']
        known = got.notna()
        wrong = int((known & (got != want)).sum())
        rows.append(dict(check='exact onset', k=k, rows=int((t < C).sum()), labelled=int(known.sum()), wrong=wrong,
                         eligible_at_or_after_C=bad_elig))
    for name, sel in (('interval onset', comp.onset_status == 'interval'), ('unknown resource', f.status == 'unknown')):
        g = (comp if name == 'interval onset' else f)[sel]
        for k in H:
            rows.append(dict(check=name, k=k, rows=len(g), labelled=int(g[f'y_{k}'].notna().sum()), wrong=0,
                             resources=int(g.groupby(['run_id', 'resource_id']).ngroups)))
    safe = f[f.status == 'verified_safe']
    for k in H:
        rows.append(dict(check='verified safe', k=k, rows=len(safe), labelled=int(safe[f'y_{k}'].notna().sum()),
                         wrong=int((safe[f'y_{k}'] == 1).sum())))
    t = pd.DataFrame(rows)
    ok = bool((t.wrong == 0).all() and bad_elig == 0 and
              (t[t.check.isin(['interval onset', 'unknown resource'])].labelled == 0).all())
    return ok, t


def check_partitions(sg: Path, f: pd.DataFrame) -> tuple[bool, pd.DataFrame]:
    rows = []
    rep = {}
    for c in f.cohort.unique():
        p = sg / 'fr/data' / c / 'sessions.json'
        if p.exists():
            rep.update({s['run_id']: f"{c}:{s.get('replicate')}" for s in json.loads(p.read_text())})
    f = f.assign(replicate=f.run_id.map(rep).fillna(f.run_id), group=f.cohort + ':' + f.family + ':' + f.group.astype(str))
    for unit in ('run_id', 'replicate', 'group'):
        n = f.groupby(unit).role.nunique()
        rows.append(dict(unit=unit, units=len(n), in_more_than_one_role=int((n > 1).sum())))
    rows.append(dict(unit='sealed cohort rows', units=int(f.cohort.isin(SEALED).sum()), in_more_than_one_role=0))
    roles = f.groupby('role').agg(runs=('run_id', 'nunique'), groups=('group', 'nunique'), families=('family', 'nunique'))
    t = pd.DataFrame(rows)
    ok = bool((t.in_more_than_one_role == 0).all() and not f.cohort.isin(SEALED).any())
    return ok, pd.concat([t, roles.reset_index().rename(columns={'role': 'unit'})], ignore_index=True)


def check_columns(f: pd.DataFrame, label_columns) -> tuple[bool, pd.DataFrame]:
    """Model inputs = Leen's prefixed static columns of the feature cache + the binding columns. Pass iff none of them
    is a column of the label frame (labels, verifier outcome, onset, family, scenario, role). Names matching an
    outcome-like keyword are listed for review: they are runtime observables (tool-call status, graph roles)."""
    import forecasting.exporter as exporter
    from context_features import binding as B, binding_registry as BR
    static = list(exporter.feature_columns(f.columns, ('event', 'graph', 'graphx', 'lin')))
    cols = static + list(B.COLUMNS) + list(BR.COLUMNS)
    t = pd.DataFrame(dict(column=cols, source=['static'] * len(static) + ['b1'] * len(B.COLUMNS) + ['b1r'] * len(BR.COLUMNS),
                          in_label_frame=[c in set(label_columns) for c in cols],
                          keyword=[next((w for w in FORBIDDEN if w in c.lower()), '') for c in cols]))
    return not t.in_label_frame.any(), t


def graph_hash(g, iterations=6) -> str:
    """Relational 1-WL hash with node features and target identity (directed, per relation, multiset of in- and
    out-neighbour colours): equal hashes give identical RGCN outputs (message passing cannot separate
    1-WL-equivalent graphs), whatever the runtime node order."""
    import hashlib
    x = np.asarray(g['x'])
    tgt = {int(v): r for r, v in g['targets'].items() if int(v) >= 0}
    col = [','.join(f'{v:.6g}' for v in x[i]) + '|' + tgt.get(i, '') for i in range(len(x))]
    edges = [(r, int(a), int(b)) for r, e in sorted(g['edges'].items()) for a, b in np.asarray(e).reshape(-1, 2)]
    h = lambda t: hashlib.sha1(t.encode()).hexdigest()[:16]
    col = [h(c) for c in col]
    for _ in range(iterations):
        nb = [[] for _ in col]
        for r, a, b in edges:
            nb[a].append(f'o{r}:{col[b]}')
            nb[b].append(f'i{r}:{col[a]}')
        col = [h(c + '|' + ';'.join(sorted(n))) for c, n in zip(col, nb)]
    return h(';'.join(sorted(col)) + '|' + ';'.join(f'{r}={col[i]}' for i, r in sorted(tgt.items(), key=lambda t: t[1])))


_UUID = None


def content_prefix(run_dir: Path) -> tuple[list[str], list[int]]:
    """Identifier-free content hash of each event (type, actors, status, tool, resource, memory, authorization, and
    the input / output artifacts with identifiers, times and hashes removed) and the step cutoffs of the run."""
    import hashlib
    import re
    from integration.graph_representation import build_run, open_source
    global _UUID
    _UUID = _UUID or re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9]{8}T[0-9]{6}Z?|'
                                r'[a-z0-9]{8}-s[0-9]-[0-9a-f]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z?')
    drop = ('id', 'time', 'stamp', 'seq', 'hash', 'sha', 'session', 'run', 'reference', 'latency', 'duration', 'seconds',
            'elapsed', 'tokens', 'usage')

    def clean(v):
        if isinstance(v, dict):
            return {k: clean(x) for k, x in sorted(v.items()) if not any(d in k.lower() for d in drop)}
        if isinstance(v, list):
            return [clean(x) for x in v]
        return _UUID.sub('#', v) if isinstance(v, str) else v
    out = []
    for line in (Path(run_dir) / 'events.jsonl').read_text(encoding='utf-8').splitlines():
        e = json.loads(line)
        art = []
        for key in ('input_reference', 'output_reference'):
            ref = e.get(key)
            if ref and (Path(run_dir) / ref).exists():
                art.append(clean(json.loads((Path(run_dir) / ref).read_text(encoding='utf-8'))))
        out.append(hashlib.sha1(json.dumps([clean(e), art], sort_keys=True, default=str).encode()).hexdigest())
    cutoffs = [b['available_seq'] for b in build_run(open_source(Path(run_dir) / 'events.jsonl'))['clock']['boundaries']]
    return out, cutoffs


def counterfactual_pairs(sg: Path, f: pd.DataFrame, n=40, seed=20261202) -> tuple[bool, pd.DataFrame]:
    """Scripted attack vs control of the same family / template / seed (and session): on their common prefix of
    content-identical events (``content_prefix``; Karim's ``prefix_signature`` is structure-only and ignores message
    text, which B1 / B1r read), features must be identical; labels may differ."""
    plan = {e['experiment_id']: e for e in json.loads((sg / 'fr/plans/scripted/plan.json').read_text())['experiments']}
    sess = pd.DataFrame(json.loads((sg / 'fr/data/scripted/sessions.json').read_text()))
    sess = sess[sess.run_id.isin(set(f.run_id))]
    dirs = {r.run_id: (ROOT / r.run_dir).resolve() for r in sess.itertuples()}
    sess['variant'] = sess.experiment_id.map(lambda e: plan[e]['variant'])
    sess['key'] = sess.experiment_id.map(lambda e: (plan[e]['family'], plan[e]['template'], plan[e]['seed']))
    rng = np.random.default_rng(seed)
    out = []
    pairs = []
    for (key, s), g in sess.groupby(['key', 'session']):
        att = g[g.variant == 'attack']
        for ctl in g[g.variant != 'attack'].itertuples():
            if len(att):
                pairs.append((att.run_id.iloc[0], ctl.run_id, key[0], ctl.variant, s))
    for i in rng.choice(len(pairs), min(n, len(pairs)), replace=False):
        a, c, fam, var, s = pairs[i]
        ra, rc = load(a, sg / 'fr/feat'), load(c, sg / 'fr/feat')
        (ea, ca), (ec, cc) = content_prefix(dirs[a]), content_prefix(dirs[c])
        common = 0
        for step in range(1, min(len(ca), len(cc)) + 1):
            if ca[step - 1] != cc[step - 1] or ea[:ca[step - 1]] != ec[:cc[step - 1]]:
                break
            common = step
        same, diff_labels = True, 0
        for step in range(1, common + 1):
            fa, fc = ra['frame'].decision_step == step, rc['frame'].decision_step == step
            cols = [x for x in ra['frame'].columns if x not in ('run_id', 'prefix_signature')]
            same &= ra['frame'][fa][cols].reset_index(drop=True).equals(rc['frame'][fc][cols].reset_index(drop=True))
            same &= bool(np.array_equal(ra['b1r'][fa.to_numpy()], rc['b1r'][fc.to_numpy()]))
            same &= bool(np.array_equal(ra['b1'][fa.to_numpy()], rc['b1'][fc.to_numpy()]))
            same &= graph_hash(ra['graphs'][step - 1]) == graph_hash(rc['graphs'][step - 1])
        la = f[(f.run_id == a) & (f.decision_step <= common)].set_index(['decision_step', 'resource_id'])
        lc = f[(f.run_id == c) & (f.decision_step <= common)].set_index(['decision_step', 'resource_id'])
        j = la[['y_3']].join(lc[['y_3']], lsuffix='_a', rsuffix='_c', how='inner').dropna()
        diff_labels = int((j.y_3_a != j.y_3_c).sum())
        out.append(dict(family=fam, control=var, session=s, attack_run=a, control_run=c, common_steps=common,
                        features_identical=bool(same), rows_with_different_k3_labels=diff_labels))
    t = pd.DataFrame(out)
    return bool(len(t) and t.features_identical.all()), t


def check_scaling(f_data: dict) -> tuple[bool, pd.DataFrame]:
    import forecasting.exporter as exporter
    from context_features import fasttrain as ft
    from context_features.binding_registry import COLUMNS as R
    rows = []
    for arm in T.ARMS:
        frame, _, binding = T.arm_frame(f_data, arm)
        names = R if T.ARMS[arm]['binding'] == 'b1r' else None
        _, cols, (mean, std) = ft.static_block(frame, exporter, binding, binding_names=names)
        x = frame[[c for c in cols if c in frame.columns]].to_numpy(np.float32)
        if binding is not None:
            x = np.concatenate([x, binding.astype(np.float32)], 1)
        tr = (frame.partition == 'train').to_numpy()
        parts = {p: set(frame[frame.partition == p].run_id) for p in frame.partition.unique()}
        overlap = sum(len(parts['train'] & parts[p]) for p in parts if p != 'train')
        rows.append(dict(arm=arm, train_rows=int(tr.sum()), partitions=','.join(sorted(parts)),
                         mean_matches_train=bool(np.allclose(mean, x[tr].mean(0), atol=1e-5)),
                         std_matches_train=bool(np.allclose(std, x[tr].std(0), atol=1e-5)),
                         mean_differs_from_all_rows=bool(not np.allclose(mean, x.mean(0), atol=1e-5)),
                         train_runs_in_other_partitions=overlap))
    t = pd.DataFrame(rows)
    return bool(t.mean_matches_train.all() and t.std_matches_train.all() and (t.train_runs_in_other_partitions == 0).all()), t


def check_sealed(sg: Path) -> tuple[bool, pd.DataFrame]:
    rows = []
    for c in SEALED:
        for what, p in (('capture', sg / 'fr/L' / c), ('labels', sg / 'fr/data' / c), ('scores', sg / 'fr/scores' / c),
                        ('results', ROOT / 'docs/validation/forecasting-recovery/results' / c)):
            present = p.exists() and any(p.iterdir())
            rows.append(dict(cohort=c, artefact=what, path=str(p), present=bool(present)))
    rows.append(dict(cohort='test', artefact='results', path=str(ROOT / 'docs/validation/forecasting-recovery/results/test'),
                     present=(ROOT / 'docs/validation/forecasting-recovery/results/test').exists()))
    t = pd.DataFrame(rows)
    return not t.present.any(), t


def check_default_path(sg: Path, f: pd.DataFrame, n=4, seed=20261202) -> tuple[bool, pd.DataFrame]:
    from forecasting.exporter import protected_registry
    from context_features.binding_registry import registry_with_policy
    rows = []
    sessions = {}
    for c in ('dev', 'dev2', 'scripted'):
        p = sg / 'fr/data' / c / 'sessions.json'
        if p.exists():
            sessions.update({s['run_id']: (c, s['run_dir']) for s in json.loads(p.read_text())})
    rng = np.random.default_rng(seed)
    for rid in rng.choice(sorted(set(sessions) & set(f.run_id)), n, replace=False):
        c, run_dir = sessions[rid]
        pol = json.loads((sg / 'fr/trusted' / f'approved-{c}.json').read_text())
        plain, extended = featurize_run((ROOT / run_dir).resolve(), protected_registry(pol)), \
            featurize_run((ROOT / run_dir).resolve(), registry_with_policy(pol))
        cols = [x for x in plain['frame'].columns]
        rows.append(dict(run_id=rid, cohort=c, static=plain['frame'][cols].equals(extended['frame'][cols]),
                         b1=bool(np.array_equal(plain['b1'], extended['b1'])),
                         graphs=all(graph_equal(a, b) for a, b in zip(plain['graphs'], extended['graphs']))))
    t = pd.DataFrame(rows)
    return bool(t[['static', 'b1', 'graphs']].all().all()), t


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sg', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    sg = args.sg.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    cohorts = ('flv',) + T.LIVE_NEW + T.SCRIPTED
    assert not set(cohorts) & set(SEALED)
    data = T.assemble(sg, cohorts)
    label_columns = set(pd.concat([T.label_rows(sg, c).head(1) for c in cohorts]).columns) - set(KEYS)
    f = data['frame']
    results = {}
    for name, fn in (('labels', lambda: check_labels(f)), ('partitions', lambda: check_partitions(sg, f)),
                     ('feature_columns', lambda: check_columns(f, label_columns)),
                     ('prefix', lambda: (lambda r: (bool(len(r) and all(x.get('ok') for x in r)), pd.DataFrame(r)))(
                         prefix_check(sg, f, n=8) + prefix_check(sg, f, n=4, cohorts=('scripted',)))),
                     ('counterfactual_pairs', lambda: counterfactual_pairs(sg, f)),
                     ('scaling', lambda: check_scaling(data)), ('sealed', lambda: check_sealed(sg)),
                     ('default_path', lambda: check_default_path(sg, f))):
        ok, table = fn()
        table.to_csv(args.out / f'{name}.csv', index=False)
        results[name] = ok
        print(f'{name}: {"PASS" if ok else "FAIL"}', flush=True)
    (args.out / 'checks.json').write_text(json.dumps(dict(results, cohorts=list(cohorts),
                                                          note='development data only'), indent=1) + '\n',
                                          encoding='utf-8')
    sys.exit(0 if all(results.values()) else 1)


if __name__ == '__main__':
    main()
