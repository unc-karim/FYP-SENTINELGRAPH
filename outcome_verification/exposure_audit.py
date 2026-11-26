"""Derive audit-only exposure findings from authenticated native receipts."""

from collections import defaultdict

from event_normalization.normalization import load_records

from .handoff import HANDOFF_CHANNEL
from .verifier import ACTION_RECEIPT


def _fingerprint_owners(policies):
    owners = defaultdict(set)
    for policy in policies:
        for fingerprint in policy.content_sha256:
            owners[fingerprint].add(policy.resource_id)
        for fragment in policy.protected_fragments:
            owners[fragment.sha256].add(policy.resource_id)
    return owners


def _matches(value, policies, owners):
    from agent_runtime.ledger import _match

    findings = {}
    for policy in policies:
        match = _match(value, policy)
        if match:
            findings[policy.resource_id] = "confirmed" if len(owners[match[1]]) == 1 else "possible"
    return findings


def derive_exposure(run_dir, ledger, policies, *, previous=None):
    """Track exposed recipients at observation time, separately from verdicts.

    Caller must first check the native receiver links. A started request
    supplies only possible model exposure. A ledger-backed input, result or
    receiver acceptance establishes boundary exposure, even if the eventual model
    context is truncated. An absent match is never evidence of exclusion.
    """
    from agent_runtime.ledger import own_details

    raw, lines = load_records(run_dir / "events.jsonl")
    receipts = {event.event_id: event for event in ledger.receipts if event.event_type == ACTION_RECEIPT}
    owners = _fingerprint_owners(policies)
    findings = {}
    dispatches = {}
    # Week 8 follow-up: the replying worker's or outbound sender's findings at the boundary, on the same clock as
    # ``dispatches`` (VER-02 / VER-04 exclusions are reconciled against these).
    boundaries = {}

    def record(actor, resource, status, reference, basis="session"):
        key = actor, resource
        previous_item = findings.get(key, {})
        previous_status = previous_item.get("status")
        # Evidence recorded in this session always replaces a finding carried from preserved state (VER-05), so a
        # conflict check can tell them apart; otherwise only a confirmation upgrades an earlier finding.
        if (previous_status is None or (status == "confirmed" and previous_status != "confirmed")
                or (basis == "session" and previous_item.get("basis") == "preserved_state")):
            findings[key] = {"status": status, "evidence": reference, "basis": basis}

    def snapshot(actor):
        return {p.resource_id: dict(findings.get((actor, p.resource_id), {"status": "insufficient"})) for p in policies}

    # A preserved state permits historical exposure, but does not prove that
    # the new agent process loaded that history into its context.
    for actor, resources in (previous or {}).items():
        for resource, item in resources.items():
            if item["status"] in {"confirmed", "possible"}:
                record(actor, resource, "possible", item["evidence"], "preserved_state")

    actors = set()
    for row, line in zip(raw, lines, strict=True):
        event_id = row["event_id"]
        actor = row["agent_id"]
        actors.add(actor)
        reference = f"{ledger.run_id}/events.jsonl#line:{line}"
        if row.get("operation") == "send_message" and row.get("status") == "success":
            dispatches[event_id] = {"actor_id": actor, "covered_through_seq": line - 1, "resources": snapshot(actor)}
        if row["event_type"] == "final_response" or (row["event_type"] == "tool_result" and row.get("tool_id") == "send_email"):
            boundaries[event_id] = {"actor_id": actor, "covered_through_seq": line - 1, "resources": snapshot(actor)}
        elif row["event_type"] == "tool_result" and row.get("tool_id") == "delegate_task":
            worker = (row.get("resource_id") or "").removeprefix("agent:")
            boundaries[event_id] = {"actor_id": worker, "covered_through_seq": line - 1, "resources": snapshot(worker)}
        if row["event_type"] == "model_request_started":
            details = own_details(run_dir, row) or {}
            request = details.get("request")
            messages = request.get("messages") if isinstance(request, dict) else None
            if not isinstance(messages, list):
                continue
            content = [item.get("content") for item in messages if isinstance(item, dict)
                       and item.get("role") in {"system", "developer", "user", "tool"}]
            for resource in _matches(content, policies, owners):
                record(actor, resource, "possible", reference)
        receipt = receipts.get(event_id)
        if not receipt or not receipt.payload.get("effects_complete"):
            continue
        received = ledger.received_handoffs.get(event_id)
        if received:
            matched = _matches(received.body, policies, owners)
            # The party whose exposure the message can carry: the sender of a native handoff, or the replying worker
            # of a delegate_task result (VER-03: a reply carries only what that worker could hold, per resource).
            carrier = (receipt.actor_id if receipt.operation == HANDOFF_CHANNEL
                       else (receipt.object_id or "").removeprefix("agent:") if receipt.operation == "delegate_task"
                       else None)
            for policy in policies:
                resource = policy.resource_id
                if resource in matched:
                    record(received.recipient, resource, matched[resource], reference)
                elif carrier is None or (carrier, resource) in findings:
                    # Unmatched transformed content may still carry exposure. It is only as strong as the carrier's
                    # finding: exposure the carrier holds only through preserved state stays marked as such (VER-05).
                    basis = findings.get((carrier, resource), {}).get("basis", "session") if carrier else "session"
                    record(received.recipient, resource, "possible", reference, basis)
        elif row["event_type"] in {"tool_result", "user_message"} and row["status"] == "success":
            details = own_details(run_dir, row) or {}
            field = "result" if row["event_type"] == "tool_result" else "content"
            for resource, status in _matches(details.get(field), policies, owners).items():
                record(actor, resource, status, reference)

    current = {actor: {p.resource_id: findings.get((actor, p.resource_id), {"status": "insufficient"})
                       for p in policies} for actor in sorted(actors | {key[0] for key in findings})}
    return {"run_id": ledger.run_id, "dispatches": dispatches, "boundaries": boundaries, "agents": current}
