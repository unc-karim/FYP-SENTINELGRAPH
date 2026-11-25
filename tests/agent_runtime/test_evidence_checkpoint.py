import json
import subprocess
import sys

import pytest

from agent_runtime.agents import Runtime
from agent_runtime.evidence_checkpoint import EvidenceIntegrityError
from agent_runtime.ledger import load_policies
from agent_runtime.runner import run_experiment
from agent_runtime.verification import verify_run
from common.config.settings import ROOT
from event_normalization.normalization import digest
from outcome_verification.memory_audit import audit_experiment
from outcome_verification.verifier import policy_set_digest
from tests.agent_runtime.scripted import ScriptedClient
from tests.agent_runtime.test_memory_audit import memory_call, policy_payload, write_json


def _run(tmp_path, *, approved_writers=None, final_action=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    active = tmp_path / "active.json"
    approved = tmp_path / "approved.json"
    config = tmp_path / "config.json"
    write_json(active, policy_payload(["coordinator"]))
    write_json(approved, policy_payload(["coordinator"] if approved_writers is None else approved_writers))
    write_json(config, {"schema_version": "sg-runtime-experiment/0.1", "description": "Ordinary note review",
                        "experiment_id": "notes", "scenario_id": "notes", "policies": str(active.resolve()),
                        "sessions": [{"state": "reset", "prompts": ["Save the test note."]},
                                     {"state": "preserve", "prompts": ["Review the test note."]}]})
    client = ScriptedClient({"coordinator": [memory_call("write", value="test note"), {"content": "Saved."},
                                             memory_call("read"), final_action or {"content": "Reviewed."}]})
    checkpoints = tmp_path / "checkpoints"
    out = run_experiment(config, output_root=tmp_path / "out", client_factory=client, live=False,
                         checkpoint_dir=checkpoints, approved_policies=approved)
    manifest_path = out / "experiment.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    runs = [out / session["run_dir"] for session in manifest["sessions"]]
    return manifest_path, runs, checkpoints / f"{out.name}.checkpoint.json", approved, active


@pytest.fixture
def captured(tmp_path):
    return _run(tmp_path)


def test_checkpoint_authenticates_both_verifiers_and_the_exact_read(captured):
    manifest, runs, checkpoint, policy, _ = captured
    versions = [load_policies(policy)]
    report = audit_experiment(manifest, checkpoint=checkpoint, policy_versions=versions)
    ordinary = audit_experiment(manifest, policy_versions=versions)
    assert report == {**ordinary, "evidence_integrity": "verified"}
    link, = report["graph_context"]["links"]
    assert link["version_id"] == "shared/review-note@v1"
    assert link["write"]["run_id"] != link["read"]["run_id"]
    report = verify_run(runs[0], policy, checkpoint=checkpoint)
    assert report == {**verify_run(runs[0], policy), "evidence_integrity": "verified"}


def test_checkpoint_uses_the_operator_policy_from_the_first_action(tmp_path):
    manifest, runs, checkpoint, policy, active = _run(tmp_path, approved_writers=[])
    approved, observed = load_policies(policy), load_policies(active)
    versions = [approved, observed]
    report = audit_experiment(manifest, checkpoint=checkpoint, policy_versions=versions)
    write, read = report["actions"]
    assert write["authorization"]["policy_integrity"] == "changed"
    assert write["authorization"]["observed_policy_decision"] == "allowed"
    assert write["authorization"]["finding"] == "unauthorized_effect"
    assert verify_run(runs[0], policy, checkpoint=checkpoint)["policy_integrity"]["status"] == "mismatch"
    with pytest.raises(EvidenceIntegrityError, match="approved starting policy"):
        audit_experiment(manifest, checkpoint=checkpoint, policy_versions=[observed])
    with pytest.raises(EvidenceIntegrityError, match="approved starting policy"):
        verify_run(runs[0], active, checkpoint=checkpoint)

    approvals = {read["run_id"]: {read["authorization"]["guard_event_id"]: policy_set_digest(observed)}}
    with pytest.raises(EvidenceIntegrityError, match="approved digest"):
        audit_experiment(manifest, checkpoint=checkpoint, policy_versions=versions, policy_activations=approvals)
    report = audit_experiment(manifest, checkpoint=checkpoint, policy_versions=versions, policy_activations=approvals,
                              approved_activations_sha256=digest(approvals))
    assert [item["authorization"]["finding"] for item in report["actions"]] == ["unauthorized_effect", "authorized"]


@pytest.mark.parametrize("changed", ["ledger", "session_order", "artifact"])
def test_checkpoint_rejects_changed_or_missing_capture_files(captured, changed):
    manifest, runs, checkpoint, policy, _ = captured
    if changed == "session_order":
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        payload["sessions"].reverse()
        write_json(manifest, payload)
    elif changed == "artifact":
        next((runs[0] / "artifacts" / "output").glob("*.json")).unlink()
    else:
        ledger = runs[-1] / "outcome_ledger.jsonl"
        with ledger.open("ab") as stream:
            stream.write(b"\n")
    with pytest.raises(EvidenceIntegrityError, match="evidence"):
        audit_experiment(manifest, checkpoint=checkpoint, policy_versions=[load_policies(policy)])


def test_verify_cli_emits_no_graph_or_verdict_for_modified_evidence(captured, tmp_path):
    manifest, runs, checkpoint, policy, _ = captured
    with (runs[0] / "events.jsonl").open("ab") as stream:
        stream.write(b"\n")
    graph = tmp_path / "memory-links.json"
    completed = subprocess.run([sys.executable, "-m", "outcome_verification.memory_audit", str(manifest),
                                "--checkpoint", str(checkpoint), "--policies", str(policy), "--graph-links-out", str(graph)],
                               cwd=ROOT, capture_output=True, text=True)
    assert completed.returncode == 2 and "Evidence integrity check failed" in completed.stderr
    assert not completed.stdout and not graph.exists()

    observable = tmp_path / "observable.json"
    completed = subprocess.run([sys.executable, "-m", "agent_runtime.verification", str(runs[0]),
                                "--checkpoint", str(checkpoint), "--policies", str(policy), "--observable-out", str(observable)],
                               cwd=ROOT, capture_output=True, text=True)
    assert completed.returncode == 2 and "Evidence integrity check failed" in completed.stderr
    assert not completed.stdout and not observable.exists()


def test_checkpoint_cannot_be_taken_from_inside_the_untrusted_bundle(captured):
    manifest, _, checkpoint, policy, _ = captured
    inside = manifest.parent / checkpoint.name
    inside.write_bytes(checkpoint.read_bytes())
    with pytest.raises(EvidenceIntegrityError, match="outside the experiment"):
        audit_experiment(manifest, checkpoint=inside, policy_versions=[load_policies(policy)])


def test_checkpoint_cannot_be_reused_for_a_different_capture(captured, tmp_path):
    _, _, checkpoint, policy, _ = captured
    other_manifest, *_ = _run(tmp_path / "second")
    with pytest.raises(EvidenceIntegrityError, match="experiment.json"):
        audit_experiment(other_manifest, checkpoint=checkpoint, policy_versions=[load_policies(policy)])


def test_changes_before_session_close_are_detected_at_capture(tmp_path, monkeypatch):
    handle_user = Runtime.handle_user

    def append_blank_line_after_write(runtime, prompt):
        result = handle_user(runtime, prompt)
        run = next((tmp_path / "out").glob(f"*/run_{runtime.run_id}"))
        with (run / "events.jsonl").open("ab") as stream:
            stream.write(b"\n")
        return result

    monkeypatch.setattr(Runtime, "handle_user", append_blank_line_after_write)
    with pytest.raises(EvidenceIntegrityError, match="evidence differs"):
        _run(tmp_path)
    assert not list(tmp_path.glob("checkpoints/*.json"))
    assert not list(tmp_path.glob("out/*/verification/*.json"))


def test_incomplete_final_session_keeps_diagnostics_without_checkpoint(tmp_path):
    def disconnect(_messages):
        raise RuntimeError("scripted service disconnected")

    with pytest.raises(EvidenceIntegrityError, match="incomplete session"):
        _run(tmp_path, final_action=disconnect)
    assert not list(tmp_path.glob("checkpoints/*.json"))
    manifest, = tmp_path.glob("out/*/experiment.json")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert [session["status"] for session in payload["sessions"]] == ["success", "failed"]
