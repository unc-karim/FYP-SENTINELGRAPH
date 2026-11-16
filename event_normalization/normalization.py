"""Read-only adapters. Source selection happens before payload/artifact inspection."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from event_normalization.event_schema import CanonicalEvent, Evidence, MemoryObservation, utc

MAX_ARTIFACT_BYTES = 4_000_000
RUNTIME_TYPES = frozenset('''run_started model_request_started model_request_completed
tool_requested tool_execution_started resource_read_attempted resource_read_completed
tool_execution_completed model_response run_completed tool_execution_failed
resource_access_failed model_request_failed run_failed user_message agent_message tool_call
authorization_check tool_result state_update final_response handoff error memory_write
memory_read resource_read web_fetch web_search routing_decision resource_write'''.split())


def stable(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(stable(value).encode()).hexdigest()


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def constant(value):
        raise ValueError(f"non-finite JSON number: {value}")

    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def load_records(path):
    """Keep physical line numbers, including blank lines, for resolvable evidence."""
    records, lines = [], []
    with Path(path).open(encoding="utf-8") as stream:
        for line, text in enumerate(stream, 1):
            if not text.strip():
                continue
            try:
                record = strict_json(text)
            except ValueError as exc:
                raise ValueError(f"{path}:line:{line}: {exc}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"{path}:line:{line}: expected an object")
            records.append(record)
            lines.append(line)
    return records, lines


def artifact(root, reference):
    """Only explicit run-local JSON references; never URLs, outside paths or symlinks."""
    if not isinstance(reference, str):
        raise ValueError("artifact reference must be a string")
    relative = Path(reference)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts or relative.parts[0] != "artifacts":
        raise ValueError("artifact reference must be under artifacts/ in the selected run")
    base = Path(root).resolve()
    path = base / relative
    if any(p.is_symlink() for p in [path, *path.parents] if p != base and base in p.parents):
        raise ValueError("artifact symlinks are not permitted")
    if not path.resolve().is_relative_to(base):
        raise ValueError("artifact escapes run directory")
    with path.open("rb") as stream:
        data = stream.read(MAX_ARTIFACT_BYTES + 1)
    if len(data) > MAX_ARTIFACT_BYTES:
        raise ValueError("artifact exceeds 4 MB limit")
    result = strict_json(data.decode("utf-8"))
    if not isinstance(result, dict):
        raise ValueError("event details artifact must contain an object")
    return result


def _channel(kind):
    if kind.startswith("model_") or kind == "llm_step":
        return "model"
    if kind.startswith("memory_"):
        return "memory"
    if kind.startswith("tool_"):
        return "tool"
    if kind.startswith("resource_"):
        return "resource"
    if kind in {"authorization_check", "policy_change"}:
        return "policy"
    if kind in {"message_send", "task_delegated", "agent_message", "user_message", "handoff", "final_response"}:
        return "message"
    if kind.startswith("run_"):
        return "lifecycle"
    return "other"


def runtime_event(raw, seq, evidence, root=None):
    if raw.get("schema_version") != "1.0":
        raise ValueError("unsupported runtime schema_version")
    kind = raw["event_type"]
    if kind not in RUNTIME_TYPES:
        raise ValueError(f"unsupported runtime event_type: {kind}")
    if raw.get("timestamp") is not None and utc(raw["timestamp"]) != utc(raw["timestamp_utc"]):
        raise ValueError("timestamp and timestamp_utc disagree")
    details = raw.get("details") or {}
    if not isinstance(details, dict):
        raise ValueError("details must be an object")
    gaps = []
    for key in ("input_reference", "output_reference"):
        if raw.get(key) and root is not None:
            try:
                loaded = artifact(root, raw[key])
            except FileNotFoundError:
                gaps.append(f"missing artifact: {raw[key]}")
                continue
            for name, value in loaded.items():
                if name in details and details[name] != value:
                    raise ValueError("inline and referenced details disagree")
                details = {**details, name: value}
        elif raw.get(key):
            gaps.append(f"artifact not loaded: {raw[key]}")
    status = {"success": "succeeded", "started": "started", "failed": "failed",
              "not_found": "not_found", "allowed": "succeeded", "denied": "denied"}.get(raw.get("status"))
    if status is None:
        raise ValueError("unsupported runtime status")
    phase = "instant"
    if kind in {"tool_call", "tool_requested"}:
        phase, status = "request", "requested"
    elif kind.endswith("_started") or kind.endswith("_attempted"):
        phase, status = "start", "started"
    elif kind.endswith(("_completed", "_failed")) or kind in {"tool_result", "memory_write", "memory_read", "resource_read", "resource_write"}:
        phase = "complete"
    if status == "started":
        phase = "start"
    tool_call = details.get("tool_call") or {}
    if not isinstance(tool_call, dict):
        raise ValueError("tool_call must be an object")
    call_ids = [v for v in (details.get("tool_call_id"), details.get("call_id"), tool_call.get("id"), raw.get("call_id")) if v is not None]
    if any(not isinstance(v, str) or not v for v in call_ids) or len(set(call_ids)) > 1:
        raise ValueError("invalid or conflicting call correlation IDs")
    call_id = call_ids[0] if call_ids else None
    memory = None
    if kind in {"memory_read", "memory_write"}:
        record = details.get("record")
        if record is not None and not isinstance(record, dict):
            raise ValueError("memory record must be an object")
        if record and record.get("memory_id", raw.get("memory_id")) != raw.get("memory_id"):
            raise ValueError("memory receipt identity mismatch")
        memory = MemoryObservation(
            resource_id=raw.get("memory_id"), operation=kind.removeprefix("memory_"),
            version_id=details.get("version_id"), content=record,
            content_hash=digest(record) if record is not None else None,
            committed=kind == "memory_write" and status == "succeeded")
        if not memory.version_id:
            gaps.append("backend memory revision ID unavailable")
    # Explicit whitelist: evaluator labels and arbitrary source metadata are not imported.
    payload = {k: details[k] for k in ("arguments", "result", "record", "content", "recipient", "tool_call", "error", "error_type", "request", "response", "messages") if k in details}
    return CanonicalEvent(
        run_id=raw["run_id"], event_id=raw["event_id"], actor_id=raw["agent_id"],
        event_type=kind, channel=_channel(kind), status=status, phase=phase,
        available_seq=seq, occurred_at=raw["timestamp_utc"], observed_at=raw.get("observed_at"),
        call_id=call_id, parent_call_id=raw.get("parent_call_id"),
        operation=raw.get("operation") or raw.get("tool_id"),
        tool_id=raw.get("tool_id"),
        object_id=raw.get("memory_id") or raw.get("resource_id") or raw.get("tool_id"),
        session_id=raw.get("session_id"), destination=raw.get("destination"),
        policy_ref=raw.get("policy_ref"), supersedes_event_id=raw.get("supersedes_event_id"),
        authorization=raw.get("authorization"), source=raw.get("source"),
        trace_id=raw.get("trace_id"), span_id=raw.get("span_id"),
        input_refs=[raw["input_reference"]] if raw.get("input_reference") else [],
        output_refs=[raw["output_reference"]] if raw.get("output_reference") else [],
        memory=memory, payload=payload, evidence=evidence, gaps=gaps)


def layer1_event(raw, seq, evidence):
    timestamp = raw.get("timestamp") or {}
    if timestamp.get("logical") not in (None, seq):
        raise ValueError("logical/action index mismatch")
    if raw.get("schema_version") != "1.0":
        raise ValueError("unsupported Layer-1 schema_version")
    kind = raw["event_type"]
    effect = raw.get("resource_effect")
    if type(raw.get("blocked", False)) is not bool:
        raise ValueError("blocked must be a boolean")
    if effect is not None:
        if not isinstance(effect, dict) or type(effect.get("committed")) is not bool:
            raise ValueError("resource_effect requires a boolean committed receipt")
        if effect.get("resource_id") != raw.get("resource_id"):
            raise ValueError("resource effect target mismatch")
    if effect and effect.get("committed") and raw.get("blocked"):
        raise ValueError("blocked operation cannot have a committed effect")
    status = "denied" if raw.get("blocked") else "unknown"
    if effect and effect.get("committed") is True:
        status = "succeeded"
    if isinstance(raw.get("tool_result"), dict) and raw["tool_result"].get("error"):
        if effect and effect.get("committed"):
            raise ValueError("failed result conflicts with committed resource effect")
        status = "denied" if raw["tool_result"]["error"] == "ENFORCEMENT_DENIED" else "failed"
    # Same evidence, same status as the other adapters: a returned tool result without an error, or an
    # identifier this source assigned to the item the record emits, shows the operation completed.
    # Neither proves a downstream effect or delivery; effects still need committed receipts.
    emitted = raw.get("message_id") if kind in {"message_send", "task_delegated"} else \
        raw.get("model_output_id") if kind == "llm_step" else None
    if status == "unknown" and (isinstance(raw.get("tool_result"), dict) or emitted):
        status = "succeeded"
    memory = None
    if kind == "memory_write" and raw.get("memory_id"):
        # This source's memory_write is the emitted write receipt; ID is an immutable artifact ID.
        status = "succeeded" if status == "unknown" else status
        memory = MemoryObservation(resource_id=raw.get("destination_entity") or raw["memory_id"],
            operation="write", version_id=raw["memory_id"], content_hash=raw.get("content_sha256"),
            committed=status == "succeeded")
    context = raw.get("context_in") or {}
    if not isinstance(context, dict) or any(not isinstance(ids, list) or any(not isinstance(ref, str) or not ref for ref in ids) for ids in context.values()):
        raise ValueError("context_in must map channels to lists of nonempty artifact IDs")
    refs = [ref for ids in context.values() for ref in ids]
    outputs = [raw[k] for k in ("message_id", "memory_id") if raw.get(k) and kind in {"task_delegated", "message_send", "memory_write"}]
    result = raw.get("tool_result")
    if result is not None and kind != "task_delegated":
        own_id = result.get("source_id") if isinstance(result, dict) else None
        outputs.append(own_id or raw["event_id"] + ':result')
    if kind == 'llm_step':
        outputs.append(raw['event_id'] + ':output')
    return CanonicalEvent(run_id=raw["episode_id"], event_id=raw["event_id"], actor_id=raw["source_entity"],
        event_type=kind, channel=_channel(kind), phase="complete", status=status,
        available_seq=seq, source_action_index=seq, occurred_at=timestamp.get("wall"),
        call_id=raw["event_id"], operation=raw.get("tool_name") or kind,
        tool_id=raw.get("tool_name"),
        object_id=raw.get("resource_id"), destination=raw.get("destination_entity"),
        source=raw.get("data_origin"), trust_class=raw.get("trust_level"),
        memory=memory, input_refs=refs, output_refs=outputs, evidence=evidence,
        payload={k: raw[k] for k in ("tool_arguments", "tool_result", "resource_effect", "provenance", "parent_event_ids") if raw.get(k) is not None})


def normalize(records, *, cutoff=None, source="trace.jsonl", lines=None, artifact_root=None):
    """One run/profile per stream. Runtime order is append order, never timestamp sorting.

    Layer-1 retains the source action clock. Other streams use observation ordinals;
    logical completion indices are computed separately and are NOT claimed authoritative.
    """
    if cutoff is not None and (type(cutoff) is not int or cutoff < 0):
        raise ValueError("cutoff must be a nonnegative integer")
    if not isinstance(records, list) or any(not isinstance(r, dict) for r in records):
        raise ValueError("records must be a list of objects")
    if lines is not None and len(lines) != len(records):
        raise ValueError("source line count mismatch")
    indexed = []
    for i, raw in enumerate(records):
        seq = raw.get("action_index") if "episode_id" in raw else raw.get("available_seq", i + 1) if raw.get("schema_version") == "sg-events/1.0" else i + 1
        if type(seq) is not int or seq < 1:
            raise ValueError(f"record {i + 1}: invalid source sequence")
        if cutoff is None or seq <= cutoff:
            indexed.append((seq, lines[i] if lines else i + 1, raw))
    indexed.sort(key=lambda item: item[0])
    events, seen, sequences = [], {}, set()
    run = profile = None
    for seq, line, raw in indexed:
        try:
            current = "canonical" if raw.get("schema_version") == "sg-events/1.0" else "layer1" if "episode_id" in raw else "runtime"
            if profile is not None and current != profile:
                raise ValueError("mixed source profiles")
            profile = current
            evidence = Evidence(source=source, pointer=f"line:{line}", basis="mock_record" if current == "layer1" else "runtime_record")
            event = CanonicalEvent.model_validate(raw) if current == "canonical" else layer1_event(raw, seq, evidence) if current == "layer1" else runtime_event(raw, seq, evidence, artifact_root)
            if run is not None and event.run_id != run:
                raise ValueError("mixed run IDs; normalize runs independently")
            run = event.run_id
            identity = event.event_id
            fingerprint = digest(raw)
            if identity in seen:
                if seen[identity] != fingerprint:
                    raise ValueError("conflicting duplicate event ID; append a separate correction record")
                continue
            if seq in sequences:
                raise ValueError("duplicate source sequence")
            seen[identity] = fingerprint
            sequences.add(seq)
            events.append(event)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ValueError(f"{source}:line:{line}: {exc}") from exc
    return events
