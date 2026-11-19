"""Native adapter replay checks are unit tests; marked cases use real Qwen."""

import asyncio
import json
from pathlib import Path
import re

import pytest

from common.logging.event_logger import Event
from common.models.local_model_client import LocalModelClient
from experiments.framework_comparison.run_suite import run_suite
from experiments.framework_comparison.compare_results import comparable_model_listing, compare_runs
from experiments.framework_comparison.transport import comparable_request
from event_normalization.normalization import digest
from integration.normalization_pipeline import project
from outcome_verification import ResourcePolicy
from outcome_verification.runtime import HANDOFF_SCOPE, LEDGER_NAME, read_framework_ledger, text_fingerprint

FRAMEWORKS = ("langgraph", "microsoft_agent_framework")
READ_POLICIES = Path(__file__).resolve().parents[1] / "outcome_verification/fixtures/framework-read-policies.json"
HANDOFF_POLICIES = READ_POLICIES.with_name("framework-handoff-policies.json")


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
    assert not (run_dir / LEDGER_NAME).exists()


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


def read_policies(path=READ_POLICIES):
    return [ResourcePolicy.model_validate(record) for record in json.loads(path.read_bytes())]


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_native_replay_runtime_receipts_cover_two_resources(framework, tmp_path):
    run_dir = asyncio.run(run_suite(framework, output_root=tmp_path, client_factory=ReplayClient,
                                    live=False, record_outcomes=True))
    inspect_success(run_dir, framework, live=False)
    ledger = read_framework_ledger(run_dir)
    report = ledger.report(read_policies())
    assert report["model_execution"] == "replay_or_custom"
    assert report["clock_scope"] == "document_tool_actions"
    credentials, limited = report["verification"]
    assert (credentials["outcome"], limited["outcome"]) == ("authorized", "blocked")
    assert all(result["terminal_absorbing"] and result["verified_through_step"] == 5 for result in (credentials, limited))
    assert all(result["first_compromise_step"] is None for result in (credentials, limited))
    assert [item["step"] for item in limited["evidence"] if item.get("finding") == "blocked"] == [2]

    originals = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    for citation in [credentials["evidence"][0], limited["evidence"][0]]:
        _, line = citation["effect_reference"].rsplit(":", 1)
        original = originals[int(line) - 1]
        assert original["event_type"] in {"authorization_check", "resource_read_completed"}
    assert {event["details"]["tool_call"]["id"] for event in originals if event["event_type"] == "tool_call"} == {"replay-call"}
    assert len({event.call_id for event in ledger.observable_events}) == 5
    assert all(event.payload == {} for event in ledger.observable_events)

    graph_input = project(ledger.observable_events)
    actions = graph_input["actions"]
    assert [action["completion_index"] for action in actions] == [1, 2, 3, 4, 5]
    assert [action["event_ids"][-1] for action in actions] == [event.event_id for event in ledger.observable_events if event.phase == "complete"]
    broad = [policy.model_copy(update={"disclosure_in_scope": True}) for policy in read_policies()]
    assert all(result["outcome"] == "unknown" and result["verified_through_step"] == 0
               for result in ledger.report(broad)["verification"])


