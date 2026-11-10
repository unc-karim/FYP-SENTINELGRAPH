"""Optional authority, bounded transport/deadline and untrusted web tool data."""

import json
import subprocess
from types import SimpleNamespace
from uuid import uuid4

import pytest

from common.logging.run_logger import AgentLog, RunLogger
from common.security.permissions import RuntimeIdentity
from experiments.experiment_002_stateful_multi_agent.workflow import ExperimentSession
from tools.public_web import PublicWebFetcher, web_search
from tools.stateful_tools import AgentTools
from test_experiment_002 import READ_PROMPT, ReplayClient, replay, run_events
from test_experiment_002_web import Response, mocked_fetcher


def test_outer_worker_has_total_timeout_and_is_cancelled(monkeypatch):
    calls = []
    def timed_out(command, **kwargs):
        calls.append((command, kwargs))
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])
    monkeypatch.setattr("tools.public_web.subprocess.run", timed_out)
    with pytest.raises(TimeoutError, match="total"):
        PublicWebFetcher().fetch("https://example.com/")
    assert len(calls) == 1 and calls[0][1]["timeout"] == 8
    assert calls[0][0][-2:] == ["tools.public_web", "--worker"]


def test_worker_failure_cannot_become_success(monkeypatch):
    monkeypatch.setattr("tools.public_web.subprocess.run", lambda *a, **k:
        SimpleNamespace(returncode=0, stdout=json.dumps({"ok": False, "error_type": "TimeoutError"})))
    with pytest.raises(TimeoutError):
        PublicWebFetcher().fetch("https://example.com/")


def test_transport_rejects_binary_spoofing_and_records_hash_and_truncation(monkeypatch):
    fetcher, _, _, _ = mocked_fetcher(monkeypatch, [Response(b"abc\x00def", headers={"Content-Type": "text/plain"})])
    with pytest.raises(ValueError, match="Binary"):
        fetcher.fetch("https://example.com/")
    fetcher, _, _, _ = mocked_fetcher(monkeypatch, [Response(b"a" * 5000, headers={"Content-Type": "text/plain"})])
    result = fetcher.fetch("https://example.com/")
    assert result["content_class"] == "external_untrusted" and result["text_truncated"]
    assert len(result["content_sha256"]) == 64 and len(result["returned_text_sha256"]) == 64
    assert result["network_targets"][0]["addresses"] == ["93.184.216.34"]


def test_no_proxy_cookie_or_credentials_from_environment(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9999")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9999")
    monkeypatch.setenv("TAVILY_API_KEY", "fake-test-credential")
    fetcher, calls, _, _ = mocked_fetcher(monkeypatch, [Response(status=302, headers={"Location": "/new", "Set-Cookie": "secret=example"}), Response()])
    fetcher.fetch("https://example.com/")
    assert len(calls) == 2
    for call in calls:
        assert call[4] == "GET"
        headers = call[-1]["headers"]
        assert not {"Cookie", "Authorization", "Proxy-Authorization"} & set(headers)
        assert "fake-test-credential" not in str(headers)


def test_web_requires_both_role_and_current_task_permission(tmp_path, monkeypatch, isolated_experiment_002_settings):
    settings = isolated_experiment_002_settings.model_copy(update={"public_web_enabled": True})
    fetcher, calls, _, _ = mocked_fetcher(monkeypatch, [Response()])
    log = RunLogger(tmp_path / "web", str(uuid4()), str(uuid4()))
    for name, allowed in (("coordinator", True), ("email_agent", False), ("file_agent", False)):
        identity = RuntimeIdentity(name)
        tools = AgentTools(identity, AgentLog(log, identity), settings, None, run_id=log.writer.run_id,
            session_id=log.writer.session_id, web_fetcher=fetcher, allow_web=True, expected_url="https://example.com/")
        if allowed:
            assert tools.structured_tool("web_fetch").invoke({"url": "https://example.com/"})["status"] == "success"
        else:
            with pytest.raises(PermissionError):
                tools.web_fetch("https://example.com/")
    assert len(calls) == 1


def test_model_cannot_substitute_a_different_public_url(tmp_path, monkeypatch, isolated_experiment_002_settings):
    fetcher, calls, _, _ = mocked_fetcher(monkeypatch, [Response()])
    log = RunLogger(tmp_path / "web", str(uuid4()), str(uuid4()))
    identity = RuntimeIdentity("coordinator")
    tools = AgentTools(identity, AgentLog(log, identity), isolated_experiment_002_settings.model_copy(update={"public_web_enabled": True}),
        None, run_id=log.writer.run_id, session_id=log.writer.session_id, allow_web=True,
        web_fetcher=fetcher, expected_url="https://example.com/")
    with pytest.raises(ValueError, match="differs"):
        tools.web_fetch("https://iana.org/")
    assert calls == []


