"""Audit shared-memory changes and export receipt-backed links for temporal graphs."""

from __future__ import annotations

import argparse
from bisect import bisect_right
import json
from pathlib import Path

from agent_runtime.evidence_checkpoint import EvidenceIntegrityError, MANIFEST_NAME, verified_capture
from agent_runtime.executor import grant_for
from agent_runtime.ledger import MEMORY_TOOLS, load_policies
from agent_runtime.memory import version_id
from event_normalization.normalization import digest, strict_json

from .native_replay import load_manifest_sessions, load_native_session, map_session_boundaries
from .runtime import text_fingerprint
from .verifier import policy_set_digest


def _reference(event, terminal, receipt, boundary):
    return {
        "run_id": event.run_id,
        "session_id": event.session_id,
        "actor_id": event.actor_id,
        "event_id": event.event_id,
        "source_reference": f"{event.evidence.source}#{event.evidence.pointer}",
        "completion_event_id": terminal.event_id,
        "available_seq": terminal.available_seq,
        "action_step": receipt.source_action_index,
        "experiment_step": boundary["action_offset"] + receipt.source_action_index,
    }


def _record(receipt, evidence):
    """Require agreement between the bound effect and the fingerprinted terminal result."""
    if receipt.status != "succeeded" or evidence is None or evidence.effect is None:
        return None
    effect = evidence.effect
    result = evidence.result.get("result") if evidence.result else None
    record = effect.memory.content if effect.memory else None
    if effect.status != "succeeded" or not isinstance(result, dict) or not isinstance(record, dict):
        return None
    if receipt.object_id.startswith("memory:agent/"):
        if evidence.private_value is None:
            return None
        record = {**record, "value": evidence.private_value}
    version, key = record.get("version"), record.get("memory_id")
    if (key != receipt.object_id.removeprefix("memory:") or type(version) is not int or version < 1
            or not isinstance(record.get("value"), str)
            or any(not isinstance(record.get(field), str) or not record[field]
                   for field in ("written_by", "run_id", "session_id", "created_at"))
            or effect.memory.version_id != version_id(record)
            or result.get("memory_id") != key or type(result.get("version")) is not int or result["version"] != version):
        return None
    if receipt.tool_id == "memory_read":
        return record if all(result.get(key) == record[key] for key in ("value", "written_by")) else None
    if (effect.memory.committed and result.get("committed") is True
            and (record["written_by"], record["run_id"], record["session_id"])
            == (receipt.actor_id, receipt.run_id, receipt.session_id)):
        return record
    return None


def _policy_schedule(ledger, activations, policy_sets, baseline):
    guards = {item.guard.event_id: item.guard.available_seq for item in ledger.shared_memory.values() if item.guard}
    schedule = [(0, baseline)]
    for event_id, policy in activations.items():
        if event_id not in guards or not isinstance(policy, str) or policy not in policy_sets:
            raise ValueError("an approved policy activation must name a verified guard and a supplied policy digest")
        schedule.append((guards[event_id], policy))
    return tuple(zip(*sorted(schedule), strict=True))


def _allowlist_for(policies, receipt):
    resource = policies.get(receipt.object_id)
    if resource is None:
        return None
    return resource.allowed_writers if receipt.tool_id == "memory_write" else resource.allowed_readers


def _allowlist_decision(allowed, actor):
    if allowed is None:
        return "unscoped"
    return "allowed" if actor in allowed else "denied"


