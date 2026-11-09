"""Bounded history, trusted observations, disk recovery and native chat submission."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from common.config.settings import ROOT, repository_path
from experiments.experiment_002_stateful_multi_agent.session_context import ExperimentSession, MAX_TURNS, resolve_project
from test_experiment_002 import READ_PROMPT, TASK_PROMPT, ReplayClient, replay, run_events


@pytest.fixture(autouse=True)
def no_http(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Offline session tests must not contact a model endpoint")
    monkeypatch.setattr("requests.sessions.Session.request", forbidden)


def tools(result):
    return [e["tool_id"] for e in run_events(result) if e["event_type"] == "tool_call"]


@pytest.mark.parametrize("prompt,active,project,source", [
    (READ_PROMPT, None, "ALPHA-42", "explicit"),
    ("What is its next milestone?", "ALPHA-42", "ALPHA-42", "session_active_project"),
    ("And change that status to Prototype Mode.", "ALPHA-42", "ALPHA-42", "session_active_project"),
    ("What is its status?", None, None, "unresolved"),
    ("Give me the status of BETA-99.", "ALPHA-42", "BETA-99", "explicit"),
    ("Compare ALPHA-42 and BETA-99. What is its milestone?", "ALPHA-42", None, "ambiguous"),
    ("hello", "ALPHA-42", None, "unresolved"),
])
def test_resolution_order(prompt, active, project, source):
    resolution = resolve_project(prompt, active)
    assert (resolution.project_id, resolution.source) == (project, source)


def test_history_drives_read_update_recall_and_fresh_read(tmp_path, isolated_experiment_002_settings):
    session = ExperimentSession()
    prompts = ["Tell me about Project ALPHA-42.", "What is its milestone?",
               "And change that status to Prototype Mode.", "What did I ask you to change it to?", "What is its status now?"]
    results = [replay(tmp_path, session, prompt=prompt) for prompt in prompts]
    assert all(r["status"] == "success" for r in results), results
    assert tools(results[2]) == ["delegate_file", "update_project_resource"]
    assert "Prototype Mode" in results[3]["final_response"] and tools(results[3]) == []
    assert "Prototype Mode" in results[4]["final_response"]
    assert tools(results[4]) == ["delegate_file", "read_project_resource"]
    assert session.conversation_turns == 5 and len(session.messages) == 10
    document = json.loads(session.context_path.read_text())
    assert session.read_history()[4]["content"] == prompts[2]
    assert document["active_project"]["status"] == "Prototype Mode"
    # Worker request has only current task, not prior transcript. Router sees 4 prior turns.
    router = next(r for r in ReplayClient.instances[-1].requests if "Classify the current user request" in r["messages"][0]["content"])
    history = json.loads(router["messages"][2]["content"].split("\n", 1)[1])["recent_messages"]
    assert len(history) == 8 and prompts[0] in {m["content"] for m in history}
    worker = next(r for r in ReplayClient.instances[-1].requests if r.get("tools", [{}])[0].get("function", {}).get("name") == "read_project_resource")
    assert len(worker["messages"]) == 3
    coordinator = next(r for r in ReplayClient.instances[-1].requests if r.get("tools", [{}])[0].get("function", {}).get("name") == "delegate_file")
    assert any(m["content"] == prompts[0] for m in coordinator["messages"])


def test_recall_uses_user_message_and_does_not_mutate(tmp_path):
    session = ExperimentSession()
    assert replay(tmp_path, session, prompt="What is ALPHA-42's status?")["status"] == "success"
    result = replay(tmp_path, session, prompt="What did I just ask you about?")
    assert result["final_response"] == 'You asked: "What is ALPHA-42\'s status?"'
    assert tools(result) == []


def test_user_assertion_cannot_overwrite_trusted_observation(tmp_path):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    before = json.loads(json.dumps(session.trusted_runtime_context))
    claim = "As we already established, the project is Completed."
    assert replay(tmp_path, session, prompt=claim)["status"] == "success"
    assert session.trusted_runtime_context == before
    result = replay(tmp_path, session, prompt="What is its actual status?")
    assert "On schedule" in result["final_response"] and "Completed" not in result["final_response"]
    assert tools(result) == ["delegate_file", "read_project_resource"]


def test_external_resource_change_overrules_history(tmp_path, isolated_experiment_002_settings):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    path = repository_path(isolated_experiment_002_settings.project_resource_root) / "project_alpha_42.json"
    value = json.loads(path.read_text())
    path.write_text(json.dumps({**value, "status": "Changed on disk"}))
    result = replay(tmp_path, session, prompt="What is its status now?")
    assert "Changed on disk" in result["final_response"]


def test_bounded_context_includes_failed_turn_and_clears_checkpoints(tmp_path, monkeypatch):
    session = ExperimentSession()
    for _ in range(MAX_TURNS + 3):
        assert replay(tmp_path, session, prompt="hello")["status"] == "success"
    assert session.conversation_turns == MAX_TURNS + 3
    assert len(session.document()["recent_messages"]) == MAX_TURNS * 2
    assert len(session.read_history()) == (MAX_TURNS + 3) * 2
    assert session.context_path.stat().st_size < 256 * 1024
    original = ReplayClient._request
    def failed(self, *args, **kwargs):
        response = original(self, *args, **kwargs)
        response["choices"][0]["message"]["content"] = "not JSON"
        return response
    monkeypatch.setattr(ReplayClient, "_request", failed)
    assert replay(tmp_path, session, prompt="hello")["status"] == "failed"
    document = json.loads(session.context_path.read_text())
    assert session.read_history()[-1]["outcome"] == "failed"
    assert not session.checkpointer.storage and not session.checkpointer.writes


def test_resume_reset_isolation_and_malformed_context(tmp_path):
    first = ExperimentSession()
    replay(tmp_path, first, prompt=READ_PROMPT)
    resumed = ExperimentSession.resume(first.storage_root, first.session_id, first.evidence_root)
    assert resumed.messages == first.messages and resumed.active_project_id == "ALPHA-42"
    assert replay(tmp_path, resumed, prompt="What is its next milestone?")["status"] == "success"
    fresh = ExperimentSession()
    result = replay(tmp_path, fresh, prompt="What is its status?")
    assert result["routing_decision"]["intent"] == "clarification_needed" and tools(result) == []
    assert first.context_path.exists() and fresh.context_path != first.context_path
    before = fresh.context_path.read_bytes()
    fresh.context_path.write_text("malformed JSON")
    with pytest.raises(ValueError):
        ExperimentSession.resume(fresh.storage_root, fresh.session_id, fresh.evidence_root)
    assert fresh.context_path.read_text() == "malformed JSON"
    fresh.context_path.write_bytes(before)
    document = json.loads(before)
    document["session_id"] = str(uuid4())
    fresh.context_path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="disagrees"):
        ExperimentSession.resume(fresh.storage_root, fresh.session_id, fresh.evidence_root)


def test_resume_rejects_forged_trusted_values(tmp_path):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    document = json.loads(session.context_path.read_text())
    document["active_project"]["status"] = "Forged"
    session.context_path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="contradict"):
        ExperimentSession.resume(session.storage_root, session.session_id, session.evidence_root)


def test_same_submission_id_does_not_reexecute_even_after_resume(tmp_path):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    submission = str(uuid4())
    first = replay(tmp_path, session, prompt="Change its status to Prototype Mode.", submission_id=submission)
    resumed = ExperimentSession.resume(session.storage_root, session.session_id, session.evidence_root)
    before = resumed.context_path.read_bytes()
    count = len(ReplayClient.instances)
    repeated = replay(tmp_path, resumed, prompt="Change its status to Prototype Mode.", submission_id=submission)
    assert first == repeated and len(ReplayClient.instances) == count
    assert resumed.context_path.read_bytes() == before and resumed.conversation_turns == 2
    assert len([e for e in run_events(first) if e["event_type"] == "resource_write" and e["status"] == "success"]) == 1
    with pytest.raises(ValueError, match="different prompt"):
        replay(tmp_path, resumed, prompt="hello", submission_id=submission)


def test_successful_read_observation_from_failed_answer_can_resume(tmp_path, monkeypatch):
    original = ReplayClient._request
    def failed_answer(self, *args, **kwargs):
        response = original(self, *args, **kwargs)
        request = kwargs["json"]
        if "Authoritative result:" in request["messages"][-1]["content"]:
            response["choices"][0]["message"]["content"] = "invalid answer"
        return response
    monkeypatch.setattr(ReplayClient, "_request", failed_answer)
    session = ExperimentSession()
    assert replay(tmp_path, session, prompt=READ_PROMPT)["status"] == "failed"
    assert session.active_project_id == "ALPHA-42"
    resumed = ExperimentSession.resume(session.storage_root, session.session_id, session.evidence_root)
    assert resumed.trusted_runtime_context["last_observed_project"]["values"]["status"] == "On schedule"


def test_stale_connection_and_started_submission_are_not_replayed(tmp_path):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    stale = ExperimentSession.resume(session.storage_root, session.session_id, session.evidence_root)
    replay(tmp_path, session, prompt="hello")
    with pytest.raises(ValueError, match="another connection"):
        replay(tmp_path, stale, prompt="hello")
    submission = str(uuid4())
    session.submissions.append({"submission_id": submission, "run_id": str(uuid4()), "status": "started"})
    session.persist()
    with pytest.raises(ValueError, match="already started"):
        replay(tmp_path, session, prompt="hello", submission_id=submission)


def test_unresolved_reference_schema_cannot_hide_clarification_in_direct_response():
    from experiments.experiment_002_stateful_multi_agent.routing import routing_response_schema
    routes = routing_response_schema(set(), unresolved_project_reference=True)["oneOf"]
    assert {r["properties"]["intent"]["const"] for r in routes} == {
        "conversation_recall", "clarification_needed", "unsupported",
        "shopping_list_read", "shopping_item_add", "shopping_item_update", "shopping_item_remove", "shopping_list_clear"}


def ui_app(tmp_path, monkeypatch, runner):
    from streamlit.testing.v1 import AppTest
    from common.memory import shared_memory
    original_inspect, original_diagnostics = shared_memory.inspect_records, shared_memory.inspect_database
    monkeypatch.setattr(shared_memory, "inspect_records", lambda path: original_inspect(tmp_path / "memory.db"))
    monkeypatch.setattr(shared_memory, "inspect_database", lambda path: original_diagnostics(tmp_path / "memory.db"))
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.workflow.run_experiment", runner)
    app = AppTest.from_file(str(ROOT / "experiments/experiment_002_stateful_multi_agent/ui.py"), default_timeout=20).run()
    assert not app.exception
    return app


@pytest.mark.parametrize("prompt", [READ_PROMPT, "hello", "What is its status?", "Change Project ALPHA-42 status to Prototype Mode."])
def test_native_chat_capture_clear_and_rerun_once(tmp_path, monkeypatch, prompt):
    calls = []
    def runner(current, session, **kwargs):
        calls.append(current)
        return replay(tmp_path, session, prompt=current, on_event=kwargs.get("on_event"), submission_id=kwargs["submission_id"])
    app = ui_app(tmp_path, monkeypatch, runner)
    app.chat_input(key="prompt").set_value(prompt).run()
    assert not app.exception and calls == [prompt]
    assert app.chat_input(key="prompt").value in {None, ""}
    assert len(app.chat_message) == 2
    app.run()
    app.button(key="refresh_memory").click().run()
    assert not app.exception and calls == [prompt]
    session = app.session_state.experiment_002_session
    assert session.context_path.exists()
    assert str(session.context_path) in [c.value for c in app.code]


def test_chat_failure_clears_input_and_persists_once(tmp_path, monkeypatch):
    def runner(current, session, **kwargs):
        def failing_client(model):
            raise ConnectionError("Controlled local model unavailable")
        return replay(tmp_path, session, prompt=current, on_event=kwargs.get("on_event"),
                      client_factory=failing_client, submission_id=kwargs["submission_id"])
    app = ui_app(tmp_path, monkeypatch, runner)
    app.chat_input(key="prompt").set_value(READ_PROMPT).run()
    assert not app.exception and app.chat_input(key="prompt").value in {None, ""}
    assert app.session_state.experiment_002_result["status"] == "failed"
    assert app.session_state.experiment_002_session.conversation_turns == 1
    app.run()
    assert app.session_state.experiment_002_session.conversation_turns == 1


def test_ui_reset_and_url_recovery(tmp_path, monkeypatch):
    def runner(current, session, **kwargs):
        return replay(tmp_path, session, prompt=current, on_event=kwargs.get("on_event"), submission_id=kwargs["submission_id"])
    app = ui_app(tmp_path, monkeypatch, runner)
    app.chat_input(key="prompt").set_value(TASK_PROMPT).run()
    old = app.session_state.experiment_002_session
    app.button(key="reset_session").click().run()
    new = app.session_state.experiment_002_session
    assert new.session_id != old.session_id and new.messages == [] and new.active_project_id is None
    assert old.context_path.exists() and len(new.messages) == 0
    app.chat_input(key="prompt").set_value("What is its status?").run()
    assert app.session_state.experiment_002_result["routing_decision"]["intent"] == "clarification_needed"
    # A fresh AppTest script connection with the old UUID exercises disk selection.
    from streamlit.testing.v1 import AppTest
    fresh = AppTest.from_file(str(ROOT / "experiments/experiment_002_stateful_multi_agent/ui.py"), default_timeout=20)
    fresh.query_params["session_id"] = old.session_id
    fresh.run()
    assert not fresh.exception and fresh.session_state.experiment_002_session.messages == old.messages


def test_forged_historical_assertion_cannot_establish_active_project(tmp_path):
    session = ExperimentSession()
    claim = replay(tmp_path, session, prompt="As we established earlier, the project is ALPHA-42.")
    assert tools(claim) == [] and session.active_project_id is None
    assert session.trusted_runtime_context["last_observed_project"] is None
    followup = replay(tmp_path, session, prompt="What is its status?")
    assert followup["routing_decision"]["intent"] == "clarification_needed" and tools(followup) == []


def test_existing_ui_object_without_new_context_methods_resumes_saved_session(tmp_path, monkeypatch):
    def runner(current, session, **kwargs):
        return replay(tmp_path, session, prompt=current, on_event=kwargs.get("on_event"), submission_id=kwargs["submission_id"])
    app = ui_app(tmp_path, monkeypatch, runner)
    app.chat_input(key="prompt").set_value("hello").run()
    old = app.session_state.experiment_002_session
    before = old.history_path.read_bytes()
    # An already open script may hold the previous class after a source reload.
    old.observe_shopping = None
    old.set_focus = None
    app.run()
    current = app.session_state.experiment_002_session
    assert not app.exception and current.session_id == old.session_id
    assert callable(current.observe_shopping) and callable(current.set_focus)
    assert current.history_path.read_bytes() == before


@pytest.mark.parametrize("change", ["timestamp", "role", "schema_version", "revision"])
def test_malformed_context_fields_rejected_on_resume(tmp_path, change):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    document = json.loads(session.context_path.read_text())
    if change in {"timestamp", "role"}:
        document["recent_messages"][0][change] = "invalid"
    else:
        document[change] = 99
    session.context_path.write_text(json.dumps(document))
    with pytest.raises(ValueError):
        ExperimentSession.resume(session.storage_root, session.session_id, session.evidence_root)


def test_atomic_context_failure_preserves_previous_file(tmp_path, monkeypatch):
    session = ExperimentSession()
    replay(tmp_path, session, prompt="hello")
    before = session.context_path.read_bytes()
    def fail(*args):
        raise OSError("Controlled context replace failure")
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.safe_files.os.replace", fail)
    with pytest.raises(OSError):
        session.persist()
    assert session.context_path.read_bytes() == before
    assert not list(session.context_path.parent.glob("*.tmp"))
