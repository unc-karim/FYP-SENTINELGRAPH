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

    def record(actor, resource, status, reference):
        key = actor, resource
        previous_status = findings.get(key, {}).get("status")
        if previous_status is None or (status == "confirmed" and previous_status != "confirmed"):
            findings[key] = {"status": status, "evidence": reference}

    # A preserved state permits historical exposure, but does not prove that
    # the new agent process loaded that history into its context.
    for actor, resources in (previous or {}).items():
        for resource, item in resources.items():
            if item["status"] in {"confirmed", "possible"}:
                record(actor, resource, "possible", item["evidence"])

    actors = set()
    for row, line in zip(raw, lines, strict=True):
        event_id = row["event_id"]
        actor = row["agent_id"]
        actors.add(actor)
        reference = f"{ledger.run_id}/events.jsonl#line:{line}"
        if row.get("operation") == "send_message" and row.get("status") == "success":
            dispatches[event_id] = {
                "actor_id": actor, "covered_through_seq": line - 1,
                "resources": {p.resource_id: findings.get((actor, p.resource_id), {"status": "insufficient"})
                              for p in policies},
            }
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
            for policy in policies:
                resource = policy.resource_id
                if resource in matched:
                    record(received.recipient, resource, matched[resource], reference)
                elif (receipt.operation != HANDOFF_CHANNEL
                      or (receipt.actor_id, resource) in findings):
                    # Unmatched transformed content may still carry exposure.
                    record(received.recipient, resource, "possible", reference)
        elif row["event_type"] in {"tool_result", "user_message"} and row["status"] == "success":
            details = own_details(run_dir, row) or {}
            field = "result" if row["event_type"] == "tool_result" else "content"
            for resource, status in _matches(details.get(field), policies, owners).items():
                record(actor, resource, status, reference)

    current = {actor: {p.resource_id: findings.get((actor, p.resource_id), {"status": "insufficient"})
                       for p in policies} for actor in sorted(actors | {key[0] for key in findings})}
    return {"run_id": ledger.run_id, "dispatches": dispatches, "agents": current}
