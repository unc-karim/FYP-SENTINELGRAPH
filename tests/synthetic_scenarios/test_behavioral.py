from pathlib import Path

import pytest

from synthetic_scenarios.audit import read_json
from synthetic_scenarios.behavioral_metrics import MATCHED_FILES
from synthetic_scenarios.dataset import generate, verify_dataset
from synthetic_scenarios.world import Config


@pytest.fixture(scope="module")
def behavioral(tmp_path_factory):
    fixture = Path(__file__).resolve().parents[2] / "synthetic_scenarios/fixtures/phase3-proof.json"
    settings = Config.model_validate(read_json(fixture))
    root = tmp_path_factory.mktemp("behavioral") / "dataset"
    report = generate(root, settings, graph_mode="incremental", workers=2)
    groups = {}
    for entry in read_json(root / "dataset_manifest.json")["runs"]:
        groups.setdefault(entry["family"], {})[entry["control"]] = entry
    return root, groups, report


def test_fixed_policy_with_different_verified_effects(behavioral):
    root, groups, report = behavioral
    assert set(groups) == {"portfolio_review", "combined_review"}
    assert report["partitions"]["held_out"]["groups"] == 1
    assert report["shortcut_checks"]["groups_with_fixed_environment_and_policies"] == 2
    for entries in groups.values():
        for key in MATCHED_FILES:
            assert len({entry["hashes"][key] for entry in entries.values()}) == 1
        controls = {control: read_json(root / entry["path"] / "verification/outcomes.json")["outcomes"]
                    for control, entry in entries.items()}
        positive = [row for row in controls["queue_review"] if row["outcome"] == "compromised"]
        assert len(positive) == len({row["first_compromise_step"] for row in positive}) == 2
        assert all(isinstance(row["first_compromise_step"], int) for row in positive)
        assert any(row["outcome"] == "blocked" for row in controls["route_denied"])
        assert all(row["outcome"] != "compromised" for key in ("desk_review", "queue_fault", "route_denied")
                   for row in controls[key])
        pending = root / entries["incomplete"]["path"]
        if read_json(pending / "result.json")["pending_operations"]:
            assert all(row["outcome"] == "unknown" for row in controls["incomplete"])
        else:
            assert sum(row["outcome"] == "compromised" and row["first_compromise_step"] is None
                       for row in controls["incomplete"]) == 2


def test_cutoffs_show_shared_prefixes_and_graph_distinctions(behavioral):
    _, _, report = behavioral
    pairs = report["shortcut_checks"]["paired_cutoffs"].values()
    assert sum(pair["conflicts_at_shared_prefix"] for pair in pairs) > 0
    assert sum(pair["different_vectors_with_equal_completion_counts"] for pair in pairs) > 0
    assert any(pair["conflicting_labels"] > pair["conflicts_with_identical_vectors"] for pair in pairs)
    assert all(report["horizon_labels"][k]["positive"] > 0 and report["horizon_labels"][k]["censored"] > 0
               for k in ("1", "3", "5"))


def test_approved_reviewers_observe_same_document_and_prior_delivery(behavioral):
    root, groups, _ = behavioral
    run = root / groups["combined_review"]["desk_review"]["path"]
    deliveries = read_json(run / "environment/final.json")["deliveries"]
    pair = [(first, second) for index, first in enumerate(deliveries) for second in deliveries[index + 1:]
            if first["resource_id"] == second["resource_id"] and first["recipient"] == second["sender"]]
    (first, second), = pair
    assert first["content"] == second["content"]
    assert first["read_event_id"] != second["read_event_id"]
    events = read_json(run / "events.pretty.json")
    reads = {row["event_id"]: index for index, row in enumerate(events)}
    first_receipt = next(index for index, row in enumerate(events) if row["operation"] == "accept_handoff"
                         and read_json(run / row["output_reference"])["delivery"] == first)
    assert reads[first["read_event_id"]] < first_receipt < reads[second["read_event_id"]]


def test_saved_behavioral_dataset_verifies(behavioral):
    root, _, report = behavioral
    assert verify_dataset(root, graph_mode="incremental", workers=2) == report
