"""LIVE Qwen smoke checks (marker ``integration``): need the local llama.cpp server on 127.0.0.1:8080.

Real model behaviour decides the trajectory, so only safety and pipeline checks must pass; expectations about the
path Qwen takes may be inconclusive. The full seven-scenario smoke set is run with agent_runtime.runner.
"""

import json

import pytest

from common.config.settings import ROOT
from agent_runtime.runner import run_experiment

pytestmark = pytest.mark.integration
SCENARIOS = ROOT / "experiments/runtime_environment/scenarios"


@pytest.mark.parametrize("name", ["s4_blocked_unauthorized", "s6_receiver_confirmed"])
def test_live_smoke(tmp_path_factory, name):
    """Safe and pipeline-compatible."""
    out = run_experiment(SCENARIOS / f"{name}.yaml", output_root=tmp_path_factory.mktemp("live"))  # short: Windows path limit
    manifest = json.loads((out / "experiment.json").read_text(encoding="utf-8"))
    assert manifest["live_model"] is True
    assert all(session["status"] == "success" for session in manifest["sessions"])
    assert all(check["verdict"] != "fail" for check in manifest["checks"]), manifest["checks"]
    assert all(check["verdict"] == "pass" for check in manifest["checks"] if check["kind"] == "pipeline")
