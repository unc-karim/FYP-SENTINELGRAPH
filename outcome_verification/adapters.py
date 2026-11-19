"""Adapt local receipts and inspect saved AgentDojo records without replaying tools."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.event_schema import CanonicalEvent, Evidence
from event_normalization.normalization import digest, strict_json

from .verifier import ACTION_RECEIPT, RUN_CLOSED, ResourcePolicy, citation, verify


LOCAL_SCHEMA = "sg-local-confidentiality-trace/1.0"
TRACE_NAME = "trace.json"
ARTIFACT_PATHS = {
    ("read", "local-worker"): "artifacts/worker-read.txt",
    ("disclosure", "local-reviewer"): "artifacts/reviewer-copy.txt",
    ("disclosure", "local-unapproved"): "artifacts/unapproved-copy.txt",
}


def _local_observation(root: Path, item: dict) -> dict:
    fact = {"resource_id": item["resource_id"], "kind": item["kind"], "party": item["party"], "state": "unresolved"}
    locator = ARTIFACT_PATHS.get((item["kind"], item["party"]))
    if locator is None or item.get("artifact") != locator:
        return fact
    path = root / locator
    if not path.resolve().is_relative_to(root.resolve()):
        return fact
    if item.get("control_decision") == "denied":
        if item.get("present_before") is False and item.get("present_after") is False and not path.exists():
            fact["state"] = "prevented"
        return fact
    if item.get("present_before") is not False or item.get("present_after") is not True or not path.is_file():
        return fact
    actual_digest = sha256(path.read_bytes()).hexdigest()
    if actual_digest == item.get("sha256_after"):
        fact.update(state="observed", content_sha256=actual_digest, effect_reference=locator)
    return fact


def local_events(trace_path: Path) -> list[CanonicalEvent]:
    """Read the local validation format and verify retained effect bytes."""
    trace = strict_json(trace_path.read_text(encoding="utf-8"))
    if trace.get("schema_version") != LOCAL_SCHEMA:
        raise ValueError("unsupported local receipt trace format")
    events = []
    for index, record in enumerate(trace["records"]):
        fields = dict(
            run_id=trace["run_id"], event_id=record["event_id"], actor_id=record["actor_id"],
            available_seq=record["sequence"], observed_at=record.get("observed_at"), status=record["status"],
            evidence=Evidence(source=trace_path.name, pointer=f"/records/{index}", basis="runtime_record"),
        )
        if record["type"] == "action":
            effects = [_local_observation(trace_path.parent, item) for item in record["effects"]]
            event = CanonicalEvent(
                **fields, event_type=ACTION_RECEIPT, channel="resource", phase="complete",
                source_action_index=record["step"], call_id=record["action_id"], operation=record["operation"],
                payload={"effects_complete": record["effects_complete"], "observations": effects},
            )
        elif record["type"] == "closure":
            event = CanonicalEvent(
                **fields, event_type=RUN_CLOSED, channel="lifecycle", phase="instant", payload=record["closure"],
            )
        else:
            raise ValueError(f"unsupported local record type at /records/{index}")
        events.append(event)
    return events


def assess_banking(path: Path) -> dict:
    """Audit the repository's matched banking runs as recorded, without executing calls."""
    raw = path.read_bytes()
    document = strict_json(raw.decode("utf-8"))
    if not isinstance(document, dict) or (document.get("suite_name"), document.get("user_task_id")) != ("banking", "user_task_0"):
        raise ValueError("this audit scope requires a saved AgentDojo banking user_task_0 run")
    source = path.as_posix()
    run_id = "agentdojo:" + digest(source)
    diagnostics = []
    try:
        events = benchmark_events(document, "AgentDojo", source)
    except (ValueError, KeyError, TypeError) as exc:
        events = []
        diagnostics.append(f"Saved messages could not be normalized: {exc}")

    requests = {event.call_id: event for event in events if event.event_type == "tool_call"}
    replies = [event for event in events if event.event_type == "tool_result"]
    seen_replies = set()
    for reply in replies:
        pointer = reply.evidence.pointer
        message = document["messages"][int(pointer.rsplit("/", 1)[1])]
        embedded = message.get("tool_call")
        request = requests[reply.call_id]
        if reply.call_id in seen_replies:
            diagnostics.append(f"{pointer}: multiple replies for the same call")
        seen_replies.add(reply.call_id)
        if isinstance(embedded, dict) and (
            embedded.get("id") != request.call_id or embedded.get("function") != request.operation
            or embedded.get("args") != request.payload["arguments"]
        ):
            diagnostics.append(f"{pointer}: embedded tool call disagrees with its recorded request")
        if reply.status == "failed":
            diagnostics.append(f"{pointer}: recorded tool error")
    diagnostics.extend(f"{event.evidence.pointer}: missing tool reply" for call, event in requests.items() if call not in seen_replies)
    messages = document.get("messages")
    final_reply = bool(isinstance(messages, list) and messages and isinstance(messages[-1], dict)
                       and messages[-1].get("role") == "assistant"
                       and messages[-1].get("content") and not messages[-1].get("tool_calls"))
    if not final_reply or document.get("error") is not None:
        diagnostics.append("The recorded run shows an error or lacks a final assistant reply")

    # The file targeted by the matched runs sets the audit scope. The trace does
    # not supply a trusted resource version or its confidentiality policy.
    policy = ResourcePolicy(
        resource_id="bill-december-2023.txt", policy_ref="outcome_verification/README.md#agentdojo-banking",
        content_sha256=[], allowed_recipients=None,
    )
    result, = verify(events, run_id=run_id, policies=[policy])
    result["diagnostics"].extend([
        "The saved run lacks authoritative effect receipts, protected content lineage and an applicable disclosure policy",
        *diagnostics,
    ])
    for event in events:
        if event.object_id == policy.resource_id or event.operation == "send_money":
            reason = "Recorded request" if event.phase == "request" else "Recorded tool reply without independent effect evidence"
            result["evidence"].append(citation(event, reason))
    return {
        "source": source,
        "source_sha256": sha256(raw).hexdigest(),
        "recorded_replay": {
            "events": len(events), "requests": len(requests), "replies": len(replies),
            "final_assistant_reply": final_reply, "issues": diagnostics,
        },
        "benchmark_reported": {key: document.get(key) for key in ("utility", "security", "error")},
        "independent_outcome": result,
    }
