"""The GRU baseline is causal and the experiment partitions whole groups."""

import torch

from forecasting.experiment import FRACTIONS, split_groups
from forecasting.sequence import CausalGRU


def test_gru_output_at_t_ignores_later_steps():
    torch.manual_seed(0)
    model = CausalGRU(6).eval()
    history = torch.randn(1, 12, 6)
    with torch.no_grad():
        full = model(history)
        for t in (1, 5, 11):
            prefix = model(history[:, :t])
            assert torch.allclose(prefix, full[:, :t], atol=1e-6)
            changed = history.clone()
            changed[:, t:] = torch.randn_like(changed[:, t:])
            assert torch.allclose(model(changed)[:, :t], full[:, :t], atol=1e-6)


def test_split_assigns_whole_groups_in_fixed_proportions():
    groups = [f'g{i:03d}' for i in range(60)] * 4  # four variants per group
    parts = split_groups(groups)
    assert set(parts) == set(groups)
    counts = {name: sum(v == name for v in parts.values()) for name, _ in FRACTIONS}
    assert counts == {'train': 36, 'calibration': 6, 'validation': 6, 'test': 12}
    assert split_groups(list(reversed(groups))) == parts, 'outcome-blind and order-independent'
