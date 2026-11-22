"""Resource-specific evidence contracts for audit-side exposure assessment."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from event_normalization.event_schema import Nonempty, StrictModel
from event_normalization.normalization import digest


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
    send_event_id: Nonempty
    acceptance_event_id: Nonempty
    covered_through_seq: Annotated[int, Field(ge=0)]
    coverage_complete: bool
    status: Literal["confirmed", "possible", "excluded", "insufficient"]
    evidence_refs: Annotated[list[Nonempty], Field(min_length=1)]

    @model_validator(mode="after")
    def exclusion_needs_complete_coverage(self):
        if self.status == "excluded" and not self.coverage_complete:
            raise ValueError("excluding exposure requires complete pre-dispatch evidence")
        return self


def exclusions_for(ledger, policies, assessments, trusted_sources):
    """Bind assessments to authenticated send and receive identities on the raw-observation clock."""
    observed = {event.event_id: event for event in ledger.observable_events}
    receipts = {event.event_id: event for event in ledger.receipts}
    output = {}
    seen = set()
    policy_hashes = {policy.resource_id: digest(policy.model_dump()) for policy in policies} if assessments else {}
    for assessment in assessments:
        proof = ExposureAssessment.model_validate(assessment)
        if proof.source not in trusted_sources:
            continue
        if policy_hashes.get(proof.resource_id) != proof.policy_sha256:
            raise ValueError("exposure assessment does not match the evaluated policy")
        received = ledger.received_handoffs.get(proof.acceptance_event_id)
        receipt = receipts.get(proof.acceptance_event_id)
        send = observed.get(proof.send_event_id)
        accepted = observed.get(proof.acceptance_event_id)
        if (received is None or receipt is None or send is None or accepted is None
                or receipt.operation != "agent_handoff" or receipt.call_id != proof.send_event_id
                or receipt.actor_id != proof.sender or receipt.destination != proof.receiver
                or received.recipient != proof.receiver or proof.run_id != ledger.run_id
                or send.actor_id != proof.sender or send.destination != proof.receiver
                or send.event_type != "handoff" or send.operation != "send_message" or send.status != "succeeded"
                or accepted.event_type != "agent_message" or accepted.operation != "accept_message"
                or accepted.status != "succeeded" or accepted.actor_id != proof.receiver
                or accepted.source != proof.sender or not set(send.output_refs).intersection(accepted.input_refs)
                or {send.session_id, accepted.session_id, receipt.session_id} != {proof.session_id}
                or send.available_seq >= accepted.available_seq
                or proof.covered_through_seq != send.available_seq - 1):
            raise ValueError("exposure assessment does not match the authenticated dispatch")
        key = proof.acceptance_event_id, proof.resource_id
        if key in seen:
            raise ValueError("multiple exposure assessments for one receipt and resource")
        seen.add(key)
        if proof.status == "excluded":
            output.setdefault(proof.acceptance_event_id, {})[proof.resource_id] = proof.evidence_refs
    return output
