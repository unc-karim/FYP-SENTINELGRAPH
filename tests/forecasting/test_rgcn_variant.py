"""RGCNVariant (Leen's E6-L4-static, ported as options): the default reproduces RGCN exactly."""

import numpy as np
import pandas as pd
import torch

from forecasting.rgcn import NODE_DIM, RELATIONS, RGCN, RGCNVariant, collate, model_name, static_matrix


def tiny_batch(static_dim=0):
    rng = np.random.default_rng(0)
    graphs = []
    for n in (5, 7):
        edges = {r: np.zeros((0, 2), np.int64) for r in RELATIONS}
        edges['ACTED_BY'] = np.array([[0, 1], [2, 1], [3, 4]])
        edges['READ_FROM'] = np.array([[0, n - 1]])
        graphs.append(dict(x=rng.random((n, NODE_DIM)).astype(np.float32), edges=edges,
                           targets={'db:a': n - 1, 'file:b': -1}))
    items = [(g, [('db:a', [0.0, 1.0], 2 * i), ('file:b', [1.0, 0.0], 2 * i + 1)]) for i, g in enumerate(graphs)]
    batch, rows = collate(items)
    if static_dim:
        batch['static'] = torch.randn(len(rows), static_dim)
    return batch


def test_default_variant_computes_exactly_the_original_rgcn():
    torch.manual_seed(3)
    original = RGCN()
    variant = RGCNVariant(layers=2, residual=False, static_dim=0)
    state = {k.replace('l1.', 'layers.0.').replace('l2.', 'layers.1.'): v for k, v in original.state_dict().items()}
    variant.load_state_dict(state)
    batch = tiny_batch()
    assert torch.equal(original(batch), variant(batch))


def test_e6_takes_static_features_and_four_residual_layers():
    model = RGCNVariant(layers=4, residual=True, static_dim=117)
    out = model(tiny_batch(static_dim=117))
    assert out.shape == (4, 3)
    assert len(model.layers) == 4
    assert sum(p.numel() for p in model.parameters()) == 87_619  # Leen's E6-L4-static parameter count


def test_static_features_are_standardized_on_train_rows_only():
    frame = pd.DataFrame(dict(eligible=[True, True, True, False], partition=['train', 'train', 'test', 'train'],
                              event__a=[0.0, 2.0, 100.0, 5.0], lin__b=[1.0, 1.0, 3.0, 1.0], other=[9, 9, 9, 9]))
    x = static_matrix(frame)
    assert x.shape == (3, 2)                       # eligible rows; only the static blocks
    assert np.allclose(x[:2, 0], [-1, 1])          # mean 1, std 1 from the two train rows
    assert x[2, 0] == 99                           # test row scaled with train statistics, not its own
    assert np.allclose(x[:, 1], [0, 0, 2])         # zero train variance: centered, not divided


def test_variant_names_never_reuse_the_original_name():
    assert model_name(4, True, True) == 'R-GCN L4-res-static'
    assert model_name(None, False, False) == 'R-GCN L2'
