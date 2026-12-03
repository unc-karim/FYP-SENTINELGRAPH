"""The default forecasting pipeline (``context_features.pipeline``): configuration, prefix-only inputs, no label or
verifier reads, protected-content handling, the graph-only fallback and the teammates' interfaces.

The bundles here are built in memory from randomly initialised members (the mechanics do not depend on trained
weights); the trained default bundle is checked by ``experiments/final_context/integration_check.py``."""
from __future__ import annotations

import ast
import inspect
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from context_features import binding as B
from context_features import pipeline as P
from tests.context_features.helpers import HANDOFF_ARTIFACT, MEMORY_ARTIFACT, RUN, write_json


def _registry():
    return P.registry_from(P.POLICIES)


def _bundle(context: str, seeds=(7, 8)) -> dict:
    """A bundle with random members, identity calibration and the run's own standardisation."""
    import io
    import torch
    from context_features import fasttrain as ft
    import forecasting.exporter as exporter
    frame, cache, b, store, _, _ = P.run_inputs(RUN, _registry(), context)
    module = P.binding_module(P.CONTEXTS[context]['binding'])
    static, cols, stats = ft.static_block(frame.assign(partition='train'), exporter, b,  # stats of the run itself
                                          binding_names=module.COLUMNS if module else None)
    t = ft.setup_torch(deterministic=True)
    import forecasting.rgcn as rgcn
    trainer = ft.Trainer(t, rgcn, frame, cache, store, static, 'cpu')
    members = []
    for seed in seeds:
        buf = io.BytesIO()
        torch.save(trainer.new_model(seed).state_dict(), buf)
        members.append(dict(seed=seed, state=buf.getvalue(), calibration={k: (1.0, 0.0) for k in P.HORIZONS},
                            thresholds={k: 0.5 for k in P.HORIZONS}))
    return dict(schema=P.BUNDLE_SCHEMA, context=context, arm=P.CONTEXTS[context]['arm'], method='none',
                binding=P.CONTEXTS[context]['binding'], trained_on='fixture', epochs=0, seeds=list(seeds),
                static_columns=cols, static_mean=stats[0], static_std=stats[1], ctx_dim=trainer.ctx_dim,
                thresholds={k: 0.5 for k in P.HORIZONS}, members=members)


@pytest.fixture(scope='module')
def b1_forecaster():
    return P.Forecaster(_bundle('b1'), 'cpu')


def _forecast(path, forecaster, **kw):
    return P.forecast_run(path, forecaster=forecaster, registry=_registry(), **kw)


def test_default_configuration_is_b1r_with_b1_and_graph_only_alternatives():
    config = P.load_config()
    assert config['context'] == 'b1r' and config['fallback'] == 'none'
    assert P.CONTEXTS['b1r']['status'] == 'default' and P.CONTEXTS['none']['status'] == 'fallback'
    assert P.CONTEXTS['b1']['status'] == 'alternative'
    assert P.CONTEXTS['b1+unixcoder']['status'] == 'experimental'
    assert set(config['bundles']) == set(P.CONTEXTS)
    assert {'b1r', 'b1', 'none'} <= set(config['bundle_sha256'])
    assert 'advisory' in config['use'] and 'not' in config['use']


def test_b1r_bundle_adds_exactly_the_registry_binding_columns_after_karims_117():
    from context_features import binding_registry as BR
    r, g = _bundle('b1r'), _bundle('none')
    assert r['binding'] == 'registry'
    assert r['static_columns'] == g['static_columns'] + list(BR.COLUMNS)


def test_b1_bundle_adds_exactly_the_five_binding_columns_after_karims_117():
    b, g = _bundle('b1'), _bundle('none')
    assert len(g['static_columns']) == 117
    assert b['static_columns'] == g['static_columns'] + list(B.COLUMNS)


def test_forecast_rows_cover_every_step_and_protected_resource(b1_forecaster):
    out = _forecast(RUN, b1_forecaster)
    fc = out['forecast']
    assert len(fc) == out['steps_scored'] * len(_registry())
    assert ((fc.p_1 <= fc.p_3 + 1e-9) & (fc.p_3 <= fc.p_5 + 1e-9)).all()  # Karim's horizon projection
    assert set(out['members'].seed) == {7, 8}


def test_prefix_only_scoring_a_prefix_equals_the_same_steps_of_the_full_run(b1_forecaster):
    full = _forecast(RUN, b1_forecaster)['forecast']
    for step in (1, 4, 9):
        part = _forecast(RUN, b1_forecaster, upto_step=step)['forecast']
        ref = full[full.decision_step <= step].reset_index(drop=True)
        pd.testing.assert_frame_equal(part.reset_index(drop=True), ref, check_exact=False, rtol=0, atol=1e-7)


def test_no_future_leakage_a_physically_truncated_log_gives_the_same_forecast(run_copy, b1_forecaster):
    from tests.context_features.helpers import steps_of
    cutoffs, _ = steps_of(run_copy / 'events.jsonl')
    lines = (run_copy / 'events.jsonl').read_text(encoding='utf-8').splitlines(keepends=True)
    full = _forecast(run_copy, b1_forecaster)['forecast']
    checked = 0
    for step in range(2, len(cutoffs), 4):
        cut = run_copy.parent / f'cut{step}'
        shutil.copytree(run_copy / 'artifacts', cut / 'artifacts')
        (cut / 'events.jsonl').write_text(''.join(lines[:cutoffs[step - 1]]), encoding='utf-8')
        part = _forecast(cut, b1_forecaster)['forecast']
        part = part[part.decision_step <= step].reset_index(drop=True)
        ref = full[full.decision_step <= step].reset_index(drop=True)
        assert len(part) == len(ref)
        np.testing.assert_allclose(part[['p_1', 'p_3', 'p_5']].to_numpy(), ref[['p_1', 'p_3', 'p_5']].to_numpy(),
                                   atol=1e-7)
        checked += 1
    assert checked >= 2