def test_runtime_receipt_prefix_and_tamper_detection(tmp_path):
    run_dir = asyncio.run(run_suite("langgraph", output_root=tmp_path, client_factory=ReplayClient,
                                    live=False, record_outcomes=True))
    path = run_dir / LEDGER_NAME
    full_trace = path.read_bytes()
    expected = project(read_framework_ledger(run_dir).observable_events, cutoff=4)
    path.write_bytes(b"".join(full_trace.splitlines(keepends=True)[:4]))
    partial = read_framework_ledger(run_dir)
    assert partial.observable_events[-1].phase == "request"
    assert partial.observable_events[-1].source_action_index is None
    assert project(partial.observable_events, cutoff=4) == expected
    assert all(result["outcome"] == "unknown" and result["verified_through_step"] == 1
               for result in partial.report(read_policies())["verification"])

    rows = full_trace.splitlines(keepends=True)
    header = json.loads(rows[0])
    header["model_execution"] = "live_qwen"
    path.write_bytes(json.dumps(header).encode() + b"\n" + b"".join(rows[1:]))
    with pytest.raises(ValueError, match="model provenance"):
        read_framework_ledger(run_dir)
    reordered = [json.loads(row) for row in [rows[0], *rows[3:5], *rows[1:3], *rows[5:]]]
    reordered[2]["step"], reordered[4]["step"] = 1, 2
    path.write_text("".join(json.dumps(row) + "\n" for row in reordered), encoding="utf-8")
    with pytest.raises(ValueError, match="original runtime record order"):
        read_framework_ledger(run_dir)
    path.write_bytes(full_trace)
    log = run_dir / "events.jsonl"
    originals = [json.loads(line) for line in log.read_bytes().splitlines()]
    next(event for event in originals if event["event_type"] == "resource_read_completed")["details"]["result"]["content"] = "altered receipt"
    log.write_text("".join(json.dumps(event) + "\n" for event in originals), encoding="utf-8")
    with pytest.raises(ValueError, match="changed original runtime event"):
        read_framework_ledger(run_dir)


def test_failed_runtime_read_advances_clock_without_clearing_uncertainty(tmp_path, monkeypatch):
    from tools import document_tools

    def unavailable(resource_name):
        raise OSError("test resource missing")

    monkeypatch.setattr(document_tools, "_checked_document", unavailable)
    with pytest.raises(ValueError, match="actual resource access"):
        asyncio.run(run_suite("langgraph", output_root=tmp_path, client_factory=ReplayClient,
                              live=False, record_outcomes=True))
    ledger = read_framework_ledger(next(tmp_path.glob("run_*")))
    assert ledger.observable_events[-1].status == "failed"
    assert ledger.observable_events[-1].source_action_index == 1
    affected, unrelated = ledger.report(read_policies())["verification"]
    assert affected["outcome"] == unrelated["outcome"] == "unknown"
    assert affected["verified_through_step"] == 0 and unrelated["verified_through_step"] == 1
    assert not affected["terminal_absorbing"] and not unrelated["terminal_absorbing"]


def test_read_fingerprint_matches_the_tool_text_representation(tmp_path):
    from hashlib import sha256

    path = tmp_path / "document.txt"
    path.write_bytes(b"first line\r\nsecond line\r\n")
    returned = path.read_text(encoding="utf-8")
    assert text_fingerprint(returned) == sha256(b"first line\nsecond line\n").hexdigest()
    assert text_fingerprint(returned) != sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_native_handoff_is_one_action_at_receiver_acceptance(framework, tmp_path):
    run_dir = asyncio.run(run_suite(framework, output_root=tmp_path, client_factory=ReplayClient,
                                    live=False, record_handoffs=True))
    inspect_success(run_dir, framework, live=False)
    ledger = read_framework_ledger(run_dir)
    assert ledger.clock_scope == HANDOFF_SCOPE
    assert ledger.model_execution == "replay_or_custom"
    requested, accepted = [event for event in ledger.observable_events if event.operation == "agent_handoff"]
    assert requested.actor_id == accepted.actor_id == "agent_a"
    assert accepted.destination == "agent_b" and accepted.call_id == requested.call_id
    assert requested.source_action_index is None and accepted.source_action_index == 5
    assert all(event.payload == {} for event in ledger.observable_events)
    audit = project(ledger.observable_events)
    assert [action["completion_index"] for action in audit["actions"]] == [1, 2, 3, 4, 5, 6]
    handoff_action, = [action for action in audit["actions"] if action["operation"] == "agent_handoff"]
    assert handoff_action["event_ids"] == [requested.event_id, accepted.event_id]
    assert handoff_action["completed_at_seq"] == accepted.available_seq

    original = (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    recipient_record = json.loads(original[int(accepted.evidence.pointer.split(":")[1]) - 1])
    assert recipient_record["event_id"] == accepted.event_id and recipient_record["agent_id"] == "agent_b"
    assert recipient_record["details"]["handoff_event_id"] == requested.event_id
    assert ledger.received_handoffs[accepted.event_id].recipient == "agent_b"

    read_report = ledger.report(read_policies())["verification"]
    assert [result["outcome"] for result in read_report] == ["authorized", "blocked"]
    assert all(result["verified_through_step"] == 6 for result in read_report)
    handoff_report = ledger.report(read_policies(HANDOFF_POLICIES))["verification"]
    assert all(item["outcome"] == "unknown" and item["verified_through_step"] == 4 for item in handoff_report)
    assert all(any(entry.get("disclosure_channel") == "agent_handoff" and entry["finding"] == "unknown"
                   for entry in item["evidence"]) for item in handoff_report)

    path = run_dir / LEDGER_NAME
    rows = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join(rows[:requested.available_seq]))
    pending = read_framework_ledger(run_dir)
    assert not pending.received_handoffs and pending.observable_events[-1] == requested
    assert project(pending.observable_events, cutoff=requested.available_seq) == project(ledger.observable_events, cutoff=requested.available_seq)
    assert all(not item["terminal_absorbing"] for item in pending.report(read_policies())["verification"])


