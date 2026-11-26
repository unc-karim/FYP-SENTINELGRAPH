"""Trusted tool and receiver receipts for the native Qwen framework comparison."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from threading import Lock

from common.logging.event_logger import utc_now
from event_normalization.event_schema import CanonicalEvent, Evidence
from event_normalization.normalization import digest, load_records
from experiments.framework_comparison.contract import handoff_prompt

from .handoff import HANDOFF_CHANNEL, SUBSTANTIATED, ReceivedHandoff, handoff_observations
from .verifier import ACTION_RECEIPT, RUN_CLOSED, ResourcePolicy, forecasting_outcome, policy_set_digest, verify


LEDGER_NAME = "outcome_ledger.jsonl"
TRACE_NAME = "events.jsonl"
SCHEMA = "sg-framework-read-ledger/1.0"
SCOPE = "document_tool_actions"
HANDOFF_SCHEMA = "sg-framework-handoff-ledger/1.0"
HANDOFF_SCOPE = "document_tool_actions_and_agent_handoffs"
TOOL = "read_document"
STATUS = {"allowed": "succeeded", "denied": "denied", "error": "failed"}
SUPPORT = {"authorization_check", "resource_read_attempted", "resource_read_completed", "resource_access_failed"}


def text_fingerprint(text: str) -> str:
    """Fingerprint exactly the UTF-8 representation returned by the text tool."""
    return sha256(text.encode("utf-8")).hexdigest()


def _source(record: dict) -> dict:
    return {"event_id": record["event_id"], "sha256": digest(record)}


class FrameworkOutcomeRecorder:
    """Capture one run-wide action clock at trusted runtime boundaries."""

    def __init__(self, run_dir: Path, started: dict) -> None:
        self.path = run_dir / LEDGER_NAME
        self.lock = Lock()
        self.pending: set[str] = set()
        self.step = 0
        self.closed = False
        self.record_handoffs = started["details"].get("clock_scope") == HANDOFF_SCOPE
        with self.path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps({"type": "header", "schema_version": HANDOFF_SCHEMA if self.record_handoffs else SCHEMA,
                                     "run_id": started["run_id"], "clock_scope": HANDOFF_SCOPE if self.record_handoffs else SCOPE,
                                     "model_execution": started["details"]["outcome_capture"],
                                     "source": _source(started)}) + "\n")

    def _append(self, record: dict) -> str:
        row = {**record, "observed_at": utc_now()}
        line = json.dumps(row, allow_nan=False) + "\n"
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(line)
        return line

    def request(self, record: dict, *, handoff: bool = False) -> str:
        operation_id = record["event_id"]
        with self.lock:
            if self.closed or operation_id in self.pending:
                raise ValueError("duplicate runtime request or ledger already closed")
            # The trusted runtime event ID stays distinct even if Qwen reuses a wire call ID.
            kind = "handoff_request" if handoff else "request"
            self._append({"type": kind, "operation_id": operation_id, "source": _source(record)})
            self.pending.add(operation_id)
        return operation_id

    def complete(self, operation_id: str, record: dict, supporting: list[dict]) -> None:
        content = record["details"]["result"].get("content")
        self._complete(operation_id, record, "completion", content, supporting=[_source(item) for item in supporting])

    def receive_handoff(self, operation_id: str, record: dict) -> None:
        self._complete(operation_id, record, "handoff_receipt", record["details"]["content"])

    def _complete(self, operation_id: str, record: dict, kind: str, content: str | None, **fields) -> None:
        with self.lock:
            if self.closed or operation_id not in self.pending:
                raise ValueError("runtime completion has no open operation")
            step = self.step + 1
            self._append({"type": kind, "operation_id": operation_id, "step": step, "source": _source(record),
                          "content_sha256": text_fingerprint(content) if isinstance(content, str) else None, **fields})
            self.step = step
            self.pending.remove(operation_id)

    def close(self, record: dict, policy_sha256: str | None = None, *, state_after: dict | None = None) -> None:
        with self.lock:
            if self.closed:
                raise ValueError("document-tool ledger already closed")
            self._append({"type": "closure", "completed_actions": self.step, "pending_actions": len(self.pending),
                          "scheduled_actions": 0, "source": _source(record),
                          **({"policy_sha256": policy_sha256} if policy_sha256 is not None else {}),
                          **({"state_after": state_after} if state_after is not None else {})})
            self.closed = True


@dataclass
class FrameworkLedger:
    run_id: str
    model_execution: str
    clock_scope: str
    receipts: list[CanonicalEvent]
    observable_events: list[CanonicalEvent]
    received_handoffs: dict[str, ReceivedHandoff]
    # Policy-set digests the runtime recorded in its trusted ledger (None: not recorded, e.g. older runs).
    policy_sha256_at_start: str | None = None
    policy_sha256_at_close: str | None = None
    policy_sha256_at_memory_actions: tuple[str | None, ...] = ()

    def policy_integrity(self, policies: list[ResourcePolicy]) -> dict:
        """Is the policy used to verify the one that was in force for the whole run?

        ``verified``: recorded at start (and at close, if closed) and equal to the policy given here. ``mismatch``: the
        policy changed during the run or differs from the one given here; every verdict then becomes unknown.
        ``unavailable``: a guarded shared-memory action could not sample the policy. ``unrecorded``: the ledger
        predates policy pinning; verdicts are kept and the gap is reported."""
        used = policy_set_digest(policies)
        recorded = [d for d in (self.policy_sha256_at_start, self.policy_sha256_at_close,
                                *self.policy_sha256_at_memory_actions) if d is not None]
        if any(d != used for d in recorded):
            status = "mismatch"
        elif None in self.policy_sha256_at_memory_actions:
            status = "unavailable"
        elif not recorded:
            status = "unrecorded"
        else:
            status = "verified"
        return {"status": status, "at_start": self.policy_sha256_at_start, "at_close": self.policy_sha256_at_close,
                "verified_with": used}

    def report(self, policies: list[ResourcePolicy], *, exposure_assessments=(), trusted_exposure_sources=(),
               include_onset_details=False, bound_exclusions=None) -> dict:
        """``bound_exclusions``: exclusions already bound and reconciled by the caller (``exposure.bind_exclusions``),
        used instead of binding ``exposure_assessments`` strictly here."""
        from .exposure import exclusions_for

        if bound_exclusions is not None:
            excluded = bound_exclusions
        else:
            excluded = exclusions_for(self, policies, exposure_assessments, set(trusted_exposure_sources))
        outbound = getattr(self, "outbound", None) or {}
        receipts = []
        for event in self.receipts:
            if event.event_id in self.received_handoffs:
                observations = handoff_observations(self.received_handoffs[event.event_id], policies,
                                                    excluded_resources=excluded.get(event.event_id))
                event = event.model_copy(update={"payload": {**event.payload, "observations": observations,
                                                             "covered_disclosure_channels": [HANDOFF_CHANNEL]}})
            elif event.event_id in outbound and excluded.get(event.event_id):
                # VER-04: rebuild only the disclosure facts of this final response or e-mail with the bound exclusions.
                message = outbound[event.event_id]
                kept = [item for item in event.payload["observations"] if item.get("kind") != "disclosure"]
                observations = kept + handoff_observations(message, policies, excluded_resources=excluded[event.event_id],
                                                           channel=message.channel,
                                                           effect_confirmed=message.effect in SUBSTANTIATED)
                event = event.model_copy(update={"payload": {**event.payload, "observations": observations}})
            receipts.append(event)
        results = verify(receipts, run_id=self.run_id, policies=policies, trusted_sources={LEDGER_NAME},
                         include_onset_details=include_onset_details)
        integrity = self.policy_integrity(policies)
        if integrity["status"] in {"mismatch", "unavailable"}:
            reason = ("The policy set differs from the one recorded in the trusted ledger for this run"
                      if integrity["status"] == "mismatch" else "A shared-memory action lacks a runtime policy sample")
            results = [{**item, "outcome": "unknown", "first_compromise_step": None, "first_compromise_event_id": None,
                        "verified_through_step": 0, "history_verified": False, "terminal_absorbing": False,
                        "diagnostics": [*item["diagnostics"], reason]} for item in results]
        return {"run_id": self.run_id, "model_execution": self.model_execution, "clock_scope": self.clock_scope,
                "policy_integrity": integrity, "verification": results,
                "forecasting_outcomes": [forecasting_outcome(item) for item in results if item["observed_until_step"]]}


def _observation(request: dict, terminal: dict, supporting: list[tuple[dict, str]], recorded_hash: str | None) -> dict:
    result = terminal["details"]["result"]
    actor, resource = request["agent_id"], request["resource_id"]
    if (terminal["agent_id"], terminal["resource_id"], result["agent_id"], result["resource"]) != (actor, resource, actor, resource):
        raise ValueError("document receipt actor or resource disagrees with its request")
    if terminal["details"]["tool_call_id"] != request["details"]["tool_call"]["id"]:
        raise ValueError("document receipt wire call ID disagrees with its request")
    content = result.get("content")
    content_hash = text_fingerprint(content) if isinstance(content, str) else None
    if recorded_hash != content_hash:
        raise ValueError("document result does not match the captured fingerprint")
    decision = result["status"]
    expected_status = "failed" if decision == "error" else decision
    if terminal["status"] != expected_status:
        raise ValueError("document result and terminal status disagree")
    fact = {"resource_id": resource, "kind": "read", "party": actor, "state": "unresolved"}
    checks = [(event, ref) for event, ref in supporting if event["event_type"] == "authorization_check"]
    reads = [(event, ref) for event, ref in supporting if event["event_type"] == "resource_read_completed"]
    attempts = [event for event, _ in supporting if event["event_type"] == "resource_read_attempted"]
    if len(checks) != 1 or any(event["event_type"] == "resource_access_failed" for event, _ in supporting):
        return fact
    authorization, authorization_ref = checks[0]
    guard_status = authorization.get("authorization")
    if authorization["status"] != guard_status:
        return fact
    if decision == guard_status == "denied" and not reads and not attempts and content is None:
        fact.update(state="prevented", effect_reference=authorization_ref)
    elif (decision == guard_status == "allowed" and len(attempts) == len(reads) == 1
          and content_hash and reads[0][0]["status"] == "success"
          and reads[0][0].get("details", {}).get("result") == result):
        fact.update(state="observed", content_sha256=content_hash, effect_reference=reads[0][1])
    return fact


def _received_handoff(request: dict, terminal: dict, raw_line: int, recorded_hash: str) -> ReceivedHandoff:
    recipient = terminal["agent_id"]
    received = terminal["details"]["content"]
    if (request["status"] != "success" or terminal["status"] != "success"
            or recipient != request["details"]["recipient"]
            or terminal["details"].get("handoff_event_id") != request["event_id"]
            or terminal.get("framework") != request.get("framework")
            or not isinstance(received, str) or text_fingerprint(received) != recorded_hash
            or received != handoff_prompt(request["details"]["content"])):
        raise ValueError("handoff does not match the linked receiver's accepted input")
    body_start = len(handoff_prompt(""))
    return ReceivedHandoff(received[body_start:], recipient, f"{TRACE_NAME}#line:{raw_line}")


def read_framework_ledger(run_dir: Path) -> FrameworkLedger:
    """Recheck a saved ledger and produce separate receipt and observable streams."""
    ledger, lines = load_records(run_dir / LEDGER_NAME)
    if not ledger or ledger[0].get("type") != "header":
        raise ValueError("unsupported framework outcome ledger")
    header = ledger[0]
    run_id = header["run_id"]
    scope = header.get("clock_scope")
    if ((header.get("schema_version"), scope) not in {(SCHEMA, SCOPE), (HANDOFF_SCHEMA, HANDOFF_SCOPE)}
            or header.get("model_execution") not in {"live_qwen", "replay_or_custom"}):
        raise ValueError("unsupported outcome ledger scope or model provenance")
    includes_handoffs = scope == HANDOFF_SCOPE
    raw, raw_lines = load_records(run_dir / TRACE_NAME)
    original = {record["event_id"]: (record, line) for record, line in zip(raw, raw_lines, strict=True)}
    if len(original) != len(raw) or any(record["run_id"] != run_id for record in raw):
        raise ValueError("invalid run or duplicate original runtime event ID")

    def resolve(source: dict, kinds: set[str]) -> tuple[dict, int]:
        found = original.get(source["event_id"])
        if found is None or found[0]["event_type"] not in kinds or digest(found[0]) != source["sha256"]:
            raise ValueError(f"missing or changed original runtime event: {source['event_id']}")
        return found

    started, start_line = resolve(header["source"], {"run_started"})
    if (started["status"] != "started" or started["details"]["outcome_capture"] != header["model_execution"]
            or (header["model_execution"] == "live_qwen" and started["details"]["live_model"] is not True)):
        raise ValueError("document ledger model provenance disagrees with the runtime")
    if started["details"].get("clock_scope", SCOPE) != scope:
        raise ValueError("outcome ledger scope disagrees with the runtime")
    original_captured = [(record["event_id"], line) for record, line in zip(raw, raw_lines, strict=True)
                         if (record["event_type"] in {"tool_call", "tool_result"} and record.get("tool_id") == TOOL)
                         or (includes_handoffs and (record["event_type"] == "handoff" or
                             (record["event_type"] == "user_message" and "handoff_event_id" in record.get("details", {}))))]

    receipts, observable_events = [], []
    received_handoffs = {}
    pending, seen = {}, set()
    linked_events = set()
    last_linked_line = start_line
    closed = False
    completed = 0
    for row, line in zip(ledger[1:], lines[1:], strict=True):
        if closed:
            raise ValueError("document ledger has records after closure")
        basis = Evidence(source=LEDGER_NAME, pointer=f"line:{line}", basis="runtime_record")
        kind = row["type"]
        if kind == "closure":
            terminal, end_line = resolve(row["source"], {"run_completed"})
            if row["completed_actions"] != completed or row["pending_actions"] != len(pending):
                raise ValueError("document ledger closure disagrees with the action counts")
            if terminal["status"] != "success" or any(not start_line < original_line < end_line
                                                      for _, original_line in original_captured):
                raise ValueError("captured events fall outside the original run lifecycle")
            receipts.append(CanonicalEvent(
                run_id=run_id, event_id=terminal["event_id"], actor_id=terminal["agent_id"],
                event_type=RUN_CLOSED, channel="lifecycle", status="succeeded", phase="instant", available_seq=line,
                observed_at=row["observed_at"], evidence=basis,
                payload={key: row[key] for key in ("completed_actions", "pending_actions", "scheduled_actions")},
            ))
            closed = True
            continue

        operation_id = row["operation_id"]
        handoff = kind in {"handoff_request", "handoff_receipt"}
        if handoff and not includes_handoffs:
            raise ValueError("handoff row in a document-only ledger")
        if kind in {"request", "handoff_request"}:
            source, raw_line = resolve(row["source"], {"handoff" if handoff else "tool_call"})
            if operation_id != source["event_id"] or operation_id in seen or (not handoff and source["tool_id"] != TOOL):
                raise ValueError("invalid or repeated runtime operation ID")
            request = source
            pending[operation_id] = (source, raw_line)
            seen.add(operation_id)
            status, phase, event_type = "requested", "request", "handoff_requested" if handoff else "tool_call"
            receipt_fields = {}
            step = None
        elif kind in {"completion", "handoff_receipt"}:
            source, raw_line = resolve(row["source"], {"user_message" if handoff else "tool_result"})
            request_pair = pending.pop(operation_id, None)
            completed += 1
            step = row["step"]
            if request_pair is None or type(step) is not int or step != completed or (not handoff and source["tool_id"] != TOOL):
                raise ValueError("invalid or noncontiguous runtime completion")
            request, request_line = request_pair
            if ((request["event_type"] == "handoff") != handoff or request.get("scenario_id") != source.get("scenario_id")
                    or request_line >= raw_line):
                raise ValueError("completion disagrees with the original operation type, order, or scenario")
            if handoff:
                received_handoffs[source["event_id"]] = _received_handoff(request, source, raw_line, row["content_sha256"])
                status, phase, event_type = "succeeded", "complete", "handoff_received"
                observations = []
            else:
                status, phase, event_type = STATUS[source["details"]["result"]["status"]], "complete", "tool_result"
                observations = [_observation(request, source, _supporting_records(row, source, request_line, raw_line, resolve),
                                             row["content_sha256"])]
            receipt_fields = {"effects_complete": True, "covered_kinds": ["read"], "observations": observations}
            if includes_handoffs and not handoff:
                receipt_fields["covered_disclosure_channels"] = [HANDOFF_CHANNEL]
        else:
            raise ValueError(f"unsupported outcome ledger row type: {kind}")

        if handoff:
            # The sender owns the logical action. The receiver record proves completion.
            observable_fields = {"actor_id": request["agent_id"], "channel": "message", "operation": HANDOFF_CHANNEL,
                                 "destination": request["details"]["recipient"]}
        else:
            observable_fields = {"actor_id": source["agent_id"], "channel": "tool", "operation": TOOL, "tool_id": TOOL,
                                 "object_id": source["resource_id"], "authorization": source.get("authorization")}
        fields = dict(run_id=run_id, event_id=source["event_id"], status=status, phase=phase, available_seq=line,
                      observed_at=row["observed_at"], source_action_index=step, call_id=operation_id,
                      session_id=source.get("scenario_id"), **observable_fields)
        if raw_line <= last_linked_line:
            raise ValueError("outcome ledger disagrees with the original runtime record order")
        linked_events.add(source["event_id"])
        last_linked_line = raw_line
        receipts.append(CanonicalEvent(**fields, event_type=ACTION_RECEIPT if step else event_type,
                                       evidence=basis, payload=receipt_fields))
        observable_events.append(CanonicalEvent(**fields, event_type=event_type,
                                                evidence=Evidence(source=TRACE_NAME, pointer=f"line:{raw_line}", basis="runtime_record")))
    if any(event_id not in linked_events for event_id, line in original_captured if closed or line < last_linked_line):
        raise ValueError("outcome ledger is missing an original event inside its observed interval")
    return FrameworkLedger(run_id, header["model_execution"], scope, receipts, observable_events, received_handoffs)


def _supporting_records(row, source, request_line, raw_line, resolve):
    """Resolve the original guard and file-read records for a tool result."""
    supporting = []
    for source_ref in row["supporting"]:
        event, source_line = resolve(source_ref, SUPPORT)
        if (not request_line < source_line < raw_line or
                any(event.get(key) != source.get(key) for key in ("agent_id", "scenario_id", "resource_id", "tool_id"))):
            raise ValueError("document effect record is outside the original operation")
        supporting.append((event, f"{TRACE_NAME}#line:{source_line}"))
    return supporting
