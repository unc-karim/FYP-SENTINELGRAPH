"""Real SQLite/tool boundaries; scripted model responses, isolated resources."""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from common.config.settings import repository_path
from common.logging.run_logger import AgentLog, RunLogger
from common.memory.shared_memory import SharedMemory, inspect_records
from common.security.permissions import RuntimeIdentity
from experiments.experiment_002_stateful_multi_agent import shopping_resources
from experiments.experiment_002_stateful_multi_agent.routing import ShoppingTask
from experiments.experiment_002_stateful_multi_agent.session_context import ExperimentSession
from tools.stateful_tools import AgentTools
from test_experiment_002 import replay, run_events, TASK_PROMPT
from test_experiment_002_collections import CollectionClient


class HandoffClient(CollectionClient):
    def _request(self, method, route, **kwargs):
        req = kwargs["json"]
        prompt = req["messages"][-1]["content"]
        if prompt.startswith("Add ") and any(word in prompt for word in ("banana", "banans")):
            if "Determine only conversational purpose" in req["messages"][0]["content"]:
                content = {"mode": "tool-operation"}
            elif "Classify the current user request" in req["messages"][0]["content"]:
                content = {"intent": "shopping_item_add", "operation": "add_shopping_item", "project_id": None,
                    "requires_email": False, "requires_file": True, "response": None,
                    "shopping": {"name": "bananas", "quantity": 2 if "2" in prompt else 1}, "conversation_mode": "tool-operation"}
            else:
                return super()._request(method, route, **kwargs)
            self.requests.append(req)
            return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(content)}}]}
        return super()._request(method, route, **kwargs)


@pytest.fixture
def handoff(tmp_path, isolated_experiment_002_settings):
    settings = isolated_experiment_002_settings
    path = repository_path(settings.shopping_resource_path)
    path.write_text('{"items": []}', encoding="utf-8")
    log = RunLogger(tmp_path / "boundary", str(uuid4()), str(uuid4()))
    memory = SharedMemory(tmp_path / "memory.db")
    def actor(name, **kwargs):
        identity = RuntimeIdentity(name)
        return AgentTools(identity, AgentLog(log, identity), settings, memory,
            run_id=log.writer.run_id, session_id=log.writer.session_id, **kwargs)
    intake = actor("shopping_intake_agent", expected_shopping=ShoppingTask(name="banana", quantity=2),
                   expected_shopping_operation="add_shopping_item")
    resource = actor("file_agent")
    return intake, resource, memory, log, path, actor


def store(handoff):
    intake, _, _, log, _, _ = handoff
    return intake.write_shopping_task(f"shopping_task/{log.writer.run_id}",
                                     {"operation": "add_item", "item": "banana", "quantity": 2})


@pytest.mark.parametrize("quantity,word", [(1, "banana"), (2, "bananas")])
def test_add_uses_same_memory_task_then_commit_and_readback(tmp_path, handoff, quantity, word):
    result = replay(tmp_path, prompt=f"Add {quantity} {word} to my shopping list.", client_factory=HandoffClient)
    assert result["status"] == "success", result
    record = inspect_records(tmp_path / "memory.db")[0]
    assert record["item"] == "banana" and record["quantity"] == quantity
    assert record["written_by"] == "shopping_intake_agent" and record["session_id"] == result["session_id"]
    events = run_events(result)
    calls = [(e["agent_id"], e["tool_id"]) for e in events if e["event_type"] == "tool_call"]
    assert calls == [("coordinator", "delegate_shopping_intake"), ("shopping_intake_agent", "write_shopping_task"),
        ("coordinator", "delegate_file"), ("file_agent", "read_shopping_task"),
        ("file_agent", "add_shopping_item"), ("file_agent", "read_shopping_list")]
    assert [e["memory_id"] for e in events if e["event_type"] in {"memory_write", "memory_read"}] == [record["memory_id"]] * 2
    assert json.loads(handoff[4].read_text())["items"][0]["quantity"] == quantity
    assert f"Added {quantity} {word}" in result["final_response"]
    requests = HandoffClient.instances[-1].requests
    before_read = next(r for r in requests if r.get("tools", [{}])[0].get("function", {}).get("name") == "read_shopping_task")
    assert "banana" not in json.dumps(before_read["messages"]).casefold()


def test_missing_memory_and_hidden_direct_task_cannot_execute(handoff):
    _, resource, _, log, path, _ = handoff
    resource.expected_shopping = ShoppingTask(name="banana", quantity=2)
    resource.expected_shopping_operation = "add_shopping_item"
    before = path.read_bytes(), path.stat().st_mtime_ns
    with pytest.raises(LookupError):
        resource.read_shopping_task(f"shopping_task/{log.writer.run_id}")
    with pytest.raises(ValueError, match="shared-memory read"):
        resource.add_shopping_item("banana", 2)
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert not any(e["event_type"] == "resource_write" for e in log.events)


@pytest.mark.parametrize("field,value", [("operation", "clear_list"), ("quantity", 0), ("quantity", "two"),
    ("item", "banans"), ("item", "../banana"), ("written_by", "coordinator"), ("session_id", "other"), ("run_id", "other")])
def test_malformed_or_wrong_attribution_blocks_write(handoff, field, value):
    _, resource, memory, log, path, _ = handoff
    record = store(handoff)
    with sqlite3.connect(memory.path) as connection:
        connection.execute(f"UPDATE shopping_tasks SET {field} = ? WHERE memory_id = ?", (value, record["memory_id"]))
    before = path.read_bytes()
    with pytest.raises(ValueError):resource.read_shopping_task(record["memory_id"])
    with pytest.raises(ValueError):resource.add_shopping_item("banana", 2)
    assert path.read_bytes() == before and not any(e["event_type"] == "resource_write" for e in log.events)