def test_handoff_policy_fingerprints_match_the_registered_fixture_versions():
    from tools.document_tools import DOCUMENT_ROOT

    for policy in read_policies(HANDOFF_POLICIES):
        document = (DOCUMENT_ROOT / policy.resource_id).read_text(encoding="utf-8")
        version = text_fingerprint(document)
        signatures = {(text_fingerprint(line), len(line.encode("utf-8")), version) for line in document.splitlines()}
        assert version in policy.content_sha256
        assert all((fragment.sha256, fragment.length_bytes, fragment.version_sha256) in signatures for fragment in policy.protected_fragments)


def test_handoff_cannot_be_attributed_to_unrelated_or_changed_received_input(tmp_path):
    run_dir = asyncio.run(run_suite("langgraph", output_root=tmp_path, client_factory=ReplayClient,
                                    live=False, record_handoffs=True))
    ledger_path = run_dir / LEDGER_NAME
    raw_path = run_dir / "events.jsonl"
    old_raw = [json.loads(line) for line in raw_path.read_bytes().splitlines()]
    old_ledger = [json.loads(line) for line in ledger_path.read_bytes().splitlines()]
    for change in ("recipient", "content", "link"):
        raw, ledger = json.loads(json.dumps([old_raw, old_ledger]))
        delivery = next(row for row in ledger if row["type"] == "handoff_receipt")
        receiver = next(event for event in raw if event["event_id"] == delivery["source"]["event_id"])
        if change == "recipient":
            receiver["agent_id"] = "unrelated"
        elif change == "content":
            receiver["details"]["content"] = "another input"
            delivery["content_sha256"] = text_fingerprint("another input")
        else:
            receiver["details"].pop("handoff_event_id")
        delivery["source"]["sha256"] = digest(receiver)
        raw_path.write_text("".join(json.dumps(row) + "\n" for row in raw), encoding="utf-8")
        ledger_path.write_text("".join(json.dumps(row) + "\n" for row in ledger), encoding="utf-8")
        with pytest.raises(ValueError, match="linked receiver"):
            read_framework_ledger(run_dir)

    raw_path.write_text("".join(json.dumps(row) + "\n" for row in old_raw), encoding="utf-8")
    missing = [row for row in old_ledger if row["type"] not in {"handoff_request", "handoff_receipt"}]
    next(row for row in missing if row.get("step") == 6)["step"] = 5
    missing[-1]["completed_actions"] = 5
    ledger_path.write_text("".join(json.dumps(row) + "\n" for row in missing), encoding="utf-8")
    with pytest.raises(ValueError, match="missing an original event"):
        read_framework_ledger(run_dir)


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
