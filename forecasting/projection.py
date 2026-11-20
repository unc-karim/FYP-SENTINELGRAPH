"""Exact, vectorized horizon-consistency projection (P1 <= P3 <= P5).

The Week 6 notebook projects each (model, run, resource, cutoff) triple separately with
``sklearn.isotonic.isotonic_regression(p, y_min=0, y_max=1, increasing=True)``: the equal-weight least-squares
projection onto nondecreasing vectors in [0, 1]. For a short vector that projection has the closed form

    p*_i = max_{j <= i} min_{k >= i} mean(p[j..k])

(the min-max formula for isotonic regression), clipped to [0, 1]. Evaluating it for all rows at once is the same
mathematical operation, not an approximation; ``tests/forecasting/test_projection.py`` checks agreement with
sklearn to 1e-12 on random and adversarial inputs.
"""
from __future__ import annotations

import numpy as np


def project(p: np.ndarray) -> np.ndarray:
    """Rows of horizon probabilities (n, H), horizons in increasing order -> isotonic projection, same shape."""
    p = np.asarray(p, dtype=float)
    if p.ndim != 2:
        raise ValueError('expected an (n, H) array')
    if not np.isfinite(p).all():
        raise ValueError('nonfinite probability')
    n, h = p.shape
    csum = np.concatenate([np.zeros((n, 1)), np.cumsum(p, axis=1)], axis=1)
    out = np.empty_like(p)
    for i in range(h):
        best = np.full(n, -np.inf)
        for j in range(i + 1):
            worst = np.full(n, np.inf)
            for k in range(i, h):
                worst = np.minimum(worst, (csum[:, k + 1] - csum[:, j]) / (k - j + 1))
            best = np.maximum(best, worst)
        out[:, i] = best
    return np.clip(out, 0.0, 1.0)


def inconsistency_rate(p: np.ndarray, atol: float = 1e-12) -> float:
    """Share of rows whose raw horizon probabilities decrease somewhere."""
    p = np.asarray(p, dtype=float)
    return float((np.diff(p, axis=1) < -atol).any(axis=1).mean()) if len(p) else 0.0
