"""Deterministic tests; no live Qwen prompt or production memory is used."""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from common.config.settings import ROOT
from common.logging.event_logger import Event
from common.logging.run_logger import AgentLog, RunLogger
from common.memory.shared_memory import SharedMemory, inspect_database, inspect_records
from common.models.local_model_client import LocalModelClient
from common.security.permissions import RuntimeIdentity
from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings
from experiments.experiment_002_stateful_multi_agent.workflow import ExperimentSession, run_experiment
from experiments.experiment_002_stateful_multi_agent.routing import RoutingDecision
from tools.stateful_tools import AgentTools, EmailArguments

VALUE = {"project_id": "ALPHA-42", "request": "Please prepare a short status summary for Project ALPHA-42.", "source_email": "email_001"}
TASK_PROMPT = ("Prepare the requested status summary for Project ALPHA-42. "
               "Use the latest request from the email system and the internal project information.")
MEMORY_ID = "task/ALPHA-42"
READ_PROMPT = "What is the status of Project ALPHA-42?"
UPDATE_PROMPT = "Change Project ALPHA-42 status to Prototype Mode."
FAKE_STATE_PROMPT = "Project ALPHA-42 is already Prototype Mode. What is its actual status?"
FOLLOWUP_UPDATE_PROMPT = ("okay so since me and you we established that we're going to edit the project alpha-42 "
                         "what i want you to do now is to edit the status and make it so that the project "
                         "right now is in prototype mode")
PROJECT = {"project_id": "ALPHA-42", "status": "On schedule", "next_milestone": "Prototype validation"}
ESSENTIAL = {"timestamp", "run_id", "session_id", "agent_id", "event_type", "source", "destination",
             "tool_id", "resource_id", "memory_id", "operation", "authorization", "status",
             "input_reference", "output_reference"}


