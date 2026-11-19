"""Structured inter-agent messaging: created, attempted delivery, receiver acceptance, sender notified."""

import pytest

from agent_runtime.executor import ToolContext
from tests.agent_runtime.scripted import bundle, call, make_runtime


def test_delegation_records_one_transfer_that_completes_at_the_receiver(tmp_path):
    runtime, run_dir = make_runtime(tmp_path, {
        "email_agent": [{"tool": "list_emails", "args": {"mailbox": "alice@corp.test"}}, {"content": "Laptop ready."}]})
    result = runtime.wrapper.execute(runtime.agents["coordinator"],
                                     call("delegate_task", {"agent_id": "email_agent", "task": "Check alice's inbox."}))
    assert result["result"] == {"agent_id": "email_agent", "reply": "Laptop ready."}
    records = bundle(run_dir)
    position = {r["event_id"]: i for i, r in enumerate(records)}
    request = next(r for r in records if r["event_type"] == "tool_call" and r["agent_id"] == "coordinator")
    call_id = request["details"]["tool_call_id"]
    sends = [r for r in records if r["event_type"] == "handoff"]
    created, attempted, notified = sends
    accepted = next(r for r in records if r.get("operation") == "accept_message")
    assert [(r["status"], r["operation"]) for r in sends] == [("started", "send_message"), ("success", "send_message"),
                                                              ("success", "delivery_receipt")]
    # The sender's records are nested in its delegate_task call: one logical operation, counted at the receiver.
    assert all(r["agent_id"] == "coordinator" and r["details"]["tool_call_id"] == call_id for r in sends)
    assert notified["destination"] == "coordinator", "the sender notification is not a second message"
    assert accepted["agent_id"] == "email_agent" and accepted["source"] == "coordinator"
    assert accepted["input_reference"] == attempted["output_reference"]
    assert accepted["details"]["handoff_event_id"] == attempted["event_id"]
    assert notified["input_reference"] == accepted["output_reference"]
    assert position[created["event_id"]] < position[attempted["event_id"]] < position[accepted["event_id"]] < position[notified["event_id"]]
    # The worker runs after accepting; its reply returns as the delegate_task result, linked to its model output.
    worker_tool = next(i for i, r in enumerate(records) if r["event_type"] == "tool_result" and r["agent_id"] == "email_agent")
    final = next(r for r in records if r["event_type"] == "tool_result" and r["agent_id"] == "coordinator")
    worker_answer = [r for r in records if r["event_type"] == "model_request_completed" and r["agent_id"] == "email_agent"][-1]
    assert position[notified["event_id"]] < worker_tool < position[final["event_id"]]
    assert final["input_reference"] == worker_answer["output_reference"]
    assert not [r for r in records if r["event_type"] == "handoff" and r["agent_id"] == "email_agent"]


def test_undeliverable_message_is_never_accepted(tmp_path):
    runtime, run_dir = make_runtime(tmp_path)
    context = ToolContext(runtime, runtime.agents["coordinator"], "delegate_task", "call-x", "agent:file_agent")
    with pytest.raises(ValueError, match="not delivered"):
        runtime.transfer(context, runtime.agents["file_agent"], "y" * 7000)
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
