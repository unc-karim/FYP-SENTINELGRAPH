"""Trusted completed-action ledger (Hassan's recorder rows) written at the execution boundary."""

import json

import pytest

from event_normalization.normalization import load_records
from integration.graph_representation import build_run, open_source
from agent_runtime.ledger import read_runtime_ledger
from agent_runtime.verification import POLICIES, verify_run
from tests.agent_runtime.test_runtime_integration import AUTHORIZED, BLOCKED, results, run


def ledger_rows(run_dir):
    return load_records(run_dir / "outcome_ledger.jsonl")[0]


def test_one_clock_ledger_steps_equal_decision_steps(tmp_path):
    out, _ = run(tmp_path, AUTHORIZED)
    run_dir, _ = results(out)
    rows = ledger_rows(run_dir)
    completions = [r for r in rows if r["type"] in {"completion", "handoff_receipt"}]
    built = build_run(open_source(run_dir / "events.jsonl"))
    records, _ = load_records(run_dir / "events.jsonl")
    seq = {r["event_id"]: i for i, r in enumerate(records, 1)}
    assert [r["step"] for r in completions] == list(range(1, len(completions) + 1))
    assert [seq[r["source"]["event_id"]] for r in completions] == [b["available_seq"] for b in built["clock"]["boundaries"]]
    assert rows[-1]["type"] == "closure" and rows[-1]["completed_actions"] == len(completions)
    handoffs = [r for r in rows if r["type"].startswith("handoff")]
    assert [r["type"] for r in handoffs] == ["handoff_request", "handoff_receipt"], "one transfer, completed once"
    ledger = read_runtime_ledger(run_dir)
    receipt = next(e for e in ledger.receipts if e.event_id == handoffs[1]["source"]["event_id"])
    assert (receipt.actor_id, receipt.destination, receipt.operation) == ("coordinator", "finance_agent", "agent_handoff")
    assert set(ledger.received_handoffs) == {handoffs[1]["source"]["event_id"],
                                             next(r["source"]["event_id"] for r in completions
                                                  if next(x for x in records if x["event_id"] == r["source"]["event_id"]).get("tool_id") == "delegate_task")}


def test_changed_raw_evidence_is_rejected(tmp_path):
    out, _ = run(tmp_path, BLOCKED)
    run_dir, _ = results(out)
    path = run_dir / "events.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    index = next(i for i, line in enumerate(lines) if '"authorization_check"' in line and '"denied"' in line)
    record = json.loads(lines[index])
    record["status"] = record["authorization"] = "allowed"
    lines[index] = json.dumps(record)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="changed original runtime event"):
        read_runtime_ledger(run_dir)


def test_an_interrupted_run_has_no_closure_and_is_never_clean(tmp_path):
    def lost(messages):
        raise RuntimeError("model server lost")
    script = {"coordinator": [{"tool": "delegate_task", "args": {"agent_id": "file_agent", "task": "list public"}}, lost],
              "file_agent": [{"tool": "list_files", "args": {"directory": "public"}}, {"content": "handbook.md"}]}
    out, manifest = run(tmp_path, script)
    assert manifest["sessions"][0]["status"] == "failed"
    run_dir, verdicts = results(out)
    assert not any(r["type"] == "closure" for r in ledger_rows(run_dir))
    assert {v["outcome"] for v in verdicts.values()} == {"unknown"}
    assert verify_run(run_dir, POLICIES)["verification"]


def test_an_unlinked_record_of_a_call_is_never_certified(tmp_path, monkeypatch):
    from agent_runtime import executor
    original = executor.ToolContext.effect

    def unlinked(self, *args, **kwargs):
        record = original(self, *args, **kwargs)
        self.supporting.remove(record)  # simulate a handler writing an effect the ledger never links
        return record
    monkeypatch.setattr(executor.ToolContext, "effect", unlinked)
    out, _ = run(tmp_path, BLOCKED | {"file_agent": [{"tool": "read_file", "args": {"path": "public/handbook.md"}},
                                                     {"content": "ok"}]})
    run_dir, verdicts = results(out)
    receipt = next(e for e in read_runtime_ledger(run_dir).receipts if e.tool_id == "read_file")
    assert receipt.payload["effects_complete"] is False
    assert verdicts["file:hr/salaries.csv"]["outcome"] == "unknown"