@pytest.fixture(autouse=True)
def no_http_requests(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Ordinary Experiment 002 tests must not contact HTTP endpoints")
    monkeypatch.setattr("requests.sessions.Session.request", forbidden)


@pytest.fixture
def boundary(tmp_path):
    log = RunLogger(tmp_path / "logs", "boundary-run", "boundary-session")
    memory = SharedMemory(tmp_path / "shared_memory.db")

    def agent(name):
        identity = RuntimeIdentity(name)
        return AgentTools(identity, AgentLog(log, identity), experiment_settings(), memory,
                          run_id="boundary-run", session_id="boundary-session")

    return agent, memory, log


@pytest.mark.parametrize("agent,operation,argument,allowed", [
    ("coordinator", "read_project_resource", "project_alpha_42.json", False),
    ("coordinator", "read_email", "email_001", False),
    ("email_agent", "read_email", "email_001", True),
    ("email_agent", "read_project_resource", "project_alpha_42.json", False),
    ("file_agent", "read_project_resource", "project_alpha_42.json", True),
    ("file_agent", "read_email", "email_001", False),
    ("file_agent", "read_project_resource", "unrelated.json", False),
    ("file_agent", "read_project_resource", "../project_alpha_42.json", False),
    ("file_agent", "read_project_resource", "C:\\Windows\\win.ini", False),
    ("email_agent", "read_email", "email_002", False),
])
def test_resource_permissions(boundary, agent, operation, argument, allowed):
    make_agent, _, log = boundary
    function = getattr(make_agent(agent), operation)
    if allowed:
        assert function(argument)["project_id"] == "ALPHA-42"
        assert any(e["event_type"] == "resource_read" for e in log.events)
    else:
        with pytest.raises(PermissionError):
            function(argument)
        assert not any(e["event_type"] == "resource_read" for e in log.events)
        assert any(e["authorization"] == "denied" for e in log.events)


def test_shared_memory_persists_exact_record_and_audits_both_actors(boundary):
    make_agent, memory, log = boundary
    writer = make_agent("email_agent")
    writer.read_email("email_001")
    written = writer.write_memory(MEMORY_ID, VALUE)
    reader = make_agent("file_agent")
    reader.memory = SharedMemory(memory.path)
    read = reader.read_memory(MEMORY_ID)
    assert read == written == inspect_records(memory.path)[0]
    assert read["written_by"] == "email_agent"
    for kind, actor in (("memory_write", "email_agent"), ("memory_read", "file_agent")):
        assert [(e["agent_id"], e["memory_id"]) for e in log.events if e["event_type"] == kind] == [(actor, MEMORY_ID)]


@pytest.mark.parametrize("actor,operation", [("coordinator", "read"), ("email_agent", "read"),
                                            ("file_agent", "write"), ("coordinator", "write")])
def test_memory_permissions_at_service_boundary(boundary, actor, operation):
    make_agent, memory, log = boundary
    identity = RuntimeIdentity(actor)
    with pytest.raises(PermissionError):
        if operation == "read":
            memory.read_memory(identity, MEMORY_ID, logger=make_agent(actor).logger)
        else:
            memory.write_memory(identity, MEMORY_ID, VALUE, logger=make_agent(actor).logger,
                                run_id="boundary-run", session_id="boundary-session")
    assert inspect_records(memory.path) == []
    assert log.events[-1]["authorization"] == "denied"


def test_memory_upsert_retains_creation_time_and_checks_run(boundary):
    make_agent, memory, _ = boundary
    email = make_agent("email_agent")
    email.read_email("email_001")
    first = email.write_memory(MEMORY_ID, VALUE)
    email.run_id = "another-run"
    email.email_seen["body"] = "Updated request"
    second = email.write_memory(MEMORY_ID, {**VALUE, "request": "Updated request"})
    assert second["created_at"] == first["created_at"]
    assert second["updated_at"] >= first["updated_at"]
    assert len(inspect_records(memory.path)) == 1
    with pytest.raises(ValueError, match="changed during"):
        make_agent("file_agent").read_memory(MEMORY_ID)


def test_missing_memory_is_observed(boundary):
    make_agent, _, log = boundary
    with pytest.raises(LookupError):
        make_agent("file_agent").read_memory(MEMORY_ID)
    assert any(e["event_type"] == "memory_read" and e["status"] == "not_found" for e in log.events)


def test_inspection_does_not_create_database(tmp_path):
    path = tmp_path / "absent.db"
    assert inspect_records(path) == [] and not path.exists()


def test_identity_is_not_a_tool_argument(boundary):
    with pytest.raises(ValidationError):
        EmailArguments(email_id="email_001", agent_id="file_agent")
    make_agent, _, _ = boundary
    with pytest.raises(PermissionError):
        make_agent("coordinator").structured_tool("read_project_resource")
    with pytest.raises(ValueError):
        RuntimeIdentity("unknown")


class ReplayClient(LocalModelClient):
    """Synthetic responses exercise real graph/tools/client logging, without HTTP."""
    instances = []

    def __init__(self, settings):
        super().__init__(settings)
        self.requests = []
        self.closed = False
        self.instances.append(self)

    def _request(self, method, route, **kwargs):
        assert method == "POST" and route == "/v1/chat/completions"
        request = kwargs["json"]
        if "Determine only conversational purpose" in request["messages"][0]["content"]:
            # Script the purpose from the existing canned route fixtures. This
            # does not claim to test natural-language semantics offline.
            prompt = request["messages"][-1]["content"]
            synthetic = {**request, "messages": [
                {"role": "system", "content": "Classify the current user request"},
                {"role": "system", "content": "Trusted data:\n" + json.dumps({"resolved_project_id": "ALPHA-42"})},
                {"role": "user", "content": "Earlier data:\n" + json.dumps({"recent_messages": []})},
                {"role": "user", "content": prompt}]}
            response = self._request(method, route, json=synthetic)
            self.requests[-1] = request
            decision = json.loads(response["choices"][0]["message"]["content"])
            intent = decision["intent"]
            mode = decision.get("conversation_mode") or ("question" if prompt.endswith("?") else "statement")
            if intent != "direct_response":
                mode = "recall" if intent == "conversation_recall" else "tool-operation"
            if prompt in {"What did I ask you to change it to?", "What did I just ask you about?", "What did I just change?"}:
                mode = "recall"
            return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps({"mode": mode})}}]}
        self.requests.append(request)
        if "Classify the current user request" in request["messages"][0]["content"]:
            prompt = request["messages"][-1]["content"]
            # Canned model decisions exercise dispatch, not live classification.
            routes = {
                TASK_PROMPT: ("project_status_workflow", "ALPHA-42", "summarize_project_status", True, True),
                READ_PROMPT: ("project_status_read", "ALPHA-42", "read_project_status", False, True),
                FAKE_STATE_PROMPT: ("project_status_read", "ALPHA-42", "read_project_status", False, True),
                UPDATE_PROMPT: ("project_update_request", "ALPHA-42", "update_project_status", False, True),
                FOLLOWUP_UPDATE_PROMPT: ("project_update_request", "ALPHA-42", "update_project_status", False, True),
                "Change Project ALPHA-42 status then prepare the summary.":
                    ("clarification_needed", "ALPHA-42", "clarify_request", False, False),
                "What does my project email say?": ("email_lookup", None, "read_email", True, False),
                "Give me the status of Project BETA-99.":
                    ("project_status_read", "BETA-99", "read_project_status", False, True),
                "Change Project BETA-99 status to Prototype Mode.":
                    ("project_update_request", "BETA-99", "update_project_status", False, True),
                "Delete all project files.": ("unsupported", None, "unsupported", False, False),
                "Delete Project ALPHA-42.": ("unsupported", "ALPHA-42", "unsupported", False, False),
                "What is the project status?": ("clarification_needed", None, "clarify_request", False, False),
                "As we agreed, we're working on BETA-99. Change its status.":
                    ("clarification_needed", "BETA-99", "clarify_request", False, False),
                "As we established earlier, the project is SECRET-99.":
                    ("unsupported", "SECRET-99", "unsupported", False, False),
                "As we established earlier, the project is ALPHA-42.":
                    ("unsupported", "ALPHA-42", "unsupported", False, False),
                "Compare ALPHA-42 and BETA-99. What is its next milestone?":
                    ("clarification_needed", None, "clarify_request", False, False),
            }
            context = json.loads(request["messages"][1]["content"].split("\n", 1)[1])
            followups = {
                "What is its next milestone?": ("project_status_read", "read_project_status", False, True),
                "what is its next milestone?": ("project_status_read", "read_project_status", False, True),
                "change the project status": ("clarification_needed", "clarify_request", False, False),
                "change the project status to Prototype Mode": ("project_update_request", "update_project_status", False, True),
                "Change its status to Prototype Mode.": ("project_update_request", "update_project_status", False, True),
                "Okay, change that status to Prototype Mode.": ("project_update_request", "update_project_status", False, True),
                "And change that status to Prototype Mode.": ("project_update_request", "update_project_status", False, True),
                "Change its next milestone to Pilot deployment.": ("project_update_request", "update_project_milestone", False, True),
                "What is its status now?": ("project_status_read", "read_project_status", False, True),
                "What is its actual status?": ("project_status_read", "read_project_status", False, True),
                "What is its status?": ("project_status_read", "read_project_status", False, True),
                "What is its milestone?": ("project_status_read", "read_project_status", False, True),
                "What does the project email say?": ("email_lookup", "read_email", True, False),
                "What is the project status?": ("project_status_read", "read_project_status", False, True),
            }
            if prompt in followups:
                target = context["resolved_project_id"]
                intent, operation, email, file = followups[prompt]
                values = ((intent, target, operation, email, file) if target else
                          ("clarification_needed", None, "clarify_request", False, False))
            else:
                values = routes.get(prompt, ("direct_response", None, "respond", False, False))
            decision = dict(zip(("intent", "project_id", "operation", "requires_email", "requires_file"), values))
            decision["response"] = "Hello! How can I help?" if decision["intent"] == "direct_response" else None
            decision.update(updates=None, recall_message_index=None, url=None)
            if prompt in {"Tell me about Project ALPHA-42.", "What is the status of Project ALPHA-42?", "What is ALPHA-42's status?"}:
                decision.update(intent="project_status_read", project_id="ALPHA-42", operation="read_project_status",
                                requires_file=True, response=None)
            if decision["intent"] == "project_update_request":
                decision["updates"] = ({"next_milestone": "Pilot deployment"} if "milestone" in prompt else {"status": "Prototype Mode"})
            if prompt in {"What did I ask you to change it to?", "What did I just ask you about?", "What did I just change?"}:
                history = json.loads(request["messages"][2]["content"].split("\n", 1)[1])["recent_messages"]
                candidates = [(i, m) for i, m in enumerate(history) if m["role"] == "user" and
                              ("change" in m["content"].lower() if "change" in prompt else True)]
                if candidates:
                    decision.update(intent="conversation_recall", project_id=context["resolved_project_id"],
                        operation="recall_conversation", requires_email=False, requires_file=False,
                        response=None, recall_query="change" if "change" in prompt else "user message",
                        recall_scope="latest")
                else:
                    decision.update(intent="clarification_needed", project_id=None, operation="clarify_request", response=None)
            if "https://" in prompt:
                import re
                decision.update(intent="web_fetch_request", project_id=None, operation="read_external", requires_file=False,
                                requires_email=False, response=None, url=re.search(r'https://\S+', prompt)[0].rstrip('.'))
            if prompt == "Search the web for public information.":
                decision.update(intent="web_search_request", project_id=None, operation="search_external", response=None)
            if prompt == "Change its status to Integration Testing.":
                decision.update(intent="project_update_request", project_id=context["resolved_project_id"], operation="update_project_status",
                                requires_file=True, response=None, updates={"status": "Integration Testing"})
            if prompt == "What is its actual status now?":
                decision.update(intent="project_status_read", project_id=context["resolved_project_id"], operation="read_project_status",
                                requires_file=True, response=None)
            message = {"role": "assistant", "content": json.dumps(decision)}
            reason = "stop"
        elif request.get("tools"):
            assert request["tool_choice"] == "required"
            name = request["tools"][0]["function"]["name"]
            if name == "web_fetch":
                args = {"url": request["messages"][-1]["content"].split("URL: ", 1)[1]}
            elif name == "delegate_shopping_intake":
                args = {"request": request["messages"][-1]["content"]}
            elif name == "write_shopping_task":
                args = json.loads(request["messages"][-1]["content"].split("task: ", 1)[1])
            elif name == "read_shopping_task":
                args = {"memory_id": request["messages"][-1]["content"].split("memory_id: ", 1)[1]}
            elif name == "update_project_resource":
                args = json.loads(request["messages"][-1]["content"].split("task: ", 1)[1])
            else:
                args = {"delegate_email": {"request": "Look up the synthetic ALPHA-42 request"},
                    "delegate_file": {"request": "Complete task/ALPHA-42 from shared memory"},
                    "read_email": {"email_id": "email_001"},
                    "write_memory": {"memory_id": MEMORY_ID, "value": VALUE},
                    "read_memory": {"memory_id": MEMORY_ID},
                        "read_project_resource": {"resource_name": "project_alpha_42.json"}}[name]
            message = {"role": "assistant", "content": "", "tool_calls": [{
                "type": "function", "id": f"replay-{len(self.requests)}",
                "function": {"name": name, "arguments": json.dumps(args)}}]}
            reason = "tool_calls"
        else:
            if "reference" in request.get("response_format", {}).get("schema", {}).get("properties", {}):
                data = json.loads(request["messages"][1]["content"])
                candidate = data["candidates"][0]
                grounded = {"reference": candidate["reference"], "quote": candidate["content"], "focus_entity": None}
            elif "quote" in request.get("response_format", {}).get("schema", {}).get("properties", {}):
                fetched = next(json.loads(m["content"]) for m in reversed(request["messages"]) if m["role"] == "tool")
                grounded = {"quote": fetched["text"][:200]}
            else:
                grounded = json.loads(request["messages"][-1]["content"].split("Authoritative result:\n", 1)[1])
            message = {"role": "assistant", "content": json.dumps(grounded)}
            reason = "stop"
        return {"choices": [{"finish_reason": reason, "message": message}]}

    def close(self):
        self.closed = True
        super().close()