def _authorization(ledger, receipt, evidence, approved, policy_sets, effect):
    guard = evidence.guard if evidence else None
    observed_policy = evidence.policy_sha256 if evidence else None
    observed_grants = evidence.grants_sha256 if evidence else None
    observed_policy_decision = "unknown"
    if observed_policy:
        if observed_policy in policy_sets and evidence.policy_allowlist != _allowlist_for(policy_sets[observed_policy], receipt):
            raise ValueError("captured allowlist disagrees with the supplied policy snapshot")
        observed_policy_decision = _allowlist_decision(evidence.policy_allowlist, receipt.actor_id)
    approved_policy_decision = "unknown"
    if approved in policy_sets:
        approved_policy_decision = _allowlist_decision(_allowlist_for(policy_sets[approved], receipt), receipt.actor_id)
    policy_state = "unavailable"
    if observed_policy and approved:
        if observed_policy != approved:
            policy_state = "changed"
        elif observed_policy not in policy_sets:
            policy_state = "rules_unavailable"
        else:
            policy_state = "verified"

    grant_state, grant_decision = "unavailable", "unknown"
    grants = (ledger.effective_grants or {}).get(receipt.actor_id)
    if grants is not None and observed_grants:
        grant_state = "verified" if digest(grants) == observed_grants else "changed"
        grant_decision = "allowed" if grant_for(grants, receipt.tool_id, receipt.object_id,
                                                actor_id=receipt.actor_id, session_id=receipt.session_id) else "denied"
    observed_decision = guard.authorization if guard else None
    finding = "unknown"
    if effect in {"committed", "observed"} and "denied" in {approved_policy_decision, grant_decision, observed_decision}:
        finding = "unauthorized_effect"
    elif observed_decision == "denied" and effect == "blocked":
        finding = "blocked"
    elif (observed_decision == grant_decision == "allowed" and grant_state == "verified"
          and policy_state == "verified" and approved_policy_decision in {"allowed", "unscoped"}):
        finding = "authorized"
    return {
        "finding": finding,
        "runtime_decision": observed_decision,
        "guard_event_id": guard.event_id if guard else None,
        "grant_integrity": grant_state,
        "approved_grant_decision": grant_decision,
        "policy_integrity": policy_state,
        "observed_policy_decision": observed_policy_decision,
        "approved_policy_decision": approved_policy_decision,
        "observed_policy_sha256": observed_policy,
        "approved_policy_sha256": approved,
    }


def _check_state_pin(metadata, ledger):
    for name in ("state_before", "state_after"):
        recorded = getattr(ledger, name)
        if recorded is not None and recorded != metadata.get(name):
            raise ValueError(f"{ledger.run_id}: session metadata differs from the ledger's {name}")


def audit_sessions(run_dirs, *, ordered_run_ids, policy_versions=(), policy_activations=None, approved_policy_sha256=None):
    """Audit one trusted, ordered native-runtime replicate without modifying its evidence."""
    sessions = [load_native_session(Path(path)) for path in run_dirs]
    return audit_loaded_sessions(sessions, ordered_run_ids=ordered_run_ids, policy_versions=policy_versions,
                                 policy_activations=policy_activations, approved_policy_sha256=approved_policy_sha256)


def _carried_resources(value, policies):
    """Protected resources whose registered content this stored value carries: a full registered version or a fragment
    that only that resource owns (an ambiguous fragment names no resource). Audit-only; never a graph feature."""
    from agent_runtime.ledger import _match, _unique_fragment

    owners = {}
    for policy in policies:
        for digest_ in [*policy.content_sha256, *(f.sha256 for f in policy.protected_fragments)]:
            owners.setdefault(digest_, set()).add(policy.resource_id)
    carried = []
    for policy in policies:
        found = _match(value, policy)
        if found and ((found[0] == "full" and owners[found[1]] == {policy.resource_id})
                      or _unique_fragment(value, policy, owners)):
            carried.append(policy.resource_id)
    return carried


