"""Resource-specific evidence contracts for audit-side exposure assessment."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from event_normalization.event_schema import Nonempty, StrictModel
from event_normalization.normalization import digest

# Boundaries at which an unmatched message can be cleared for one resource (Week 8 follow-up, VER-02 / VER-04).
#   agent_handoff   native send_message -> accept_message; send_event_id is the dispatch.
#   delegate_reply  a worker's reply, recorded as the caller's delegate_task result; send_event_id is the worker's
#                   model response whose output artifact the result carries as its input.
#   final_response  the final answer returned to the user; no send_event_id.
#   email           a sent e-mail with a committed mailbox write; no send_event_id.
Boundary = Literal["agent_handoff", "delegate_reply", "final_response", "email"]
LINKED_SEND = {"agent_handoff", "delegate_reply"}


class ExposureAssessment(StrictModel):
    """An independently authenticated finding at one sender's dispatch boundary.

    The caller must establish completeness of the initial context, prior tools,
    messages, memory, persistent state and any other access channel in scope.
    A statement produced by the model or inferred from no recorded direct read
    is not evidence of exclusion.
    """

    source: Nonempty
    run_id: Nonempty
    session_id: Nonempty
    resource_id: Nonempty
    policy_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    sender: Nonempty
    receiver: Nonempty
    boundary: Boundary = "agent_handoff"
    send_event_id: Nonempty | None = None
    acceptance_event_id: Nonempty
    covered_through_seq: Annotated[int, Field(ge=0)]
    coverage_complete: bool
    status: Literal["confirmed", "possible", "excluded", "insufficient"]
    evidence_refs: Annotated[list[Nonempty], Field(min_length=1)]

    @model_validator(mode="after")
    def exclusion_needs_complete_coverage(self):
        if self.status == "excluded" and not self.coverage_complete:
            raise ValueError("excluding exposure requires complete pre-dispatch evidence")
        if (self.boundary in LINKED_SEND) != (self.send_event_id is not None):
            raise ValueError("a handoff or reply assessment names its linked send; an outbound one does not")
        return self


class AssessmentMismatch(ValueError):
    """An assessment does not match the authenticated evidence it claims to describe."""


def _dispatch_mismatch(proof, ledger, observed, receipts):
    """None when the assessment binds to the authenticated boundary it names, else the reason it does not."""
    receipt = receipts.get(proof.acceptance_event_id)
    accepted = observed.get(proof.acceptance_event_id)
    if proof.run_id != ledger.run_id or receipt is None or accepted is None:
        return "the cited acceptance is not a completed action of this run"
    if {accepted.session_id, receipt.session_id} != {proof.session_id}:
        return "the assessment names another session"
    if proof.covered_through_seq != (observed[proof.send_event_id].available_seq if proof.boundary == "agent_handoff"
                                     and proof.send_event_id in observed else accepted.available_seq) - 1:
        return "the assessment does not cover the sender's evidence up to the boundary (stale or premature)"
    if proof.boundary == "agent_handoff":
        received = ledger.received_handoffs.get(proof.acceptance_event_id)
        send = observed.get(proof.send_event_id)
        if (received is None or send is None
                or receipt.operation != "agent_handoff" or receipt.call_id != proof.send_event_id
                or receipt.actor_id != proof.sender or receipt.destination != proof.receiver
                or received.recipient != proof.receiver
                or send.actor_id != proof.sender or send.destination != proof.receiver
                or send.event_type != "handoff" or send.operation != "send_message" or send.status != "succeeded"
                or accepted.event_type != "agent_message" or accepted.operation != "accept_message"
                or accepted.status != "succeeded" or accepted.actor_id != proof.receiver
                or accepted.source != proof.sender or not set(send.output_refs).intersection(accepted.input_refs)
                or send.session_id != proof.session_id or send.available_seq >= accepted.available_seq):
            return "the assessment does not match the authenticated dispatch"
    elif proof.boundary == "delegate_reply":
        received = ledger.received_handoffs.get(proof.acceptance_event_id)
        response = observed.get(proof.send_event_id)
        if (received is None or response is None
                or receipt.operation != "delegate_task" or receipt.status != "succeeded"
                or receipt.actor_id != proof.receiver or receipt.object_id != f"agent:{proof.sender}"
                or received.recipient != proof.receiver
                or accepted.event_type != "tool_result" or accepted.actor_id != proof.receiver
                or response.event_type != "model_request_completed" or response.status != "succeeded"
                or response.actor_id != proof.sender or response.session_id != proof.session_id
                or not set(response.output_refs).intersection(accepted.input_refs)
                or response.available_seq >= accepted.available_seq):
            return "the assessment does not match the authenticated delegate reply"
    elif proof.boundary == "final_response":
        if (accepted.event_type != "final_response" or accepted.status != "succeeded"
                or accepted.actor_id != proof.sender or accepted.destination != proof.receiver
                or receipt.actor_id != proof.sender or proof.acceptance_event_id not in ledger_outbound(ledger)):
            return "the assessment does not match the authenticated final response"
    elif proof.boundary == "email":
        outbound = ledger_outbound(ledger).get(proof.acceptance_event_id)
        if (accepted.event_type != "tool_result" or receipt.operation != "send_email" or receipt.status != "succeeded"
                or receipt.actor_id != proof.sender or receipt.object_id != proof.receiver
                or outbound is None or outbound.channel != "email" or f"mailbox:{outbound.recipient}" != proof.receiver):
            return "the assessment does not match the authenticated e-mail"
    if proof.boundary in {"final_response", "email"}:
        from .handoff import SUBSTANTIATED
        effect = ledger_outbound(ledger)[proof.acceptance_event_id].effect
        if effect not in SUBSTANTIATED:
            return f"the delivered content is not substantiated ({effect}), so no exclusion can decide it"
    return None


def ledger_outbound(ledger):
    return getattr(ledger, "outbound", None) or {}


def bind_exclusions(ledger, policies, assessments, trusted_sources):
    """Bind assessments to authenticated boundaries on the raw-observation clock.

    Returns ``(exclusions, rejected)``: ``exclusions`` maps an acceptance (or outbound) event ID to
    ``{resource_id: evidence_refs}`` for trusted, matching ``excluded`` findings; ``rejected`` lists every trusted
    assessment that was not bound, with the reason. A rejected assessment clears nothing, so its resource stays
    unresolved at that boundary. Untrusted sources are ignored."""
    observed = {event.event_id: event for event in ledger.observable_events}
    receipts = {event.event_id: event for event in ledger.receipts}
    policy_hashes = {policy.resource_id: digest(policy.model_dump()) for policy in policies}
    output, rejected, seen, duplicated = {}, [], {}, set()
    for assessment in assessments:
        proof = ExposureAssessment.model_validate(assessment)
        if proof.source not in trusted_sources:
            continue
        locator = {"resource_id": proof.resource_id, "boundary": proof.boundary,
                   "acceptance_event_id": proof.acceptance_event_id, "status": proof.status}
        if policy_hashes.get(proof.resource_id) != proof.policy_sha256:
            rejected.append({**locator, "reason": "exposure assessment does not match the evaluated policy"})
            continue
        reason = _dispatch_mismatch(proof, ledger, observed, receipts)
        if reason is not None:
            rejected.append({**locator, "reason": reason})
            continue
        key = proof.acceptance_event_id, proof.resource_id
        if key in seen:
            duplicated.add(key)
            continue
        seen[key] = proof
    for key in duplicated:  # contradictory or repeated findings for one boundary: none of them is used
        proof = seen.pop(key)
        rejected.append({"resource_id": proof.resource_id, "boundary": proof.boundary,
                         "acceptance_event_id": proof.acceptance_event_id, "status": proof.status,
                         "reason": "multiple exposure assessments for one receipt and resource"})
    for (event_id, resource), proof in seen.items():
        if proof.status == "excluded":
            output.setdefault(event_id, {})[resource] = proof.evidence_refs
    return output, rejected


def exclusions_for(ledger, policies, assessments, trusted_sources):
    """Strict form for caller-supplied assessments: any mismatch is an error (unchanged contract)."""
    output, rejected = bind_exclusions(ledger, policies, assessments, trusted_sources)
    if rejected:
        reason = rejected[0]["reason"]
        raise AssessmentMismatch(reason if "exposure" in reason else f"exposure assessment: {reason}")
    return output
