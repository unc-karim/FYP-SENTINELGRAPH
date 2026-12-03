"""Check measured replay uses the same graph, features and scoring entry points."""
import numpy as np
import pandas as pd

from context_features import offline_benchmark as bench
from context_features import pipeline as P
from tests.context_features.helpers import RUN
from tests.context_features.test_forecast_pipeline import _bundle


def test_incremental_inputs_and_frozen_outputs_match_reference():
    model = P.Forecaster(_bundle('b1'), 'cpu')
    registry = P.registry_from(P.POLICIES)
    current = P.run_inputs(RUN, registry, 'b1', upto_step=5)
    reference = P.run_inputs(RUN, registry, 'b1', upto_step=5, reference_prefixes=True)
    pd.testing.assert_frame_equal(current[0], reference[0], check_exact=True)
    np.testing.assert_array_equal(current[2], reference[2])
    a, _ = model.score(*current[:4])
    b, _ = model.score(*reference[:4])
    pd.testing.assert_frame_equal(a, b, check_exact=True)


def test_benchmark_sample_clock_and_stage_contract(tmp_path):
    path = bench.synthetic_trace(tmp_path / 'events.jsonl', padding=3, decisions=2)
    model = P.Forecaster(_bundle('b1', seeds=(7,)), 'cpu')
    result = bench.one_trace(path, model, P.registry_from(P.POLICIES), repeats=2, warmup=1)
    assert result['completed_actions'] == 2
    assert result['per_step']['total_per_step']['n'] == 4
    assert result['per_step']['total_per_step']['p95'] is None
    assert result['per_replay']['event_loading']['n'] == 2
    for row in result['step_samples']:
        assert row['edges'] > 0 and row['nodes'] > 0
        phases = row['phases_ms']
        assert phases['total_per_step'] >= phases['graph_prefix_construction']
        assert phases['reference_graph_prefix'] >= 0
        assert phases['incremental_graph_update'] >= 0
        assert phases['ensemble_inference'] > 0 and phases['calibration_projection'] > 0
        assert 0 < phases['output_serialization'] <= phases['total_per_step']
    assert bench.stats(list(range(100)))['p99'] is not None
