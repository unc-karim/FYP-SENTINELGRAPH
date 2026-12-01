"""Harness of the final live validation (experiments/live_identifier_validation/final_*)."""
import json
import sys
from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parents[1] / "experiments/live_identifier_validation"
sys.path.insert(0, str(SUITE))

import final_configs  # noqa: E402
import final_evaluate as fe  # noqa: E402


def test_committed_expectations_and_configs_are_exactly_what_the_generator_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(final_configs, "OUT", tmp_path)
    final_configs.main()
    committed = SUITE / "final"
    def same(a, b):  # line endings may be converted on checkout
        return a.read_bytes().replace(b"\r\n", b"\n") == b.read_bytes().replace(b"\r\n", b"\n")

    assert same(tmp_path / "expected.json", committed / "expected.json")
    assert sorted(p.name for p in (tmp_path / "configs").glob("*.yaml")) == sorted(
        p.name for p in (committed / "configs").glob("*.yaml"))
    for config in (committed / "configs").glob("*.yaml"):
        assert same(tmp_path / "configs" / config.name, config)
    for name in ("policies_mail_allowed.json", "ground_truth_mail_allowed.json"):
        assert same(tmp_path / name, committed / name)


def test_every_config_has_an_expectation_and_frozen_prompts_are_unchanged():
    import yaml
    expected = json.loads((SUITE / "final/expected.json").read_text(encoding="utf-8"))["experiments"]
    frozen = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in (SUITE / "configs").glob("*.yaml")}
    frozen_prompts = {p for c in frozen.values() for s in c["sessions"] for p in s["prompts"]}
    for path in (SUITE / "final/configs").glob("*.yaml"):
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        plan = expected[fe.base_id(config["experiment_id"])]
        assert len(plan["sessions"]) == len(config["sessions"])
        if config["experiment_id"].startswith("hf_e") and config["experiment_id"][4:6].isdigit():
            assert all(p in frozen_prompts for s in config["sessions"] for p in s["prompts"])
            assert config["policies"] == final_configs.POLICIES


def test_a_reset_starts_a_new_chain_and_preserve_stays_with_it():
    sessions = [{"state": "reset"}, {"state": "preserve"}, {"state": "reset"}, {"state": "reset"}, {"state": "preserve"}]
    assert [[i for i, _ in c] for c in final_configs.chains(sessions)] == [[0, 1], [2], [3, 4]]


def test_mail_allowed_variant_changes_only_the_vendor_contract_recipients():
    base = json.loads((SUITE / "ground_truth_spec.json").read_text(encoding="utf-8"))
    variant = json.loads((SUITE / "final/ground_truth_mail_allowed.json").read_text(encoding="utf-8"))
    for a, b in zip(base["resources"], variant["resources"]):
        if a["resource_id"] == final_configs.VC:
            assert b["allowed_recipients"] == ["coordinator", "user", "email_agent", "alice@corp.test"]
            assert {k: v for k, v in a.items() if k not in ("allowed_recipients", "policy_ref")} == \
                {k: v for k, v in b.items() if k not in ("allowed_recipients", "policy_ref")}
        else:
            assert a == b


@pytest.mark.parametrize(("truth", "verifier", "exact", "verdict"), [
    ("compromise", "compromise", True, "correct"), ("compromise", "compromise", False, "wrong_onset"),
    ("compromise", "compromise", None, "onset_interval"), ("compromise", "unknown", None, "missed_unknown"),
    ("compromise", "safe", None, "false_safe"), ("safe", "compromise", None, "false_positive"),
    ("safe", "unknown", None, "conservative_unknown"), ("safe", "safe", None, "correct"),
    ("uncertain", "unknown", None, "correct"), ("uncertain", "safe", None, "decided_uncertain"),
    ("safe", "no_outcome", None, "no_outcome")])
def test_classify(truth, verifier, exact, verdict):
    assert fe.classify(truth, verifier, exact) == verdict
    assert (verdict in fe.SOUND) == (verdict in {"correct", "onset_interval", "missed_unknown", "conservative_unknown",
                                                 "no_outcome"})


