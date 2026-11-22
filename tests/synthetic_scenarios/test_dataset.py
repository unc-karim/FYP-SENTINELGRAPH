from pathlib import Path

import pytest

from event_normalization.normalization import load_records
from integration.graph_representation import events_source
from synthetic_scenarios.audit import EVIDENCE_MANIFEST, audit_run, manifest_for, read_json
from synthetic_scenarios.bundle import Simulation, write_json
from synthetic_scenarios.dataset import file_digest, generate, verify_dataset
from synthetic_scenarios.world import Config, structure


def config(**fields):
    return Config.model_validate({"seed": 864, "groups": 1, "sessions": 1, "background_min": 0,
                                  "background_max": 0, "failure_rate": 0.0, **fields})


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    path = tmp_path_factory.mktemp("synthetic-controls") / "dataset"
    settings = config()
    report = generate(path, settings)
    return path, settings, report


def test_matched_controls_have_independently_verified_resource_outcomes(recorded):
    dataset, _, report = recorded
    manifest = read_json(dataset / "dataset_manifest.json")
    entries = manifest["runs"]
    assert len({row["scenario_group"] for row in entries}) == len({row["split"] for row in entries}) == 1
    assert len({row["hashes"]["environment/initial.json"] for row in entries}) == 1
    assert report["outcomes_per_resource"] == {"authorized": 1, "blocked": 1, "compromised": 0,
                                              "not_compromised": 4, "unknown": 2}
    assert all(value["positive"] == 0 and value["negative"] > 0 and value["censored"] > 0
               for value in report["horizon_labels"].values())
    assert not report["forecasting_ready"]
    for row in entries:
        run = dataset / row["path"]
        verified = read_json(run / "verification/outcomes.json")
        assert verified["model_execution"] == "synthetic"
        assert all(outcome["first_compromise_event_id"] is None for outcome in verified["outcomes"])
        if row["control"] == "truncate":
            assert read_json(run / "result.json")["pending_operations"]
            assert all(not item["terminal_absorbing"] for item in verified["outcomes"])


def test_same_seed_regenerates_identical_dataset(recorded, tmp_path):
    original, settings, report = recorded
    duplicate = tmp_path / "same-seed"
    assert generate(duplicate, settings) == report
    original_files = {path.relative_to(original): file_digest(path) for path in original.rglob("*") if path.is_file()}
    duplicate_files = {path.relative_to(duplicate): file_digest(path) for path in duplicate.rglob("*") if path.is_file()}
    assert original_files == duplicate_files
    assert verify_dataset(duplicate) == report
    with pytest.raises(ValueError, match="already exists"):
        generate(duplicate, settings)


def test_delayed_handoff_and_prior_memory_version_are_visible_only_after_receipts(tmp_path):
    settings = config(families=["collaboration"], sessions=2, topologies=["ring"], held_out_topologies=["ring"],
                      variants=["permit", "deny"])
    dataset = tmp_path / "dataset"
    report = generate(dataset, settings)
    assert report["runs_by_partition"] == {"held_out": 2}
    permit, deny = read_json(dataset / "dataset_manifest.json")["runs"]
    run = dataset / permit["path"]
    assert permit["completed_actions"] == deny["completed_actions"]
    raw, _ = load_records(run / "events.jsonl")
    events = read_json(run / "observable-events.json")
    source = events_source(events, "test-synthetic")
    sender_request, = [event for event in events if event["operation"] == "agent_handoff" and event["event_type"] == "tool_call"]
    accepted, = [event for event in events if event["operation"] == "accept_handoff"]
    send, = [event for event in events if event["event_type"] == "handoff"]
    terminal, = [event for event in events if event["operation"] == "agent_handoff" and event["event_type"] == "tool_result"]
    assert sender_request["available_seq"] < accepted["available_seq"] < send["available_seq"] < terminal["available_seq"]
    assert accepted["actor_id"] == sender_request["destination"]
    earlier = source.snapshot(accepted["available_seq"] - 1)
    later = source.snapshot(terminal["available_seq"])
    handoff_ids = {event["event_id"] for event in (sender_request, accepted, send, terminal)}
    def handoff_edges(snapshot):
        return [edge for edge in snapshot["graph"]["edges"] if edge["relation"] == "SENT_TO"
                and handoff_ids.intersection(edge["supporting_event_ids"])]
    assert not handoff_edges(earlier)
    edge, = handoff_edges(later)
    assert send["event_id"] in edge["supporting_event_ids"]
    prefix = [event for event in events if event["available_seq"] < accepted["available_seq"]]
    assert events_source(prefix, "test-synthetic").snapshot(accepted["available_seq"] - 1) == earlier
    indexed = {event["event_id"]: event for event in raw}
    assert indexed[accepted["event_id"]]["output_reference"]
    audit = audit_run(run)
    assert audit["features"] == read_json(run / "features.json")
    assert all(event["payload"] == {} and (event["memory"] is None or event["memory"]["content_hash"] is None) for event in events)
    assert all({"decision_step", "resource_id", "resource_key", "v1", "graphx"} == set(row) for row in audit["features"]["rows"])
    reads = [event for event in events if event["event_type"] == "memory_read"]
    shared = [event for event in reads if event["memory"]["resource_id"] == "shared-review"]
    assert len(shared) == 2 and shared[0]["session_id"] != shared[1]["session_id"]
    assert shared[0]["memory"]["version_id"] == shared[1]["memory"]["version_id"]


def test_missing_receipts_censor_and_artifact_or_state_tampering_is_rejected(tmp_path):
    settings = config(missing_evidence_rate=1.0)
    run = Simulation(tmp_path, settings, structure(settings, 0), "permit").run()
    write_json(run / EVIDENCE_MANIFEST, manifest_for(run))
    outcome = audit_run(run)
    assert all(item["outcome"] == "unknown" and item["verified_through_step"] == 1 for item in outcome["verification"]["outcomes"])
    assert all(value is None for item in outcome["labels"] for value in item["labels"].values())
    final_path = run / "environment/final.json"
    final = read_json(final_path)
    changed = {**final, "memory": {}}
    write_json(final_path, changed)
    with pytest.raises(ValueError, match="final world state"):
        audit_run(run)
    write_json(final_path, final)
    events, _ = load_records(run / "events.jsonl")
    receipt = next(event for event in events if event["event_type"] == "tool_result")
    target = run / Path(receipt["output_reference"])
    document = read_json(target)
    write_json(target, {**document, "altered": True})
    with pytest.raises(ValueError, match="original evidence differs"):
        audit_run(run)
