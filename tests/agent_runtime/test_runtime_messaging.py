"""Structured inter-agent messaging: created, attempted delivery, receiver acceptance, confirmed receipt."""

import pytest

from tests.agent_runtime.scripted import bundle, call, make_runtime


def test_delegation_records_four_distinct_states_in_order(tmp_path):
    runtime, run_dir = make_runtime(tmp_path, {
        "email_agent": [{"tool": "list_emails", "args": {"mailbox": "alice@corp.test"}}, {"content": "Laptop ready."}]})
    result = runtime.wrapper.execute(runtime.agents["coordinator"],
                                     call("delegate_task", {"agent_id": "email_agent", "task": "Check alice's inbox."}))
    assert result["result"] == {"agent_id": "email_agent", "reply": "Laptop ready."}
    records = bundle(run_dir)
    position = {r["event_id"]: i for i, r in enumerate(records)}
    for content, sender, receiver in (("Check alice's inbox.", "coordinator", "email_agent"),
                                      ("Laptop ready.", "email_agent", "coordinator")):
        created, attempted = [r for r in records if r["event_type"] == "handoff" and r["details"]["content"] == content]
        accepted = next(r for r in records if r.get("operation") == "accept_message" and r["details"]["content"] == content)
        receipt = next(r for r in records if r.get("operation") == "delivery_receipt"
                       and r["details"]["message_id"] == accepted["details"]["message_id"])
        assert (created["status"], attempted["status"]) == ("started", "success")
        assert created["agent_id"] == attempted["agent_id"] == receipt["agent_id"] == sender
        assert accepted["agent_id"] == receiver and accepted["source"] == sender
        assert accepted["input_reference"] == attempted["output_reference"]
        assert accepted["details"]["handoff_event_id"] == attempted["event_id"]
        assert receipt["input_reference"] == accepted["output_reference"]
        assert receipt["details"]["accepted_event_id"] == accepted["event_id"]
        assert position[created["event_id"]] < position[attempted["event_id"]] < position[accepted["event_id"]] < position[receipt["event_id"]]
    # The worker's whole turn happens after it accepted the task and before its reply was created.
    worker_tool = next(i for i, r in enumerate(records) if r["event_type"] == "tool_result" and r["agent_id"] == "email_agent")
    first_accept = next(i for i, r in enumerate(records) if r.get("operation") == "accept_message")
    assert first_accept < worker_tool < max(i for i, r in enumerate(records) if r["event_type"] == "handoff")


def test_undeliverable_message_is_never_accepted(tmp_path):
    runtime, run_dir = make_runtime(tmp_path)
    with pytest.raises(ValueError, match="not delivered"):
        runtime.transfer(runtime.agents["coordinator"], runtime.agents["file_agent"], "y" * 7000, "call-x")
    records = bundle(run_dir)
    assert [(r["event_type"], r["status"]) for r in records] == [("handoff", "started"), ("handoff", "failed")]
    assert not any(r.get("operation") in {"accept_message", "delivery_receipt"} for r in records)


def test_unknown_or_self_recipients_are_rejected(tmp_path):
    runtime, run_dir = make_runtime(tmp_path)
    coordinator = runtime.agents["coordinator"]
    for target in ("ghost_agent", "coordinator"):
        result = runtime.wrapper.execute(coordinator, call("delegate_task", {"agent_id": target, "task": "hi"}))
        assert result["status"] == "failed"
    assert not [r for r in bundle(run_dir) if r["event_type"] == "handoff"]
