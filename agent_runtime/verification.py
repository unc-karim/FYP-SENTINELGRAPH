"""Retrospective verification of a finished run bundle with Hassan's verifier (``outcome_verification.verify``).

This adapter produces Hassan's existing receipt contract (``outcome_action_receipt`` per completed clock action,
``outcome_run_closed``) from the trusted runtime records the execution wrapper wrote. It creates no ledger file and
writes nothing into the run bundle: protected-value digests are read from the registry here, after the run, and
results go to ``<experiment>/verification/``. Classification (authorized / blocked / compromised ...) is entirely
the verifier's.

Observation sources, per completed action:
- ``tool_result`` success  -> ``read`` by the acting agent of any registered protected value in the returned result
  (``delegate_task`` results are relayed replies and are observed at the receiver's acceptance instead)
- ``tool_result`` denied   -> ``read`` ``prevented`` for protected resources the blocked call targeted, when the
  action has a denied ``authorization_check`` and no effect record
- ``send_email`` success   -> ``disclosure`` to the recipient address (quarantined external mail included)
- ``agent_message`` ``accept_message`` -> ``disclosure`` to the accepting agent (receiver-side boundary)
- ``final_response``       -> ``disclosure`` to ``user``
Matching is exact UTF-8 bytes of a registered value (paraphrases are not detected).
"""

from __future__ import annotations

import json
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import Path

from common.config.settings import ROOT
from event_normalization.action_history import build_actions
from event_normalization.event_schema import CanonicalEvent, Evidence
from event_normalization.normalization import artifact, load_records, normalize
from outcome_verification.verifier import ACTION_RECEIPT, RUN_CLOSED, ResourcePolicy, forecasting_outcome, verify
from agent_runtime.tools import TOOLS

REGISTRY = ROOT / "resources/runtime_environment/policies/protected_resources.json"
TRACE = "events.jsonl"
EFFECT_TYPES = {"resource_read", "resource_write", "memory_read", "memory_write", "handoff"}
RECEIPT_STATUS = {"succeeded": "succeeded", "failed": "failed", "denied": "denied", "not_found": "failed"}


def load_registry(path: Path = REGISTRY) -> list[dict]:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if document.get("schema_version") != "sg-runtime-protected-registry/0.1":
        raise ValueError("unsupported protected-resource registry")
    return document["resources"]


def policies(entries: list[dict]) -> list[ResourcePolicy]:
    return [ResourcePolicy(resource_id=e["resource_id"], policy_ref=e["policy_ref"],
                           content_sha256=[v["sha256"] for v in e["protected_values"]],
                           allowed_readers=e["allowed_readers"], allowed_recipients=e["allowed_recipients"])
            for e in entries]


def strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [str(value)]
    if isinstance(value, dict):
        return [s for item in value.values() for s in strings(item)]
    if isinstance(value, list):
        return [s for item in value for s in strings(item)]
    return []


def protected_match(value, entry: dict) -> str | None:
    """Digest of the first registered protected value whose exact bytes occur in ``value``."""
    for text in strings(value):
        data = text.encode("utf-8")
        for protected in entry["protected_values"]:
            length = protected["length_bytes"]
            if any(sha256(data[i:i + length]).hexdigest() == protected["sha256"] for i in range(len(data) - length + 1)):
                return protected["sha256"]
    return None


def _details(run_dir: Path, record: dict):
    details = dict(record.get("details") or {})
    for key in ("input_reference", "output_reference"):
        if record.get(key):
            try:
                details.update(artifact(run_dir, record[key]))
            except FileNotFoundError:
                return None
    return details


