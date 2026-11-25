"""Fixtures for the context-feature tests."""
import shutil

import pytest

from tests.context_features.helpers import RUN


@pytest.fixture
def run_copy(tmp_path):
    """The committed run, copied so a test can edit its events or artifacts."""
    target = tmp_path / RUN.name
    shutil.copytree(RUN, target)
    return target
