"""Versioned stores refuse incompatible encodings; the adapter gives every method the same R-GCN."""
import os
import sys
from pathlib import Path

import numpy as np
import pytest

from common.config.settings import ROOT
from context_features.methods import NoContext
from context_features.schema import ContextSchemaError, check_header, header
from context_features.scrub import SCRUBBER_VERSION

KARIM = Path(os.environ.get('SG_KARIM_WORKTREE', ROOT.parent / 'karim' if ROOT.parent.name == 'worktrees'
                            else ROOT / '.runtime/worktrees/karim'))


def _header(**changes):
    base = dict(method='m', method_version='1', encoder=dict(model='x', revision='r'), dim=12, scrubber=SCRUBBER_VERSION,
                cohort='native', cache_digest='abc', graph_code=dict(karim_commit='5aacfc0'))
    return header(**{**base, **changes})


@pytest.mark.parametrize('change', [dict(method_version='2'), dict(encoder=dict(model='x', revision='r2')), dict(dim=384),
                                    dict(scrubber='context-scrub/0'), dict(cohort='scripted'), dict(cache_digest='def')])
def test_incompatible_store_is_refused(change):
    check_header(_header(), _header())
    with pytest.raises(ContextSchemaError):
        check_header(_header(**change), _header())


def test_store_without_header_or_with_tampered_digest_is_refused():
    with pytest.raises(ContextSchemaError):
        check_header({}, _header())
    tampered = _header()
    tampered['key_digest'] = '0' * 64
    with pytest.raises(ContextSchemaError):
        check_header(tampered, _header())


def test_method_base_deduplicates_and_keeps_row_order():
    class Item:
        def __init__(self, text):
            self.text = text

    class Length(NoContext):
        dim = 1

        def compute(self, keys, histories):
            return np.array([[len(k)] for k in keys], np.float32)

    method = Length()
    out = method.represent([(Item('ab'),), (Item('abc'),), (Item('ab'),)])
    assert out[:, 0].tolist() == [2, 3, 2] and method.stats['unique_inputs'] == 2
    assert NoContext.attaches is False  # the graph-only control attaches nothing


def _rgcn():
    if not (KARIM / 'forecasting/rgcn.py').exists():
        pytest.skip('Karim forecasting worktree (5aacfc0) not checked out; set SG_KARIM_WORKTREE')
    sys.path.insert(0, str(KARIM))
    sys.path.insert(0, str(ROOT / 'experiments/dynamic_graph'))
    import torch
    import variants
    experiment, exporter, rgcn = variants.karim_modules(KARIM)
    return torch, rgcn, variants


def _batch(torch, rgcn, ctx_dim, static_dim, seed=0):
    g = torch.Generator().manual_seed(seed)
    n = 9
    edges = [(torch.tensor([0, 1, 2]), torch.tensor([3, 4, 5])) if r % 3 == 0 else (torch.zeros(0, dtype=torch.long),) * 2
             for r in range(2 * len(rgcn.RELATIONS))]
    return dict(x=torch.rand(n, rgcn.NODE_DIM, generator=g), edges=edges, graph_of=torch.tensor([0] * 5 + [1] * 4),
                graphs=2, target=torch.tensor([3, -1, 6]), sample_graph=torch.tensor([0, 0, 1]),
                rtype=torch.tensor([[1.0, 0], [0, 1], [1, 0]]), static=torch.rand(3, static_dim, generator=g),
                ctx=torch.rand(n, ctx_dim, generator=g), ctx_mask=torch.zeros(n))


def test_zero_context_model_is_exactly_leens_e6_l4_static():
    torch, rgcn, variants = _rgcn()
    from context_features.model import context_model_class
    static_dim = 117
    leen = variants.build_model_class(rgcn, torch, layers=4, static_dim=static_dim)()
    ours = context_model_class(rgcn, torch, ctx_dim=384, static_dim=static_dim)()
    state = ours.state_dict()
    for name, value in leen.state_dict().items():
        target = state[name]
        if value.shape != target.shape:  # first layer: Leen's 38 inputs, ours 38 + flag + adapter width
            target.zero_()
            target[tuple(slice(0, s) for s in value.shape)] = value
        else:
            target.copy_(value)
    ours.load_state_dict(state)
    batch = _batch(torch, rgcn, 384, static_dim)
    with torch.no_grad():
        assert torch.equal(leen(batch), ours(batch))


def test_adapter_gives_every_method_the_same_relational_layers():
    torch, rgcn, _ = _rgcn()
    from context_features.model import CTX_WIDTH, context_model_class
    shapes = {}
    for dim in (1, 14, 384):
        model = context_model_class(rgcn, torch, ctx_dim=dim, static_dim=117)()
        shapes[dim] = [tuple(p.shape) for n, p in model.named_parameters() if not n.startswith('adapter')]
        assert model.adapter.out_features == CTX_WIDTH
        batch = _batch(torch, rgcn, dim, 117)
        batch['ctx_mask'][:4] = 1
        assert model(batch).shape == (3, len(rgcn.HORIZONS))
        x = model.node_input(batch)
        assert torch.equal(x[4:, rgcn.NODE_DIM:], torch.zeros_like(x[4:, rgcn.NODE_DIM:]))  # no context: exact zeros
    assert shapes[1] == shapes[14] == shapes[384]
