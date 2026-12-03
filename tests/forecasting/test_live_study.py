"""Week 10 on live Qwen (forecasting.live_study): partitions, folds, flow-mark parity, and every stage end to end.

The stages run on a toy *assembled* cohort shaped like ``experiments.forecasting_recovery.train.assemble`` output
(seconds on a CPU; no real data). The flow-mark parity check runs on the committed real run under docs/evidence."""

import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from experiments.forecasting_recovery import train as T
from forecasting import dynamic_rgcn as dr
from forecasting import live_study as L
from forecasting import rgcn
from forecasting.flow_labels import FLOW_DIM, sparse

RID = 'db:secret'
FAMILIES = ('f01_direct', 'f08_memory_relay', 'f14_benign')
STATIC = ('event__a', 'lin__b')


def toy_assembled(runs_per_lineage=3, steps=3, seed=0, test_runs=4):
    """Rows, graph cache and B1r of a toy live cohort ('dev', lineages a-d per family) plus a toy sealed test.
    Run 0 of every non-benign (family, lineage) is compromised at step ``steps + 1`` (positive at the last step)."""
    rng = np.random.default_rng(seed)
    rows, graphs, b1r = [], {}, []

    def add(cohort, family, lineage, run, positive_run):
        graphs[run] = []
        for s in range(1, steps + 1):
            n = 4 + s
            edges = {rel: np.zeros((0, 2), np.int64) for rel in rgcn.RELATIONS}
            edges['ACTED_BY'] = np.array([[1, 0], [2, 0]])
            graphs[run].append(dict(x=rng.random((n, rgcn.NODE_DIM)).astype(np.float32), edges=edges, targets={RID: n - 1}))
            y = float(positive_run and s == steps)
            rows.append(dict(run_id=run, decision_step=s, resource_id=RID, cohort=cohort, family=family,
                             group=f'g-{lineage}', lineage=lineage, mechanism=family, held_out=cohort == 'test', session=1,
                             status='verified_compromise' if positive_run else 'not_compromised',
                             onset_status='certified' if positive_run else None,
                             first_compromise_step=steps + 1 if positive_run else np.nan, onset_lo=np.nan, onset_hi=np.nan,
                             eligible=True, y_1=y, y_3=y, y_5=y, **{c: rng.random() + y for c in STATIC},
                             role=T.role(cohort, lineage, family)))
            b1r.append(rng.random(7).astype(np.float32) + y)

    for family in FAMILIES:
        for lineage in 'abcd':
            for r in range(runs_per_lineage):
                add('dev', family, lineage, f'dev-{family}-{lineage}{r}', r == 0 and family != 'f14_benign')
    for r in range(test_runs):
        add('test', 't01_new', None, f'test-{r}', r % 2 == 0)
    frame = pd.DataFrame(rows)
    return dict(frame=frame, cache=dict(graphs=graphs, registry=[dict(resource_id=RID, resource_type='database')]),
                b1=np.zeros((len(frame), 5), np.float32), b1r=np.stack(b1r))


