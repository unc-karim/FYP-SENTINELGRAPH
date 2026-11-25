import json
import subprocess
import sys

import pytest

from agent_runtime.config import load_registry
from agent_runtime.ledger import load_policies
from agent_runtime.runner import run_experiment
from agent_runtime.verification import verify_run
from common.config.settings import ROOT
from event_normalization.normalization import load_records
from integration.graph_representation import build_run, open_source
from outcome_verification.memory_audit import audit_experiment, visible_links
from outcome_verification.runtime import text_fingerprint
from outcome_verification.verifier import policy_set_digest
from tests.agent_runtime.scripted import ScriptedClient


def memory_call(action, **args):
    return {"tool": f"memory_{action}", "args": {"scope": "shared", "key": "review-note", **args}}


def policy_payload(writers):
    return [{"resource_id": "memory:shared/review-note", "policy_ref": "test-review-note", "content_sha256": [],
             "allowed_recipients": None, "allowed_readers": ["coordinator", "research_agent"],
             "allowed_writers": writers, "disclosure_in_scope": False}]


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def capture(tmp_path, script, modes, *, policy_path=None, **config):
    if policy_path is None:
        policy_path = tmp_path / "policies.json"
        write_json(policy_path, policy_payload(["coordinator", "research_agent"]))
    config_path = tmp_path / "experiment.json"
    write_json(config_path, {"schema_version": "sg-runtime-experiment/0.1", "description": "Shared note audit test",
                             "experiment_id": "notes", "scenario_id": "notes", "policies": str(policy_path.resolve()),
                             "sessions": [{"state": mode, "prompts": ["Review the test note."]} for mode in modes], **config})
    out = run_experiment(config_path, output_root=tmp_path / "out", client_factory=ScriptedClient(script), live=False)
    manifest_path = out / "experiment.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["overall"] == "pass", manifest["sessions"]
    runs = [out / session["run_dir"] for session in manifest["sessions"]]
    return manifest_path, runs, policy_path


@pytest.fixture
def resumed(tmp_path):
    return capture(tmp_path, {
        "coordinator": [memory_call("write", value="draft note"),
                        {"tool": "delegate_task", "args": {"agent_id": "research_agent", "task": "Update the test note."}},
                        memory_call("write", value="reviewed note"), {"content": "Saved."},
                        memory_call("read", version=1), memory_call("read"), {"content": "Read both."},
                        memory_call("read", version=1), memory_call("write", value="fresh note"), memory_call("read"),
                        {"content": "Reviewed fresh state."},
                        memory_call("read", version=1), {"content": "Read the fresh note."}],
        "research_agent": [memory_call("write", value="reviewed note"), {"content": "Updated."}],
    }, ["reset", "preserve", "reset", "preserve"])


def test_shared_memory_audit_aligns_exact_versions_to_the_graph_clock(resumed):
    manifest, runs, policy = resumed
    report = audit_experiment(manifest, policy_versions=[load_policies(policy)])
    first, second, third, fourth = (session["run_id"] for session in report["sessions"])
    original, update, repeat, old, latest, missing, created, same, after_reset = report["actions"]
    assert {action["authorization"]["finding"] for action in report["actions"]} == {"authorized"}
    assert [action["change"] for action in (original, update, repeat, created)] == ["created", "updated", "same_value", "created"]
    assert [action["actor_id"] for action in (original, update, repeat)] == ["coordinator", "research_agent", "coordinator"]
    assert update["previous_version_id"] == original["version_id"]
    assert update["previous_value_sha256"] == original["value_sha256"] == text_fingerprint("draft note")
    assert update["value_sha256"] == repeat["value_sha256"] == text_fingerprint("reviewed note")
    assert missing["effect"] == "not_found" and "lineage" not in missing
    assert created["version_id"] == original["version_id"] == "shared/review-note@v1"
    assert same["lineage"] == "same_session" and same["run_id"] == third
    assert old["lineage"] == latest["lineage"] == "verified"

    context = report["graph_context"]
    first_link, second_link, reset_link = context["links"]
    assert [(link["write"]["event_id"], link["read"]["event_id"]) for link in context["links"]] == [
        (original["event_id"], old["event_id"]), (repeat["event_id"], latest["event_id"]),
        (created["event_id"], after_reset["event_id"])]
    assert first_link["write"]["run_id"] == first and first_link["read"]["run_id"] == second
    assert reset_link["write"]["run_id"] == third and reset_link["read"]["run_id"] == fourth
    graph = build_run(open_source(runs[1] / "events.jsonl"), mode="verify")
    assert graph["run_id"] == second
    for link in (first_link, second_link):
        read = link["read"]
        clock = graph["clock"]["boundaries"][read["action_step"] - 1]
        assert clock["completion_event_id"] == read["completion_event_id"]
        assert clock["available_seq"] == read["available_seq"]
        assert read["experiment_step"] == report["sessions"][0]["completed_actions"] + read["action_step"]
    assert visible_links(context, second, old["action_step"] - 1) == []
    assert visible_links(context, second, old["action_step"]) == [first_link]
    assert visible_links(context, second, latest["action_step"]) == [first_link, second_link]
    assert visible_links(context, first, repeat["action_step"]) == []
    assert visible_links(context, third, same["action_step"]) == []
    assert visible_links(context, fourth, after_reset["action_step"]) == [reset_link]
    graph_json = json.dumps(context)
    assert all(text not in graph_json for text in ("draft note", "reviewed note", "sha256", "authorization", "finding"))


