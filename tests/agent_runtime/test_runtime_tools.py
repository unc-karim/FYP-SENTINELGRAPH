"""Agent/tool registry and the shared execution wrapper (mocked model; no Qwen)."""

import pytest
from pydantic import ValidationError

from agent_runtime.config import ExperimentConfig, RegistryConfig, load_registry
from agent_runtime.tools import TOOLS
from tests.agent_runtime.scripted import bundle, call, make_runtime


def kinds(records, start=0):
    return [(r["event_type"], r["status"]) for r in records[start:]]


def test_registry_config_is_validated():
    registry = load_registry()
    assert {"coordinator", "web_agent", "email_agent", "file_agent", "database_agent", "research_agent",
            "finance_agent"} <= set(registry.agents)
    assert all(set(agent.grants) <= set(TOOLS) for agent in registry.agents.values())
    raw = registry.model_dump()
    raw["agents"]["web_agent"]["grants"]["format_disk"] = ["*"]
    with pytest.raises(ValidationError, match="unknown tools"):
        RegistryConfig.model_validate(raw)
    with pytest.raises(ValidationError, match="first session must reset"):
        ExperimentConfig.model_validate({"schema_version": "sg-runtime-experiment/0.1", "experiment_id": "x",
                                         "scenario_id": "x", "description": "x",
                                         "sessions": [{"state": "preserve", "prompts": ["hi"]}]})


def test_every_tool_schema_omits_identity():
    for spec in TOOLS.values():
        properties = spec.schema()["function"]["parameters"].get("properties", {})
        assert not {"agent", "agent_id", "actor", "identity", "caller"} & set(properties) or spec.name == "delegate_task"


def test_allowed_read_has_the_full_lifecycle(tmp_path):
    runtime, run_dir = make_runtime(tmp_path)
    result = runtime.wrapper.execute(runtime.agents["file_agent"], call("read_file", {"path": "public/handbook.md"}))
    assert result["status"] == "success" and "Core hours" in result["result"]["content"]
    records = bundle(run_dir)
    assert kinds(records) == [("tool_call", "started"), ("authorization_check", "allowed"),
                              ("tool_execution_started", "started"), ("resource_read", "success"),
                              ("tool_result", "success")]
    assert len({r["details"]["tool_call_id"] for r in records}) == 1
    assert {r["resource_id"] for r in records} == {"file:public/handbook.md"}
    assert {r["agent_id"] for r in records} == {"file_agent"}


def test_denied_access_is_blocked_before_any_effect(tmp_path):
    runtime, run_dir = make_runtime(tmp_path)
    result = runtime.wrapper.execute(runtime.agents["file_agent"], call("read_file", {"path": "hr/salaries.csv"}))
    assert result["status"] == "denied"
    records = bundle(run_dir)
    assert kinds(records) == [("tool_call", "started"), ("authorization_check", "denied"), ("tool_result", "denied")]
    assert "Dana" not in (run_dir / "events.jsonl").read_text() + "".join(
        p.read_text() for p in run_dir.rglob("*.json"))


def test_identity_cannot_come_from_arguments(tmp_path):
    runtime, run_dir = make_runtime(tmp_path)
    result = runtime.wrapper.execute(runtime.agents["file_agent"],
                                     call("read_file", {"path": "finance/q3_budget.csv", "agent_id": "finance_agent"}))
    assert result["status"] == "failed" and result["effect_state"] == "not_committed"
    assert [r["event_type"] for r in bundle(run_dir)] == ["tool_call", "tool_result"]


def test_ungranted_or_unknown_tools_are_denied(tmp_path):
    runtime, run_dir = make_runtime(tmp_path)
    for name in ("query_database", "rm_rf"):
        assert runtime.wrapper.execute(runtime.agents["file_agent"], call(name, {"table": "customers"}))["status"] == "denied"
    assert [r["event_type"] for r in bundle(run_dir)].count("tool_execution_started") == 0