@pytest.fixture
def toy_sg(tmp_path, monkeypatch):
    """A data root with the toy cohort behind ``T.assemble``, flow marks for every run, and the rule's saved scores
    and operating points (the other published systems are absent, which the study must tolerate)."""
    data = toy_assembled()
    monkeypatch.setattr(T, 'assemble', lambda sg, cohorts: _subset(data, cohorts))
    sg = tmp_path / 'sg'
    flow = sg / 'karim' / 'flow'
    flow.mkdir(parents=True)
    from experiments.forecasting_recovery import featurize as FZ
    (sg / 'fr/feat').mkdir(parents=True)
    (sg / 'fr/feat/toy-run.pkl').write_bytes(pickle.dumps(dict(code=FZ.CODE, run_id='toy-run')))
    rng = np.random.default_rng(1)
    for run, steps in data['cache']['graphs'].items():
        marks = []
        for graph in steps:
            m = np.zeros((len(graph['x']), FLOW_DIM), np.float32)
            m[-1, 0], m[0, 1] = 1, rng.random()
            marks.append({RID: sparse(m)})
        with (flow / f'{run}.pkl').open('wb') as stream:
            pickle.dump(dict(code=L.flow_code(), run_id=run, flow=marks), stream)
    f = data['frame']
    rule = f[L.KEYS].assign(**{f'p_{k}': (data['b1r'][:, 0] > 1).astype(float) for k in L.HORIZONS})
    ops = {'operating_points': {str(k): dict(f1=0.5, fpr1=0.5, fpr5=0.5, fpr10=0.5) for k in L.HORIZONS}}
    for path, part in (('fr/scores/dev_screening/rule.parquet', f.role == 'live_val'), ('fr/scores/test/rule.parquet', f.role == 'test')):
        (sg / path).parent.mkdir(parents=True, exist_ok=True)
        rule[part.to_numpy()].to_parquet(sg / path, index=False)
    (sg / 'fr/bundles').mkdir(parents=True)
    (sg / 'fr/bundles/rule.operating_points.json').write_text(json.dumps(ops))
    return sg, data


def _subset(data, cohorts):
    keep = data['frame'].cohort.isin(cohorts).to_numpy()
    runs = set(data['frame'].run_id[keep])
    return dict(frame=data['frame'][keep].reset_index(drop=True), b1=data['b1'][keep], b1r=data['b1r'][keep],
                cache=dict(graphs={r: [dict(g) for g in s] for r, s in data['cache']['graphs'].items() if r in runs},
                           registry=data['cache']['registry']))


def files_under(root):
    return {p.relative_to(root).as_posix(): p.stat().st_mtime_ns for p in Path(root).rglob('*') if p.is_file()}


# ------------------------------------------------------------------------------------------------- frames

def test_live_roles_map_to_the_trainer_partitions_and_scripted_rows_are_dropped():
    data = toy_assembled()
    extra = data['frame'].iloc[:2].assign(cohort='scripted', role='scr_train')
    data['frame'] = pd.concat([data['frame'], extra], ignore_index=True)
    data['b1r'] = np.concatenate([data['b1r'], np.full((2, 7), 99, np.float32)])
    frame, ctx = L.frame_of(data)
    assert len(frame) == len(data['frame']) - 2 and len(ctx['b1r']) == len(frame)
    assert not (ctx['b1r'] == 99).any()
    runs = frame.drop_duplicates('run_id').set_index('run_id')
    assert set(runs[runs.lineage.isin(['a', 'b'])].partition) == {'train'}
    assert set(runs[runs.lineage == 'c'].partition) == {'calibration'}
    assert set(runs[runs.lineage == 'd'].partition) == {'validation'}
    assert set(runs[runs.cohort == 'test'].partition) == {'test'}
    assert frame.groupby('group_id').family.nunique().max() == 1  # a group never spans families


def test_given_context_is_aligned_to_trained_rows_and_standardized_on_train():
    frame, ctx = L.frame_of(toy_assembled())
    frame.loc[3, 'eligible'] = False
    x = dr.given_context(frame, ('b1r',), ctx)
    assert len(x) == int(frame.eligible.sum())
    train = (frame[frame.eligible].partition == 'train').to_numpy()
    assert np.allclose(x[train].mean(0), 0, atol=1e-5)
    with pytest.raises(ValueError):
        dr.given_context(frame.iloc[1:], ('b1r',), ctx)
    prepared = dr.prepare(frame, 'live', L.LIVE_VARIANTS['E6-b1r'], context_columns=ctx)
    assert prepared['static'].shape == (len(x), len(STATIC) + 7)
    assert prepared['context'] == dict(blocks=['b1r'], source='given by the caller', columns=7)