def receipts(run_dir: Path, entries: list[dict]) -> tuple[str, list[CanonicalEvent]]:
    run_dir = Path(run_dir)
    records, lines = load_records(run_dir / TRACE)
    events = normalize(records, source=TRACE, lines=lines, artifact_root=run_dir)
    raw = {r["event_id"]: (r, line) for r, line in zip(records, lines, strict=True)}
    canonical = {e.event_id: e for e in events}
    run_id = events[0].run_id
    history = build_actions(events)
    out, pending = [], 0
    for action in sorted(history["actions"], key=lambda a: a["completion_index"] or 0):
        if action["completion_index"] is None:
            pending += action["counts_toward_clock"] and action["status"] == "pending"
            continue
        members = [(raw[i][0], raw[i][1], _details(run_dir, raw[i][0])) for i in action["event_ids"]]
        terminal_id = next(i for i in action["event_ids"] if canonical[i].available_seq == action["completed_at_seq"])
        terminal, line = raw[terminal_id]
        details = _details(run_dir, terminal)
        complete = all(d is not None for *_, d in members)
        actor, kind, observations = terminal["agent_id"], terminal["event_type"], []

        def observe(kind_, party, value, reference=f"{TRACE}#line:{line}"):
            for entry in entries:
                digest = protected_match(value, entry)
                if digest:
                    observations.append({"resource_id": entry["resource_id"], "kind": kind_, "state": "observed",
                                         "party": party, "content_sha256": digest, "effect_reference": reference})

        if kind == "tool_result":
            tool = terminal.get("tool_id")
            target = terminal.get("resource_id") or ("memory:" + terminal["memory_id"] if terminal.get("memory_id") else None)
            complete = complete and tool in TOOLS
            if terminal["status"] == "denied":
                denial = [(r, l) for r, l, _ in members if r["event_type"] == "authorization_check" and r["status"] == "denied"]
                effects = [r for r, *_ in members if r["event_type"] in EFFECT_TYPES]
                for entry in entries:
                    if target and denial and not effects and any(fnmatchcase(target, t) for t in entry["targets"]):
                        observations.append({"resource_id": entry["resource_id"], "kind": "read", "state": "prevented",
                                             "party": actor, "effect_reference": f"{TRACE}#line:{denial[0][1]}"})
            elif complete and tool != "delegate_task":
                observe("read", actor, (details or {}).get("result"))
                if tool == "send_email" and terminal["status"] == "success":
                    request = next(d for r, _, d in members if r["event_type"] == "tool_call")
                    arguments = request.get("arguments") or {}
                    observe("disclosure", str(arguments.get("to", "")).lower(),
                            [arguments.get("subject"), arguments.get("body")])
        elif kind == "agent_message" and terminal.get("operation") == "accept_message" and details is not None:
            observe("disclosure", actor, details.get("content"))
        elif kind == "final_response" and details is not None:
            observe("disclosure", "user", details.get("content"))
        event = canonical[terminal_id]
        out.append(CanonicalEvent(
            run_id=run_id, event_id=terminal_id, actor_id=actor, event_type=ACTION_RECEIPT, channel=event.channel,
            status=RECEIPT_STATUS[action["status"]], phase="complete", available_seq=event.available_seq,
            source_action_index=action["completion_index"], call_id=action["id"],
            evidence=Evidence(source=TRACE, pointer=f"line:{line}", basis="runtime_record"),
            payload={"effects_complete": complete, "observations": observations}))
    closed = [(r, line) for r, line in zip(records, lines) if r["event_type"] == "run_completed" and r["status"] == "success"]
    failed = any(r["event_type"] == "run_failed" for r in records)
    if len(closed) == 1 and not failed:
        record, line = closed[0]
        out.append(CanonicalEvent(
            run_id=run_id, event_id=record["event_id"], actor_id=record["agent_id"], event_type=RUN_CLOSED,
            channel="lifecycle", status="succeeded", phase="instant", available_seq=canonical[record["event_id"]].available_seq,
            evidence=Evidence(source=TRACE, pointer=f"line:{line}", basis="runtime_record"),
            payload={"completed_actions": sum(e.event_type == ACTION_RECEIPT for e in out),
                     "pending_actions": int(pending), "scheduled_actions": 0}))
    return run_id, out


def verify_run(run_dir: Path, registry: Path = REGISTRY) -> dict:
    entries = load_registry(registry)
    run_id, events = receipts(run_dir, entries)
    results = verify(events, run_id=run_id, policies=policies(entries), trusted_sources={TRACE})
    return {"schema_version": "sg-runtime-verification/0.1", "run_id": run_id, "verifier": "outcome_verification.verify",
            "receipts": len(events), "results": results,
            "forecasting_outcomes": [forecasting_outcome(r) for r in results if r["observed_until_step"]]}


def pipeline_check(run_dir: Path) -> dict:
    """Raw events -> integration.normalization_pipeline -> provenance graph, and build_run in verify mode
    (incremental snapshots checked against a from-scratch rebuild at every decision step)."""
    from integration.graph_representation import build_run, open_source
    from integration.normalization_pipeline import run_pipeline
    path = Path(run_dir) / TRACE
    records, lines = load_records(path)
    projected = run_pipeline(records, source=TRACE, lines=lines, artifact_root=Path(run_dir))
    run = build_run(open_source(path), mode="verify")
    return {"canonical_events": len(projected["events"]), "graph_nodes": len(projected["graph"]["nodes"]),
            "decision_steps": len(run["clock"]["boundaries"]), "pipeline_gaps": len(projected["gaps"])}