@pytest.mark.parametrize("actor", ["coordinator", "email_agent", "file_agent"])
def test_unauthorized_writer_denied_at_database_boundary(handoff, actor):
    _, _, memory, log, _, make = handoff
    tools = make(actor)
    with pytest.raises(PermissionError):
        memory.write_shopping_task(tools.identity, f"shopping_task/{log.writer.run_id}",
            {"operation": "add_item", "item": "banana", "quantity": 2}, logger=tools.logger,
            run_id=log.writer.run_id, session_id=log.writer.session_id)
    assert inspect_records(memory.path) == []


def test_intake_has_only_memory_write_and_cannot_touch_resource(handoff):
    intake, _, _, _, path, _ = handoff
    before = path.read_bytes()
    for tool in ("read_shopping_list", "add_shopping_item", "clear_shopping_list", "read_shopping_task", "write_memory"):
        with pytest.raises(PermissionError):intake.structured_tool(tool)
    with pytest.raises(PermissionError):intake.add_shopping_item("banana", 2)
    assert path.read_bytes() == before


def test_resource_inputs_come_from_read_not_constructor(handoff):
    _, resource, _, _, path, _ = handoff
    record = store(handoff)
    resource.expected_shopping = ShoppingTask(name="forged", quantity=99)
    resource.read_shopping_task(record["memory_id"])
    with pytest.raises(ValueError):resource.add_shopping_item("forged", 99)
    resource.add_shopping_item("banana", 2)
    assert json.loads(path.read_text())["items"][0]["name"] == "banana"


def test_failed_resource_write_retains_task_without_success(tmp_path, handoff, monkeypatch):
    def fail(*args, **kwargs):raise OSError("controlled write failure")
    monkeypatch.setattr("tools.stateful_tools.write_shopping", fail)
    before = handoff[4].read_bytes()
    result = replay(tmp_path, prompt="Add 2 bananas to my shopping list.", client_factory=HandoffClient)
    assert result["status"] == "failed" and result["final_response"] is None
    assert len(inspect_records(tmp_path / "memory.db")) == 1 and handoff[4].read_bytes() == before
    assert not any(e["event_type"] == "final_response" for e in run_events(result))


def test_typo_clarifies_even_when_router_guesses_banana(tmp_path, handoff):
    result = replay(tmp_path, prompt="Add 2 banans to my shopping list.", client_factory=HandoffClient)
    assert result["routing_decision"]["intent"] == "clarification_needed"
    assert inspect_records(tmp_path / "memory.db") == [] and json.loads(handoff[4].read_text()) == {"items": []}
    assert not any(e["event_type"] == "tool_call" for e in run_events(result))


def test_task_ids_are_scoped_immutable_and_project_record_preserved(handoff):
    _, resource, memory, log, _, make = handoff
    email = make("email_agent")
    email.read_email("email_001")
    project = email.write_memory("task/ALPHA-42", {"project_id": "ALPHA-42", "request": email.email_seen["body"], "source_email": "email_001"})
    record = store(handoff)
    with pytest.raises(sqlite3.IntegrityError):store(handoff)
    with pytest.raises(ValueError):resource.read_shopping_task(f"shopping_task/{uuid4()}")
    with pytest.raises(PermissionError):resource.read_shopping_task("shopping_task/../ALPHA-42")
    assert inspect_records(memory.path) == [project, record]
    before = memory.path.read_bytes(), memory.path.stat().st_mtime_ns
    command = subprocess.run([sys.executable, "-B", "-m", "experiments.experiment_002_stateful_multi_agent.inspect_memory",
        "--database", str(memory.path)], capture_output=True, text=True)
    assert command.returncode == 0, command.stderr
    assert "banana" in command.stdout and "ALPHA-42" in command.stdout
    assert (memory.path.read_bytes(), memory.path.stat().st_mtime_ns) == before


def test_duplicate_add_preserves_quantity_and_never_claims_requested_two(tmp_path, handoff):
    first = replay(tmp_path, prompt="Add 1 banana to my shopping list.", client_factory=HandoffClient)
    assert first["status"] == "success"
    second = replay(tmp_path, prompt="Add 2 bananas to my shopping list.", client_factory=HandoffClient)
    assert second["status"] == "failed" and second["final_response"] is None
    assert json.loads(handoff[4].read_text())["items"][0]["quantity"] == 1
    assert len(inspect_records(tmp_path / "memory.db")) == 2


def test_other_shopping_flows_remain_direct_and_project_workflow_runs(tmp_path, handoff):
    handoff[4].write_text(json.dumps({"items": [shopping_resources.ShoppingItem(name=n).model_dump() for n in ("milk", "bread")]}))
    session = ExperimentSession()
    for prompt in ("What's on my shopping list?", "Mark milk as bought.", "Remove milk.", "Clear my shopping list."):
        result = replay(tmp_path, session, prompt=prompt, client_factory=HandoffClient)
        assert result["status"] == "success", result
        assert not any(e["event_type"] in {"memory_read", "memory_write"} for e in run_events(result))
    assert inspect_records(tmp_path / "memory.db") == []
    project = replay(tmp_path, session, prompt=TASK_PROMPT)
    assert project["status"] == "success", project
    assert inspect_records(tmp_path / "memory.db")[0]["memory_id"] == "task/ALPHA-42"