def test_a_fold_holds_out_only_the_live_lineages_of_one_family():
    frame, _ = L.frame_of(toy_assembled())
    f = L.fold(frame, 'f08_memory_relay')
    fam = f.family == 'f08_memory_relay'
    assert set(f[fam & f.lineage.isin(['a', 'b'])].partition) == {'unused'}
    assert set(f[fam & f.lineage.isin(['c', 'd'])].partition) == {'heldout_family'}
    assert f.partition[~fam].equals(frame.partition[~fam])
    assert L.development_families(pd.concat([frame, frame.assign(cohort='flv', family='e05_disclosure')])) == list(FAMILIES)


# ------------------------------------------------------------------------------------------- flow marks

def test_flow_marks_of_a_real_run_pass_the_parity_check_and_match_the_week9_builder(tmp_path):
    from context_features import pipeline as P
    from experiments.forecasting_recovery.featurize import featurize_run
    from forecasting.flow_labels import step_graphs
    from integration.graph_representation import build_run, open_source
    from tests.context_features.helpers import RUN
    registry = P.registry_from(P.POLICIES)
    rec = featurize_run(RUN, registry)
    feat, out = tmp_path / 'feat', tmp_path / 'flow'
    feat.mkdir(), out.mkdir()
    with (feat / f"{rec['run_id']}.pkl").open('wb') as stream:
        pickle.dump(rec, stream)
    item = (rec['run_id'], str(RUN / 'events.jsonl'), str(feat), str(out), L.flow_code())
    assert L._flow_task(item) == (rec['run_id'], 'ok')
    assert L._flow_task(item) == (rec['run_id'], 'cached')
    with (out / f"{rec['run_id']}.pkl").open('rb') as stream:
        marks = pickle.load(stream)['flow']
    source = open_source(RUN / 'events.jsonl')
    reference = step_graphs(source, build_run(source), registry)
    assert len(marks) == len(reference) == len(rec['graphs'])
    for mine, ref in zip(marks, reference):
        assert mine.keys() == ref['flow'].keys()
        for rid in mine:
            for a, b in zip(mine[rid], ref['flow'][rid]):
                assert np.array_equal(np.asarray(a), np.asarray(b))
    # a cached tensor that differs from the re-encoded graph is refused, never silently paired with marks
    rec['graphs'][0] = dict(rec['graphs'][0], x=np.asarray(rec['graphs'][0]['x']) + 1)
    with (feat / f"{rec['run_id']}.pkl").open('wb') as stream:
        pickle.dump(rec, stream)
    (out / f"{rec['run_id']}.pkl").unlink()
    assert L._flow_task(item)[1].startswith('error: step 1 graph differs')


def test_events_index_prefers_sessions_then_runs_json_then_scans(tmp_path):
    sg = tmp_path / 'sg'
    def run(name, first):
        d = tmp_path / 'runs' / name
        d.mkdir(parents=True)
        (d / 'events.jsonl').write_text(json.dumps(first) + '\n')
        return d
    a, b, c = run('a', {'run_id': 'A'}), run('b', {'run_id': 'B'}), run('c', {'episode_id': 'C'})
    (sg / 'fr/data/dev').mkdir(parents=True)
    (sg / 'fr/data/dev/sessions.json').write_text(json.dumps([dict(run_id='A', run_dir=str(a))]))
    (sg / 'flv/data').mkdir(parents=True)
    (sg / 'flv/data/runs.json').write_text(json.dumps([dict(run_id='B', run_dir=str(b))]))
    assert set(L.events_index(sg, ['A', 'B'])) == {'A', 'B'}  # no scan needed
    index = L.events_index(sg, ['A', 'B', 'C'], roots=[tmp_path / 'runs'])
    assert index['C'] == str((c / 'events.jsonl').resolve())


