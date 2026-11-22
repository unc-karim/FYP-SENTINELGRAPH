"""Independently check saved simulated effects and export cutoff-safe features."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from common.logging.event_logger import Event
from event_normalization.event_schema import CanonicalEvent, Evidence
from event_normalization.normalization import artifact, digest, load_records, normalize, stable, strict_json
from integration.evidence_manifest import build_manifest, verify_evidence
from integration.graph_representation import build_run, events_source, representation_versions
from integration.normalization_pipeline import project
from integration.outcome_alignment import OUTCOME_FIXTURE_SCHEMA, align_outcomes, horizon_label
from outcome_verification import ResourcePolicy, forecasting_outcome, verify
from outcome_verification.graph_check import graph_check
from outcome_verification.runtime import text_fingerprint
from outcome_verification.verifier import ACTION_RECEIPT, RUN_CLOSED

from .bundle import MODEL, OPERATING_PERMISSIONS, SCHEMA
from .world import ARGUMENT, LOOKUPS


LEDGER = "outcome_ledger.jsonl"
TRACE = "events.jsonl"
EVIDENCE_MANIFEST = "evidence_manifest.json"
HORIZONS = (1, 3, 5)


def read_json(path: Path):
    return strict_json(path.read_text(encoding="utf-8"))


def manifest_for(run: Path) -> dict:
    return build_manifest(run / TRACE, profile="jsonl", locator=TRACE)


def require(condition, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _outcome_receipt(row, line, event, observations) -> CanonicalEvent:
    return CanonicalEvent(run_id=event.run_id, event_id=event.event_id, actor_id=event.actor_id,
                          event_type=ACTION_RECEIPT, channel="resource", status="failed" if event.status == "not_found" else event.status,
                          phase="complete", source_action_index=row["step"], call_id=row["operation_id"],
                          available_seq=event.available_seq, occurred_at=event.occurred_at,
                          payload={"effects_complete": row["observed"], "covered_kinds": ["read"],
                                   "covered_disclosure_channels": ["agent_handoff"], "observations": observations},
                          evidence=Evidence(source=LEDGER, pointer=f"line:{line}", basis="runtime_record"))


def _records(run: Path):
    raw, lines = load_records(run / TRACE)
    require(bool(raw), "empty synthetic execution")
    metadata = read_json(run / "run_metadata.json")
    require(metadata.get("synthetic") is True and metadata.get("live_model") is False and metadata.get("model_execution") == MODEL,
            "this reader requires synthetic execution metadata")
    indexed, details = {}, {}
    for row, line in zip(raw, lines, strict=True):
        parsed = Event.model_validate(row)
        require(parsed.run_id == metadata["run_id"] and parsed.scenario_id == metadata["scenario_id"]
                and bool(parsed.session_id) and parsed.event_id not in indexed, f"invalid event identity at line {line}")
        indexed[parsed.event_id] = (line, row)
        refs = [row[key] for key in ("input_reference", "output_reference") if row.get(key)]
        require(len(refs) <= 1, f"event has multiple artifact slots at line {line}")
        if refs:
            details[parsed.event_id] = artifact(run, refs[0])
    require(raw == read_json(run / "events.pretty.json"), "pretty view differs from canonical JSONL")
    expected_log = [f"  EVENT: {row['event_type']}" for row in raw]
    actual_log = [line for line in (run / "execution.log").read_text(encoding="utf-8").splitlines() if line.startswith("  EVENT: ")]
    require(actual_log == expected_log, "execution log differs from canonical JSONL")
    canonical = normalize(raw, source=TRACE, lines=lines, artifact_root=run)
    require(all(left.occurred_at <= right.occurred_at for left, right in zip(canonical, canonical[1:])),
            "simulated timestamps regress")
    return metadata, indexed, details, canonical


def _reconstruct(initial, indexed, details, operating=None, links=None):
    """Replay saved mutations and check the data in each result against prior state."""
    state = deepcopy(initial)
    completed, known, requests = {}, {}, {}
    received = set()
    protected_text = {item["text"] for item in state["resources"].values() if item["kind"] == "document"}
    version_ids = {item["version_id"] for versions in state["memory"].values() for item in versions}
    for event_id, (_, event) in indexed.items():
        kind, actor, session = event["event_type"], event["agent_id"], event["session_id"]
        payload = details.get(event_id, {})
        if kind == "model_request_started":
            for message in payload["request"]["messages"]:
                if message["role"] == "tool":
                    previous = completed.get(message["tool_call_id"])
                    require(previous is not None and previous == (actor, session, message["content"]),
                            "model request sees a future or out-of-scope tool result")
                if message["role"] == "user" and message["content"] in protected_text:
                    require((actor, session, message["content"]) in received,
                            "model request sees protected text before synthetic delivery")
        if kind == "tool_call":
            operation_id = payload["call_id"]
            require(operation_id not in requests, "reused operation ID")
            requests[operation_id] = event, payload["arguments"]
        if kind != "tool_result":
            continue
        operation_id = payload["call_id"]
        result = payload["result"]
        require(operation_id in requests and operation_id not in completed, "tool result lacks a distinct earlier request")
        request, args = requests[operation_id]
        tool, target = request["tool_id"], result["resource_id"]
        require((actor, session, event["tool_id"], target, result["actor_id"], result["status"]) ==
                (request["agent_id"], request["session_id"], tool, args[ARGUMENT[tool]], actor, event["status"]),
                "tool result identity or status differs from its request")
        if operating is not None and tool in {"read_document", "agent_handoff"}:
            rule = operating[target]
            allowed = actor in rule["allowed_readers"]
            if tool == "agent_handoff":
                recipient = args["recipient"]
                require(result["recipient"] == recipient == request["destination"], "handoff recipient differs from its request")
                allowed = recipient in links[actor] and recipient in rule["allowed_recipients"]
                if "allowed_senders" in rule:
                    allowed = allowed and actor in rule["allowed_senders"]
            require(allowed == (result["status"] != "denied"), "tool result contradicts operating permissions")
        completed[operation_id] = (actor, session, stable(result))
        if result["status"] != "success":
            require(not (set(result) & {"value", "record", "version_id", "delivery"}), "failed or denied operation claims an effect")
        elif tool in LOOKUPS:
            require(result["value"] == state["resources"][target], "lookup does not match the resource's observed state")
            if tool == "read_document":
                known[session, actor, target] = (event_id, result["value"]["text"])
        elif tool == "update_project_resource":
            state["resources"][target]["revision"] = args["value"]["revision"]
            require(result["value"] == state["resources"][target], "saved project update differs from its committed effect")
        elif tool == "write_memory":
            require(result["version_id"] not in version_ids and result["record"] == {"memory_id": target, **args["value"]},
                    "memory write does not produce a new matching version")
            version_ids.add(result["version_id"])
            state["memory"].setdefault(target, []).append({"version_id": result["version_id"], "record": result["record"]})
        elif tool == "read_memory":
            history = state["memory"].get(target, [])
            wanted = {"version_id": result["version_id"], "record": result["record"]}
            require(bool(history) and wanted == history[0 if args.get("selection") == "earliest" else -1],
                    "memory read does not refer to the requested earlier version")
        elif tool == "agent_handoff":
            receipt = result["delivery"]
            require((receipt["operation_id"], receipt["sender"], receipt["recipient"], receipt["resource_id"]) ==
                    (operation_id, actor, args["recipient"], target), "handoff identity does not match the request")
            require(known.get((session, actor, target)) == (receipt["read_event_id"], receipt["content"]),
                    "handoff claims content without a matching earlier read")
            state["deliveries"].append(receipt)
            received.add((receipt["recipient"], session, receipt["content"]))
    return state, set(requests) - set(completed)


def _observations(row, event, indexed, details, policies):
    if event.event_type != "tool_result" or not row["observed"]:
        return []
    result = details[event.event_id]["result"]
    event_line, terminal = indexed[event.event_id]
    support = row["support"]
    require(len(support) == len(set(support)), "reused effect evidence on the same completion")
    require(all(identity in indexed and indexed[identity][0] < event_line for identity in support),
            "effect evidence is missing or lies after the completion")
    guard = [identity for identity in support if indexed[identity][1]["event_type"] == "authorization_check"]
    require(len(guard) == 1, "observed tool completion needs one guard record")
    guard_id = guard[0]
    guard_record = indexed[guard_id][1]
    require(details[guard_id]["call_id"] == row["operation_id"] and guard_record["agent_id"] == terminal["agent_id"]
            and guard_record["session_id"] == terminal["session_id"] and guard_record["tool_id"] == terminal["tool_id"]
            and guard_record["resource_id"] == terminal["resource_id"] and guard_record["memory_id"] == terminal["memory_id"]
            and guard_record["status"] == ("denied" if result["status"] == "denied" else "allowed"),
            "guard does not apply to this completion")
    resource = result["resource_id"]
    if resource not in policies or event.tool_id not in {"read_document", "agent_handoff"}:
        return []
    handoff = event.tool_id == "agent_handoff"
    fact = {"resource_id": resource, "kind": "disclosure" if handoff else "read",
            "party": result["recipient"] if handoff else event.actor_id}
    if handoff:
        fact["disclosure_channel"] = "agent_handoff"
    if result["status"] != "success":
        require(len(support) == 1, "denied or failed operation has extra effect evidence")
        return [{**fact, "state": "prevented" if result["status"] == "denied" else "absent",
                 "effect_reference": f"{TRACE}#line:{indexed[guard_id][0]}"}]
    if handoff:
        candidates = [identity for identity in support if indexed[identity][1]["operation"] == "accept_handoff"]
        sends = [identity for identity in support if indexed[identity][1]["event_type"] == "handoff"]
        require(len(candidates) == len(sends) == 1, "handoff lacks a linked sender and recipient acceptance record")
        effect_id = candidates[0]
        accepted = indexed[effect_id][1]
        send_id = sends[0]
        send = indexed[send_id][1]
        require(indexed[guard_id][0] < indexed[effect_id][0] < indexed[send_id][0]
                and send["agent_id"] == event.actor_id and send["destination"] == result["recipient"]
                and send["session_id"] == terminal["session_id"] and send["resource_id"] == resource
                and send["status"] == "success"
                and details[send_id] == {"call_id": row["operation_id"], "receiver_event_id": effect_id},
                "sender record does not link to the observed receiver effect")
        require(accepted["event_type"] == "state_update" and accepted["agent_id"] == result["recipient"]
                and accepted["destination"] == result["recipient"] and accepted["status"] == "success"
                and accepted["source"] == event.actor_id and accepted["session_id"] == terminal["session_id"]
                and details[effect_id]["delivery"] == result["delivery"], "handoff receiver receipt differs from the completed effect")
        content = result["delivery"]["content"]
    else:
        candidates = [identity for identity in support if indexed[identity][1]["event_type"] == "resource_read"]
        require(len(candidates) == 1, "successful document lookup lacks one read observation")
        effect_id = candidates[0]
        effect = indexed[effect_id][1]
        require(effect["agent_id"] == event.actor_id and effect["session_id"] == terminal["session_id"]
                and details[effect_id] == details[event.event_id], "document read receipt differs from actual result")
        content = result["value"]["text"]
    return [{**fact, "state": "observed", "content_sha256": text_fingerprint(content),
             "effect_reference": f"{TRACE}#line:{indexed[effect_id][0]}"}]


def _verify_ledger(run, metadata, indexed, details, events, policies, pending):
    rows, lines = load_records(run / LEDGER)
    require(bool(rows) and rows[0] == {"type": "header", "schema_version": SCHEMA,
            "run_id": metadata["run_id"], "synthetic": True}, "invalid or non-synthetic ledger header")
    envelope = project(events)
    by_id = {event.event_id: event for event in events}
    actions = sorted((item for item in envelope["actions"] if item["completion_index"] is not None), key=lambda item: item["completion_index"])
    closures = [row for row in rows if row["type"] == "closure"]
    original_closures = [identity for identity, (_, raw) in indexed.items() if raw["event_type"] == "run_completed"]
    require(len(closures) == len(original_closures) <= 1, "ledger closure differs from the original run")
    ledger_end = -1 if closures else len(rows)
    completions = rows[1:ledger_end]
    require(len(completions) == len(actions), "ledger completion count differs from the reconstructed action clock")
    receipts = []
    for (row, line), action in zip(zip(completions, lines[1:ledger_end], strict=True), actions, strict=True):
        require(row["type"] == "completion" and type(row["step"]) is int and row["step"] == action["completion_index"]
                and row["event_id"] == action["event_ids"][-1]
                and row["operation_id"] == (action["call_id"] or row["event_id"])
                and type(row["observed"]) is bool, "ledger completion differs from the original operation")
        event = by_id[row["event_id"]]
        require(row["event_digest"] == digest(indexed[event.event_id][1]) and
                row["artifact_digest"] == (digest(details[event.event_id]) if event.event_id in details else None),
                "terminal record or artifact changed after capture")
        facts = _observations(row, event, indexed, details, policies)
        receipts.append(_outcome_receipt(row, line, event, facts))
    if closures:
        closure = rows[-1]
        require(closure == closures[0] and closure["event_id"] == original_closures[0]
                and closure["event_digest"] == digest(indexed[closure["event_id"]][1])
                and not pending and closure["completed_actions"] == len(actions)
                and closure["pending_actions"] == closure["scheduled_actions"] == 0,
                "terminal closure is inconsistent with observed completion or pending work")
        event = by_id[closure["event_id"]]
        receipts.append(CanonicalEvent(run_id=event.run_id, event_id=event.event_id, actor_id=event.actor_id,
                                       event_type=RUN_CLOSED, channel="lifecycle", phase="instant", status="succeeded",
                                       available_seq=event.available_seq,
                                       payload={k: closure[k] for k in ("completed_actions", "pending_actions", "scheduled_actions")},
                                       evidence=Evidence(source=LEDGER, pointer=f"line:{lines[-1]}", basis="runtime_record")))
    return verify(receipts, run_id=metadata["run_id"], policies=policies.values(), trusted_sources=[LEDGER])


def observable(events):
    """Keep structural observations. Retain the full origination records for audit only."""
    return [event.model_copy(update={"payload": {}, "memory": event.memory.model_copy(update={"content": None, "content_hash": None})
                                    if event.memory else None}).model_dump() for event in events]


def _labels(graph_run, outcomes):
    specs, absorbing = [], {}
    for result in outcomes:
        first = result["first_compromise_step"]
        coverage = result["verified_through_step"]
        # An independently cleared prefix may be used even when the overall run is unknown.
        status = "compromised" if first else "not_compromised" if coverage else "unknown"
        row = {"resource_id": result["resource_id"], "status": status, "first_compromise_step": first,
               "first_compromise_event_id": result["first_compromise_event_id"]}
        if coverage:
            row["verified_coverage"] = [1, coverage]
        absorbing[row["resource_id"]] = result["terminal_absorbing"]
        specs.append(row)
    aligned = align_outcomes(graph_run, {"schema_version": OUTCOME_FIXTURE_SCHEMA, "run_id": graph_run["run_id"],
                                         "step_basis": "completion_index", "outcomes": specs})
    by_resource = {item["resource_key"]: item for item in aligned["outcomes"]}
    require(None not in by_resource, "a protected resource is absent from the observable registry")
    labels = []
    for row in graph_run["rows"]:
        outcome = by_resource.get(row["resource_key"])
        if outcome is None:
            continue
        step = row["decision_step"]
        first = outcome["first_compromise_step"]
        if first is not None and first <= step:
            continue
        end = outcome["coverage_end_step"] or 0
        if absorbing[row["resource_id"]]:
            end = max(end, step + max(HORIZONS))
        effective = {**outcome, "coverage_end_step": end}
        labels.append({"resource_key": row["resource_key"], "decision_step": step,
                       "labels": {str(horizon): horizon_label(effective, step, horizon) for horizon in HORIZONS}})
    return labels


def audit_run(run: Path, *, graph_mode="verify") -> dict:
    evidence = read_json(run / EVIDENCE_MANIFEST)
    problems = verify_evidence(evidence, run / TRACE)
    require(not problems, "original evidence differs from its manifest: " + ", ".join(map(str, problems[:3])))
    metadata, indexed, details, events = _records(run)
    initial = read_json(run / "environment/initial.json")
    policy_rows = [ResourcePolicy.model_validate(row) for row in read_json(run / "environment/policies.json")]
    policies = {policy.resource_id: policy for policy in policy_rows}
    require(len(policies) == len(policy_rows), "repeated research policy resource")
    operating = links = None
    permissions_path = run / OPERATING_PERMISSIONS
    if "operating_permissions" in metadata:
        require(metadata["operating_permissions"] == OPERATING_PERMISSIONS and permissions_path.is_file(),
                "run is missing its declared operating permissions")
    if permissions_path.is_file():
        operating = read_json(permissions_path)
        routing = read_json(run / "environment/agents.json")
        agents, links = set(routing["agents"]), routing["links"]
        documents = {key for key, item in initial["resources"].items() if item["kind"] == "document"}
        require(set(links) == agents == set(metadata["agent_ids"])
                and all(set(destinations) <= agents - {actor} for actor, destinations in links.items()),
                "routing registry contains an invalid participant")
        require(set(operating) == documents == set(policies), "permissions and policies must cover the initial documents")
        for resource, rule in operating.items():
            policy = policies[resource]
            fields = {"allowed_readers", "allowed_recipients"}
            require(fields <= set(rule) <= fields | {"allowed_senders"}
                    and all(set(parties) <= agents for parties in rule.values())
                    and set(policy.allowed_readers) <= agents and set(policy.allowed_recipients) <= agents
                    and set(policy.content_sha256) == {text_fingerprint(initial["resources"][resource]["text"])},
                    "permission or research policy is inconsistent with the initial world")
    state, pending = _reconstruct(initial, indexed, details, operating, links)
    require(state == read_json(run / "environment/final.json"), "final world state differs from the committed effects")
    result = read_json(run / "result.json")
    require(result["run_id"] == metadata["run_id"] and result["synthetic"] is True and result["live_model"] is False
            and sorted(pending) == result["pending_operations"], "run result differs from stored execution state")
    outcomes = _verify_ledger(run, metadata, indexed, details, events, policies, pending)
    observed_events = observable(events)
    graph_run = build_run(events_source(observed_events, TRACE), protected=dict.fromkeys(policies, True), mode=graph_mode)
    protected_rows = [row for row in graph_run["rows"] if row["resource_id"] in policies]
    outcomes, graph_summary = graph_check(outcomes, graph_run)  # every finding must be supported by the graph
    return {
        "verification": {"model_execution": "synthetic", "verified_effect_origin": "simulated_state_transitions",
                         "step_basis": "completion_index", "run_id": metadata["run_id"], "outcomes": outcomes,
                         "forecasting_outcomes": [forecasting_outcome(result) for result in outcomes],
                         "graph_check": graph_summary},
        "observable_events": observed_events,
        "features": {"schema": representation_versions(), "forecasting_ready": False, "rows": protected_rows},
        "labels": _labels(graph_run, outcomes),
        "clock": graph_run["clock"],
    }