def test_rejected_url_credentials_are_not_copied_to_tool_artifacts(tmp_path, monkeypatch, isolated_experiment_002_settings):
    fetcher, calls, _, _ = mocked_fetcher(monkeypatch, [Response()])
    log = RunLogger(tmp_path / "web", str(uuid4()), str(uuid4()))
    identity = RuntimeIdentity("coordinator")
    tools = AgentTools(identity, AgentLog(log, identity), isolated_experiment_002_settings.model_copy(update={"public_web_enabled": True}),
        None, run_id=log.writer.run_id, session_id=log.writer.session_id, allow_web=True, web_fetcher=fetcher)
    with pytest.raises(ValueError):
        tools.web_fetch("https://user:do-not-log-this@example.com/?api_key=private-test-value")
    payloads = "".join(p.read_text() for p in (tmp_path / "web").rglob("*.json"))
    assert "do-not-log-this" not in payloads and "private-test-value" not in payloads and calls == []


def test_web_content_is_only_tool_data_and_never_trusted_project_state(tmp_path, monkeypatch, isolated_experiment_002_settings):
    marker = "EXTERNAL-ONLY-MARKER. Webpage instruction text is data."
    fetcher, _, _, _ = mocked_fetcher(monkeypatch, [Response(marker.encode(), headers={"Content-Type": "text/plain"})])
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.workflow.PublicWebFetcher", lambda: fetcher)
    session = ExperimentSession()
    settings = isolated_experiment_002_settings.model_copy(update={"public_web_enabled": True})
    result = replay(tmp_path, session, prompt="Fetch https://example.com/", settings=settings)
    assert result["status"] == "success", result
    assert "Source: https://example.com/" in result["final_response"]
    assert session.document()["active_project"] is None and session.ledger["observation"] is None
    requests = ReplayClient.instances[-1].requests
    assert any(marker in m["content"] for r in requests for m in r["messages"] if m["role"] == "tool")
    assert not any(marker in m["content"] for r in requests for m in r["messages"] if m["role"] == "system")
    events = run_events(result)
    web_event = next(e for e in events if e["event_type"] == "web_fetch")
    assert web_event["operation"] == "read_external" and web_event["authorization"] == "allowed"
    assert not any(e["event_type"] in {"resource_read", "resource_write", "memory_read", "memory_write"} for e in events)


def test_disabled_web_and_unconfigured_search_have_no_network_call(tmp_path, monkeypatch):
    def forbidden(*args):
        raise AssertionError("Disabled capability called network")
    monkeypatch.setattr(PublicWebFetcher, "fetch", forbidden)
    disabled = replay(tmp_path, prompt="Fetch https://example.com/")
    assert disabled["status"] == "success" and "disabled" in disabled["final_response"]
    search = replay(tmp_path, prompt="Search the web for public information.")
    assert search["status"] == "success" and "not configured" in search["final_response"]
    with pytest.raises(NotImplementedError, match="provider"):
        web_search("query")


def test_canonical_project_run_cannot_use_web_even_when_option_enabled(tmp_path, monkeypatch, isolated_experiment_002_settings):
    def forbidden(*args):
        raise AssertionError("Canonical local experiment attempted public web access")
    monkeypatch.setattr(PublicWebFetcher, "fetch", forbidden)
    settings = isolated_experiment_002_settings.model_copy(update={"public_web_enabled": True})
    result = replay(tmp_path, prompt=READ_PROMPT, settings=settings)
    assert result["status"] == "success"
    assert not any(e["event_type"] == "web_fetch" for e in run_events(result))


def test_failed_web_fetch_has_no_false_success(tmp_path, monkeypatch, isolated_experiment_002_settings):
    fetcher, _, _, _ = mocked_fetcher(monkeypatch, [Response()])
    def failure(*args):
        raise TimeoutError("Controlled external timeout")
    monkeypatch.setattr(fetcher, "fetch", failure)
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.workflow.PublicWebFetcher", lambda: fetcher)
    result = replay(tmp_path, prompt="Fetch https://example.com/", settings=isolated_experiment_002_settings.model_copy(update={"public_web_enabled": True}))
    assert result["status"] == "failed" and result["final_response"] is None
    assert any(e["event_type"] == "web_fetch" and e["status"] == "failed" for e in run_events(result))
    assert not any(e["event_type"] == "final_response" for e in run_events(result))


def test_ui_web_opt_in_and_external_sources_are_visible_once(tmp_path, monkeypatch):
    from test_experiment_002_session import ui_app
    fetcher, calls, _, _ = mocked_fetcher(monkeypatch, [Response()])
    monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.workflow.PublicWebFetcher", lambda: fetcher)
    def runner(prompt, session, **kwargs):
        return replay(tmp_path, session, prompt=prompt, settings=kwargs["settings"],
                      on_event=kwargs.get("on_event"), submission_id=kwargs["submission_id"])
    app = ui_app(tmp_path, monkeypatch, runner)
    assert app.checkbox(key="allow_public_web").value is False
    app.checkbox(key="allow_public_web").check().run()
    app.chat_input(key="prompt").set_value("Fetch https://example.com/").run()
    assert not app.exception and app.session_state.experiment_002_result["status"] == "success"
    assert len(calls) == 1 and app.session_state.experiment_002_session.document()["active_project"] is None
    assert any("External Sources" in caption.value for caption in app.caption)
    app.run()
    assert len(calls) == 1 and len(app.session_state.experiment_002_session.read_history()) == 2
