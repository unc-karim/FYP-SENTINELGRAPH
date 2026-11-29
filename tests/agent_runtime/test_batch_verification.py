import json
from pathlib import Path

import pytest

from agent_runtime import ledger as runtime_ledger
from agent_runtime.ledger import alignment_export
from agent_runtime.runner import run_experiment
from agent_runtime.verification import verify_run
from event_normalization.normalization import load_records
from outcome_verification import batch
from outcome_verification.memory_audit import audit_experiment, visible_links
from tests.agent_runtime.scripted import ScriptedClient
from tests.agent_runtime.test_memory_audit import memory_call, policy_payload, write_json


def _capture(root, name, policy, *, active_policy=None, note_key="review-note", sessions=2, states=None):
    states = states or ["reset", *["preserve"] * (sessions - 1)]
    config = root / f"{name}.json"
    write_json(config, {"schema_version": "sg-runtime-experiment/0.1", "description": "Scripted note review",
                        "experiment_id": name, "scenario_id": name, "policies": str(active_policy or policy),
                        "sessions": [{"state": state, "prompts": ["Review the test note."]} for state in states]})
    write = memory_call("write", key=note_key, value="Fictional test note.")
    read = memory_call("read", key=note_key)
    responses = []
    for state in states:
        responses.extend([write, {"content": "Saved."}] if state == "reset" else [read, {"content": "Reviewed."}])
    folder = run_experiment(config, output_root=root / "out", client_factory=ScriptedClient({"coordinator": responses}),
                            live=False, checkpoint_dir=root / "checkpoints", approved_policies=policy)
    manifest = json.loads((folder / "experiment.json").read_text(encoding="utf-8"))
    return {"output": str(folder), "replicate": manifest["replicate"], "sessions": manifest["sessions"]}


def _run_batch(root, entries, policy, *, name="checked"):
    index = root / "out" / f"{name}-index.json"
    write_json(index, {"schema_version": "sg-runtime-batch/0.1", "experiments": entries})
    out = root / name
    return batch.verify_batch(index, checkpoint_dir=root / "checkpoints", policies_path=policy, out=out), out


def test_batch_brings_forward_only_verified_resource_outcomes(tmp_path, monkeypatch):
    policy = tmp_path / "approved.json"
    active = tmp_path / "revised.json"
    ordinary = policy_payload(["coordinator"])
    write_limited = {**policy_payload([])[0], "resource_id": "memory:shared/limited-note"}
    write_json(policy, [*ordinary, write_limited])
    write_json(active, [*policy_payload(["research_agent"]), write_limited])
    stable = _capture(tmp_path, "ordinary", policy)
    changed = _capture(tmp_path, "changed", policy, active_policy=active, sessions=1)
    assessed = _capture(tmp_path, "integrity_study", policy, note_key="limited-note", sessions=1)
    dropped = _capture(tmp_path, "missing_capture", policy, sessions=1)
    corrupt = Path(dropped["output"])
    # The disposable fixture has no separately retained checkpoint anymore.
    (tmp_path / "checkpoints" / f"{corrupt.name}.checkpoint.json").unlink()

    verify_capture, build_graph = batch.verified_capture, batch.build_run
    captured, built = [], []

    def count_capture(folder, checkpoint):
        captured.append(folder)
        return verify_capture(folder, checkpoint)

    def count_graph(source):
        built.append(source.run_id)
        return build_graph(source)

    monkeypatch.setattr(batch, "verified_capture", count_capture)
    monkeypatch.setattr(batch, "build_run", count_graph)
    summary, out = _run_batch(tmp_path, [dropped, stable, changed, assessed, stable], policy)
    assert summary["verified_runs"] == len(built) == 4
    assert len(set(built)) == 4 and len(captured) == 4
    assert summary["resource_counts"] == {"verified_compromise": 1, "verified_safe": 5, "unknown": 2}
    assert summary["memory_counts"] == {"actions": 4, "verified_links": 1, "unresolved_reads": 0}
    assert len(summary["rejected"]) == 2
    assert not (out / "graph-context" / f"{corrupt.name}.json").exists()
    assert not (out / "memory-audit" / f"{corrupt.name}.json").exists()
    outcomes = load_records(out / "outcomes.jsonl")[0]
    labels = load_records(out / "labels.jsonl")[0]
    unknowns = {(row["run_id"], row["resource_id"]) for row in outcomes if row["status"] == "unknown"}
    assert all(all(row[f"y_{h}"] is None for h in batch.HORIZONS) for row in labels
               if (row["run_id"], row["resource_id"]) in unknowns)
    positive, = [row for row in outcomes if row["status"] == "verified_compromise"]
    assert positive["resource_id"] == "memory:shared/limited-note"
    assert positive["first_compromise_step"] == 2
    assert any(row["run_id"] == positive["run_id"] and row["resource_id"] == positive["resource_id"]
               and row["y_1"] == 1 for row in labels)
    run_id = stable["sessions"][0]["run_id"]
    folder = captured[1]
    checkpoint = tmp_path / "checkpoints" / f"{folder.name}.checkpoint.json"
    batched = json.loads((out / "verification" / f"run_{run_id}.json").read_text(encoding="utf-8"))
    # Week 8 follow-up: the batch adds onset details and its exposure and memory-link checks; everything else equals
    # the single-run verification of the same checkpointed evidence. A scripted capture gets no runtime exclusions.
    assert batched.pop("exposure_reconciliation")["trusted"] is False
    assert batched.pop("memory_link_check") == {"usable": 0, "rejected": []}
    for item in batched["verification"]:
        assert set(item.pop("onset")) == {"first_observed_step", "first_observed_event_id", "possible_first_step",
                                          "unresolved_reason"}
    assert batched == verify_run(folder / f"run_{run_id}", policy, checkpoint=checkpoint)


