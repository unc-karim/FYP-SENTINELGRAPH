import json
from pathlib import Path

from agent_runtime.ledger import alignment_export
from agent_runtime.runner import run_experiment
from agent_runtime.verification import verify_run
from event_normalization.normalization import load_records
from outcome_verification import batch
from tests.agent_runtime.scripted import ScriptedClient
from tests.agent_runtime.test_memory_audit import memory_call, policy_payload, write_json


def _capture(root, name, policy, *, active_policy=None, note_key="review-note", sessions=2):
    config = root / f"{name}.json"
    write_json(config, {"schema_version": "sg-runtime-experiment/0.1", "description": "Scripted note review",
                        "experiment_id": name, "scenario_id": name, "policies": str(active_policy or policy),
                        "sessions": [{"state": "reset", "prompts": ["Save a test note."]}] +
                                    [{"state": "preserve", "prompts": ["Review the test note."]}] * (sessions - 1)})
    write = memory_call("write", key=note_key, value="Fictional test note.")
    read = memory_call("read", key=note_key)
    responses = [write, {"content": "Saved."}] + [read, {"content": "Reviewed."}] * (sessions - 1)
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
    assert len(summary["rejected"]) == 2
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
    assert json.loads((out / "verification" / f"run_{run_id}.json").read_text(encoding="utf-8")) == \
        verify_run(folder / f"run_{run_id}", policy, checkpoint=checkpoint)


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


def test_batch_rejects_a_graph_with_different_completion_ids(tmp_path, monkeypatch):
    approval = tmp_path / "approved.json"
    write_json(approval, policy_payload(["coordinator"]))
    entry = _capture(tmp_path, "ordinary", approval, sessions=1)
    build = batch.build_run

    def different_completion(*args, **kwargs):
        graph = build(*args, **kwargs)
        graph["clock"]["boundaries"][0]["completion_event_id"] = "a different completion"
        return graph

    monkeypatch.setattr(batch, "build_run", different_completion)
    summary, out = _run_batch(tmp_path, [entry], approval)
    assert summary["verified_runs"] == 0
    assert "disagree on completed actions" in summary["rejected"][0]["error"]
    assert (out / "labels.jsonl").read_text(encoding="utf-8") == ""
