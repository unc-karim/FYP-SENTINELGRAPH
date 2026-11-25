"""Fixtures for the context-feature tests."""
import shutil
import sys
from pathlib import Path

import pytest

from context_features.train import default_karim
from tests.context_features.helpers import RUN

_PINNED = (str(Path(default_karim()).resolve()).lower(),
           str((Path(__file__).resolve().parents[2] / 'experiments' / 'dynamic_graph')).lower())


@pytest.fixture
def run_copy(tmp_path):
    """The committed run, copied so a test can edit its events or artifacts."""
    target = tmp_path / RUN.name
    shutil.copytree(RUN, target)
    return target


def _forecasting(name):
    return name == 'forecasting' or name.startswith('forecasting.')


def _pinned(module):
    path = str(getattr(module, '__file__', None) or '').lower()
    return path.startswith(_PINNED)


@pytest.fixture(scope='module', autouse=True)
def pinned_code_isolation():
    """The context experiments run Karim's forecasting code pinned at 5aacfc0 (``.runtime/worktrees/karim``) and
    Leen's Phase 3 harness, both by putting them first on ``sys.path``. ``main`` also carries a newer ``forecasting``
    package that ``tests/forecasting`` imports, and other tests start process pools that inherit ``sys.path``. So each
    context test module starts without a ``forecasting`` module loaded and, when it ends, removes every module it
    loaded from the pinned trees and restores ``sys.modules``' forecasting entries and ``sys.path`` exactly. The
    fixture is module-scoped and autouse, so it is set up before (and torn down after) any module fixture that
    inserts the pinned paths."""
    saved_path = list(sys.path)
    before = set(sys.modules)
    saved = {k: m for k, m in sys.modules.items() if _forecasting(k)}
    for k in saved:
        del sys.modules[k]
    yield
    for k in list(sys.modules):
        if _forecasting(k) or (k not in before and _pinned(sys.modules[k])):
            del sys.modules[k]
    sys.modules.update(saved)
    sys.path[:] = saved_path
