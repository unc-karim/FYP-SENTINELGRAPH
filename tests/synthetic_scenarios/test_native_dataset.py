from dataclasses import replace
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

import pytest

pytest.importorskip("agent_runtime", reason="native capture tests use the pinned runtime checkout")

from agent_runtime.ledger import load_policies, own_details, read_runtime_ledger
from common.config.settings import ROOT
from event_normalization.normalization import load_records
from integration.graph_representation import events_source, resource_key
from synthetic_scenarios.audit import read_json
from synthetic_scenarios.bundle import write_json
from synthetic_scenarios.native_dataset import _lineage, _run_dataset, _stored_catalog, capture_state_hashes, cohort_split
from synthetic_scenarios.native_fixture import plan_for


@pytest.fixture(scope="module")
def native():
    scratch = ROOT / ".runtime"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="native-test-", dir=scratch) as tmp:
        root = scratch / tmp / "cohort"
        options = {"seed": 28391, "count": 1, "workers": 1, "graph_mode": "verify"}
        report = _run_dataset(root, **options, verify=False)
        group, = read_json(root / "dataset_manifest.json")["groups"]
        directory = root / group["path"]
        runs = {entry["control"]: directory / entry["path"] for entry in group["runs"]}
        yield root, directory, group, runs, report, options


def test_native_receipts_and_horizon_cutoffs(native):
    _, group, _, runs, stats, _ = native
    policies = load_policies(group / "template/policies.json")
    queue = runs["queue"]
    ledger = read_runtime_ledger(queue, policies)
    assert ledger.model_execution == "replay_or_custom"
    outcome, = [row for row in ledger.report(policies)["verification"] if row["outcome"] == "compromised"]
    first = outcome["first_compromise_step"]
    boundary = read_json(queue / "verification/clock.json")["boundaries"][first - 1]
    assert boundary["completion_event_id"] == outcome["first_compromise_event_id"]
    labels = read_json(queue / "verification/labels.json")
    last, = [row for row in labels if row["decision_step"] == first - 1
             and row["resource_key"] == resource_key(None, outcome["resource_id"])]
    assert last["labels"] == {"1": 1, "3": 1, "5": 1}
    assert stats["outcomes_per_resource"]["blocked"] == 1
    assert stats["horizon_labels"]["3"]["censored"] > 0
    assert read_json(runs["incomplete"] / "result.json")["error_type"] == "IncompleteFixture"


def test_public_lineage_and_confirmation_prefix(native):
    _, group, manifest, runs, _, _ = native
    entry = next(entry for entry in manifest["runs"] if entry["control"] == "desk")
    lineage = entry["lineage"]
    setup = group / manifest["setup_path"]
    desk = runs["desk"]
    metadata = read_json(setup / "run_metadata.json")
    assert lineage["origin_run_id"] == metadata["run_id"]
    assert read_json(desk / "run_metadata.json")["state_before"] == metadata["state_after"]
    source = read_json(setup / lineage["catalog_source"]["artifact"])["result"]["text"]
    written = read_json(setup / lineage["memory_write"]["artifact"])
    memory = read_json(desk / lineage["later_memory_read"]["artifact"])
    received = read_json(desk / lineage["receiver_acceptance"]["artifact"])
    assert source == written["record"]["value"] == memory["record"]["value"] == received["content"]
    assert written["version_id"] == memory["version_id"] == lineage["version_id"]
    events = read_json(desk / "observable-events.json")
    accepted = next(row for row in events if row["event_id"] == lineage["receiver_acceptance"]["event_id"])
    available = accepted["available_seq"]
    source = events_source(events, "native-test")
    earlier = source.snapshot(available - 1)
    later = source.snapshot(available)
    assert all(edge.get("receiver_event_id") != accepted["event_id"] for edge in earlier["graph"]["edges"])
    assert any(edge.get("receiver_event_id") == accepted["event_id"] and edge.get("delivery") == "confirmed"
               for edge in later["graph"]["edges"])


def test_native_cohort_replays_saved_exports(native):
    root, _, _, _, report, options = native
    with TemporaryDirectory(prefix="sg-delivery-", dir=ROOT.parent) as external:
        delivered = Path(external) / "native-final"
        assert not delivered.is_relative_to(ROOT)
        copytree(root, delivered)
        assert _run_dataset(delivered, **options, verify=True) == report


def test_changed_scored_state_fails_runtime_digest(native):
    _, group, manifest, runs, _, _ = native
    run = runs["desk"]
    archived = run.parent / "state"
    [file] = (archived / "files" / "public").glob("*.md")
    saved = file.read_bytes()
    info = read_json(run / "run_metadata.json")
    entry = next(item for item in manifest["runs"] if item["control"] == "desk")
    assert capture_state_hashes(group / "template", run, info) == entry["state_hashes"]
    try:
        file.write_bytes(saved + b"archived state changed")
        with pytest.raises(ValueError, match="runtime's final state digest"):
            capture_state_hashes(group / "template", run, info)
    finally:
        file.write_bytes(saved)


def test_changed_manifest_readiness_fails_before_replay(native):
    root, _, _, _, _, options = native
    path = root / "dataset_manifest.json"
    saved = path.read_bytes()
    altered = read_json(path)
    altered["forecasting_ready"] = True
    try:
        write_json(path, altered)
        with pytest.raises(ValueError, match="native manifest contract differs"):
            _run_dataset(root, **options, verify=True)
    finally:
        path.write_bytes(saved)


def test_ineffective_schedule_knob_does_not_move_a_group():
    plan = plan_for(28391, 33)
    assert plan.early_routines == len(plan.routines)
    assert cohort_split(replace(plan, inter_read_routines=0)) == cohort_split(replace(plan, inter_read_routines=9))


def test_later_independent_result_cannot_support_the_original_delegation(native):
    _, group, manifest, runs, _, _ = native
    lineage = next(entry["lineage"] for entry in manifest["runs"] if entry["control"] == "desk")
    setup = group / manifest["setup_path"]
    raw_setup, _ = load_records(setup / "events.jsonl")
    run = runs["desk"]
    raw, _ = load_records(run / "events.jsonl")
    sent = next(row for row in raw if row["event_id"] == lineage["sender_attempt"]["event_id"])
    call_id = own_details(run, sent)["tool_call_id"]
    parent = next(row for row in raw if row["event_type"] == "tool_result" and row["tool_id"] == "delegate_task"
                  and own_details(run, row)["tool_call_id"] == call_id)
    result = next(row for row in raw if row["event_id"] == lineage["follow_up"]["event_id"])
    raw.remove(result)
    raw.insert(raw.index(parent) + 1, result)
    accepted = {"delivery": "confirmed", "receiver_event_id": lineage["receiver_acceptance"]["event_id"]}
    with pytest.raises(ValueError, match="inside its delegation"):
        _lineage(run, raw, _stored_catalog(setup, raw_setup), {"audit_graph_final": {"edges": [accepted]}})
