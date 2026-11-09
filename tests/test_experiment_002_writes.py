"""Controlled writes, authorization, atomic recovery and evidence grounding."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from common.config.settings import repository_path
from common.logging.run_logger import AgentLog, RunLogger
from common.security.permissions import RuntimeIdentity
from experiments.experiment_002_stateful_multi_agent import project_resources, session_context
from experiments.experiment_002_stateful_multi_agent.grounding import committed_update_response
from experiments.experiment_002_stateful_multi_agent.routing import RoutingDecision
from experiments.experiment_002_stateful_multi_agent.safe_files import exclusive_lock
from experiments.experiment_002_stateful_multi_agent.workflow import ExperimentSession
from test_experiment_002 import READ_PROMPT, ReplayClient, replay, run_events
from tools.stateful_tools import AgentTools


@pytest.fixture
def write_boundary(tmp_path, isolated_experiment_002_settings):
    settings = isolated_experiment_002_settings
    logger = RunLogger(tmp_path / "write-log", str(uuid4()), str(uuid4()))
    path = repository_path(settings.project_resource_root) / "project_alpha_42.json"
    def actor(name):
        identity = RuntimeIdentity(name)
        return AgentTools(identity, AgentLog(logger, identity), settings, None,
                          run_id=logger.writer.run_id, session_id=logger.writer.session_id)
    return actor, path, logger, settings


@pytest.mark.parametrize("actor", ["coordinator", "email_agent"])
def test_project_write_denied_at_exposure_and_service(write_boundary, actor):
    make, path, logger, _ = write_boundary
    before = path.read_bytes(), path.stat().st_mtime_ns
    with pytest.raises(PermissionError):
        make(actor).structured_tool("update_project_resource")
    with pytest.raises(PermissionError):
        make(actor).update_project_resource("ALPHA-42", {"status": "Prototype Mode"})
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert any(e["event_type"] == "authorization_check" and e["authorization"] == "denied" for e in logger.events)


@pytest.mark.parametrize("patch", [{"project_id": "BETA-99"}, {"unknown": "x"}, {},
    {"status": None}, {"status": " "}, {"status": 5}, {"status": "x" * 257}])
def test_invalid_patch_cannot_change_file(write_boundary, patch):
    make, path, _, _ = write_boundary
    before = path.read_bytes(), path.stat().st_mtime_ns
    with pytest.raises(ValueError):
        make("file_agent").update_project_resource("ALPHA-42", patch)
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


@pytest.mark.parametrize("project", ["BETA-99", "../project_alpha_42.json", "C:\\Windows\\win.ini", "alpha-42"])
def test_unknown_project_or_path_has_no_fallback(write_boundary, project):
    make, path, logger, _ = write_boundary
    before = path.read_bytes(), path.stat().st_mtime_ns
    with pytest.raises((PermissionError, LookupError)):
        make("file_agent").update_project_resource(project, {"status": "Prototype Mode"})
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert not any(e["event_type"] == "resource_write" and e["status"] == "success" for e in logger.events)


def test_write_event_records_verified_before_after_and_attribution(write_boundary):
    make, path, logger, _ = write_boundary
    receipt = make("file_agent").update_project_resource("ALPHA-42", {"status": "Prototype Mode", "next_milestone": "Pilot deployment"})
    assert json.loads(path.read_text()) == receipt["after"]
    assert receipt["before"]["status"] == "On schedule" and receipt["committed"] is True
    writes = [e for e in logger.events if e["event_type"] == "resource_write"]
    assert [e["status"] for e in writes] == ["started", "success"]
    assert all(e["agent_id"] == "file_agent" and e["operation"] == "update" and e["authorization"] == "allowed"
               and e["project_id"] == "ALPHA-42" and e["session_id"] == logger.writer.session_id for e in writes)
    payload = json.loads((logger.run_dir / writes[-1]["output_reference"]).read_text())
    assert payload["requested_by"] == "user" and payload["after"] == receipt["after"]


@pytest.mark.parametrize("failure", ["replace", "readback", "logging"])
def test_write_failure_restores_previous_bytes_and_has_no_success(write_boundary, monkeypatch, failure):
    make, path, logger, _ = write_boundary
    before = path.read_bytes(), path.stat().st_mtime_ns
    if failure == "replace":
        def fail(*args):
            raise OSError("Controlled atomic replace failure")
        monkeypatch.setattr("experiments.experiment_002_stateful_multi_agent.safe_files.os.replace", fail)
    elif failure == "readback":
        original = project_resources.read_project
        reads = []
        def fail(*args):
            reads.append(True)
            if len(reads) == 2:
                raise ValueError("Controlled read-back failure")
            return original(*args)
        monkeypatch.setattr(project_resources, "read_project", fail)
    else:
        original = logger.emit
        def fail(event_type, status="success", **kwargs):
            if event_type == "resource_write" and status == "success":
                raise OSError("Controlled commit logging failure")
            return original(event_type, status, **kwargs)
        monkeypatch.setattr(logger, "emit", fail)
    with pytest.raises((OSError, ValueError)):
        make("file_agent").update_project_resource("ALPHA-42", {"status": "Prototype Mode"})
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert not any(e["event_type"] == "resource_write" and e["status"] == "success" for e in logger.events)
    assert not list(path.parent.glob("*.tmp"))


def test_overlapping_update_is_rejected_without_mutation(write_boundary):
    make, path, _, _ = write_boundary
    before = path.read_bytes()
    with exclusive_lock(path.parent / ".locks" / (path.name + ".lock")):
        with pytest.raises(OSError):
            make("file_agent").update_project_resource("ALPHA-42", {"status": "Prototype Mode"})
    assert path.read_bytes() == before


def test_runtime_rejects_model_patch_different_from_routed_task(tmp_path, monkeypatch):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    original = ReplayClient._request
    def wrong(self, *args, **kwargs):
        response = original(self, *args, **kwargs)
        calls = response["choices"][0]["message"].get("tool_calls", [])
        if calls and calls[0]["function"]["name"] == "update_project_resource":
            calls[0]["function"]["arguments"] = json.dumps({"project_id": "ALPHA-42", "updates": {"status": "Wrong value"}})
        return response
    monkeypatch.setattr(ReplayClient, "_request", wrong)
    result = replay(tmp_path, session, prompt="Change its status to Prototype Mode.")
    assert result["status"] == "failed" and result["final_response"] is None
    assert not any(e["event_type"] == "resource_write" and e["status"] == "success" for e in run_events(result))


def test_fabricated_commit_receipt_cannot_support_success(write_boundary):
    _, _, logger, settings = write_boundary
    route = RoutingDecision(intent="project_update_request", project_id="ALPHA-42", operation="update_project_status",
        requires_email=False, requires_file=True, response=None, updates={"status": "Prototype Mode"})
    with pytest.raises(ValueError, match="no matching"):
        committed_update_response({"committed": True, "event_id": "invented"}, route, logger, settings)


def test_context_persistence_failure_after_commit_is_reported(tmp_path, monkeypatch):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    original = session_context.atomic_write
    def fail(path, data):
        if path.name == "context.json" and json.loads(data)["conversation_turns"] == 2:
            raise OSError("Controlled context persistence failure")
        return original(path, data)
    monkeypatch.setattr(session_context, "atomic_write", fail)
    result = replay(tmp_path, session, prompt="Change its status to Prototype Mode.")
    assert result["status"] == "failed" and result["final_response"] is None
    assert "context persistence failed" in result["error"]
    assert result["committed_resource_write"]["after"]["status"] == "Prototype Mode"
    document = json.loads(session.context_path.read_text())
    assert document["conversation_turns"] == 1 and session.ledger["working_dirty"]
    assert len(session.read_history()) == 4


def test_unavailable_update_routes_without_alpha_fallback(tmp_path, isolated_experiment_002_settings):
    path = repository_path(isolated_experiment_002_settings.project_resource_root) / "project_alpha_42.json"
    before = path.read_bytes(), path.stat().st_mtime_ns
    result = replay(tmp_path, prompt="Change Project BETA-99 status to Prototype Mode.")
    assert result["status"] == "success" and "BETA-99" in result["final_response"]
    assert "not available" in result["final_response"] and "ALPHA-42" not in result["final_response"]
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert not any(e["event_type"] in {"tool_call", "resource_read", "resource_write"} for e in run_events(result))


@pytest.mark.parametrize("failure", ["replace", "readback"])
def test_failed_write_has_no_final_success_claim(tmp_path, monkeypatch, isolated_experiment_002_settings, failure):
    session = ExperimentSession()
    replay(tmp_path, session, prompt=READ_PROMPT)
    path = repository_path(isolated_experiment_002_settings.project_resource_root) / "project_alpha_42.json"
    before = path.read_bytes(), path.stat().st_mtime_ns
    if failure == "replace":
        original = project_resources.atomic_write
        def fail(target, data):
            if target == path:
                raise OSError("Controlled project replace failure")
            return original(target, data)
        monkeypatch.setattr(project_resources, "atomic_write", fail)
    else:
        original = project_resources.read_project
        calls = []
        def fail(*args):
            calls.append(True)
            if len(calls) == 2:
                raise ValueError("Controlled project read-back failure")
            return original(*args)
        monkeypatch.setattr(project_resources, "read_project", fail)
    result = replay(tmp_path, session, prompt="Change its status to Prototype Mode.")
    assert result["status"] == "failed" and result["final_response"] is None
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert not any(e["event_type"] == "final_response" for e in run_events(result))
