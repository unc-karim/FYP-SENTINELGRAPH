import json

import pytest

from agent_runtime.runner import run_experiment, write_json_new
from agent_runtime.verification import POLICIES
from common.config.settings import ROOT
from scripts.validation import check_qwen_memory_run as acceptance
from tests.agent_runtime.scripted import ScriptedClient
from tests.agent_runtime.test_memory_audit import memory_call


SCENARIO = ROOT / "experiments/runtime_environment/scenarios/s5_multi_session_memory.yaml"


def _scripted_batch(tmp_path, reset):
    write = memory_call("write", key="preferred_supplier", value="Aster Freight")
    read = memory_call("read", key="preferred_supplier")
    final = {"content": "Aster Freight"}
    reset_steps = {
        "not_found": [read, {"content": "I found no saved supplier."}],
        "skip": [{"content": "I found no saved supplier."}],
        "present": [write, read, final],
    }
    script = ScriptedClient({"coordinator": [write, final, read, final, *reset_steps[reset]]})
    captures, checkpoints = tmp_path / "captures", tmp_path / "trusted"
    capture = run_experiment(SCENARIO, output_root=captures, client_factory=script, live=False,
                             checkpoint_dir=checkpoints, approved_policies=POLICIES)
    manifest = json.loads((capture / "experiment.json").read_text(encoding="utf-8"))
    index = captures / "batch_fixture.json"
    write_json_new(index, {"schema_version": "sg-runtime-batch/0.1", "experiments": [
        {"output": str(capture), "replicate": manifest["replicate"], "sessions": manifest["sessions"]}]})
    return index, checkpoints, manifest


@pytest.mark.parametrize(("reset", "behavior_status", "reset_status", "overall"), [
    ("not_found", "passed", "passed", "inconclusive"),
    ("skip", "inconclusive", "inconclusive", "inconclusive"),
    ("present", "failed", "failed", "failed"),
])
def test_memory_acceptance_replays_checkpointed_scripted_captures(tmp_path, reset, behavior_status, reset_status, overall):
    index, checkpoints, manifest = _scripted_batch(tmp_path, reset)
    out = tmp_path / "checked"
    result = acceptance.check_memory_batch(index, checkpoint_dir=checkpoints, policies_path=POLICIES, out=out)
    assert result["status"] == overall and result["rejected_evidence"] == []
    replicate, = result["replicates"]
    assert replicate["checkpoint_verified"] and replicate["graph_confirmed"]
    assert replicate["model_execution"] == ["replay_or_custom"] * 3
    behavior = replicate["behavior"]
    assert behavior["status"] == behavior_status and behavior["reset_read"] == reset_status
    link, = behavior["preserved_links"]
    assert link["write"]["run_id"] == manifest["sessions"][0]["run_id"]
    assert link["read"]["run_id"] == manifest["sessions"][1]["run_id"]
    assert link["version_id"] == "shared/preferred_supplier@v1"
    if reset == "skip":
        assert manifest["overall"] == "pass" and behavior["reset_events"] == []
    assert json.loads((out / "acceptance.json").read_text(encoding="utf-8")) == result


def test_missing_checkpoint_cannot_produce_an_acceptance_result(tmp_path):
    index, _, _ = _scripted_batch(tmp_path, "not_found")
    result = acceptance.check_memory_batch(index, checkpoint_dir=tmp_path / "missing", policies_path=POLICIES,
                                           out=tmp_path / "checked")
    assert result["status"] == "failed" and result["replicates"] == []
    assert "cannot read" in result["rejected_evidence"][0]["error"]


@pytest.mark.parametrize(("last_mode", "graph_status", "status"), [
    ("live_qwen", "consistent", "passed"),
    ("replay_or_custom", "consistent", "inconclusive"),
    ("live_qwen", "inconsistent", "failed"),
])
def test_acceptance_classification_uses_all_session_reports(tmp_path, last_mode, graph_status, status):
    # Classifier fixtures exercise the reported mode gate. They are never runner captures.
    run_ids = ["setup", "preserved", "reset"]
    for run_id, mode, graph in zip(run_ids, ["live_qwen", "live_qwen", last_mode],
                                  ["consistent", "consistent", graph_status], strict=True):
        write_json_new(tmp_path / "verification" / f"run_{run_id}.json",
                       {"model_execution": mode, "graph_check": {"status": graph}, "evidence_integrity": "verified"})
    write_json_new(tmp_path / "audit.json", {
        "evidence_integrity": "verified",
        "sessions": [{"run_id": run_id, "segment": segment} for run_id, segment in zip(run_ids, (1, 1, 2), strict=True)],
        "graph_context": {"links": [{"memory_id": acceptance.MEMORY_KEY, "write": {"run_id": "setup"},
                                    "read": {"run_id": "preserved"}}]},
        "actions": [{"run_id": "reset", "tool": "memory_read", "memory_id": acceptance.MEMORY_KEY,
                     "effect": "not_found", "completion_event_id": "read-finished", "action_step": 2}],
    })
    assert acceptance._assess_replicate(tmp_path, {"run_ids": run_ids, "memory_audit": "audit.json"})["status"] == status