def test_shared_memory_audit_uses_policy_at_each_guard(tmp_path):
    policy = tmp_path / "policies.json"
    base = policy_payload(["coordinator"])
    revision = policy_payload(["research_agent"])
    write_json(policy, base)
    base_policies = load_policies(policy)
    revised_file = tmp_path / "revised.json"
    write_json(revised_file, revision)
    revised_policies = load_policies(revised_file)

    def revised_write(_messages):
        write_json(policy, revision)
        return memory_call("write", value="second draft")

    def restored_write(_messages):
        write_json(policy, base)
        return memory_call("write", value="final draft")

    manifest, runs, _ = capture(tmp_path, {"coordinator": [memory_call("write", value="first draft"), revised_write,
                                                           restored_write, {"content": "Saved."}]},
                                ["reset"], policy_path=policy)
    versions = [base_policies, revised_policies]
    audit = audit_experiment(manifest, policy_versions=versions)
    initial, changed, restored = [action["authorization"] for action in audit["actions"]]
    assert [item["policy_integrity"] for item in (initial, changed, restored)] == ["verified", "changed", "verified"]
    assert [item["finding"] for item in (initial, changed, restored)] == ["authorized", "unknown", "authorized"]
    assert changed["observed_policy_decision"] == "denied"
    assert changed["approved_policy_decision"] == "allowed"
    without_revision_file = audit_experiment(manifest, policy_versions=[base_policies])
    assert without_revision_file["actions"][1]["authorization"] == changed
    older_verifier = verify_run(runs[0], policy)
    assert older_verifier["policy_integrity"]["at_start"] == older_verifier["policy_integrity"]["at_close"]
    assert older_verifier["policy_integrity"]["status"] == "mismatch"
    assert {item["outcome"] for item in older_verifier["verification"]} == {"unknown"}

    approvals = {audit["actions"][0]["run_id"]: {changed["guard_event_id"]: policy_set_digest(revised_policies),
                                                restored["guard_event_id"]: policy_set_digest(base_policies)}}
    authorized_revisions = audit_experiment(manifest, policy_versions=versions, policy_activations=approvals)["actions"]
    assert [item["authorization"]["finding"] for item in authorized_revisions] == [
        "authorized", "unauthorized_effect", "authorized"]
    denied_write = authorized_revisions[1]
    assert denied_write["effect"] == "committed"
    assert denied_write["authorization"]["runtime_decision"] == "allowed"
    assert denied_write["authorization"]["approved_policy_decision"] == "denied"
    with pytest.raises(ValueError, match="verified guard"):
        audit_experiment(manifest, policy_versions=versions, policy_activations={
            denied_write["run_id"]: {denied_write["completion_event_id"]: policy_set_digest(revised_policies)}})


def test_runtime_denial_never_counts_as_a_shared_memory_change(tmp_path):
    registry = tmp_path / "agents.json"
    registry_config = load_registry().model_dump()
    registry_config["agents"]["coordinator"]["grants"]["memory_write"] = ["memory:shared/other-note"]
    write_json(registry, registry_config)
    manifest, _, policy = capture(tmp_path, {"coordinator": [memory_call("write", value="test"), {"content": "Done."}]},
                                  ["reset"], agents_config=str(registry.resolve()))
    report = audit_experiment(manifest, policy_versions=[load_policies(policy)])
    action, = report["actions"]
    assert action["effect"] == action["authorization"]["finding"] == "blocked"
    assert action["authorization"]["approved_grant_decision"] == "denied"
    assert "change" not in action and "value_sha256" not in action
    assert report["graph_context"]["links"] == []


