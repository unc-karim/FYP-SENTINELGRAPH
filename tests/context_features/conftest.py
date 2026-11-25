"""Fixtures for the context-feature tests."""
import shutil
import sys

import pytest

from tests.context_features.helpers import RUN


@pytest.fixture
def run_copy(tmp_path):
    """The committed run, copied so a test can edit its events or artifacts."""
    target = tmp_path / RUN.name
    shutil.copytree(RUN, target)
    return target


@pytest.fixture(autouse=True)
def pinned_forecasting_modules():
    """The context experiments pin Karim's forecasting code at 5aacfc0 (``.runtime/worktrees/karim``), while
    ``main`` also carries a newer ``forecasting/`` package that ``tests/forecasting`` imports. Both are the same
    package name, so in one pytest session whichever is imported first would be served to the other. Each context
    test therefore starts without any ``forecasting`` module loaded and leaves ``sys.modules`` and ``sys.path``
    exactly as it found them."""
    saved_path = list(sys.path)
    saved = {k: m for k, m in sys.modules.items() if k == 'forecasting' or k.startswith('forecasting.')}
    for k in saved:
        del sys.modules[k]
    yield
    for k in [k for k in sys.modules if k == 'forecasting' or k.startswith('forecasting.')]:
        del sys.modules[k]
    sys.modules.update(saved)
    sys.path[:] = saved_path