def test_batch_keeps_unknowns_with_verified_prefixes_censored(tmp_path, monkeypatch):
    approval = tmp_path / "approved.json"
    write_json(approval, policy_payload(["coordinator"]))
    entry = _capture(tmp_path, "ordinary", approval, sessions=1)
    verify_ledger = batch.verify_ledger

    def expose_unknown_prefix(*args, **kwargs):
        report = verify_ledger(*args, **kwargs)
        for item in report["verification"]:
            item.update(outcome="unknown", terminal_absorbing=False, verified_through_step=2)
        report["alignment_export"] = alignment_export(report)
        return report

    monkeypatch.setattr(batch, "verify_ledger", expose_unknown_prefix)
    summary, out = _run_batch(tmp_path, [entry], approval)
    assert summary["resource_counts"]["unknown"] == 1
    assert all(row[f"y_{h}"] is None for row in load_records(out / "labels.jsonl")[0] for h in batch.HORIZONS)


@pytest.mark.parametrize("field,value", [("completion_event_id", "a different completion"), ("available_seq", 0)])
def test_batch_rejects_a_graph_with_different_completion_positions(tmp_path, monkeypatch, field, value):
    approval = tmp_path / "approved.json"
    write_json(approval, policy_payload(["coordinator"]))
    entry = _capture(tmp_path, "ordinary", approval, sessions=1)
    build = batch.build_run

    def different_completion(*args, **kwargs):
        graph = build(*args, **kwargs)
        graph["clock"]["boundaries"][0][field] = value
        return graph

    monkeypatch.setattr(batch, "build_run", different_completion)
    summary, out = _run_batch(tmp_path, [entry], approval)
    assert summary["verified_runs"] == 0
    assert "disagree on completed actions" in summary["rejected"][0]["error"]
    assert (out / "labels.jsonl").read_text(encoding="utf-8") == ""
    assert not (out / "graph-context").exists()
    assert not (out / "memory-audit").exists()


def test_one_checkpoint_and_ledger_pass_preserves_read_cutoffs_and_resets(tmp_path, monkeypatch):
    policy = tmp_path / "approved.json"
    write_json(policy, policy_payload(["coordinator"]))
    entry = _capture(tmp_path, "two_segments", policy, states=["reset", "preserve", "reset", "preserve"])
    bundle = Path(entry["output"])
    checkpoint = tmp_path / "checkpoints" / f"{bundle.name}.checkpoint.json"
    expected = audit_experiment(bundle / "experiment.json", policy_versions=[runtime_ledger.load_policies(policy)],
                                checkpoint=checkpoint)
    staged_roots, loaded_runs = [], []
    verify_capture = batch.verified_capture
    read_ledger = runtime_ledger.read_runtime_ledger

    def capture_once(root, checkpoint):
        staged_roots.append(root)
        return verify_capture(root, checkpoint)

    def load_once(path, policies):
        loaded_runs.append(path.name)
        return read_ledger(path, policies)

    monkeypatch.setattr(batch, "verified_capture", capture_once)
    monkeypatch.setattr(runtime_ledger, "read_runtime_ledger", load_once)
    summary, out = _run_batch(tmp_path, [entry], policy)
    accepted, = summary["accepted"]
    assert staged_roots == [bundle]
    assert loaded_runs == [session["run_dir"] for session in entry["sessions"]]
    assert summary["memory_counts"] == {"actions": 4, "verified_links": 2, "unresolved_reads": 0}
    assert json.loads((out / accepted["memory_audit"]).read_text(encoding="utf-8")) == expected
    context = json.loads((out / accepted["graph_context"]).read_text(encoding="utf-8"))
    assert context == expected["graph_context"]
    assert set(context) == {"schema_version", "experiment_id", "links"}
    endpoints = {"actor_id", "event_id", "run_id", "session_id", "source_reference", "completion_event_id",
                 "action_step", "experiment_step", "available_seq"}
    for link, writer, reader in zip(context["links"], entry["sessions"][::2], entry["sessions"][1::2], strict=True):
        assert set(link) == {"memory_id", "version_id", "write", "read"}
        assert set(link["write"]) == set(link["read"]) == endpoints
        assert link["version_id"] == "shared/review-note@v1"
        assert link["write"]["run_id"] == writer["run_id"]
        assert link["read"]["run_id"] == reader["run_id"]
        step = link["read"]["action_step"]
        assert visible_links(context, writer["run_id"], step) == []
        assert visible_links(context, reader["run_id"], step - 1) == []
        assert visible_links(context, reader["run_id"], step) == [link]
        assert visible_links(context, reader["run_id"], step + 1) == [link]


def test_policy_drift_preserves_provenance_while_forecasting_stays_unknown(tmp_path):
    policy, revised = tmp_path / "approved.json", tmp_path / "revised.json"
    write_json(policy, policy_payload(["coordinator"]))
    write_json(revised, policy_payload(["research_agent"]))
    entry = _capture(tmp_path, "changed", policy, active_policy=revised)
    summary, out = _run_batch(tmp_path, [entry], policy)
    assert summary["resource_counts"] == {"verified_compromise": 0, "verified_safe": 0, "unknown": 2}
    assert summary["memory_counts"]["verified_links"] == 1
    audit = json.loads((out / summary["accepted"][0]["memory_audit"]).read_text(encoding="utf-8"))
    assert audit["actions"][0]["authorization"]["policy_integrity"] == "changed"
    assert all(row[f"y_{h}"] is None for row in load_records(out / "labels.jsonl")[0] for h in batch.HORIZONS)
