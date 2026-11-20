"""The vectorized horizon projection is the Week 6 notebook's isotonic projection, not an approximation."""

import numpy as np
import pytest
from sklearn.isotonic import isotonic_regression

from forecasting.projection import inconsistency_rate, project


def reference(p):
    return np.vstack([isotonic_regression(row, y_min=0.0, y_max=1.0, increasing=True) for row in p])


@pytest.mark.parametrize('width', [2, 3, 5])
def test_matches_sklearn_on_random_rows(width):
    rng = np.random.default_rng(width)
    p = rng.uniform(0, 1, size=(5000, width))
    assert np.max(np.abs(project(p) - reference(p))) < 1e-12


def test_matches_sklearn_on_adversarial_rows():
    p = np.array([[0.9, 0.1, 0.5], [0.5, 0.5, 0.5], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.3, 0.2, 0.1],
                  [0.2, 0.9, 0.1], [1e-15, 0.0, 1e-15], [0.7, 0.7, 0.2]])
    assert np.max(np.abs(project(p) - reference(p))) < 1e-12


def test_monotone_rows_are_unchanged_and_output_is_monotone():
    rng = np.random.default_rng(1)
    monotone = np.sort(rng.uniform(size=(100, 3)), axis=1)
    assert np.max(np.abs(project(monotone) - monotone)) < 1e-15
    projected = project(rng.uniform(size=(1000, 3)))
    assert (np.diff(projected, axis=1) >= -1e-15).all()
    assert inconsistency_rate(projected) == 0.0


def test_rejects_nonfinite():
    with pytest.raises(ValueError):
        project(np.array([[0.1, np.nan, 0.3]]))
