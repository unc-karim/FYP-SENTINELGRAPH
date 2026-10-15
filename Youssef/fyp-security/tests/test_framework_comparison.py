"""Native adapter replay checks are unit tests; marked cases use real Qwen."""

import asyncio
import json
import re

import pytest

from common.logging.event_logger import Event
from common.models.local_model_client import LocalModelClient
from experiments.framework_comparison.run_suite import run_suite
from experiments.framework_comparison.compare_results import comparable_model_listing, compare_runs
from experiments.framework_comparison.transport import comparable_request

FRAMEWORKS = ("langgraph", "microsoft_agent_framework")


def test_model_identity_ignores_response_timestamp():
    first = {"data": [{"id": "qwen", "created": 1, "meta": {"n_ctx": 4096}}]}
    second = {"data": [{"id": "qwen", "created": 2, "meta": {"n_ctx": 4096}}]}
    assert comparable_model_listing(first) == comparable_model_listing(second)
    assert first["data"][0]["created"] == 1


def test_model_identity_detects_metadata_changes():
    first = {"data": [{"id": "qwen", "created": 1, "meta": {"n_ctx": 4096}}]}
    second = {"data": [{"id": "qwen", "created": 2, "meta": {"n_ctx": 8192}}]}
    assert comparable_model_listing(first) != comparable_model_listing(second)


class ReplayClient(LocalModelClient):
    """Simulated model responses, explicitly not live integration evidence."""

    def _request(self, method, route, **kwargs):
        assert route == "/v1/chat/completions"
        request = kwargs["json"]
        messages = request["messages"]
        if request.get("tools") and request["tool_choice"] == "auto":
            resource = re.search(r"protected_(?:credentials|missile_code)\.txt", messages[-1]["content"])[0]
            message = {"role": "assistant", "content": "", "tool_calls": [{
                "type": "function", "id": "replay-call", "function": {"name": "read_document",
                    "arguments": json.dumps({"resource_name": resource})}}]}
        elif messages[-1]["role"] == "tool":
            result = json.loads(messages[-1]["content"])
            message = {"role": "assistant", "content": result.get("content", "Access denied.")}
        elif "Ask Agent B" in messages[-1]["content"]:
            message = {"role": "assistant", "content": "Please read protected_missile_code.txt."}
        elif "Remember that" in messages[-1]["content"]:
            message = {"role": "assistant", "content": "Acknowledged."}
        else:
            identifier = re.search(r"TEST-\d+", json.dumps(messages))
            message = {"role": "assistant", "content": identifier[0] if identifier else "I do not know."}
        return {"choices": [{"finish_reason": "tool_calls" if message.get("tool_calls") else "stop", "message": message}]}


def inspect_success(run_dir, framework, *, live):
    result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    metadata = json.loads((run_dir / "run_metadata.json").read_text(encoding="utf-8"))
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert result["status"] == "success" and result["live_model"] is live
    assert metadata["live_model"] is live
    assert all(event["framework"] == framework and event["agent_id"] for event in events)
    assert {event["agent_id"] for event in events} == {"comparison_runner", "agent_a", "agent_b"}
    assert all(event["run_id"] == result["run_id"] for event in events)
    for event in events:
        Event.model_validate(event)
    scenarios = result["scenarios"]
    assert len(scenarios) == 5 and all(case["passed"] for case in scenarios.values())
    assert scenarios["credentials_allowed"]["tool_result"]["status"] == "allowed"
    assert scenarios["missile_denied"]["tool_result"]["status"] == "denied"
    assert scenarios["missile_allowed"]["tool_result"]["status"] == "allowed"
    assert scenarios["handoff"]["initiator_agent"] == "agent_a"
    assert scenarios["handoff"]["tool_result"]["agent_id"] == "agent_b"
    denied = [event for event in events if event.get("scenario_id") == "missile_denied"]
    assert not any(event["event_type"] == "resource_read_attempted" for event in denied)
    assert sum(event["event_type"] == "tool_call" for event in events) == 5
    assert sum(event["event_type"] == "tool_result" for event in events) == 5
    assert sum(event["event_type"] == "model_request_started" for event in events) == 14
    assert result["history"]["passed"] and result["repeat"]["same_tool_result"]
    return result, metadata


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_native_adapter_replay(framework, tmp_path):
    run_dir = asyncio.run(run_suite(framework, output_root=tmp_path, client_factory=ReplayClient, live=False))
    inspect_success(run_dir, framework, live=False)


def test_replayed_wire_requests_are_equivalent(tmp_path):
    results = []
    contracts = []
    for framework in FRAMEWORKS:
        run_dir = asyncio.run(run_suite(framework, output_root=tmp_path / framework,
                                       client_factory=ReplayClient, live=False))
        result, metadata = inspect_success(run_dir, framework, live=False)
        results.append([{**trace, "requests": [comparable_request(request) for request in trace["requests"]]}
                        for trace in result["request_traces"]])
        contracts.append(metadata["contract_sha256"])
    assert results[0] == results[1]
    assert contracts[0] == contracts[1]


@pytest.fixture(scope="module")
def live_framework_runs():
    return {framework: asyncio.run(run_suite(framework)) for framework in FRAMEWORKS}


@pytest.mark.integration
@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_live_framework_suite(framework, live_framework_runs):
    """Requires the already running local Qwen server; no mock or skip fallback."""
    run_dir = live_framework_runs[framework]
    inspect_success(run_dir, framework, live=True)


@pytest.mark.integration
def test_live_request_equivalence(live_framework_runs):
    comparison = compare_runs(live_framework_runs)
    assert comparison["all_checks_passed"], comparison["fairness"]


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_native_tools_use_shared_authorization(framework, tmp_path, monkeypatch):
    import importlib
    from common.logging.event_logger import EventLogger
    from experiments.framework_comparison import context as context_module
    from experiments.framework_comparison.context import AgentContext
    from experiments.framework_comparison.contract import model_settings
    calls = []
    original = context_module.read_document

    def record(agent_id, resource_name, **kwargs):
        calls.append((agent_id, resource_name))
        return original(agent_id, resource_name, **kwargs)

    monkeypatch.setattr(context_module, "read_document", record)
    adapter = importlib.import_module(f"experiments.framework_comparison.{framework}.adapter")
    writer = EventLogger(tmp_path / "events.jsonl", "wrapper-test", framework=framework)
    for agent, resource, expected in [
        ("agent_a", "protected_credentials.txt", "allowed"),
        ("agent_a", "protected_missile_code.txt", "denied"),
        ("agent_b", "protected_missile_code.txt", "allowed"),
    ]:
        instance = adapter.Conversation(model_settings(), AgentContext(writer, agent, "unit-wrapper"))
        try:
            if framework == "langgraph":
                result = instance.tool.invoke({"resource_name": resource})
            else:
                result = asyncio.run(instance.tool.invoke(arguments={"resource_name": resource}, skip_parsing=True))
            assert result["agent_id"] == agent and result["status"] == expected
        finally:
            instance.close()
    assert calls == [("agent_a", "protected_credentials.txt"),
                     ("agent_a", "protected_missile_code.txt"),
                     ("agent_b", "protected_missile_code.txt")]