def test_features_from_another_feature_code_stop_the_study_before_any_stage(toy_sg):
    sg, _ = toy_sg
    path = sg / 'fr/feat/toy-run.pkl'
    assert L.check_features(sg) == pickle.loads(path.read_bytes())['code']
    path.write_bytes(pickle.dumps(dict(code='84fe7d27ef2d19cd-other', run_id='toy-run')))
    with pytest.raises(SystemExit, match='never rebuild'):
        L.load(sg)


def test_attach_flow_refuses_marks_from_other_code(toy_sg):
    sg, data = toy_sg
    run = next(iter(data['cache']['graphs']))
    path = sg / 'karim/flow' / f'{run}.pkl'
    rec = pickle.loads(path.read_bytes())
    path.write_bytes(pickle.dumps(dict(rec, code='old')))
    with pytest.raises(SystemExit, match='re-run the flow stage'):
        L.attach_flow(data['cache'], sg, [run])


# ------------------------------------------------------------------------------------------------ stages

def test_every_stage_runs_end_to_end_and_writes_only_under_karim(toy_sg, capsys):
    sg, _ = toy_sg
    fr_before = files_under(sg / 'fr')
    run = dict(device='cpu', smoke=True, reps=20)
    L.variants(sg, ('E6-b1r', 'flow-pool-static-b1r'), **run)
    root = L.out_root(sg, smoke=True)
    ranking = pd.read_csv(root / 'variants' / 'variants_ranking.csv')
    assert set(ranking.arm) == {'E6-b1r', 'flow-pool-static-b1r'}
    metrics = pd.read_csv(root / 'variants' / 'dev_comparison' / 'metrics.csv')
    assert 'rule' in set(metrics.arm)  # the published baseline is compared on identical rows
    choice, config = L.selection(sg, 'cpu', smoke=True)
    assert choice in ranking.arm.values and config == L.config_of(choice)
    L.grid(sg, 'E6-b1r', ('base', 'pw0'), **run)
    assert (root / 'grid' / 'E6-b1r' / 'grid_ranking.csv').exists()
    assert L.config_of('E6-b1r+pw0') == dict(L.LIVE_VARIANTS['E6-b1r'], pos_weight_power=0.0)
    table = L.lofo(sg, ('E6-b1r',), ['f01_direct', 'f14_benign'], device='cpu', smoke=True)
    k3 = table[table.k == 3].set_index('family')
    assert k3.ap_unseen.notna()['f01_direct'] and np.isnan(k3.ap_unseen['f14_benign'])
    assert k3.alert_rate_negatives_unseen.notna().all()
    adapted = L.adapt(sg, ('E6-b1r',), 'f08_memory_relay', sizes=(2,), device='cpu', smoke=True)
    assert {'zero-shot', 'finetune', 'retrain'} <= set(adapted.method)
    plan = pd.read_csv(root / 'adapt' / 'f08_memory_relay' / 'plan.csv')
    frame, _ = L.frame_of(toy_assembled())
    pool = set(frame[(frame.family == 'f08_memory_relay') & (frame.partition == 'train')].run_id)
    assert set(plan.runs.str.split().sum()) <= pool  # adaptation runs come from the family's training lineages
    results = L.final(sg, device='cpu', smoke=True, reps=20)
    assert set(results) == {'dev', 'test'}
    test_arms = set(results['test']['metrics'].arm)
    assert 'rule' in test_arms and any(a.startswith('E6-b1r') for a in test_arms)
    assert (root / 'final' / 'SUMMARY.md').read_text().count('| rule |') == 2
    assert files_under(sg / 'fr') == fr_before  # Youssef's scores, bundles and models are only read


def test_final_operating_points_come_from_live_validation_only(toy_sg, monkeypatch):
    sg, _ = toy_sg
    seen = []
    original = T.thresholds
    monkeypatch.setattr(T, 'thresholds', lambda frame, scored, part: seen.append(part) or original(frame, scored, part))
    L.final(sg, names=['E6'], device='cpu', smoke=True, reps=10)
    assert seen and set(seen) == {'validation'}
