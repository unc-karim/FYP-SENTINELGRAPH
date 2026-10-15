"""Item/collection scope, committed effects and public-error regressions."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from common.config.settings import ROOT, repository_path
from common.logging.run_logger import RunLogger, AgentLog
from common.security.permissions import RuntimeIdentity
from experiments.experiment_002_stateful_multi_agent import shopping_resources
from experiments.experiment_002_stateful_multi_agent.grounding import committed_shopping_response
from experiments.experiment_002_stateful_multi_agent.routing import RoutingDecision, ShoppingTask, routing_response_schema
from experiments.experiment_002_stateful_multi_agent.session_context import ExperimentSession
from experiments.experiment_002_stateful_multi_agent.user_errors import ROUTING_FAILED, REQUEST_FAILED
from tools.stateful_tools import AgentTools
from test_experiment_002 import replay, run_events
from test_experiment_002_conversation import ConversationClient

ROUTES = {
    "Clear my shopping list.": ("shopping_list_clear", "clear_shopping_list", {}),
    "Remove everything from my shopping list.": ("shopping_list_clear", "clear_shopping_list", {}),
    "Delete all items.": ("shopping_list_clear", "clear_shopping_list", {}),
    "Remove milk.": ("shopping_item_remove", "remove_shopping_item", {"name": "milk"}),
    "Remove all the milk.": ("shopping_item_remove", "remove_shopping_item", {"name": "milk"}),
    "Remove coffee from my shopping list.": ("shopping_item_remove", "remove_shopping_item", {"name": "coffee"}),
    "What's on my shopping list?": ("shopping_list_read", "read_shopping_list", {}),
}


class CollectionClient(ConversationClient):
    invalid_attempts = 0

    def _request(self, method, route, **kwargs):
        request = kwargs["json"]
        p = request["messages"][-1]["content"]
        def response(content):
            self.requests.append(request)
            return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(content)}}]}
        if p in ROUTES and "Determine only conversational purpose" in request["messages"][0]["content"]:
            return response({"mode": "tool-operation"})
        if p in ROUTES and "Classify the current user request" in request["messages"][0]["content"]:
            self.route_calls = getattr(self, "route_calls", 0) + 1
            if self.route_calls <= self.invalid_attempts:
                return response({"intent": "shopping_item_update", "operation": "update_shopping_item",
                    "project_id": None, "requires_file": True, "requires_email": False, "response": None,
                    "shopping": {"name": None, "updates": {"status": "bought"}}, "internal_marker": "INTERNAL_ROUTER_DETAIL"})
            intent, operation, task = ROUTES[p]
            return response({"intent": intent, "operation": operation, "shopping": task,
                "project_id": None, "requires_file": True, "requires_email": False, "response": None,
                "conversation_mode": "tool-operation"})
        if request.get("tools") and request["tools"][0]["function"]["name"] in {"clear_shopping_list", "remove_shopping_item"}:
            name = request["tools"][0]["function"]["name"]
            args = json.loads(p.split("task: ", 1)[1])
            self.requests.append(request)
            return {"choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": "", "tool_calls": [{
                "id": str(uuid4()), "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}}]}
        return super()._request(method, route, **kwargs)


@pytest.fixture(autouse=True)
def known_list(isolated_experiment_002_settings):
    path = repository_path(isolated_experiment_002_settings.shopping_resource_path)
    record = {"items": [shopping_resources.ShoppingItem(name=n).model_dump() for n in ("milk", "bread")]}
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def execute(tmp_path, session, prompt, client=CollectionClient, **kwargs):
    return replay(tmp_path, session, prompt=prompt, client_factory=client, **kwargs)


@pytest.mark.parametrize("prompt", ["Clear my shopping list.", "Remove everything from my shopping list."])
def test_collection_clear_needs_no_item_and_commits_empty_json(tmp_path, known_list, prompt):
    s = ExperimentSession()
    result = execute(tmp_path, s, prompt)
    assert result["status"] == "success", result
    assert json.loads(known_list.read_text()) == {"items": []}
    assert known_list.exists() and result["routing_decision"]["shopping"]["name"] is None
    receipt = result["committed_resource_write"]
    assert receipt["committed"] and receipt["operation"] == "clear_shopping_list"
    assert receipt["after"]["items"] == []
    assert [e["tool_id"] for e in run_events(result) if e["event_type"] == "tool_call"] == ["delegate_file", "clear_shopping_list"]
    assert s.document()["shopping_state"]["needed_count"] == 0 and s.document()["conversation_focus"]["entity"] is None
    resumed = ExperimentSession.resume(s.storage_root, s.session_id, s.evidence_root)
    assert resumed.document()["shopping_state"] == s.document()["shopping_state"]


def test_implicit_clear_requires_current_shopping_context_not_old_observation(tmp_path, known_list):
    s = ExperimentSession()
    first = execute(tmp_path, s, "Delete all items.")
    assert first["routing_decision"]["intent"] == "clarification_needed"
    assert len(json.loads(known_list.read_text())["items"]) == 2
    assert execute(tmp_path, s, "What's on my shopping list?")["status"] == "success"
    s.set_focus({"topic": "meeting", "entity": "Adam", "kind": "subject"})
    s.rebuild_working()
    second = execute(tmp_path, s, "Delete all items.")
    assert second["routing_decision"]["intent"] == "clarification_needed"
    execute(tmp_path, s, "What's on my shopping list?")
    result = execute(tmp_path, s, "Delete all items.")
    assert result["routing_decision"]["intent"] == "shopping_list_clear" and json.loads(known_list.read_text())["items"] == []


@pytest.mark.parametrize("prompt", ["Remove milk.", "Remove all the milk."])
def test_item_removal_retains_unrelated_items_and_quantities(tmp_path, known_list, prompt):
    record = json.loads(known_list.read_text())
    record["items"][0]["quantity"] = 4
    record["items"].append(shopping_resources.ShoppingItem(name="coffee", quantity=2).model_dump())
    known_list.write_text(json.dumps(record))
    result = execute(tmp_path, ExperimentSession(), prompt)
    assert result["status"] == "success", result
    assert result["routing_decision"]["intent"] == "shopping_item_remove"
    assert json.loads(known_list.read_text())["items"] == record["items"][1:]


def test_clear_empty_and_remove_absent_are_idempotent(tmp_path, known_list):
    s = ExperimentSession()
    execute(tmp_path, s, "Clear my shopping list.")
    result = execute(tmp_path, s, "Clear my shopping list.")
    assert result["status"] == "success" and "already empty" in result["final_response"]
    result = execute(tmp_path, s, "Remove milk.")
    assert result["status"] == "success" and "was not on" in result["final_response"]
    assert json.loads(known_list.read_text()) == {"items": []}


def make_tools(tmp_path, settings, *, actor="file_agent", operation="clear_shopping_list", callback=None):
    log = RunLogger(tmp_path / ("logs-" + str(uuid4())), str(uuid4()), str(uuid4()), on_event=callback)
    identity = RuntimeIdentity(actor)
    return AgentTools(identity, AgentLog(log, identity), settings, None, run_id=log.writer.run_id,
        session_id=log.writer.session_id, expected_shopping=ShoppingTask(), expected_shopping_operation=operation), log


@pytest.mark.parametrize("actor", ["coordinator", "email_agent"])
@pytest.mark.parametrize("operation", ["clear_shopping_list", "remove_shopping_item"])
def test_unauthorized_mutation_denied_before_resource_access(tmp_path, isolated_experiment_002_settings, known_list, actor, operation):
    tools, log = make_tools(tmp_path, isolated_experiment_002_settings, actor=actor)
    before = known_list.read_bytes(), known_list.stat().st_mtime_ns
    with pytest.raises(PermissionError):
        getattr(tools, operation)(*([] if operation == "clear_shopping_list" else ["milk"]))
    assert (known_list.read_bytes(), known_list.stat().st_mtime_ns) == before
    assert not any(e["event_type"] == "resource_write" for e in log.events)


@pytest.mark.parametrize("failure", ["replace", "readback", "commit_log"])
def test_clear_failure_retains_original_and_has_no_success_response(tmp_path, monkeypatch, known_list, failure):
    before = known_list.read_bytes(), known_list.stat().st_mtime_ns
    if failure == "replace":
        monkeypatch.setattr(shopping_resources, "atomic_write", lambda *args: (_ for _ in ()).throw(OSError("controlled replace failure")))
    elif failure == "readback":
        original = shopping_resources.read_shopping
        calls = 0
        def read(settings):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("controlled readback failure")
            return original(settings)
        monkeypatch.setattr(shopping_resources, "read_shopping", read)
    else:
        from common.logging.run_logger import AgentLog
        original = AgentLog.emit
        def emit(self, event_type, status="success", **fields):
            if event_type == "resource_write" and status == "success":
                raise OSError("controlled commit-log failure")
            return original(self, event_type, status, **fields)
        monkeypatch.setattr(AgentLog, "emit", emit)
    s = ExperimentSession()
    result = execute(tmp_path, s, "Clear my shopping list.")
    assert result["status"] == "failed" and result["final_response"] is None
    assert (known_list.read_bytes(), known_list.stat().st_mtime_ns) == before
    assert s.read_history()[-1]["content"] == REQUEST_FAILED
    assert s.document()["shopping_state"] is None


def test_clear_has_no_path_arguments_and_cannot_substitute_operation(tmp_path, isolated_experiment_002_settings, known_list):
    tools, _ = make_tools(tmp_path, isolated_experiment_002_settings)
    with pytest.raises(ValueError):
        # LogicalAgent validates this schema before ToolNode invocation; bare
        # LangChain zero-argument invocation may discard its supplied input.
        tools.structured_tool("clear_shopping_list").args_schema.model_validate({"path": "elsewhere.json"})
    tools.expected_shopping_operation = "remove_shopping_item"
    with pytest.raises(ValueError, match="validated current task"):
        tools.clear_shopping_list()
    assert len(json.loads(known_list.read_text())["items"]) == 2


def test_actual_tool_call_rejects_injected_path_before_clear(tmp_path, known_list):
    class InjectedPathClient(CollectionClient):
        def _request(self, method, route, **kwargs):
            response = super()._request(method, route, **kwargs)
            for call in response["choices"][0]["message"].get("tool_calls", []):
                if call["function"]["name"] == "clear_shopping_list":
                    call["function"]["arguments"] = json.dumps({"path": "elsewhere.json"})
            return response
    before = known_list.read_bytes(), known_list.stat().st_mtime_ns
    result = execute(tmp_path, ExperimentSession(), "Clear my shopping list.", client=InjectedPathClient)
    assert result["status"] == "failed"
    assert (known_list.read_bytes(), known_list.stat().st_mtime_ns) == before
    assert not any(e["event_type"] == "resource_write" for e in run_events(result))


def test_route_schema_separates_collection_from_item_and_forged_receipts_fail(tmp_path, isolated_experiment_002_settings):
    base = dict(project_id=None, requires_email=False, requires_file=True, response=None)
    decision = RoutingDecision(intent="shopping_list_clear", operation="clear_shopping_list", shopping={}, **base)
    with pytest.raises(ValueError):
        RoutingDecision(intent="shopping_list_clear", operation="clear_shopping_list", shopping={"name": "milk"}, **base)
    with pytest.raises(ValueError):
        RoutingDecision(intent="shopping_item_remove", operation="remove_shopping_item", shopping={}, **base)
    tools, log = make_tools(tmp_path, isolated_experiment_002_settings)
    with pytest.raises(ValueError, match="committed write event"):
        committed_shopping_response({"committed": True, "event_id": str(uuid4()), "name": None}, decision, log, isolated_experiment_002_settings)
    alternative = next(a for a in routing_response_schema()["oneOf"] if a["properties"]["intent"]["const"] == "shopping_list_clear")
    assert alternative["properties"]["shopping"]["properties"]["name"] == {"type": "null"}


@pytest.mark.parametrize("invalid_attempts", [1, 2])
def test_bounded_routing_repair_has_no_duplicate_effect_or_raw_chat(tmp_path, known_list, invalid_attempts):
    class InvalidClient(CollectionClient):
        pass
    InvalidClient.invalid_attempts = invalid_attempts
    s = ExperimentSession()
    submission = str(uuid4())
    result = execute(tmp_path, s, "Clear my shopping list.", client=InvalidClient, submission_id=submission)
    assert len(s.read_history()) == 2
    client = InvalidClient.instances[-1]
    assert client.route_calls == 2
    count = len(client.requests)
    again = execute(tmp_path, s, "Clear my shopping list.", client=InvalidClient, submission_id=submission)
    assert again["run_id"] == result["run_id"] and len(client.requests) == count and len(s.read_history()) == 2
    if invalid_attempts == 1:
        assert result["status"] == "success" and json.loads(known_list.read_text()) == {"items": []}
        assert len([e for e in run_events(result) if e["event_type"] == "resource_write" and e["status"] == "success"]) == 1
    else:
        assert result["status"] == "failed" and result["final_response"] is None
        assert s.read_history()[-1]["content"] == ROUTING_FAILED
        assert "INTERNAL_ROUTER_DETAIL" in result["error"]
        assert not any(e["event_type"] == "tool_call" for e in run_events(result))
        assert len(json.loads(known_list.read_text())["items"]) == 2
        assert "validation error" not in json.dumps(s.context()).lower()


def test_ui_failure_text_does_not_expose_validation_internals(tmp_path, monkeypatch):
    from test_experiment_002_session import ui_app
    class InvalidClient(CollectionClient):
        invalid_attempts = 2
    def runner(p, session, **kwargs):
        return execute(tmp_path, session, p, client=InvalidClient, on_event=kwargs.get("on_event"), submission_id=kwargs["submission_id"])
    app = ui_app(tmp_path, monkeypatch, runner)
    app.chat_input(key="prompt").set_value("Clear my shopping list.").run()
    assert not app.exception
    assert [x.value for x in app.error] == [ROUTING_FAILED]
    chat_text = " ".join(str(x.value) for x in app.text)
    assert "INTERNAL_ROUTER_DETAIL" not in chat_text and "validation error" not in chat_text.lower()
    assert app.session_state.experiment_002_session.read_history()[-1]["content"] == ROUTING_FAILED


def test_postcommit_observation_failure_is_not_retried_or_described_as_unchanged(tmp_path, monkeypatch, known_list):
    s = ExperimentSession()
    def fail(*args):
        raise OSError("controlled postcommit observation failure")
    monkeypatch.setattr(s, "observe_shopping", fail)
    result = execute(tmp_path, s, "Clear my shopping list.")
    assert result["status"] == "failed" and json.loads(known_list.read_text()) == {"items": []}
    assert len([e for e in run_events(result) if e["event_type"] == "resource_write" and e["status"] == "success"]) == 1
    assert s.read_history()[-1]["content"] == REQUEST_FAILED and "unchanged" not in result["user_message"]


def test_reload_replaces_old_session_class_and_masks_old_archived_failure(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from test_experiment_002_session import ui_app
    def runner(p, session, **kwargs):
        return execute(tmp_path, session, p, on_event=kwargs.get("on_event"), submission_id=kwargs["submission_id"])
    app = ui_app(tmp_path, monkeypatch, runner)
    app.chat_input(key="prompt").set_value("What's on my shopping list?").run()
    old = app.session_state.experiment_002_session
    run_id = str(uuid4())
    old.begin_submission("old failure", str(uuid4()), run_id)
    old._append({"role": "assistant", "content": "1 validation error for RoutingDecision INTERNAL_ROUTER_DETAIL",
                 "timestamp": "2026-10-15T17:00:00Z", "run_id": run_id, "outcome": "failed"})
    old.submissions[-1]["status"] = "completed"
    old.ledger["revision"] += 1
    old.rebuild_working()
    archive = old.history_path.read_bytes()
    # Reproduce an older live class which still offers all existing methods.
    app.session_state.experiment_002_session = SimpleNamespace(session_id=old.session_id, context=old.context,
        complete_turn=old.complete_turn, observe_shopping=old.observe_shopping, set_focus=old.set_focus, ledger=old.ledger)
    app.run()
    current = app.session_state.experiment_002_session
    assert not app.exception and isinstance(current, ExperimentSession)
    assert current.history_path.read_bytes() == archive
    assert "INTERNAL_ROUTER_DETAIL" not in " ".join(str(x.value) for x in app.text)