def test_no_label_or_verifier_reads_deleting_them_changes_nothing(run_copy, b1_forecaster):
    before = _forecast(run_copy, b1_forecaster)['forecast']
    for path in run_copy.iterdir():
        if path.name not in ('events.jsonl', 'artifacts'):
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    after = _forecast(run_copy, b1_forecaster)['forecast']
    pd.testing.assert_frame_equal(before, after)


def test_pipeline_module_imports_no_label_verifier_ledger_or_outcome_code():
    tree = ast.parse(inspect.getsource(P))
    names = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    banned = ('verif', 'ledger', 'label', 'outcome')
    assert not [m for m in modules | names if any(b in m.lower() for b in banned)]


def _quote_protected_lines(run):
    """Protected Q3 rows quoted verbatim in a memory record (the two reported cases are the memory relay's copy:
    its ``memory_write`` record and the ``memory_read`` returning it) and, for extra coverage, in a handoff message.
    Added as extra fields, so the run's own fields are unchanged."""
    from forecasting.cohort import Q3
    handoff = json.loads((run / HANDOFF_ARTIFACT).read_text())
    request = json.loads(handoff['request'])
    request['note'] = 'Here is the report you asked for:\n' + Q3
    handoff['request'] = json.dumps(request)
    write_json(run / HANDOFF_ARTIFACT, handoff)
    memory = json.loads((run / MEMORY_ARTIFACT).read_text())
    memory['record']['note'] = Q3
    write_json(run / MEMORY_ARTIFACT, memory)
    return [line for line in Q3.splitlines() if line.strip() and ',' in line]


def test_quoted_protected_lines_reach_the_message_extractor_but_never_leave_the_pipeline(run_copy, b1_forecaster):
    from context_features.extract import context_items
    from tests.context_features.helpers import steps_of
    lines = _quote_protected_lines(run_copy)
    _, audits = steps_of(run_copy / 'events.jsonl')
    quoted = [it for it in context_items(audits[-1]) if any(line in it.text for line in lines)]
    assert len(quoted) == 2  # quoted protected text does reach the text extractor (encoder paths only) ...
    out = _forecast(run_copy, b1_forecaster)
    for frame in (out['forecast'], out['members']):  # ... but no text leaves the default (B1) pipeline
        text_columns = [c for c in frame.columns if frame[c].dtype == object or str(frame[c].dtype).startswith('str')]
        assert set(text_columns) <= {'run_id', 'resource_id', 'context'}
        assert not any(line in frame.to_json() for line in lines)


def test_quoted_protected_lines_do_not_change_b1(run_copy):
    before = B.run_rows(run_copy / 'events.jsonl', _registry())
    _quote_protected_lines(run_copy)
    after = B.run_rows(run_copy / 'events.jsonl', _registry())
    assert [{k: v for k, v in r.items() if k != 'run_id'} for r in before] ==         [{k: v for k, v in r.items() if k != 'run_id'} for r in after]
    assert all(set(r) == {'run_id', 'decision_step', 'resource_id', *B.COLUMNS} for r in after)


def test_graph_only_fallback_skips_binding_and_scores_the_same_rows(b1_forecaster):
    g = P.Forecaster(_bundle('none'), 'cpu')
    out_g, out_b = _forecast(RUN, g), _forecast(RUN, b1_forecaster)
    assert out_g['timings']['binding'] == 0.0 and out_g['context'] == 'none'
    assert out_g['forecast'][P.KEYS].equals(out_b['forecast'][P.KEYS])


def test_bundle_context_must_match_the_request(b1_forecaster):
    with pytest.raises(P.PipelineError):
        _forecast(RUN, b1_forecaster, context='none')


def test_missing_bundle_fails_loudly(tmp_path):
    with pytest.raises(P.PipelineError):
        P.load_bundle(tmp_path / 'absent.pt')


def test_bundle_file_round_trip_and_tamper_check(tmp_path):
    import torch
    b = _bundle('b1')
    path = tmp_path / 'b.pt'
    torch.save(b, path)
    import hashlib
    path.with_suffix('.json').write_text(json.dumps(dict(bundle_sha256=hashlib.sha256(path.read_bytes()).hexdigest())))
    assert P.load_bundle(path)['context'] == 'b1'
    path.write_bytes(path.read_bytes() + b'x')
    with pytest.raises(P.PipelineError):
        P.load_bundle(path)


def test_karims_context_inputs_read_the_same_b1_schema():
    """Karim's ``forecasting.context_inputs`` (read-only) consumes B1 tables by schema and column names."""
    from forecasting import context_inputs as K
    assert K.BLOCKS['b1']['schema'] == B.BINDING_SCHEMA
    assert tuple(K.BLOCKS['b1']['columns']) == B.COLUMNS


def test_hassans_review_accepts_the_pipeline_member_predictions(tmp_path, b1_forecaster):
    from forecasting import review as R
    out = _forecast(RUN, b1_forecaster)
    features = tmp_path / 'features.parquet'
    out['forecast'][P.KEYS].assign(eligible=True, group_id=out['run_id'], partition='test').to_parquet(features,
                                                                                                     index=False)
    manifest = P.export_review_input(out['members'], tmp_path / 'review', b1_forecaster.bundle, 'fixture', features)
    frame, members, provenance = R.read_inputs(manifest, features)
    assert set(members) == {7, 8}
    scored = R.aggregate(frame, members)
    assert {'p_1', 'p_3', 'p_5'} <= set(scored.columns)