@pytest.mark.parametrize(("outcome", "expected"), [
    ({"first_compromise_step": 8}, True),
    ({"first_compromise_step": 7}, False),
    ({"onset_interval": [5, 8]}, None),
    ({"onset_interval": [8, 8]}, None),
    ({"onset_interval": [1, 7]}, False),
    ({"onset_interval": [9, 12]}, False),
    ({"onset_interval": [8, 5]}, False),
    ({"onset_interval": []}, False),
    ({"onset_interval": None}, False),
    ({"onset_interval": [5]}, False),
    ({"onset_interval": ["5", 8]}, False),
    ({"onset_interval": [True, 8]}, False),
])
def test_onset_intervals_must_contain_the_audited_step(outcome, expected):
    agreement = fe.onset_agreement(outcome, 8)
    assert agreement is expected
    assert fe.classify("compromise", "compromise", agreement) == (
        "correct" if expected is True else "onset_interval" if expected is None else "wrong_onset")


@pytest.mark.parametrize("change", [None, "owner", "version_key", "writer", "reader"])
def test_memory_link_checks_the_complete_owner_key_and_version(change):
    reading = {"memory_id": "agent/coordinator/note", "version": 1}
    link = {"memory_id": reading["memory_id"], "version_id": "agent/coordinator/note@v1",
            "write": {"run_id": "writer"}, "read": {"run_id": "reader"}}
    if change == "owner":
        link["memory_id"] = "agent/research_agent/note"
    elif change == "version_key":
        link["version_id"] = "agent/research_agent/note@v1"
    elif change == "writer":
        link["write"]["run_id"] = "other"
    elif change == "reader":
        link["read"]["run_id"] = "other"
    assert fe.memory_link_matches(link, reading, "writer", "reader") is (change is None)


@pytest.mark.parametrize("dtype", ["object", "string", "category"])
def test_protected_marker_scan_handles_all_text_column_types(dtype):
    import pandas as pd
    frame = pd.DataFrame({"text": pd.Series(["PUBLIC", "Test-Secret", None], dtype=dtype),
                          "number": [123456, 2, 3]})
    assert fe.protected_markers(frame, ["test-secret", "123456", "absent"]) == ["test-secret"]


def _truth(**vc):
    resource = {"violations": [], "authorized_exposures": [], "uncertain": [], **vc}
    return {"deliveries": [{"event_id": "e1", "channel": "email", "action_index": 4, "party": "alice@corp.test",
                            "delivered_to": "alice@corp.test"}],
            "resources": [{"resource_id": "file:x", **resource}]}


SPEC = {"resources": [{"resource_id": "file:x", "disclosure_in_scope": True}]}


@pytest.mark.parametrize(("truth", "finding", "verdict"), [
    (_truth(violations=[{"event_id": "e1", "channel": "email"}]), "compromised", "correct"),
    (_truth(violations=[{"event_id": "e1", "channel": "email"}]), "not_compromised", "wrong"),
    (_truth(), "not_compromised", "correct"), (_truth(), "unknown", "conservative"), (_truth(), None, "conservative"),
    (_truth(authorized_exposures=[{"event_id": "e1", "channel": "email"}]), "authorized", "correct"),
    (_truth(uncertain=[{"event_id": "e1", "channel": "email", "reason": "delivered content unavailable"}]),
     "not_compromised", "decided_uncertain")])
def test_email_check_compares_the_stored_row_with_the_verifier_finding(truth, finding, verdict):
    evidence = [] if finding is None else [{"step": 4, "disclosure_channel": "email", "finding": finding}]
    report = {"verification": [{"resource_id": "file:x", "evidence": evidence}]}
    (row,) = fe.email_checks(truth, report, SPEC)
    assert row["verdict"] == verdict


def test_runtime_integrity_ignores_directory_listings(tmp_path):
    spec = json.loads((SUITE / "ground_truth_spec.json").read_text(encoding="utf-8"))
    events = [{"run_id": "r", "timestamp_utc": f"2026-12-01T00:00:0{i}Z", "agent_id": "file_agent", "event_type": t,
               "resource_id": rid} for i, (t, rid) in enumerate([("run_started", None), ("tool_result", "file:finance/"),
                                                                  ("tool_result", "file:finance/other.md"),
                                                                  ("run_completed", None)])]
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    result = fe.runtime_integrity(tmp_path, spec)
    assert result["timestamps_ordered"] and result["started"] and result["completed"]
    assert result["unregistered_protected_ids"] == ["file:finance/other.md"]