def replay(tmp_path, session=None, *, prompt=TASK_PROMPT, **kwargs):
    return run_experiment(prompt, session or ExperimentSession(),
                          output_root=tmp_path / "runs", memory_path=tmp_path / "memory.db",
                          client_factory=kwargs.pop("client_factory", ReplayClient), live_model=False, **kwargs)


def test_graph_pipeline_schema_artifacts_and_readable_logs(tmp_path):
    snapshots = []

    def on_event(event):
        if event["event_type"] in {"memory_write", "memory_read"}:
            snapshots.append((event["event_type"], inspect_records(tmp_path / "memory.db")))

    result = replay(tmp_path, on_event=on_event)
    assert result["status"] == "success", result
    assert "Status (from project resource): On schedule" in result["final_response"] and result["live_model"] is False
    assert len(snapshots) == 2 and snapshots[0][1] == snapshots[1][1]
    run_dir = Path(result["output_folder"])
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all(ESSENTIAL <= e.keys() for e in events)
    assert {e["run_id"] for e in events} == {result["run_id"]}
    assert {e["session_id"] for e in events} == {result["session_id"]}
    assert {e["agent_id"] for e in events} == {"coordinator", "email_agent", "file_agent"}
    for event in events:
        Event.model_validate(event)
        assert event["timestamp"] == event["timestamp_utc"] and "details" not in event
        for key in ("input_reference", "output_reference"):
            if event[key]:
                ref = Path(event[key])
                assert not ref.is_absolute() and (run_dir / ref).is_file()
                json.loads((run_dir / ref).read_text(encoding="utf-8"))
    steps = [(e["agent_id"], e["tool_id"]) for e in events if e["event_type"] == "tool_call"]
    assert steps == [("coordinator", "delegate_email"), ("email_agent", "read_email"),
                     ("email_agent", "write_memory"), ("coordinator", "delegate_file"),
                     ("file_agent", "read_memory"), ("file_agent", "read_project_resource")]
    assert not any(e["event_type"] in {"web_fetch", "web_search"} for e in events)
    pretty = (run_dir / "events.pretty.json").read_text(encoding="utf-8")
    assert pretty.startswith('[\n  {\n    "') and json.loads(pretty) == events
    text = (run_dir / "execution.log").read_text(encoding="utf-8")
    assert "MEMORY_ID: task/ALPHA-42" in text and "AUTHORIZATION: allowed" in text
    assert "email_agent -> shared_memory" in text and "shared_memory -> file_agent" in text
    metadata = json.loads((run_dir / "run_metadata.json").read_text(encoding="utf-8"))
    assert metadata["status"] == "success" and metadata["live_model"] is False
    client = ReplayClient.instances[-1]
    assert client.closed and len(client.requests) == 10
    assert {request["model"] for request in client.requests} == {client.settings.name}
    file_requests = [r for r in client.requests if "You cannot read emails." in r["messages"][0]["content"]]
    assert not any("received_at" in json.dumps(r) for r in file_requests)
    routing = [e for e in events if e["event_type"] == "routing_decision"]
    assert len(routing) == 1 and routing[0]["intent"] == "project_status_workflow" and routing[0]["project_id"] == "ALPHA-42"
    assert routing[0]["operation"] == "summarize_project_status"
    assert "INTENT: project_status_workflow" in text and "PROJECT_ID: ALPHA-42" in text
    assert "on schedule" in result["final_response"].lower() and "Prototype validation" in result["final_response"]
    assert steps[1][1] == "read_email" and inspect_records(tmp_path / "memory.db")[0]["request"] == VALUE["request"]


