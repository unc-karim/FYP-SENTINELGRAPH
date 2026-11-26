"""Youssef's context tables as a readout block of the dynamic-graph R-GCN (forecasting.context_inputs)."""

import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from forecasting import context_inputs as ci
from forecasting import dynamic_rgcn as dr

B1 = ci.BLOCKS['b1']['columns']

# The seven variants as they were before context was added: they must never change.
ORIGINAL = {
    'L4': dict(layers=4),
    'L4-static': dict(layers=4, static=True),
    'L4-flow': dict(layers=4, flow=True),
    'L4-flow-pool': dict(layers=4, flow=True, flow_pool=True),
    'L2-flow': dict(layers=2, flow=True),
    'L4-flow-static': dict(layers=4, flow=True, static=True),
    'L4-flow-pool-static': dict(layers=4, flow=True, flow_pool=True, static=True),
}


def frame():
    """Six rows, one ineligible; train rows first, then validation."""
    return pd.DataFrame(dict(run_id=['r1', 'r1', 'r2', 'r2', 'r3', 'r3'], decision_step=[1, 2, 1, 2, 1, 2],
                             resource_id=['db:x'] * 6, eligible=[True, True, True, False, True, True],
                             partition=['train', 'train', 'train', 'train', 'validation', 'validation']))


def write_table(tmp_path, cohort='native', rows=None, schema='sg-binding-features/0.1', digest=None):
    samples = tmp_path / ci.SAMPLES[cohort]
    samples.mkdir(parents=True, exist_ok=True)
    (samples / 'manifest.json').write_text('{"export": 1}')
    keys = frame()[ci.KEYS]
    table = keys.copy()
    for i, col in enumerate(B1):
        table[col] = np.arange(len(keys), dtype=float) * (i + 1)
    table = table.iloc[::-1] if rows is None else rows(table)  # stored in another order than the frame
    out = tmp_path / 'context' / cohort / 'binding'
    out.mkdir(parents=True, exist_ok=True)
    table.to_parquet(out / 'binding.parquet', index=False)
    digest = digest or hashlib.sha256((samples / 'manifest.json').read_bytes()).hexdigest()
    (out / 'binding_header.json').write_text(json.dumps(dict(schema=schema, version='binding/2', columns=list(B1),
                                                             samples_manifest_sha256=digest, rows=len(table))))
    return samples


def test_rows_are_joined_by_key_in_the_order_train_iterates(tmp_path):
    samples = write_table(tmp_path)
    x = ci.load_block(frame(), 'native', 'b1', samples, tmp_path)
    # eligible rows of the frame are positions 0, 1, 2, 4, 5; column 0 holds the position, column 1 twice it
    assert x[:, 0].tolist() == [0, 1, 2, 4, 5]
    assert x[:, 1].tolist() == [0, 2, 4, 8, 10]


def test_a_table_from_another_export_is_refused(tmp_path):
    samples = write_table(tmp_path, digest='0' * 64)
    with pytest.raises(ci.ContextTableError, match='another samples export'):
        ci.load_block(frame(), 'native', 'b1', samples, tmp_path)


def test_a_missing_row_is_refused(tmp_path):
    samples = write_table(tmp_path, rows=lambda t: t.iloc[1:])
    with pytest.raises(ci.ContextTableError, match='does not cover'):
        ci.load_block(frame(), 'native', 'b1', samples, tmp_path)


def test_another_schema_is_refused(tmp_path):
    samples = write_table(tmp_path, schema='sg-binding-features/9')
    with pytest.raises(ci.ContextTableError, match='schema'):
        ci.load_block(frame(), 'native', 'b1', samples, tmp_path)


def test_a_missing_table_names_the_command_to_build_it(tmp_path):
    with pytest.raises(ci.ContextTableError, match='build it'):
        ci.load_block(frame(), 'scripted', 'b1', tmp_path, tmp_path)


def test_context_is_standardized_on_train_rows_only(tmp_path):
    samples = write_table(tmp_path)
    x = ci.context_matrix(frame(), 'native', ('b1',), samples, tmp_path)
    train = np.array([True, True, True, False, False])
    assert np.allclose(x[train].mean(0), 0, atol=1e-6)
    assert np.allclose(x[train].std(0), 1, atol=1e-5)


def test_firing_reports_a_constant_block(tmp_path):
    def constant(t):
        t[list(B1)] = 0.0
        return t
    samples = write_table(tmp_path, rows=constant)
    assert not ci.fires(frame(), 'native', ('b1',), samples, tmp_path)
    samples = write_table(tmp_path)
    assert ci.fires(frame(), 'native', ('b1',), samples, tmp_path)


def test_the_original_variants_are_unchanged():
    assert {k: dr.VARIANTS[k] for k in ORIGINAL} == ORIGINAL


def test_every_context_variant_has_a_parent_without_its_last_block():
    added = set(dr.VARIANTS) - set(ORIGINAL)
    assert added == set(dr.PARENT)
    for name, parent in dr.PARENT.items():
        child, base = dict(dr.VARIANTS[name]), dict(dr.VARIANTS[parent])
        assert child.pop('context')[:-1] == base.pop('context', ())
        assert child == base


def test_context_widens_only_the_readout_and_keeps_the_e6_layout():
    torch = pytest.importorskip('torch')
    count = lambda m: sum(p.numel() for p in m.parameters())
    e6 = dr.build_model_class(torch, layers=4, static_dim=117)()
    assert count(e6) == 87_619  # Leen's E6-L4-static
    with_b1 = dr.build_model_class(torch, layers=4, static_dim=117 + len(B1))()
    assert count(with_b1) - count(e6) == len(B1) * 32  # one extra input column per context feature, nothing else
