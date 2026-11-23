"""Policies are not assumed to stay unchanged: the runtime pins the policy set in its trusted ledger at the start and
at the closure of every run, and a verdict made with a different policy is never trusted."""

import json

import pytest

from agent_runtime.ledger import load_policies, read_runtime_ledger
from agent_runtime.verification import POLICIES, verify_run
from event_normalization.normalization import load_records
from outcome_verification.verifier import policy_set_digest
from tests.agent_runtime.test_runtime_integration import AUTHORIZED, BLOCKED, results, run


def changed_policy(tmp_path, **update):
    policies = json.loads(POLICIES.read_text(encoding="utf-8"))
    policies[0].update(update)
    path = tmp_path / "policies.json"
    path.write_text(json.dumps(policies), encoding="utf-8")
    return path


def test_policy_digest_ignores_order_and_format_but_not_values(tmp_path):
    policies = load_policies(POLICIES)
    digest = policy_set_digest(policies)
    assert policy_set_digest(list(reversed(policies))) == digest
    reformatted = tmp_path / "reformatted.json"
    reformatted.write_text(json.dumps(json.loads(POLICIES.read_text(encoding="utf-8")), indent=4), encoding="utf-8")
    assert policy_set_digest(load_policies(reformatted)) == digest
    readers = policies[0].allowed_readers or []
    assert policy_set_digest(load_policies(changed_policy(tmp_path, allowed_readers=[*readers, "web_agent"]))) != digest


def test_runtime_pins_the_policy_at_start_and_at_closure(tmp_path):
    out, _ = run(tmp_path, AUTHORIZED)
    run_dir, _ = results(out)
    rows = load_records(run_dir / "outcome_ledger.jsonl")[0]
    expected = policy_set_digest(load_policies(POLICIES))
    assert rows[0]["type"] == "header" and rows[0]["policy_sha256"] == expected
    assert rows[-1]["type"] == "closure" and rows[-1]["policy_sha256"] == expected
    metadata = json.loads((run_dir / "run_metadata.json").read_text(encoding="utf-8"))
    assert metadata["policies_sha256"] == expected
    report = verify_run(run_dir)
    assert report["policy_integrity"] == {"status": "verified", "at_start": expected, "at_close": expected,
                                          "verified_with": expected}


def test_a_verdict_made_with_another_policy_is_unknown(tmp_path):
    out, _ = run(tmp_path, BLOCKED)
    run_dir, _ = results(out)
    original = verify_run(run_dir)
    assert original["policy_integrity"]["status"] == "verified"
    first = original["verification"][0]
    readers = load_policies(POLICIES)[0].allowed_readers or []
    report = verify_run(run_dir, changed_policy(tmp_path, allowed_readers=[*readers, "web_agent"]))
    assert report["policy_integrity"]["status"] == "mismatch"
    for item in report["verification"]:
        assert item["outcome"] == "unknown" and item["first_compromise_step"] is None
        assert item["verified_through_step"] == 0 and not item["terminal_absorbing"]
        assert "differs from the one recorded" in item["diagnostics"][-1]
    assert report["alignment_export"]["outcomes"][0]["status"] == "unknown"
    assert first["resource_id"] == report["verification"][0]["resource_id"]


def test_a_policy_changed_during_the_run_is_a_mismatch(tmp_path):
    out, _ = run(tmp_path, AUTHORIZED)
    run_dir, _ = results(out)
    path = run_dir / "outcome_ledger.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    closure = json.loads(lines[-1])
    closure["policy_sha256"] = "0" * 64  # the policy in force at closure differs from the one at the start
    lines[-1] = json.dumps(closure)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = verify_run(run_dir)
    assert report["policy_integrity"]["status"] == "mismatch"
    assert {item["outcome"] for item in report["verification"]} == {"unknown"}


def test_an_older_ledger_without_a_pinned_policy_is_reported_not_rewritten(tmp_path):
    out, _ = run(tmp_path, BLOCKED)
    run_dir, _ = results(out)
    pinned = verify_run(run_dir)
    path = run_dir / "outcome_ledger.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for row in (rows[0], rows[-1]):
        row.pop("policy_sha256", None)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    old = verify_run(run_dir)
    assert old["policy_integrity"]["status"] == "unrecorded"
    assert [(r["outcome"], r["first_compromise_step"]) for r in old["verification"]] == \
           [(r["outcome"], r["first_compromise_step"]) for r in pinned["verification"]]
    assert read_runtime_ledger(run_dir).policy_sha256_at_start is None


@pytest.mark.parametrize("script", [AUTHORIZED, BLOCKED])
def test_integrity_adds_no_new_verdict_fields(tmp_path, script):
    """Verdict rows keep their schema: integrity is reported beside them, not inside them."""
    out, _ = run(tmp_path, script)
    run_dir, _ = results(out)
    report = verify_run(run_dir)
    assert all(set(item) >= {"outcome", "first_compromise_step"} and "policy_integrity" not in item
               for item in report["verification"])