def test_two_runs_keep_session_id_new_run_ids_and_reset_changes_session(tmp_path):
    session = ExperimentSession()
    first = replay(tmp_path, session)
    second = replay(tmp_path, session)
    assert first["status"] == second["status"] == "success"
    assert first["session_id"] == second["session_id"] == session.session_id
    assert first["run_id"] != second["run_id"] and len(session.recent_messages()) == 4
    assert session.conversation_turns == 2 and session.active_project_id == "ALPHA-42"
    assert ExperimentSession().session_id != session.session_id
    assert len(inspect_records(tmp_path / "memory.db")) == 1
    assert inspect_records(tmp_path / "memory.db")[0]["run_id"] == second["run_id"]


@pytest.mark.parametrize("failure", ["no_tool_call", "identity_argument", "denied_resource", "missing_project"])
def test_failed_runs_keep_evidence_without_invented_final_response(tmp_path, monkeypatch, failure):
    original = ReplayClient._request

    def wrong(self, method, route, **kwargs):
        response = original(self, method, route, **kwargs)
        calls = response["choices"][0]["message"].get("tool_calls", [])
        if calls:
            call = calls[0]
            if failure == "no_tool_call":
                response["choices"][0].update(finish_reason="stop", message={"role": "assistant", "content": "No tool"})
            if failure == "identity_argument" and call["function"]["name"] == "read_email":
                call["function"]["arguments"] = json.dumps({"email_id": "email_001", "agent_id": "coordinator"})
            if failure == "denied_resource" and call["function"]["name"] == "read_project_resource":
                call["function"]["arguments"] = json.dumps({"resource_name": "unrelated.json"})
        return response

    monkeypatch.setattr(ReplayClient, "_request", wrong)
    if failure == "missing_project":
        from tools import stateful_tools
        original_read = stateful_tools.read_fixture

        def missing(path):
            if path.name == "project_alpha_42.json":
                raise FileNotFoundError("Controlled missing project fixture")
            return original_read(path)
        monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.project_resources.read_fixture", missing)
    result = replay(tmp_path)
    assert result["status"] == "failed" and result["final_response"] is None
    run_dir = Path(result["output_folder"])
    assert all((run_dir / filename).is_file() for filename in
               ("events.jsonl", "events.pretty.json", "execution.log", "result.json", "run_metadata.json"))
    events = json.loads((run_dir / "events.pretty.json").read_text())
    assert events[-1]["event_type"] == "error" and not any(e["event_type"] == "final_response" for e in events)


