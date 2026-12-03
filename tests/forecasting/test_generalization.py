"""Week 10 (forecasting.generalization): fold building, adaptation frames, cohort merging, the new trainer options.

Everything runs on a toy cohort of a few tiny graphs (seconds on a CPU; no real data, no caches)."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

from forecasting import dynamic_rgcn as dr
from forecasting import generalization as g
from forecasting import rgcn, rgcn_train
from forecasting.flow_labels import FLOW_DIM, sparse

RID = 'db:secret'


def toy(runs_per_group=2, steps=3, families=('alpha', 'beta', 'gamma'), groups_per_family=3, prefix='r', seed=0):
    """A cohort with native-style fixed partitions: alpha and beta split train/validation/test, gamma held out.
    Every run has one positive resource-step at the last step (so every partition has both classes)."""
    rng = np.random.default_rng(seed)
    rows, graphs = [], {}
    split = ['train', 'validation', 'test']
    for f, family in enumerate(families):
        for gi in range(groups_per_family):
            group = f'{prefix}{family}-g{gi}'
            part = 'heldout_family' if family == 'gamma' else split[gi % 3]
            for r in range(runs_per_group):
                run = f'{group}-run{r}'
                graphs[run] = []
                for s in range(1, steps + 1):
                    n = 4 + s
                    edges = {rel: np.zeros((0, 2), np.int64) for rel in rgcn.RELATIONS}
                    edges['ACTED_BY'] = np.array([[1, 0], [2, 0]])
                    edges['READ_FROM'] = np.array([[1, n - 1]])
                    marks = np.zeros((n, FLOW_DIM), np.float32)
                    marks[n - 1, 0] = 1
                    marks[0, 1] = s / steps
                    graphs[run].append(dict(x=rng.random((n, rgcn.NODE_DIM)).astype(np.float32), edges=edges,
                                            targets={RID: n - 1}, flow={RID: sparse(marks)}))
                    positive = float(s == steps and r == 0)
                    rows.append(dict(run_id=run, decision_step=s, resource_id=RID, group_id=group, family=family,
                                     partition=part, eligible=True, y_1=positive, y_3=positive, y_5=positive,
                                     event__a=rng.random() + positive, lin__b=rng.random()))
    cache = dict(graphs=graphs, registry=[dict(resource_id=RID, resource_type='database')], encoding=rgcn.ENCODING)
    return pd.DataFrame(rows), cache


# ------------------------------------------------------------------------------------------- trainer options

def test_default_options_reproduce_the_original_training_exactly():
    frame, cache = toy()
    prepared = dr.prepare(frame, 'native', dr.VARIANTS['L4-flow-pool-static'])
    a, info_a, _ = dr.fit_seed(frame, cache, prepared, 7, 2, 'cpu')
    b, info_b, _ = dr.fit_seed(frame, cache, prepared, 7, 2, 'cpu', **{k: v for k, v in rgcn_train.TRAIN_DEFAULTS.items()})
    pd.testing.assert_frame_equal(a, b)
    assert 'train_options' not in info_a and 'train_options' not in info_b  # default runs record nothing new


@pytest.mark.parametrize('model', [dict(), dict(layers=4, residual=True, static=True)])
def test_the_week10_trainer_at_its_defaults_is_exactly_rgcn_train(model):
    frame, cache = toy()
    a, info_a = rgcn.train(frame, cache, epochs=2, seed=7, device='cpu', **model)
    b, info_b = rgcn_train.train(frame, cache, epochs=2, seed=7, device='cpu', **model)
    pd.testing.assert_frame_equal(a, b)
    assert info_a['best_validation_ap_k3'] == info_b['best_validation_ap_k3']


def test_rgcn_py_keeps_the_feature_code_of_the_frozen_recovery_cache():
    """featurize.code_version() hashes all of forecasting/rgcn.py (and five other files). Youssef's frozen features in
    <sg>/fr/feat were built under 84fe7d27ef2d19cd, and featurize.load refuses every run under any other hash, so the
    whole live study stops. Training options belong in forecasting/rgcn_train.py, never in rgcn.py."""
    from experiments.forecasting_recovery import featurize
    assert featurize.code_version() == '84fe7d27ef2d19cd'


def test_changed_options_are_recorded_and_change_the_model():
    frame, cache = toy()
    prepared = dr.prepare(frame, 'native', dr.VARIANTS['L4-flow'])
    a, _, _ = dr.fit_seed(frame, cache, prepared, 7, 2, 'cpu')
    b, info, _ = dr.fit_seed(frame, cache, prepared, 7, 2, 'cpu', focal_gamma=2.0, pos_weight_power=1.0, lr=1e-2)
    assert info['train_options'] == dict(focal_gamma=2.0, pos_weight_power=1.0, lr=1e-2)
    assert not np.allclose(a.raw_3, b.raw_3)


def test_zero_dropout_adds_nothing_and_dropout_only_acts_while_training():
    frame, cache = toy()
    torch.manual_seed(1)
    plain = dr.build_model_class(torch, layers=4, flow=True)()
    torch.manual_seed(1)
    dropped = dr.build_model_class(torch, layers=4, flow=True, dropout=0.5)()
    batch, _ = dr.flow_collate(torch)([(cache['graphs'][frame.run_id[0]][0], [(RID, [0.0, 1.0], 0)])])
    plain.eval(), dropped.eval()
    assert torch.equal(plain(batch), dropped(batch))  # same weights; dropout is off in eval mode
    dropped.train()
    assert not torch.equal(plain(batch), dropped(batch))


def test_state_out_and_init_state_round_trip():
    frame, cache = toy()
    prepared = dr.prepare(frame, 'native', dr.VARIANTS['L4-flow'])
    state = {}
    a, _, _ = dr.fit_seed(frame, cache, prepared, 7, 2, 'cpu', state_out=state)
    b, info, _ = dr.fit_seed(frame, cache, prepared, 8, 0, 'cpu', init_state=state, select_best=False)
    assert info['train_options']['init_state'] == 'given'
    assert np.allclose(a.raw_3, b.raw_3, atol=1e-6)  # zero epochs from the saved weights: the same model


def test_training_on_another_partition_uses_only_its_rows():
    frame, cache = toy()
    frame.loc[frame.partition == 'test', 'partition'] = 'adapt'
    prepared = dr.prepare(frame, 'native', dr.VARIANTS['L4-flow'])
    _, info, _ = dr.fit_seed(frame, cache, prepared, 7, 1, 'cpu', train_partition='adapt', calibrate_on='adapt',
                             select_best=False)
    assert info['train_options'] == dict(train_partition='adapt', calibrate_on='adapt', select_best=False)


# ------------------------------------------------------------------------------------- leave one family out

def test_holding_out_the_original_family_is_the_original_split():
    frame, _ = toy()
    assert g.lofo_frame(frame, 'gamma').partition.equals(frame.partition)


def test_another_fold_resplits_the_original_family_by_whole_groups():
    frame, _ = toy(groups_per_family=5)
    fold = g.lofo_frame(frame, 'alpha')
    assert set(fold[fold.family == 'alpha'].partition) == {'heldout_family'}
    gamma = fold[fold.family == 'gamma'].drop_duplicates('group_id').partition.value_counts().to_dict()
    assert gamma == {'train': 3, 'validation': 1, 'test': 1}
    beta = frame.family == 'beta'
    assert fold.partition[beta].equals(frame.partition[beta])  # other families keep their partition
    assert fold.groupby('group_id').partition.nunique().max() == 1
    assert g.lofo_frame(frame, 'alpha').partition.equals(fold.partition)  # deterministic


def test_a_fold_without_validation_positives_is_reported():
    frame, _ = toy()
    frame.loc[frame.partition == 'validation', ['y_1', 'y_3', 'y_5']] = 0.0
    assert g.fold_problems(frame) == ['validation has one class at k = 3']


# ---------------------------------------------------------------------------------------------- adaptation

def test_adaptation_plan_keeps_evaluation_groups_apart_and_nests_sets():
    frame, _ = toy(groups_per_family=9)
    evaluation, plans = g.adaptation_plan(frame, eval_groups=5, sizes=(1, 2, 4), draws=3)
    pool = set(frame[frame.partition == 'heldout_family'].group_id) - set(evaluation)
    assert len(evaluation) == 5 and len(pool) == 4
    assert all(set(chosen) <= pool for _, _, chosen in plans)
    assert sum(1 for n, _, _ in plans if n == 4) == 1      # the whole pool is one set, kept once
    for d in {d for _, d, _ in plans}:
        sets = {n: set(c) for n, dd, c in plans if dd == d}
        assert all(sets[a] <= sets[b] for a in sets for b in sets if a < b)  # nested within a draw


def test_adapt_frames_never_fit_on_evaluation_groups():
    frame, _ = toy(groups_per_family=9)
    evaluation, plans = g.adaptation_plan(frame, eval_groups=5)
    _, _, chosen = plans[1]
    source, finetune, retrain = g.adapt_frames(frame, evaluation, chosen)
    for f in (source, finetune, retrain):
        assert set(f[f.group_id.isin(evaluation)].partition) == {'heldout_family'}
        assert f[frame.partition != 'heldout_family'].partition.equals(frame[frame.partition != 'heldout_family'].partition)
    assert set(finetune[finetune.group_id.isin(chosen)].partition) == {'adapt'}
    assert set(retrain[retrain.group_id.isin(chosen)].partition) == {'train'}
    assert 'adapt' not in set(source.partition) and 'train' not in set(source[source.family == 'gamma'].partition)


def test_recalibration_is_monotone_per_horizon():
    frame, cache = toy(groups_per_family=9)
    evaluation, plans = g.adaptation_plan(frame, eval_groups=5)
    source, _, _ = g.adapt_frames(frame, evaluation, plans[-1][2])
    prepared = dr.prepare(source, 'native', dr.VARIANTS['L4-flow'])
    scored, _, _ = dr.fit_seed(source, cache, prepared, 7, 1, 'cpu')
    recal = g.recalibrate(scored, source, plans[-1][2])
    for k in (1, 3, 5):  # a logistic map of the logit: the order is kept (or exactly reversed by a negative slope)
        assert abs(scored[f'raw_{k}'].corr(recal[f'raw_{k}'], method='spearman')) == pytest.approx(1)


def test_recalibration_refuses_a_single_class():
    frame, cache = toy(groups_per_family=9)
    evaluation, plans = g.adaptation_plan(frame, eval_groups=5)
    chosen = plans[0][2]
    frame.loc[frame.group_id.isin(chosen), ['y_1', 'y_3', 'y_5']] = 0.0
    scored = frame[g.KEYS].assign(**{f'{c}_{k}': 0.5 for c in ('raw', 'p') for k in (1, 3, 5)})
    assert g.recalibrate(scored, frame, chosen) is None


# ------------------------------------------------------------------------------------------ cohort transfer

def test_merge_keeps_source_partitions_and_marks_target_rows():
    fs, cs = toy(prefix='s')
    ft, ct = toy(prefix='t', seed=1)
    frame, cache = g.merge_cohorts('scripted', 'native', fs, ft, cs, ct)
    assert set(frame[frame.run_id.isin(fs.run_id)].partition) == set(fs.partition)
    assert set(frame[frame.run_id.isin(ft.run_id)].partition) == {'target:' + p for p in set(ft.partition)}
    assert set(cache['graphs']) == set(cs['graphs']) | set(ct['graphs'])
    assert frame.group_id.str.startswith(('scripted:', 'native:')).all()


def test_merge_refuses_colliding_runs_types_and_columns():
    fs, cs = toy(prefix='s')
    with pytest.raises(ValueError, match='run ids'):
        g.merge_cohorts('scripted', 'native', fs, fs.copy(), cs, cs)
    ft, ct = toy(prefix='t')
    with pytest.raises(ValueError, match='static columns'):
        g.merge_cohorts('scripted', 'native', fs, ft.drop(columns='lin__b'), cs, ct)
    retyped = dict(ct, registry=[dict(resource_id=RID, resource_type='file')])
    with pytest.raises(ValueError, match='two types'):
        g.merge_cohorts('scripted', 'native', fs, ft, cs, retyped)


def test_transfer_trains_on_source_rows_only_and_scores_the_target():
    fs, cs = toy(prefix='s')
    ft, ct = toy(prefix='t', seed=1)
    frame, cache = g.merge_cohorts('scripted', 'native', fs, ft, cs, ct)
    prepared = dr.prepare(frame, 'transfer', dr.VARIANTS['L4-flow-pool-static'])
    scored, _, _ = dr.fit_seed(frame, cache, prepared, 7, 1, 'cpu')
    assert set(ft.run_id) <= set(scored.run_id)
    # the static block is standardized on the source's train rows only
    train = frame[frame.eligible].reset_index(drop=True).partition == 'train'
    assert np.allclose(prepared['static'][train.to_numpy()].mean(0), 0, atol=1e-5)


# ------------------------------------------------------------- every command end to end (1 epoch, toy cohort)

@pytest.fixture
def toy_world(tmp_path, monkeypatch):
    """Both cohorts are toy cohorts; results go to tmp_path. Exercises the file layout, resuming and summaries."""
    cohorts = {'native': toy(groups_per_family=9, prefix='n'), 'scripted': toy(prefix='s', seed=1)}
    cohorts['scripted'][0]['partition'] = cohorts['scripted'][0].partition.replace('heldout_family', 'test')
    monkeypatch.setattr(dr, 'OUT', tmp_path / 'out')
    monkeypatch.setattr(dr, 'SAMPLES', {c: tmp_path / c for c in cohorts})
    monkeypatch.setattr(g.experiment, 'load', lambda samples, transfer: cohorts[Path(samples).name][0].copy())
    monkeypatch.setattr(dr, 'load_cache', lambda cohort: cohorts[cohort][1])
    return tmp_path / 'out'


def test_every_command_runs_end_to_end_and_writes_only_week10(toy_world):
    pytest.importorskip('xgboost', reason='the synthetic study\'s XGBoost reference needs xgboost')
    from pathlib import Path as P
    week9 = toy_world / 'native' / 'runs' / 'L4' / g.run_tag(40, 'cpu')
    week9.mkdir(parents=True)
    (toy_world / 'native' / 'runs' / 'L4-flow' / g.run_tag(40, 'cpu')).mkdir(parents=True)
    frame, cache = g.experiment.load('native', False), dr.load_cache('native')
    for name in ('L4', 'L4-flow'):  # stand-ins for week 9's finished runs
        scored, _, _ = dr.fit_seed(frame, cache, dr.prepare(frame, 'native', dr.VARIANTS[name]), 7, 1, 'cpu')
        scored.to_parquet(toy_world / 'native' / 'runs' / name / g.run_tag(40, 'cpu') / 'predictions_seed7.parquet')
    before = {p: p.stat().st_mtime for p in (toy_world / 'native' / 'runs').rglob('*')}

    boot = g.against('native', 'L4', device='cpu')
    assert set(boot.variant) == {'L4-flow'}
    table, _ = g.lofo(['L4-flow'], device='cpu', smoke=True)
    assert set(table.family) == {'alpha', 'beta', 'gamma'}
    table, _ = g.grid('native', 'L4-flow', ('base', 'drop0.2', 'focal2'), device='cpu', smoke=True)
    assert {'L4-flow+base', 'L4-flow+drop0.2', 'L4-flow+focal2'} <= set(table.config)
    by_size, _ = g.adapt('L4-flow', device='cpu', smoke=True)
    assert set(by_size.method) == {'zero-shot', 'recalibrate', 'finetune', 'retrain'}
    table, _ = g.transfer('scripted', 'native', ['L4-static'], device='cpu', smoke=True)
    assert set(table.training) == {'transferred'}  # no in-domain week-9 run of L4-static at this tag

    assert {p: p.stat().st_mtime for p in (toy_world / 'native' / 'runs').rglob('*')} == before
    written = {p.relative_to(toy_world).parts[1] for p in toy_world.rglob('*.csv')}
    assert written <= {'week10', 'week10-smoke'}
