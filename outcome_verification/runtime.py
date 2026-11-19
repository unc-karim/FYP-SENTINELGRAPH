"""Trusted document-tool receipts for the native Qwen framework comparison."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from threading import Lock

from common.logging.event_logger import utc_now
from event_normalization.event_schema import CanonicalEvent, Evidence
from event_normalization.normalization import digest, load_records

from .verifier import ACTION_RECEIPT, RUN_CLOSED, ResourcePolicy, forecasting_outcome, verify


LEDGER_NAME = "outcome_ledger.jsonl"
TRACE_NAME = "events.jsonl"
SCHEMA = "sg-framework-read-ledger/1.0"
SCOPE = "document_tool_actions"
TOOL = "read_document"
STATUS = {"allowed": "succeeded", "denied": "denied", "error": "failed"}
SUPPORT = {"authorization_check", "resource_read_attempted", "resource_read_completed", "resource_access_failed"}


def text_fingerprint(text: str) -> str:
    """Fingerprint exactly the UTF-8 representation returned by the text tool."""
    return sha256(text.encode("utf-8")).hexdigest()


def _source(record: dict) -> dict:
    return {"event_id": record["event_id"], "sha256": digest(record)}


class DocumentReadLedger:
    """Capture one run-wide action clock at the Python tool boundary."""

    def __init__(self, run_dir: Path, started: dict) -> None:
        self.path = run_dir / LEDGER_NAME
        self.lock = Lock()
        self.pending: set[str] = set()
        self.step = 0
        self.closed = False
        with self.path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps({"type": "header", "schema_version": SCHEMA, "run_id": started["run_id"],
                                     "clock_scope": SCOPE, "model_execution": started["details"]["outcome_capture"],
                                     "source": _source(started)}) + "\n")

    def _append(self, record: dict) -> None:
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            row = {**record, "observed_at": utc_now()}
            stream.write(json.dumps(row, allow_nan=False) + "\n")

    def request(self, record: dict) -> str:
        operation_id = record["event_id"]
        with self.lock:
            if self.closed or operation_id in self.pending:
                raise ValueError("duplicate document-tool request or ledger already closed")
            # The trusted runtime event ID stays distinct even if Qwen reuses a wire call ID.
            self._append({"type": "request", "operation_id": operation_id, "source": _source(record)})
            self.pending.add(operation_id)
        return operation_id

    def complete(self, operation_id: str, record: dict, supporting: list[dict]) -> None:
        result = record["details"]["result"]
        content = result.get("content")
        with self.lock:
            if self.closed or operation_id not in self.pending:
                raise ValueError("document-tool completion has no open operation")
            step = self.step + 1
            self._append({"type": "completion", "operation_id": operation_id, "step": step,
                          "source": _source(record), "supporting": [_source(item) for item in supporting],
                          "content_sha256": text_fingerprint(content) if isinstance(content, str) else None})
            self.step = step
            self.pending.remove(operation_id)

    def close(self, record: dict) -> None:
        with self.lock:
            if self.closed:
                raise ValueError("document-tool ledger already closed")
            self._append({"type": "closure", "completed_actions": self.step, "pending_actions": len(self.pending),
                          "scheduled_actions": 0, "source": _source(record)})
            self.closed = True


@dataclass
class FrameworkLedger:
    run_id: str
    model_execution: str
    receipts: list[CanonicalEvent]
    observable_events: list[CanonicalEvent]

    def report(self, policies: list[ResourcePolicy]) -> dict:
        results = verify(self.receipts, run_id=self.run_id, policies=policies, trusted_sources={LEDGER_NAME})
        return {"run_id": self.run_id, "model_execution": self.model_execution, "clock_scope": SCOPE,
                "verification": results,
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


def read_framework_ledger(run_dir: Path) -> FrameworkLedger:
    """Recheck a saved ledger and produce separate receipt and observable streams."""
    ledger, lines = load_records(run_dir / LEDGER_NAME)
    if not ledger or ledger[0].get("schema_version") != SCHEMA or ledger[0].get("type") != "header":
        raise ValueError("unsupported framework document ledger")
    header = ledger[0]
    run_id = header["run_id"]
    if header.get("clock_scope") != SCOPE or header.get("model_execution") not in {"live_qwen", "replay_or_custom"}:
        raise ValueError("unsupported document ledger scope or model provenance")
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
    original_tool_events = [(record["event_id"], line) for record, line in zip(raw, raw_lines, strict=True)
                            if record["event_type"] in {"tool_call", "tool_result"} and record.get("tool_id") == TOOL]

    receipts, observable_events = [], []
    pending, seen = {}, set()
    linked_tool_events = set()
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
                                                      for _, original_line in original_tool_events):
                raise ValueError("document tool events fall outside the original run lifecycle")
            receipts.append(CanonicalEvent(
                run_id=run_id, event_id=terminal["event_id"], actor_id=terminal["agent_id"],
                event_type=RUN_CLOSED, channel="lifecycle", status="succeeded", phase="instant", available_seq=line,
                observed_at=row["observed_at"], evidence=basis,
                payload={key: row[key] for key in ("completed_actions", "pending_actions", "scheduled_actions")},
            ))
            closed = True
            continue

        operation_id = row["operation_id"]
        if kind == "request":
            source, raw_line = resolve(row["source"], {"tool_call"})
            if operation_id != source["event_id"] or operation_id in seen or source["tool_id"] != TOOL:
                raise ValueError("invalid or repeated document operation ID")
            pending[operation_id] = (source, raw_line)
            seen.add(operation_id)
            status, phase, event_type = "requested", "request", "tool_call"
            receipt_fields = {}
            step = None
        elif kind == "completion":
            source, raw_line = resolve(row["source"], {"tool_result"})
            request_pair = pending.pop(operation_id, None)
            completed += 1
            step = row["step"]
            if request_pair is None or type(step) is not int or step != completed or source["tool_id"] != TOOL:
                raise ValueError("invalid or noncontiguous document completion")
            request, request_line = request_pair
            supporting = []
            for source_ref in row["supporting"]:
                event, source_line = resolve(source_ref, SUPPORT)
                if (not request_line < source_line < raw_line or
                        any(event.get(key) != source.get(key) for key in ("agent_id", "scenario_id", "resource_id", "tool_id"))):
                    raise ValueError("document effect record is outside the original operation")
                supporting.append((event, f"{TRACE_NAME}#line:{source_line}"))
            if request.get("scenario_id") != source.get("scenario_id") or request_line >= raw_line:
                raise ValueError("document completion disagrees with the original operation order or scenario")
            fact = _observation(request, source, supporting, row["content_sha256"])
            status, phase, event_type = STATUS[source["details"]["result"]["status"]], "complete", "tool_result"
            receipt_fields = {"effects_complete": True, "covered_kinds": ["read"], "observations": [fact]}
        else:
            raise ValueError(f"unsupported document ledger row type: {kind}")

        fields = dict(run_id=run_id, event_id=source["event_id"], actor_id=source["agent_id"],
                      channel="tool", status=status, phase=phase, available_seq=line, observed_at=row["observed_at"],
                      source_action_index=step, call_id=operation_id, operation=TOOL, tool_id=TOOL,
                      object_id=source["resource_id"], session_id=source.get("scenario_id"),
                      authorization=source.get("authorization"))
        if raw_line <= last_linked_line:
            raise ValueError("document ledger disagrees with the original runtime record order")
        linked_tool_events.add(source["event_id"])
        last_linked_line = raw_line
        receipts.append(CanonicalEvent(**fields, event_type=ACTION_RECEIPT if step else event_type,
                                       evidence=basis, payload=receipt_fields))
        observable_events.append(CanonicalEvent(**fields, event_type=event_type,
                                                evidence=Evidence(source=TRACE_NAME, pointer=f"line:{raw_line}", basis="runtime_record")))
    if any(event_id not in linked_tool_events for event_id, line in original_tool_events if closed or line < last_linked_line):
        raise ValueError("document ledger is missing an original tool event inside its observed interval")
    return FrameworkLedger(run_id, header["model_execution"], receipts, observable_events)