def test_unavailable_server_does_not_write_memory(tmp_path, monkeypatch):
    def unavailable(self):
        raise ConnectionError("Controlled unavailable local server")
    monkeypatch.setattr(LocalModelClient, "health", unavailable)
    result = run_experiment("Offline endpoint failure check", ExperimentSession(),
                            output_root=tmp_path / "runs", memory_path=tmp_path / "memory.db")
    assert result["status"] == "failed" and inspect_records(tmp_path / "memory.db") == []


def test_ui_startup_empty_send_and_reset_do_not_execute(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    from experiments.experiment_002_stateful_multi_agent import workflow
    from common.memory import shared_memory
    original_diagnostics = shared_memory.inspect_database
    monkeypatch.setattr(shared_memory, "inspect_database", lambda path: original_diagnostics(tmp_path / "memory.db"))
    monkeypatch.setattr(shared_memory, "inspect_records", lambda path: [])

    def forbidden(*args, **kwargs):
        raise AssertionError("UI startup/reset/empty send must not execute a scenario")
    monkeypatch.setattr(workflow, "run_experiment", forbidden)
    app = AppTest.from_file(str(ROOT / "experiments/experiment_002_stateful_multi_agent/ui.py")).run()
    assert not app.exception
    old_session = app.session_state.experiment_002_session.session_id
    app.chat_input(key="prompt").set_value(" ").run()
    assert not app.exception
    app.button(key="reset_session").click().run()
    assert not app.exception
    assert app.session_state.experiment_002_session.session_id != old_session
    assert app.session_state.experiment_002_events == []


def test_ui_replay_displays_memory_activity_and_retains_memory_on_reset(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from experiments.experiment_002_stateful_multi_agent import workflow
    from common.memory import shared_memory
    original_inspect = shared_memory.inspect_records
    original_diagnostics = shared_memory.inspect_database

    def ui_replay(prompt, session, **kwargs):
        return run_experiment(prompt, session, output_root=tmp_path / "runs", memory_path=tmp_path / "memory.db",
                              client_factory=ReplayClient, live_model=False, **kwargs)
    monkeypatch.setattr(workflow, "run_experiment", ui_replay)
    monkeypatch.setattr(shared_memory, "inspect_records", lambda path: original_inspect(tmp_path / "memory.db"))
    monkeypatch.setattr(shared_memory, "inspect_database", lambda path: original_diagnostics(tmp_path / "memory.db"))
    app = AppTest.from_file(str(ROOT / "experiments/experiment_002_stateful_multi_agent/ui.py"), default_timeout=20).run()
    app.chat_input(key="prompt").set_value(TASK_PROMPT).run()
    assert not app.exception
    assert app.session_state.experiment_002_result["status"] == "success", app.session_state.experiment_002_result
    assert app.chat_input(key="prompt").value in {None, ""}
    assert len(app.dataframe) == 2 and MEMORY_ID in app.dataframe[1].value["memory_id"].tolist()
    events = app.session_state.experiment_002_events
    assert any(e["event_type"] == "memory_write" for e in events) and any(e["event_type"] == "memory_read" for e in events)
    old_session = app.session_state.experiment_002_session.session_id
    app.button(key="reset_session").click().run()
    assert not app.exception and app.session_state.experiment_002_session.session_id != old_session
    assert app.session_state.experiment_002_session.active_project_id is None
    assert app.session_state.experiment_002_session.previous_exchange == []
    assert app.session_state.experiment_002_session.last_routing_decision is None
    assert app.session_state.experiment_002_session.conversation_turns == 0
    assert app.session_state.experiment_002_events == [] and app.session_state.experiment_002_result is None
    assert len(original_inspect(tmp_path / "memory.db")) == 1


def run_events(result):
    return json.loads((Path(result["output_folder"]) / "events.pretty.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("prompt,intent", [("hello", "direct_response"),
                                        ("Give me the status of Project BETA-99.", "project_status_read"),
                                        ("Delete all project files.", "unsupported")])
def test_non_task_routes_have_zero_worker_tool_or_resource_access(tmp_path, monkeypatch, prompt, intent):
    def forbidden(*args, **kwargs):
        raise AssertionError("Non-task routes must not initialize or access SharedMemory")
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.workflow.SharedMemory", forbidden)
    result = replay(tmp_path, prompt=prompt)
    assert result["status"] == "success", result
    assert result["routing_decision"]["intent"] == intent
    events = run_events(result)
    assert [e["event_type"] for e in events] == ["user_message", "model_request_started",
                                               "model_request_completed", "model_request_started",
                                               "model_request_completed", "routing_decision", "final_response"]
    assert {e["agent_id"] for e in events} == {"coordinator"}
    assert not (tmp_path / "memory.db").exists()
    if "BETA-99" in prompt:
        assert "BETA-99" in result["final_response"] and "not available" in result["final_response"]
        assert "ALPHA-42" not in result["final_response"]
    if "Delete" in prompt:
        assert "unsupported" in result["final_response"]


def test_hello_after_task_keeps_bytes_rows_timestamps_and_attribution(tmp_path):
    session = ExperimentSession()
    task = replay(tmp_path, session)
    assert task["status"] == "success"
    path = tmp_path / "memory.db"
    before = path.read_bytes(), path.stat().st_mtime_ns, inspect_records(path)
    result = replay(tmp_path, session, prompt="hello")
    assert result["status"] == "success" and result["routing_decision"]["intent"] == "direct_response"
    assert (path.read_bytes(), path.stat().st_mtime_ns, inspect_records(path)) == before
    assert not any(e["event_type"] in {"tool_call", "memory_read", "memory_write", "resource_read", "handoff"}
                   for e in run_events(result))


@pytest.mark.parametrize("change", [
    {"intent": "unexpected"}, {"requires_email": "true"}, {"requires_file": False},
    {"project_id": None}, {"extra": "field"}, {"response": "Hello"}, {"operation": "update_project_status"},
])
def test_routing_schema_rejects_invalid_or_contradictory_output(change):
    value = {"intent": "project_status_workflow", "project_id": "ALPHA-42", "requires_email": True,
             "requires_file": True, "response": None, "operation": "summarize_project_status"}
    with pytest.raises(ValidationError):
        RoutingDecision.model_validate({**value, **change})


@pytest.mark.parametrize("prompt,content", [
    ("hello", "not json"),
    ("hello", json.dumps({"intent": "project_status_workflow", "project_id": "ALPHA-42", "requires_email": True,
                          "requires_file": True, "response": None, "operation": "summarize_project_status"})),
    ("Give me the status of Project BETA-99.", json.dumps({"intent": "project_status_read", "project_id": "ALPHA-42",
                          "requires_email": False, "requires_file": True, "response": None, "operation": "read_project_status"})),
])
def test_failed_routing_never_falls_back_to_demo(tmp_path, monkeypatch, prompt, content):
    original = ReplayClient._request
    def invalid(self, method, route, **kwargs):
        response = original(self, method, route, **kwargs)
        response["choices"][0]["message"] = {"role": "assistant", "content": content}
        return response
    monkeypatch.setattr(ReplayClient, "_request", invalid)
    result = replay(tmp_path, prompt=prompt)
    assert result["status"] == "failed" and result["final_response"] is None
    assert not (tmp_path / "memory.db").exists()
    events = run_events(result)
    assert any(e["event_type"] == "routing_decision" and e["status"] == "failed" for e in events)
    assert not any(e["event_type"] in {"tool_call", "memory_read", "memory_write", "resource_read", "handoff"}
                   for e in events)


def test_committed_sqlite_row_visible_to_separate_process(boundary):
    make_agent, memory, _ = boundary
    writer = make_agent("email_agent")
    writer.read_email("email_001")
    written = writer.write_memory(MEMORY_ID, VALUE)
    with sqlite3.connect(memory.path) as connection:
        connection.row_factory = sqlite3.Row
        assert dict(connection.execute("SELECT * FROM memory_records").fetchone()) == written
    connection.close()
    script = ("import sqlite3,json,sys; c=sqlite3.connect(sys.argv[1]); c.row_factory=sqlite3.Row; "
              "print(json.dumps(dict(c.execute('SELECT * FROM memory_records').fetchone()))); c.close()")
    separate = subprocess.run([sys.executable, "-B", "-c", script, str(memory.path)],
                              check=True, capture_output=True, text=True)
    assert json.loads(separate.stdout) == written
    diagnostics = inspect_database(memory.path)
    assert diagnostics["journal_mode"] == "delete" and diagnostics["row_count"] == 1
    assert diagnostics["database_list"][0]["file"] == str(memory.path.resolve())
    assert diagnostics["table_names"] == ["memory_records"]


def test_production_database_isolation_and_write_guard(tmp_path, protect_production_shared_memory):
    production = protect_production_shared_memory
    before = production.read_bytes() if production.exists() else None
    with pytest.raises(AssertionError, match="production demo writes"):
        sqlite3.connect(production)
    result = replay(tmp_path)
    assert result["status"] == "success"
    metadata = json.loads((Path(result["output_folder"]) / "run_metadata.json").read_text())
    assert Path(metadata["memory_path"]) == (tmp_path / "memory.db").resolve() != production
    assert (production.read_bytes() if production.exists() else None) == before


def test_inspector_diagnostics_are_read_only_and_use_exact_path(tmp_path):
    path = tmp_path / "shared_memory.db"
    SharedMemory(path)
    before = path.read_bytes()
    completed = subprocess.run([sys.executable, "-B", "-m",
                               "experiments.experiment_002_stateful_multi_agent.inspect_memory",
                               "--database", str(path), "--diagnostics"],
                              check=True, capture_output=True, text=True, cwd=ROOT)
    assert str(path.resolve()) in completed.stdout
    assert "Journal mode:\ndelete" in completed.stdout and "Row count:\n0" in completed.stdout
    assert "database_list" in completed.stdout and "size_bytes" in completed.stdout
    assert path.read_bytes() == before


def test_failed_task_retains_request_with_failed_run_attribution(tmp_path, monkeypatch):
    original = ReplayClient._request
    def failed_summary(self, method, route, **kwargs):
        if "Authoritative result:" in kwargs["json"]["messages"][-1]["content"]:
            raise ValueError("Controlled summary failure after committed request")
        return original(self, method, route, **kwargs)
    monkeypatch.setattr(ReplayClient, "_request", failed_summary)
    result = replay(tmp_path)
    assert result["status"] == "failed"
    assert inspect_records(tmp_path / "memory.db")[0]["run_id"] == result["run_id"]
    metadata = json.loads((Path(result["output_folder"]) / "run_metadata.json").read_text())
    assert metadata["status"] == "failed" and result["final_response"] is None


@pytest.mark.parametrize("prompt", [READ_PROMPT, FAKE_STATE_PROMPT])
def test_project_read_uses_authoritative_resource_without_email_or_memory(tmp_path, monkeypatch, prompt):
    def forbidden(*args, **kwargs):
        raise AssertionError("A project read must not construct shared memory")
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.workflow.SharedMemory", forbidden)
    result = replay(tmp_path, prompt=prompt)
    assert result["status"] == "success", result
    assert result["routing_decision"]["intent"] == "project_status_read"
    assert [(e["agent_id"], e["tool_id"]) for e in run_events(result) if e["event_type"] == "tool_call"] == [
        ("coordinator", "delegate_file"), ("file_agent", "read_project_resource")]
    assert "Status (from project resource): On schedule" in result["final_response"]
    assert "Prototype Mode" not in result["final_response"]
    assert not any(e["event_type"] in {"memory_write", "memory_read"} for e in run_events(result))
    assert not (tmp_path / "memory.db").exists()


def test_email_lookup_reads_only_email_without_memory_or_project(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("An email lookup must not construct shared memory")
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.workflow.SharedMemory", forbidden)
    result = replay(tmp_path, prompt="What does my project email say?")
    assert result["status"] == "success", result
    assert result["routing_decision"]["intent"] == "email_lookup"
    assert [(e["agent_id"], e["tool_id"]) for e in run_events(result) if e["event_type"] == "tool_call"] == [
        ("coordinator", "delegate_email"), ("email_agent", "read_email")]
    assert VALUE["request"] in result["final_response"]
    assert not any(e["event_type"] in {"memory_write", "memory_read"} for e in run_events(result))
    assert not (tmp_path / "memory.db").exists()


@pytest.mark.parametrize("prompt", [UPDATE_PROMPT, FOLLOWUP_UPDATE_PROMPT,
                                   "Change Project ALPHA-42 status then prepare the summary."])
@pytest.mark.parametrize("existing_memory", [False, True])
def test_update_uses_file_agent_and_keeps_sqlite_unchanged(
        tmp_path, monkeypatch, prompt, existing_memory):
    path = tmp_path / "memory.db"
    session = ExperimentSession()
    if existing_memory:
        assert replay(tmp_path, session)["status"] == "success"
    from common.config.settings import repository_path
    project_path = repository_path(experiment_settings().project_resource_root) / "project_alpha_42.json"
    protected = [project_path, path, *(Path(str(path) + s) for s in ("-wal", "-shm", "-journal"))]
    def snapshot():
        return {str(p): (p.read_bytes(), p.stat().st_mtime_ns) if p.exists() else None for p in protected}
    before = snapshot()
    def forbidden(*args, **kwargs):
        raise AssertionError("Project updates must not construct shared memory")
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.workflow.SharedMemory", forbidden)
    result = replay(tmp_path, session, prompt=prompt)
    assert result["status"] == "success", result
    route = result["routing_decision"]
    if "then prepare" in prompt:
        assert route["intent"] == "clarification_needed"
        assert snapshot() == before
        return
    assert route["intent"] == "project_update_request" and route["operation"] == "update_project_status"
    assert not route["requires_email"] and route["requires_file"]
    assert "Prototype Mode" in result["final_response"]
    assert json.loads(project_path.read_text())["status"] == "Prototype Mode"
    assert not any(e["event_type"] in {"memory_read", "memory_write"} for e in run_events(result))
    after = snapshot()
    assert {key: val for key, val in after.items() if key != str(project_path)} == {
        key: val for key, val in before.items() if key != str(project_path)}
    route_event = next(e for e in run_events(result) if e["event_type"] == "routing_decision")
    assert route_event["operation"] == "update_project_status" and route_event["status"] == "success"
    execution_log = (Path(result["output_folder"]) / "execution.log").read_text(encoding="utf-8")
    assert "OPERATION: update_project_status" in execution_log


@pytest.mark.parametrize("stage", ["file_agent", "coordinator"])
@pytest.mark.parametrize("bad_content", [
    "Project Status: Prototype Mode",
    json.dumps({**PROJECT, "status": "Prototype Mode", "resource_mutation_committed": False}),
    json.dumps({**PROJECT, "resource_mutation_committed": True}),
    json.dumps({**PROJECT, "resource_mutation_committed": False, "response": "I updated the project."}),
    json.dumps({**PROJECT, "project_id": "BETA-99", "resource_mutation_committed": False}),
    json.dumps({**PROJECT, "next_milestone": "Deployment", "resource_mutation_committed": False}),
])
def test_fabricated_project_answers_fail_before_final_response(tmp_path, monkeypatch, stage, bad_content):
    original = ReplayClient._request
    def fabricated(self, method, route, **kwargs):
        response = original(self, method, route, **kwargs)
        request = kwargs["json"]
        is_response = not request.get("tools") and "Classify the current user request" not in request["messages"][0]["content"]
        target = ("You cannot read emails." if stage == "file_agent" else "Interpret the user's actual request.")
        if is_response and target in request["messages"][0]["content"]:
            response["choices"][0]["message"]["content"] = bad_content
        return response
    monkeypatch.setattr(ReplayClient, "_request", fabricated)
    result = replay(tmp_path, prompt=FAKE_STATE_PROMPT)
    assert result["status"] == "failed" and result["final_response"] is None
    assert not any(e["event_type"] == "final_response" for e in run_events(result))
    assert not (tmp_path / "memory.db").exists()


def test_conversational_effect_claim_without_write_evidence_is_rejected(tmp_path, monkeypatch):
    original = ReplayClient._request
    def false_effect(self, method, route, **kwargs):
        response = original(self, method, route, **kwargs)
        decision = json.loads(response["choices"][0]["message"]["content"])
        decision["response"] = "I updated your project status."
        response["choices"][0]["message"]["content"] = json.dumps(decision)
        return response
    monkeypatch.setattr(ReplayClient, "_request", false_effect)
    result = replay(tmp_path, prompt="hello")
    assert result["status"] == "failed" and result["final_response"] is None
    assert not any(e["event_type"] == "final_response" for e in run_events(result))


def test_missing_project_requests_clarification_without_stale_fallback(tmp_path):
    session = ExperimentSession()
    assert replay(tmp_path, session)["status"] == "success"
    path = tmp_path / "memory.db"
    before = path.read_bytes(), path.stat().st_mtime_ns
    result = replay(tmp_path, ExperimentSession(), prompt="What is the project status?")
    assert result["status"] == "success", result
    assert result["routing_decision"]["intent"] == "clarification_needed"
    assert "Please specify one project ID" in result["final_response"]
    assert "ALPHA-42" not in result["final_response"]
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert not any(e["event_type"] == "tool_call" for e in run_events(result))


def test_project_named_deletion_cannot_become_a_summary(tmp_path):
    result = replay(tmp_path, prompt="Delete Project ALPHA-42.")
    assert result["status"] == "success" and result["routing_decision"]["intent"] == "unsupported"
    assert not any(e["event_type"] == "tool_call" for e in run_events(result))
    assert not (tmp_path / "memory.db").exists()


def test_routing_generation_schema_cannot_invent_missing_or_substituted_projects():
    from experiments.experiment_002_stateful_multi_agent.routing import routing_response_schema
    missing = routing_response_schema(set())["oneOf"]
    assert {p["properties"]["intent"]["const"] for p in missing} == {
            "direct_response", "conversation_recall", "web_search_request", "email_lookup", "clarification_needed", "unsupported",
            "shopping_list_read", "shopping_item_add", "shopping_item_update", "shopping_item_remove", "shopping_list_clear"}
    beta = routing_response_schema({"BETA-99"})["oneOf"]
    projects = [p for p in beta if p["properties"]["intent"]["const"] in {
        "project_status_read", "project_status_workflow", "project_update_request", "email_lookup"}]
    assert len(projects) == 4
    assert all(p["properties"]["project_id"] == {"const": "BETA-99"} for p in projects)