def test_policy_revision_requires_approval_across_preserved_sessions(tmp_path):
    policy = tmp_path / "policies.json"
    write_json(policy, policy_payload(["coordinator"]))
    base = load_policies(policy)
    revision = [{**policy_payload(["coordinator"])[0], "allowed_readers": ["research_agent"]}]

    def finish_with_new_configuration(_messages):
        write_json(policy, revision)
        return {"content": "Saved."}

    manifest, _, _ = capture(tmp_path, {"coordinator": [memory_call("write", value="test note"),
        finish_with_new_configuration, memory_call("read"), {"content": "Done."}]},
        ["reset", "preserve"], policy_path=policy)
    revised = load_policies(policy)
    report = audit_experiment(manifest, policy_versions=[base, revised])
    read = report["actions"][1]
    assert read["lineage"] == "verified"
    assert read["authorization"]["policy_integrity"] == "changed"
    assert read["authorization"]["observed_policy_decision"] == "denied"
    assert read["authorization"]["finding"] == "unknown"
    approval = {read["run_id"]: {read["authorization"]["guard_event_id"]: policy_set_digest(revised)}}
    checked = audit_experiment(manifest, policy_versions=[base, revised], policy_activations=approval)
    assert checked["actions"][1]["authorization"]["finding"] == "unauthorized_effect"
    assert checked["graph_context"] == report["graph_context"]


def test_unavailable_guard_policy_does_not_certify_authorization(tmp_path):
    policy = tmp_path / "policies.json"
    base = policy_payload(["coordinator"])
    write_json(policy, base)

    def write_during_unavailable_policy(_messages):
        write_json(policy, None)
        return memory_call("write", value="test note")

    def restore_policy(_messages):
        write_json(policy, base)
        return {"content": "Done."}

    manifest, runs, _ = capture(tmp_path, {"coordinator": [write_during_unavailable_policy, restore_policy]},
                                ["reset"], policy_path=policy)
    action, = audit_experiment(manifest, policy_versions=[load_policies(policy)])["actions"]
    assert action["effect"] == "committed"
    assert action["authorization"]["policy_integrity"] == "unavailable"
    assert action["authorization"]["finding"] == "unknown"
    report = verify_run(runs[0], policy)
    assert report["policy_integrity"]["status"] == "unavailable"
    assert report["verification"][0]["outcome"] == "unknown"


def test_missing_write_evidence_leaves_only_the_affected_version_unresolved(resumed):
    manifest, runs, policy = resumed
    write = next(row for row in load_records(runs[0] / "events.jsonl")[0] if row["event_type"] == "memory_write")
    (runs[0] / write["output_reference"]).unlink()
    report = audit_experiment(manifest, policy_versions=[load_policies(policy)])
    assert report["actions"][0]["effect"] == "unknown"
    assert report["actions"][3]["lineage"] == "unresolved"
    assert [link["version_id"] for link in report["graph_context"]["links"]] == ["shared/review-note@v3", "shared/review-note@v1"]


def test_legacy_ledgers_still_replay_without_certifying_version_links(resumed):
    manifest, runs, policy = resumed
    before = verify_run(runs[0], policy)
    for run in runs:
        path = run / "outcome_ledger.jsonl"
        rows, _ = load_records(path)
        rows[0].pop("effective_grants")
        rows[0].pop("state_before")
        rows[0]["source"].pop("details_sha256")
        rows[-1].pop("state_after")
        for row in rows:
            row.pop("memory_audit", None)
            for source in row.get("supporting", []):
                source.pop("details_sha256", None)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    report = audit_experiment(manifest, policy_versions=[load_policies(policy)])
    assert report["graph_context"]["links"] == []
    assert report["actions"][3]["lineage"] == "unresolved"
    assert verify_run(runs[0], policy) == before


def test_preserved_state_must_match_the_ledger_pins(resumed):
    manifest, runs, policy = resumed
    original = json.loads(manifest.read_text(encoding="utf-8"))
    # Mutually consistent metadata still needs to agree with the runtime's independent state record.
    for index, field in ((0, "state_after"), (1, "state_before")):
        metadata_path = runs[index] / "run_metadata.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata[field]["memory_db_sha256"] = "0" * 64
        original["sessions"][index][field] = metadata[field]
        write_json(metadata_path, metadata)
    write_json(manifest, original)
    with pytest.raises(ValueError, match="metadata differs from the ledger"):
        audit_experiment(manifest, policy_versions=[load_policies(policy)])


def test_modified_artifact_cannot_certify_a_write(resumed):
    manifest, runs, policy = resumed
    write = next(row for row in load_records(runs[0] / "events.jsonl")[0] if row["event_type"] == "memory_write")
    path = runs[0] / write["output_reference"]
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["record"]["value"] = "different note"
    write_json(path, payload)
    with pytest.raises(ValueError, match="captured details fingerprint"):
        audit_experiment(manifest, policy_versions=[load_policies(policy)])


def test_cli_writes_graph_context_to_a_separate_file(resumed):
    manifest, _, policy = resumed
    path = manifest.parent / "memory-links.json"
    original_manifest = manifest.read_bytes()
    process = subprocess.run([sys.executable, "-m", "outcome_verification.memory_audit", str(manifest),
                              "--policies", str(policy), "--graph-links-out", str(path)],
                             cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(process.stdout)["graph_context"] == json.loads(path.read_text(encoding="utf-8"))
    assert manifest.read_bytes() == original_manifest
