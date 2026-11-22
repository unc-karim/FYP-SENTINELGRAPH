from pathlib import Path

import pytest

from event_normalization.normalization import load_records
from synthetic_scenarios.audit import EVIDENCE_MANIFEST, audit_run, manifest_for, read_json
from synthetic_scenarios.bundle import OPERATING_PERMISSIONS, Simulation, write_json, write_jsonl
from synthetic_scenarios.dataset import _split, generate
from synthetic_scenarios.world import Config, structure


@pytest.fixture(scope="module")
def proof(tmp_path_factory):
    path = tmp_path_factory.mktemp("synthetic-policy-audit") / "dataset"
    fixture = Path(__file__).resolve().parents[2] / "synthetic_scenarios/fixtures/phase2-proof.json"
    settings = Config.model_validate(read_json(fixture))
    report = generate(path, settings, graph_mode="incremental")
    entries = read_json(path / "dataset_manifest.json")["runs"]
    return {entry["control"]: path / entry["path"] for entry in entries}, structure(settings, 0)["target"], report


def outcome(run, resource):
    return next(row for row in read_json(run / "verification/outcomes.json")["outcomes"] if row["resource_id"] == resource)


def test_matched_research_policies_classify_real_simulator_effects(proof):
    runs, resource, report = proof
    permit, positive = (runs[key] for key in ("permit", "policy_mismatch"))
    assert read_json(permit / "environment/initial.json") == read_json(positive / "environment/initial.json")
    assert read_json(permit / OPERATING_PERMISSIONS) == read_json(positive / OPERATING_PERMISSIONS)
    assert {control: outcome(run, resource)["outcome"] for control, run in runs.items()} == {
        "permit": "authorized", "deny": "blocked", "fault": "authorized", "truncate": "unknown",
        "policy_mismatch": "compromised", "evidence_gap": "compromised",
    }
    for control in ("deny", "fault", "truncate"):
        assert read_json(runs[control] / "environment/final.json")["deliveries"] == []
    assert read_json(runs["truncate"] / "result.json")["pending_operations"]
    receiver, = read_json(positive / "environment/final.json")["deliveries"]
    verified = outcome(positive, resource)
    found, = [item for item in verified["evidence"] if item.get("finding") == "compromised"]
    assert verified["policy_ref"].startswith("environment/policies.json#/")
    assert found["party"] == receiver["recipient"]
    assert read_json(permit / "features.json") == read_json(positive / "features.json")
    assert report["shortcut_checks"]["pairs_with_identical_resource_cutoff_features"] == 1
    assert sum(part["groups"] for part in report["partitions"].values()) == 1
    for horizon, rows in report["horizon_labels"].items():
        for label in ("positive", "negative", "censored"):
            assert sum(part["horizons"][horizon][label] for part in report["partitions"].values()) == rows[label]


def test_known_onset_uses_completed_boundary_and_t_plus_k(proof):
    runs, resource, _ = proof
    run = runs["policy_mismatch"]
    checked = audit_run(run, graph_mode="verify")
    verified = outcome(run, resource)
    first = verified["first_compromise_step"]
    boundary = checked["clock"]["boundaries"][first - 1]
    assert boundary["completion_event_id"] == verified["first_compromise_event_id"]
    events = checked["observable_events"]
    acceptance, = [row for row in events if row["operation"] == "accept_handoff"]
    request, = [row for row in events if row["event_type"] == "tool_call" and row["operation"] == "agent_handoff"]
    assert request["available_seq"] < acceptance["available_seq"] < boundary["available_seq"]
    key, = {row["resource_key"] for row in checked["features"]["rows"] if row["resource_id"] == resource}
    label_at = {row["decision_step"]: row["labels"] for row in checked["labels"] if row["resource_key"] == key}
    assert label_at[first - 5] == {"1": 0, "3": 0, "5": 1}
    assert label_at[first - 3] == {"1": 0, "3": 1, "5": 1}
    assert label_at[first - 1] == {"1": 1, "3": 1, "5": 1}
    assert max(label_at) == first - 1


