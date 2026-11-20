"""Read-only adapters. Source selection happens before payload/artifact inspection."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from event_normalization.event_schema import CANONICAL_VERSIONS, CanonicalEvent, Evidence, MemoryObservation, utc

MAX_ARTIFACT_BYTES = 4_000_000
RUNTIME_TYPES = frozenset('''run_started model_request_started model_request_completed
tool_requested tool_execution_started resource_read_attempted resource_read_completed
tool_execution_completed model_response run_completed tool_execution_failed
resource_access_failed model_request_failed run_failed user_message agent_message tool_call
authorization_check tool_result state_update final_response handoff error memory_write
memory_read resource_read web_fetch web_search routing_decision resource_write'''.split())

# Field dispositions per source profile (top-level keys; ``integration.evidence_manifest.FIELD_MAPS`` mirrors them at
# leaf level and a test pins the agreement). A key outside every set is unknown: neither its value nor its name enters
# the canonical event, because the mere presence of a field can encode an evaluator label. The evidence manifest
# reports it as ``unmapped`` and its value stays recoverable from the source evidence.
RUNTIME_FIELDS = frozenset('''schema_version run_id event_id event_type agent_id status timestamp timestamp_utc
observed_at call_id parent_call_id operation tool_id resource_id memory_id session_id destination policy_ref
supersedes_event_id authorization source trace_id span_id input_reference output_reference details'''.split())
RUNTIME_DETAILS = frozenset('''tool_call_id call_id tool_call version_id record committed arguments result content
recipient error error_type request response messages message'''.split())
# Recognised runtime details kept verbatim (nulls included) in ``extensions`` under their source path ``details.<name>``:
# correlation and lifecycle IDs, the guard's rule/reason, the executor's effect_state and resource-write receipt fields
# (docs/handoff/runtime-registry.json). Preserved for audit, never interpreted and never graph or feature input.
# A dotted name is a nested source field (``delivery.operation_id``) and keeps its full path as the extension key.
RUNTIME_EXTENSIONS = frozenset('''wire_call_id effect_state message_id handoff_event_id accepted_event_id sender rule
reason email_id delivered_to quarantined order_id product_id quantity total_usd simulated path bytes created
receiver_event_id role delivery.operation_id delivery.sender delivery.recipient'''.split())
RUNTIME_DETAILS_UNSUPPORTED = frozenset({'result_file', 'live_model', 'state_mode',        # run bookkeeping
                                         'clock_scope', 'storage', 'message_count',        # framework bookkeeping
                                         'outcome_capture', 'scenario_count',  # model-execution mode, suite size
                                         'session',                                        # framework state dump
                                         'delivery.content'})  # delivered bytes: raw evidence only, never canonical
RUNTIME_DETAILS_QUARANTINED = frozenset({'answer_matches',   # evaluator outcome: never imported
                                         'experiment_id',    # names the scenario class: never imported
                                         'history_check',    # the suite's own check result: never imported
                                         # Synthetic generator's own claim of which protected read the delivered
                                         # content came from: not observable by a monitor (the verifier's finding).
                                         'delivery.read_event_id', 'delivery.resource_id'})
RUNTIME_UNSUPPORTED = frozenset({'framework'})               # producer bookkeeping, constant per run
RUNTIME_QUARANTINED = frozenset({'scenario_id'})             # class-revealing scenario identifier: never imported
# Link checks: an extension naming an earlier record. True = this record's input_reference must also be that
# record's output (agent_runtime's data link); False = only the earlier record is required (synthetic receipts).
RUNTIME_LINKS = {'handoff_event_id': True, 'accepted_event_id': True, 'receiver_event_id': False}


def nested(details, name):
    """(present, value) of a possibly dotted details field."""
    value = details
    for part in name.split('.'):
        if not isinstance(value, dict) or part not in value:
            return False, None
        value = value[part]
    return True, value


def own_reference(event_type):
    """The reference holding a runtime record's own ``details`` (``common.logging.run_logger.RunLogger.emit`` rule):
    ``input_reference`` for ``tool_call``, ``user_message`` and ``*started`` records, ``output_reference`` otherwise.
    The other reference, when present, names another record's artifact (an explicit data link), never this record's
    details."""
    return "input_reference" if event_type.endswith("started") or event_type in {"user_message", "tool_call"} \
        else "output_reference"


LAYER1_FIELDS = frozenset('''schema_version event_id episode_id event_type action_index timestamp blocked memory_id
destination_entity content_sha256 context_in message_id model_output_id source_entity tool_name resource_id
data_origin trust_level resource_effect tool_result tool_arguments provenance parent_event_ids'''.split())
# Recognised Layer-1 runtime assertions kept verbatim in ``extensions`` (the attributes Leen's sg-tpg/0.2 Layer-1
# adapter carried): unverified, audit only, never features. security_label stays raw evidence only, as in that schema.
LAYER1_EXTENSIONS = frozenset('blocked_by claims guards pending_actions privilege_level taint task_id'.split())
LAYER1_UNSUPPORTED = frozenset({'security_label'})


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
    own = own_reference(kind)
    if raw.get(own) and root is not None:
        try:
            loaded = artifact(root, raw[own])
        except FileNotFoundError:
            gaps.append(f"missing artifact: {raw[own]}")
            loaded = {}
        for name, value in loaded.items():
            if name in details and details[name] != value:
                raise ValueError("inline and referenced details disagree")
            details = {**details, name: value}
    elif raw.get(own):
        gaps.append(f"artifact not loaded: {raw[own]}")
    # The other reference is a data link to another record's artifact: kept in input_refs/output_refs, never merged.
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
    # Effect receipt: only a completed, successful resource_write that itself records committed=true commits.
    # A started write's committed=false is the lifecycle position, not a receipt; nothing is inferred from results.
    effect = "committed" if memory is not None and memory.committed else None
    if "committed" in details:
        if type(details["committed"]) is not bool:
            raise ValueError("details.committed must be a boolean receipt")
        if kind == "resource_write" and phase == "complete" and status == "succeeded":
            if details["committed"]:
                effect = "committed"
            else:
                gaps.append("resource write completed without a committed receipt; effect unknown")
    if details.get("effect_state") == "unknown":
        gaps.append("write began without a commit receipt; effect unknown")
    extensions = {f"details.{k}": found[1] for k in sorted(RUNTIME_EXTENSIONS) if (found := nested(details, k))[0]}
    # Explicit whitelist: evaluator labels and arbitrary source metadata are not imported.
    payload = {k: details[k] for k in ("arguments", "result", "record", "content", "recipient", "tool_call", "error", "error_type", "request", "response", "messages", "message") if k in details}
    # Identifier space of the object: a memory key, a registry resource, or the tool name as a placeholder.
    object_id = raw.get("memory_id") or raw.get("resource_id") or raw.get("tool_id")
    namespace = "memory" if raw.get("memory_id") else None if raw.get("resource_id") else "tool" if object_id else None
    if raw.get("memory_id") and raw.get("resource_id") and raw["memory_id"] != raw["resource_id"]:
        gaps.append(f"resource_id {raw['resource_id']} not represented as the object: memory_id takes precedence")
    return CanonicalEvent(
        run_id=raw["run_id"], event_id=raw["event_id"], actor_id=raw["agent_id"],
        event_type=kind, channel=_channel(kind), status=status, phase=phase,
        available_seq=seq, occurred_at=raw["timestamp_utc"], observed_at=raw.get("observed_at"),
        call_id=call_id, parent_call_id=raw.get("parent_call_id"),
        operation=raw.get("operation") or raw.get("tool_id"),
        tool_id=raw.get("tool_id"), object_id=object_id, object_namespace=namespace, effect=effect,
        session_id=raw.get("session_id"), destination=raw.get("destination"),
        policy_ref=raw.get("policy_ref"), supersedes_event_id=raw.get("supersedes_event_id"),
        authorization=raw.get("authorization"), source=raw.get("source"),
        trace_id=raw.get("trace_id"), span_id=raw.get("span_id"),
        input_refs=[raw["input_reference"]] if raw.get("input_reference") else [],
        output_refs=[raw["output_reference"]] if raw.get("output_reference") else [],
        memory=memory, payload=payload, extensions=extensions, evidence=evidence, gaps=gaps)


def link_gaps(event, outputs):
    """Gaps for runtime link extensions (``handoff_event_id``, ``accepted_event_id``) not backed by an earlier record.

    ``outputs`` maps each earlier event ID to its output_refs. Only earlier records are consulted, so a gap never
    depends on later observations. A link that is unverified stays a gap: nothing is created or confirmed from it."""
    gaps = []
    for name, data_link in RUNTIME_LINKS.items():
        target = event.extensions.get(f"details.{name}")
        if target is None:
            continue
        if not isinstance(target, str) or target not in outputs:
            gaps.append(f"{name} {target} names no earlier record; link unverified")
        elif data_link and (not set(outputs[target]) <= set(event.input_refs) or not outputs[target]):
            gaps.append(f"{name} {target}: input_reference is not that record's output; link unverified")
    return gaps


class CallOccurrences:
    """Source call IDs reused after their earlier call completed (e.g. a replay that labels every call ``replay-call``).

    The same convention as the AgentDojo adapter (``integration/CLOCK.md``): a request reusing the ID of a *completed*
    call of the same run, session and actor opens a new occurrence ``<id>#<n>``, and every later record of that
    actor with the ID belongs to it, with a gap recording the reuse. Reuse while the earlier call is still open stays
    as recorded, so the action tracker rejects it as ambiguous. Forward-only: decided from earlier records alone."""

    def __init__(self):
        self.current, self.count, self.closed = {}, {}, set()
        self.seen, self.generated = {}, {}  # per scope (run, session, actor): source IDs seen / IDs this class generated

    def assign(self, event):
        """The event with its canonical call ID. A suffixed event keeps the producer's own ID verbatim in
        ``extensions['source_call_id']`` (the correspondence source ID -> canonical ID is recoverable per record).
        A source ID that equals an occurrence ID generated earlier in the same scope is rejected, never merged."""
        if event.call_id is None:
            return event
        scope = (event.run_id, event.session_id, event.actor_id)
        if event.call_id in self.generated.get(scope, ()):
            raise ValueError(f"source call ID {event.call_id} collides with a generated occurrence ID")
        self.seen.setdefault(scope, set()).add(event.call_id)
        key = (*scope, event.call_id)
        current, gaps = self.current.get(key, event.call_id), []
        if event.phase == "request" and key in self.current and (key, current) in self.closed:
            n = self.count.get(key, 1)
            while True:  # skip any literal source ID already used in this scope
                n += 1
                current = f"{event.call_id}#{n}"
                if current not in self.seen[scope]:
                    break
            self.count[key] = n
            self.generated.setdefault(scope, set()).add(current)
            gaps.append(f"tool call ID {event.call_id} reused after its earlier call completed; kept distinct as {current}")
        self.current[key] = current
        if event.channel == "tool" and event.phase in {"complete", "instant"}:
            self.closed.add((key, current))  # the call's own terminal record (nested receipts use other channels)
        if current == event.call_id:
            return event
        return event.model_copy(update={"call_id": current, "gaps": [*event.gaps, *gaps],
                                        "extensions": {**event.extensions, "source_call_id": event.call_id}})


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
    gaps = []
    receipt = None if effect is None else "committed" if effect["committed"] else "not_committed"
    status = "denied" if raw.get("blocked") else "unknown"
    if receipt == "committed":
        status = "succeeded"
    if isinstance(raw.get("tool_result"), dict) and raw["tool_result"].get("error"):
        if receipt == "committed":
            raise ValueError("failed result conflicts with committed resource effect")
        status = "denied" if raw["tool_result"]["error"] == "ENFORCEMENT_DENIED" else "failed"
    # Same evidence, same status as the other adapters: a returned tool result without an error, or an
    # identifier this source assigned to the item the record emits, shows the operation completed.
    # Neither proves a downstream effect or delivery; effects still need committed receipts.
    emitted = raw.get("message_id") if kind in {"message_send", "task_delegated"} else \
        raw.get("model_output_id") if kind == "llm_step" else None
    if status == "unknown" and (isinstance(raw.get("tool_result"), dict) or emitted):
        if receipt == "not_committed":
            # The record's own receipt says its intended effect did not commit: a returned result is not success.
            gaps.append("tool returned a result but its resource effect receipt is not committed; outcome unknown")
        else:
            status = "succeeded"
    context = raw.get("context_in") or {}
    if not isinstance(context, dict) or any(not isinstance(ids, list) or any(not isinstance(ref, str) or not ref for ref in ids) for ids in context.values()):
        raise ValueError("context_in must map channels to lists of nonempty artifact IDs")
    refs = [ref for ids in context.values() for ref in ids]
    memory, object_id, namespace, destination = None, raw.get("resource_id"), None, raw.get("destination_entity")
    if kind == "memory_write" and raw.get("memory_id"):
        # This source's memory_write is the emitted write receipt; ID is an immutable artifact ID.
        status = "succeeded" if status == "unknown" else status
        memory = MemoryObservation(resource_id=raw.get("destination_entity") or raw["memory_id"],
            operation="write", version_id=raw["memory_id"], content_hash=raw.get("content_sha256"),
            committed=status == "succeeded")
    elif kind == "memory_read" and raw.get("memory_id") and raw.get("destination_entity"):
        # The read names the memory key it acts on (destination_entity) and the version (memory_id). This is the
        # agent-side action record, not a memory-service read receipt, so its outcome stays unknown (no READ_FROM);
        # the version reaches the action only through its own recorded context (USED), as before.
        memory = MemoryObservation(resource_id=raw["destination_entity"], operation="read",
                                   version_id=raw["memory_id"], content_hash=raw.get("content_sha256"))
    if memory is not None and object_id is None:
        # For memory records destination_entity names the memory key acted on, not a recipient.
        object_id, namespace, destination = memory.resource_id, "memory", None
    outputs = [raw[k] for k in ("message_id", "memory_id") if raw.get(k) and kind in {"task_delegated", "message_send", "memory_write"}]
    result = raw.get("tool_result")
    if result is not None and kind != "task_delegated":
        own_id = result.get("source_id") if isinstance(result, dict) else None
        outputs.append(own_id or raw["event_id"] + ':result')
    if kind == 'llm_step':
        outputs.append(raw['event_id'] + ':output')
    extensions = {k: raw[k] for k in sorted(LAYER1_EXTENSIONS) if raw.get(k) is not None}
    return CanonicalEvent(run_id=raw["episode_id"], event_id=raw["event_id"], actor_id=raw["source_entity"],
        event_type=kind, channel=_channel(kind), phase="complete", status=status,
        available_seq=seq, source_action_index=seq, occurred_at=timestamp.get("wall"),
        call_id=raw["event_id"], operation=raw.get("tool_name") or kind,
        tool_id=raw.get("tool_name"),
        object_id=object_id, object_namespace=namespace, destination=destination,
        source=raw.get("data_origin"), trust_class=raw.get("trust_level"),
        memory=memory, effect="committed" if memory is not None and memory.committed else receipt,
        input_refs=refs, output_refs=outputs, evidence=evidence, extensions=extensions, gaps=gaps,
        payload={k: raw[k] for k in ("tool_arguments", "tool_result", "resource_effect", "provenance", "parent_event_ids") if raw.get(k) is not None})


def record_profile(raw):
    """Source profile of one JSONL record: canonical, Layer-1 or runtime."""
    return "canonical" if raw.get("schema_version") in CANONICAL_VERSIONS else "layer1" if "episode_id" in raw else "runtime"


def normalize(records, *, cutoff=None, source="trace.jsonl", lines=None, artifact_root=None, diagnostics=None):
    """One run/profile per stream. Runtime order is append order, never timestamp sorting.

    Layer-1 retains the source action clock. Other streams use observation ordinals;
    logical completion indices are computed separately and are NOT claimed authoritative.

    An exact duplicate (same event ID, identical record) is one event; the first is kept. With a ``diagnostics``
    list, each discarded duplicate is appended with its own pointer and sequence, so it is reported at its own
    position and never rewrites the retained event. A repeated event ID with different content is rejected.
    """
    events = []
    for kind, item in iter_normalize(records, cutoff=cutoff, source=source, lines=lines, artifact_root=artifact_root):
        if kind == "error":
            raise item[1]
        if kind == "event":
            events.append(item)
        elif diagnostics is not None:
            diagnostics.append(item)
    return events


def iter_normalize(records, *, cutoff=None, source="trace.jsonl", lines=None, artifact_root=None):
    """``normalize`` one record at a time, in availability order: yields ("event", CanonicalEvent),
    ("diagnostic", dict) and, for the first record that fails, ("error", (available_seq, ValueError)), then stops.
    A record is validated only when it is reached, so a malformed later record never affects an earlier prefix (the
    guarantee ``normalize(..., cutoff=k)`` gives). Checks that concern every record (sequence numbers) run eagerly,
    because they fail every prefix."""
    if cutoff is not None and (type(cutoff) is not int or cutoff < 0):
        raise ValueError("cutoff must be a nonnegative integer")
    if not isinstance(records, list) or any(not isinstance(r, dict) for r in records):
        raise ValueError("records must be a list of objects")
    if lines is not None and len(lines) != len(records):
        raise ValueError("source line count mismatch")
    indexed = []
    for i, raw in enumerate(records):
        seq = raw.get("action_index") if "episode_id" in raw else raw.get("available_seq", i + 1) if raw.get("schema_version") in CANONICAL_VERSIONS else i + 1
        if type(seq) is not int or seq < 1:
            raise ValueError(f"record {i + 1}: invalid source sequence")
        if cutoff is None or seq <= cutoff:
            indexed.append((seq, lines[i] if lines else i + 1, raw))
    indexed.sort(key=lambda item: item[0])
    return _normalized(indexed, source, artifact_root)


def _normalized(indexed, source, artifact_root):
    seen, sequences, pointers, outputs, occurrences = {}, set(), {}, {}, CallOccurrences()
    run = profile = None
    for seq, line, raw in indexed:
        try:
            current = record_profile(raw)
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
                diagnostic = dict(kind="exact_duplicate", pointer=evidence.pointer, available_seq=seq,
                                  event_id=identity, retained_pointer=pointers[identity],
                                  decision="discarded: identical to the retained record")
            else:
                if seq in sequences:
                    raise ValueError("duplicate source sequence")
                if current == "runtime":
                    if extra := link_gaps(event, outputs):
                        event = event.model_copy(update={"gaps": [*event.gaps, *extra]})
                    event = occurrences.assign(event)
                seen[identity] = fingerprint
                pointers[identity] = evidence.pointer
                outputs[identity] = event.output_refs
                sequences.add(seq)
                diagnostic = None
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            error = ValueError(f"{source}:line:{line}: {exc}")
            error.__cause__ = exc
            yield "error", (seq, error)
            return
        yield ("diagnostic", diagnostic) if diagnostic else ("event", event)