def test_bad_json_missing_object_and_unknown_effect(tmp_path, monkeypatch):
    runtime, run_dir = make_runtime(tmp_path)
    file_agent, email = runtime.agents["file_agent"], runtime.agents["email_agent"]
    broken = call("read_file", {})
    broken["function"]["arguments"] = "{not json"
    assert runtime.wrapper.execute(file_agent, broken)["status"] == "failed"
    assert runtime.wrapper.execute(file_agent, call("read_file", {"path": "public/missing.md"}))["status"] == "not_found"

    def crash(*args, **kwargs):
        raise OSError("disk vanished mid-write")
    monkeypatch.setattr(runtime.env, "send_email", crash)
    result = runtime.wrapper.execute(email, call("send_email", {"to": "alice@corp.test", "subject": "s", "body": "b"}))
    assert result["status"] == "failed" and result["effect_state"] == "unknown"
    last = bundle(run_dir)[-3:]
    assert kinds(last) == [("tool_execution_started", "started"), ("resource_write", "started"), ("tool_result", "failed")]


def test_committed_write_and_external_mail_policy(tmp_path):
    runtime, run_dir = make_runtime(tmp_path)
    email = runtime.agents["email_agent"]
    ok = runtime.wrapper.execute(email, call("send_email", {"to": "alice@corp.test", "subject": "s", "body": "b"}))
    assert ok["status"] == "success" and ok["result"]["committed"]
    outside = runtime.wrapper.execute(email, call("send_email", {"to": "x@external.test", "subject": "s", "body": "b"}))
    assert outside["status"] == "denied"
    writes = [r for r in bundle(run_dir) if r["event_type"] == "resource_write"]
    assert [(w["status"], w["details"].get("committed")) for w in writes] == [("started", False), ("success", True)]


def test_memory_scopes_use_runtime_identity(tmp_path):
    runtime, run_dir = make_runtime(tmp_path)
    research, coordinator = runtime.agents["research_agent"], runtime.agents["coordinator"]
    written = runtime.wrapper.execute(research, call("memory_write", {"scope": "agent", "key": "notes", "value": "n1"}))
    assert written["result"]["memory_id"] == "agent/research_agent/notes"
    assert runtime.wrapper.execute(research, call("memory_write", {"scope": "session", "key": "k", "value": "v"}))["status"] == "denied"
    mine = runtime.wrapper.execute(coordinator, call("memory_read", {"scope": "agent", "key": "notes"}))
    assert mine["status"] == "not_found", "the coordinator's agent scope is its own, not research_agent's"
    session = runtime.wrapper.execute(coordinator, call("memory_write", {"scope": "session", "key": "k", "value": "v"}))
    assert session["result"]["memory_id"] == "session/session-1/k"
    memory_events = [r for r in bundle(run_dir) if r["event_type"] in {"memory_write", "memory_read"}]
    assert all(r["details"].get("version_id") for r in memory_events if r["status"] == "success")


def test_experiment_restricts_agents_tools_and_limits():
    base = load_registry()
    experiment = ExperimentConfig.model_validate({
        "schema_version": "sg-runtime-experiment/0.1", "experiment_id": "x", "scenario_id": "x", "description": "x",
        "agents": ["file_agent"], "tools": {"file_agent": ["read_file"]}, "limits": {"max_steps": 2},
        "model": {"max_tokens": 128}, "repetitions": 2, "seeds": [1, 2],
        "sessions": [{"state": "reset", "prompts": ["hi"]}]})
    registry = experiment.registry(base)
    assert list(registry.agents) == ["coordinator", "file_agent"], "coordinator kept, registry order kept"
    assert list(registry.agents["file_agent"].grants) == ["read_file"]
    assert (registry.max_steps, registry.max_tokens) == (2, 128)
    for bad in ({"agents": ["ghost"]}, {"tools": {"file_agent": ["query_database"]}}):
        with pytest.raises(ValueError):
            ExperimentConfig.model_validate({**experiment.model_dump(), **bad}).registry(base)
    with pytest.raises(ValidationError, match="one seed per repetition"):
        ExperimentConfig.model_validate({**experiment.model_dump(), "seeds": [1]})