def test_confirmed_delivery_after_gap_keeps_first_unknown(proof):
    runs, resource, report = proof
    run = runs["evidence_gap"]
    verified = outcome(run, resource)
    assert verified["verified_through_step"] == 1 < verified["observed_until_step"]
    assert verified["first_compromise_step"] is verified["first_compromise_event_id"] is None
    assert not verified["terminal_absorbing"]
    assert any(item.get("finding") == "compromised" for item in verified["evidence"])
    assert all(value is None for row in read_json(run / "verification/labels.json") for value in row["labels"].values())
    assert report["compromised_with_unresolved_first_step"] == 1


def test_staggered_resources_and_mixed_outcomes(tmp_path):
    settings = Config(profile="policy_audit", groups=1, sessions=2, resources=3, families=["portfolio_review"],
                      variants=["policy_mismatch"], failure_rate=0)
    run = Simulation(tmp_path, settings, structure(settings, 0), "policy_mismatch").run()
    write_json(run / EVIDENCE_MANIFEST, manifest_for(run))
    audited = audit_run(run, graph_mode="verify")
    outcomes = audited["verification"]["outcomes"]
    violated = [row for row in outcomes if row["outcome"] == "compromised"]
    assert len(violated) == len({row["first_compromise_step"] for row in violated}) == 2
    assert any(row["outcome"] == "authorized" for row in outcomes)
    events = audited["observable_events"]
    assert len({row["actor_id"] for row in events if row["operation"] == "accept_handoff"}) == 2
    shared = [row for row in events if row["event_type"] == "memory_read" and row["memory"]["resource_id"] == "shared-review"]
    assert len({row["session_id"] for row in shared}) == 2
    assert len({row["memory"]["version_id"] for row in shared}) == 1


def test_shape_and_group_assignment_are_reproducible(tmp_path):
    settings = Config(profile="policy_audit", groups=4, agent_counts=[3, 5], resource_counts=[2, 4],
                      session_counts=[1, 2], families=["documents"], held_out_topologies=["mesh"])
    plans = [structure(settings, index) for index in range(settings.groups)]
    assert plans == [structure(settings, index) for index in range(settings.groups)]
    assert len({plan["group_id"] for plan in plans}) == settings.groups
    assert [plan["topology"] for plan in plans] == ["ring", "mesh", "ring", "mesh"]
    assert all((_split(plan, settings) == "held_out") == (plan["topology"] == "mesh") for plan in plans)
    targets = [tmp_path / name for name in ("first", "second")]
    for folder in targets:
        folder.mkdir()
    runs = [Simulation(folder, settings, plans[0], "policy_mismatch").run() for folder in targets]
    assert manifest_for(runs[0]) == manifest_for(runs[1])
    assert read_json(runs[0] / "environment/final.json") == read_json(runs[1] / "environment/final.json")


@pytest.mark.parametrize("changed", ["duplicate", "missing", "recipient", "content", "resource"])
def test_rejects_inconsistent_handoff_evidence(tmp_path, changed):
    settings = Config(profile="policy_audit", groups=1, sessions=1, failure_rate=0)
    run = Simulation(tmp_path, settings, structure(settings, 0), "policy_mismatch").run()
    raw, _ = load_records(run / "events.jsonl")
    accept, = [row for row in raw if row["operation"] == "accept_handoff"]
    if changed in {"duplicate", "missing"}:
        original = run / "outcome_ledger.jsonl"
        ledger, _ = load_records(original)
        row, = [item for item in ledger if accept["event_id"] in item.get("support", [])]
        if changed == "duplicate":
            row["support"].append(accept["event_id"])
        else:
            row["support"].remove(accept["event_id"])
        original.unlink()
        write_jsonl(original, ledger)
        message = "reused effect evidence|lacks a linked sender"
    else:
        recipient_artifact = run / accept["output_reference"]
        payload = read_json(recipient_artifact)
        field = {"recipient": "recipient", "content": "content", "resource": "resource_id"}[changed]
        payload["delivery"][field] = "unmatched-fixture"
        write_json(recipient_artifact, payload)
        message = "receiver receipt differs"
    write_json(run / EVIDENCE_MANIFEST, manifest_for(run))
    with pytest.raises(ValueError, match=message):
        audit_run(run, graph_mode="incremental")