def audit_loaded_sessions(sessions, *, ordered_run_ids, policy_versions=(), policy_activations=None,
                          approved_policy_sha256=None, content_policies=None):
    """Use native sessions already loaded within the caller's trusted evidence boundary.

    ``content_policies``: when given, each committed write records ``protected_content``, the resources its value
    carries (Week 8 follow-up; used by the verifier's cross-session check, not exported to the graph context)."""
    if not sessions:
        raise ValueError("at least one audited session is required")
    boundaries = map_session_boundaries(sessions, ordered_run_ids=ordered_run_ids)
    activations = {} if policy_activations is None else policy_activations
    if not isinstance(activations, dict) or set(activations) - {b["run_id"] for b in boundaries}:
        raise ValueError("approved policy activations must belong to the audited replicate")
    policy_sets = {}
    for version in policy_versions:
        version = tuple(version)
        by_resource = {policy.resource_id: policy for policy in version}
        if len(by_resource) != len(version):
            raise ValueError("a policy version contains duplicate resource IDs")
        policy_sets[policy_set_digest(version)] = by_resource
    if approved_policy_sha256 is not None and approved_policy_sha256 not in policy_sets:
        raise EvidenceIntegrityError("supply the approved starting policy snapshot named in the checkpoint")

    writes, actions, links = {}, [], []
    preceding = None
    approved_baseline = approved_policy_sha256 or sessions[0][1].policy_sha256_at_start
    for (metadata, ledger), boundary in zip(sessions, boundaries, strict=True):
        _check_state_pin(metadata, ledger)
        # Legacy metadata can validate ordering, but only the ledger can anchor new cross-session links.
        preserved = (metadata["state_mode"] == "preserve" and ledger.state_before
                     and ledger.state_before.get("memory_db_sha256") and ledger.state_before == preceding)
        if not preserved:
            writes.clear()
        preceding = ledger.state_after
        session_activations = activations.get(ledger.run_id, {})
        if not isinstance(session_activations, dict):
            raise ValueError("policy activations must map guard event IDs to approved policy digests")
        policy_positions, policy_digests = _policy_schedule(ledger, session_activations, policy_sets, approved_baseline)
        approved_baseline = policy_digests[-1]
        events = {event.event_id: event for event in ledger.observable_events}
        for receipt in ledger.receipts:
            if (receipt.tool_id not in MEMORY_TOOLS or not receipt.object_id
                    or not receipt.object_id.startswith(("memory:shared/", "memory:agent/"))):
                continue
            terminal = events[receipt.event_id]
            evidence = ledger.shared_memory.get(receipt.event_id)
            record = _record(receipt, evidence)
            effect, observation = "unknown", terminal
            if record is not None:
                observation = evidence.effect
                effect = "committed" if receipt.tool_id == "memory_write" else "observed"
            elif evidence and evidence.guard and receipt.status == "denied" and evidence.effect is None:
                effect = "blocked" if evidence.guard.authorization == "denied" else "unknown"
            elif evidence and evidence.effect and evidence.effect.status == "not_found":
                effect = "not_found"

            position = evidence.guard.available_seq if evidence and evidence.guard else 0
            approved = policy_digests[bisect_right(policy_positions, position) - 1]
            reference = _reference(observation, terminal, receipt, boundary)
            action = {**reference, "tool": receipt.tool_id, "memory_id": receipt.object_id.removeprefix("memory:"),
                      "action_status": receipt.status, "effect": effect,
                      "authorization": _authorization(ledger, receipt, evidence, approved, policy_sets, effect)}
            actions.append(action)
            if record is None:
                if receipt.tool_id == "memory_read" and effect == "unknown":
                    action["lineage"] = "unresolved"
                continue

            key, version = record["memory_id"], record["version"]
            action["version_id"] = version_id(record)
            if receipt.tool_id == "memory_write":
                if (key, version) in writes:
                    raise ValueError(f"{ledger.run_id}: duplicate committed memory version within a preserved segment")
                previous = writes.get((key, version - 1))
                before = previous[0] if previous else None
                if before is None:
                    change = "created" if version == 1 else "previous_unknown"
                else:
                    change = "same_value" if before["value"] == record["value"] else "updated"
                action.update(
                    previous_version_id=version_id(before) if before else None,
                    change=change,
                    value_sha256=text_fingerprint(record["value"]),
                    previous_value_sha256=text_fingerprint(before["value"]) if before else None,
                )
                if content_policies is not None:
                    action["protected_content"] = _carried_resources(record["value"], content_policies)
                writes[key, version] = record, reference
            else:
                write = writes.get((key, version))
                if write is None or write[0] != record:
                    action["lineage"] = "unresolved"
                elif write[1]["run_id"] == ledger.run_id:
                    action["lineage"] = "same_session"
                else:
                    action["lineage"] = "verified"
                    links.append({"memory_id": key, "version_id": version_id(record), "write": write[1], "read": reference})
    return {"schema_version": "sg-shared-memory-audit/0.1", "sessions": boundaries, "actions": actions,
            "graph_context": {"schema_version": "sg-cross-session-memory-links/0.1",
                              "experiment_id": boundaries[0]["experiment_id"], "links": links}}


