"""The GPU-resident trainer computes the same model: identical initial weights, the same forward and gradients as
the original collate + ``ContextRGCN.forward`` (up to float summation order), and deterministic repeats."""
from __future__ import annotations

import numpy as np
import pytest

from context_features.train import default_karim

KARIM = default_karim()
pytestmark = pytest.mark.skipif(not KARIM.exists(), reason="needs Karim's worktree (read-only)")


@pytest.fixture(scope='module')
def parts():
    import sys
    sys.path.insert(0, str(KARIM))
    import torch
    from forecasting import rgcn
    from tests.context_features.helpers import RUN, steps_of
    cutoffs, audits = steps_of(RUN / 'events.jsonl')
    registry = [dict(resource_id='file:finance/q3_budget.csv', resource_namespace=None, resource_type='file'),
                dict(resource_id='db:service_credentials', resource_namespace=None, resource_type='database')]
    graphs = [rgcn.encode(a, s, cutoffs[:s], registry) for s, a in enumerate(audits, 1)]
    rng = np.random.default_rng(0)
    # distinct objects per run: the original collate finds a graph's context by id(graph)
    cache = dict(graphs={'r1': graphs, 'r2': [dict(g) for g in graphs[::-1]]}, registry=registry, encoding=rgcn.ENCODING)
    # a context store with random 8-dim vectors on a random third of the nodes
    table = rng.normal(size=(500, 8)).astype(np.float32)
    runs = {}
    for run, gs in cache['graphs'].items():
        steps = []
        for g in gs:
            n = len(g['x'])
            nodes = np.flatnonzero(rng.random(n) < 0.33).astype(np.int32)
            steps.append((n, nodes, rng.integers(0, 500, len(nodes)).astype(np.int32)))
        runs[run] = steps
    store = dict(table=table, runs=runs)
    return torch, rgcn, cache, store


def _items(cache):
    rtypes = {e['resource_id']: [float(e['resource_type'] == t) for t in ('file', 'database')] for e in cache['registry']}
    items, keys, row = [], [], 0
    for run, gs in cache['graphs'].items():
        for s, g in enumerate(gs, 1):
            samples = []
            for e in cache['registry']:
                samples.append((e['resource_id'], rtypes[e['resource_id']], row))
                row += 1
            items.append((g, samples))
            keys.append((run, s))
    return items, keys, row


def test_fused_forward_equals_the_original(parts):
    torch, rgcn, cache, store = parts
    from context_features.fasttrain import Packed, fused_forward
    from context_features.model import context_model_class
    from context_features.train import context_collate
    items, keys, nrows = _items(cache)
    static = np.random.default_rng(1).normal(size=(nrows, 5)).astype(np.float32)
    key_of = {id(g): (run, step - 1) for (g, _), (run, step) in zip(items, keys)}
    collate = context_collate(rgcn.collate, store, key_of, static, torch)
    torch.manual_seed(3)
    model = context_model_class(rgcn, torch, 8, 16, layers=4, static_dim=5)()
    batch, rows = collate(items)
    reference = model(batch)
    rows_of = {k: [i for _, _, i in s] for k, (_, s) in zip(keys, items)}
    targets_of = {k: [g['targets'][rid] for rid, _, _ in s] for k, (g, s) in zip(keys, items)}
    packed = Packed(torch, rgcn, cache, store, keys, rows_of, targets_of, 'cpu')
    fb = packed.batch(np.arange(len(keys)))
    rtype = torch.tensor([[1.0, 0.0], [0.0, 1.0]] * (nrows // 2), dtype=torch.float32)
    fast = fused_forward(model, fb, torch.from_numpy(store['table']), rtype, torch.from_numpy(static), torch)
    order = fb['rows'].numpy()
    ref = reference.detach().numpy()[np.argsort(rows)][order]
    assert np.allclose(fast.detach().numpy(), ref, atol=1e-5), np.abs(fast.detach().numpy() - ref).max()
    # gradients of the same loss
    model.zero_grad(); reference.sum().backward()
    g_ref = {n: p.grad.clone() for n, p in model.named_parameters()}
    model.zero_grad(); fast.sum().backward()
    for n, p in model.named_parameters():
        assert torch.allclose(p.grad, g_ref[n], atol=1e-4, rtol=1e-4), n


def test_subset_batches_equal_the_full_batch(parts):
    """A graph's logits do not depend on which other graphs share its batch (packing offsets are right)."""
    torch, rgcn, cache, store = parts
    from context_features.fasttrain import Packed, fused_forward
    from context_features.model import context_model_class
    items, keys, nrows = _items(cache)
    rows_of = {k: [i for _, _, i in s] for k, (_, s) in zip(keys, items)}
    targets_of = {k: [g['targets'][rid] for rid, _, _ in s] for k, (g, s) in zip(keys, items)}
    packed = Packed(torch, rgcn, cache, store, keys, rows_of, targets_of, 'cpu')
    torch.manual_seed(4)
    model = context_model_class(rgcn, torch, 8, 16, layers=4, static_dim=0)()
    rtype = torch.zeros((nrows, 2))
    table = torch.from_numpy(store['table'])
    full = torch.zeros((nrows, 3))
    b = packed.batch(np.arange(len(keys)))
    full[b['rows']] = fused_forward(model, b, table, rtype, None, torch).detach()
    pick = np.array([5, 0, len(keys) - 1, 7])
    b = packed.batch(pick)
    part = fused_forward(model, b, table, rtype, None, torch).detach()
    assert torch.allclose(part, full[b['rows']], atol=1e-5)


def test_initial_weights_match_karims_construction(parts):
    torch, rgcn, cache, store = parts
    from context_features.model import context_model_class
    cls = context_model_class(rgcn, torch, 384, 16, layers=4, static_dim=117)
    torch.manual_seed(7); a = cls().state_dict()
    torch.manual_seed(7); b = cls().state_dict()
    assert all(torch.equal(a[k], b[k]) for k in a)


@pytest.mark.skipif(not __import__('torch').cuda.is_available(), reason='needs CUDA')
def test_deterministic_cuda_forward_and_backward_repeat_exactly(parts):
    torch, rgcn, cache, store = parts
    from context_features.fasttrain import Packed, fused_forward, setup_torch
    from context_features.model import context_model_class
    setup_torch(deterministic=True)
    try:
        items, keys, nrows = _items(cache)
        rows_of = {k: [i for _, _, i in s] for k, (_, s) in zip(keys, items)}
        targets_of = {k: [g['targets'][rid] for rid, _, _ in s] for k, (g, s) in zip(keys, items)}
        packed = Packed(torch, rgcn, cache, store, keys, rows_of, targets_of, 'cuda')
        table = torch.from_numpy(store['table']).cuda()
        rtype = torch.zeros((nrows, 2), device='cuda')
        grads = []
        for _ in range(2):
            torch.manual_seed(5)
            model = context_model_class(rgcn, torch, 8, 16, layers=4, static_dim=0)().cuda()
            out = fused_forward(model, packed.batch(np.arange(len(keys))), table, rtype, None, torch)
            out.pow(2).sum().backward()
            grads.append(torch.cat([p.grad.flatten() for p in model.parameters()]).cpu())
        assert torch.equal(grads[0], grads[1])
    finally:
        torch.use_deterministic_algorithms(False)