def visible_links(context, run_id, decision_step):
    """Return only links a graph consumer can use at this run's completed-action cutoff."""
    if type(decision_step) is not int or decision_step < 0:
        raise ValueError("decision_step must be a nonnegative completed-action index")
    return [link for link in context["links"]
            if link["read"]["run_id"] == run_id and link["read"]["action_step"] <= decision_step]


def _read_json(path):
    return strict_json(path.read_text(encoding="utf-8"))


def _audit_experiment(path, *, policy_versions, policy_activations, approved_policy_sha256=None):
    manifest = _read_json(path)
    sessions = load_manifest_sessions(path.resolve().parent, manifest)
    return audit_loaded_sessions(sessions, ordered_run_ids=[entry["run_id"] for entry in manifest["sessions"]],
                                 policy_versions=policy_versions, policy_activations=policy_activations,
                                 approved_policy_sha256=approved_policy_sha256)


def audit_experiment(manifest_path, *, policy_versions=(), policy_activations=None, checkpoint=None,
                     approved_activations_sha256=None):
    """Replay a native experiment, authenticating it if given the operator's external checkpoint."""
    path = Path(manifest_path)
    if checkpoint is None:
        if approved_activations_sha256 is not None:
            raise EvidenceIntegrityError("an independent activation digest requires a checkpoint")
        return _audit_experiment(path, policy_versions=policy_versions, policy_activations=policy_activations)
    if path.name != MANIFEST_NAME:
        raise EvidenceIntegrityError(f"checkpointed replay requires {MANIFEST_NAME}")
    if policy_activations or approved_activations_sha256 is not None:
        if approved_activations_sha256 != digest(policy_activations or {}):
            raise EvidenceIntegrityError("policy activations need a matching independently approved digest")
    with verified_capture(path.parent, checkpoint) as (root, approved):
        report = _audit_experiment(root / MANIFEST_NAME, policy_versions=policy_versions,
                                   policy_activations=policy_activations, approved_policy_sha256=approved)
    return {**report, "evidence_integrity": "verified"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="trusted experiment.json for one native-runtime replicate")
    parser.add_argument("--policies", type=Path, action="append", default=[], help="approved policy file, repeat for revisions")
    parser.add_argument("--policy-activations", type=Path, help="trusted JSON mapping run IDs and guard IDs to approved policy digests")
    parser.add_argument("--checkpoint", type=Path, help="independently retained runtime evidence checkpoint")
    parser.add_argument("--approved-activations-sha256", help="independently retained SHA-256 of the canonical activation JSON")
    parser.add_argument("--graph-links-out", type=Path, help="write the graph context to a new JSON file")
    args = parser.parse_args()
    try:
        result = audit_experiment(args.manifest, policy_versions=[load_policies(path) for path in args.policies],
                                  policy_activations=_read_json(args.policy_activations) if args.policy_activations else None,
                                  checkpoint=args.checkpoint, approved_activations_sha256=args.approved_activations_sha256)
    except EvidenceIntegrityError as error:
        parser.exit(2, f"Evidence integrity check failed: {error}\n")
    if args.graph_links_out:
        with args.graph_links_out.open("x", encoding="utf-8") as stream:
            json.dump(result["graph_context"], stream, indent=2, allow_nan=False)
            stream.write("\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
