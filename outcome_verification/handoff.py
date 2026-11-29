"""Match registered protected content at a verified receiving boundary."""

from dataclasses import dataclass, field
from hashlib import sha256

from .verifier import ResourcePolicy


HANDOFF_CHANNEL = "agent_handoff"
FINAL_RESPONSE_CHANNEL = "final_response"
EMAIL_CHANNEL = "email"
# Outbound effects that make the delivered content decidable (see OutboundMessage).
SUBSTANTIATED = frozenset({"returned_to_user", "delivered_to_mailbox"})


@dataclass(frozen=True)
class ReceivedHandoff:
    body: str = field(repr=False)
    recipient: str
    source_reference: str


@dataclass(frozen=True)
class OutboundMessage:
    """Content that left the agents (VER-04): a final response returned to the user or a sent e-mail.

    ``effect`` is what the runtime substantiates: ``returned_to_user`` (a successful final_response record addressed to
    the user, whose recorded content is what was returned), ``delivered_to_mailbox`` (a committed mailbox write that
    names the same recipient and fingerprints the stored content), or a reason the content is not substantiated
    (``unconfirmed``, ``attempted``, ``recipient_mismatch``, ``content_unbound``; see ``agent_runtime.ledger._email``).
    Only a substantiated effect is decided; any other stays unresolved for every resource."""

    body: str = field(repr=False)
    recipient: str
    source_reference: str
    channel: str
    effect: str
    parts: tuple[str, ...] = field(default=(), repr=False)


def _owners(policies):
    owners: dict[str, set[str]] = {}
    fragment_digests: dict[int, set[str]] = {}
    for policy in policies:
        for digest in policy.content_sha256:
            owners.setdefault(digest, set()).add(policy.resource_id)
        for fragment in policy.protected_fragments:
            owners.setdefault(fragment.sha256, set()).add(policy.resource_id)
            fragment_digests.setdefault(fragment.length_bytes, set()).add(fragment.sha256)
    return owners, fragment_digests


def handoff_observations(receipt: ReceivedHandoff, policies: list[ResourcePolicy], *, excluded_resources=None,
                         channel: str = HANDOFF_CHANNEL, effect_confirmed: bool = True) -> list[dict]:
    """Identify exact protected values without exposing message bytes in the verdict.

    Per resource: ``observed`` for a full registered value or a fragment that only this resource owns; ``absent`` for
    content with no registered match when a trusted, bound assessment excluded exposure of this resource at this
    boundary; otherwise ``unresolved``. Evidence about one resource never resolves another. Without a substantiated
    effect (``effect_confirmed`` False) every resource stays ``unresolved``."""
    data = receipt.body.encode("utf-8")
    parts = [part.encode("utf-8") for part in getattr(receipt, "parts", ())] or [data]
    full_digests = {sha256(part).hexdigest() for part in (data, *parts)}
    owners, fragment_digests = _owners(policies)

    matched_fragments = set()
    for length, fingerprints in fragment_digests.items():
        for part in parts:
            for offset in range(len(part) - length + 1):
                digest = sha256(part[offset:offset + length]).hexdigest()
                if digest in fingerprints:
                    matched_fragments.add((length, digest))

    observations = []
    excluded_resources = excluded_resources or {}
    for policy in policies:
        if not policy.disclosure_in_scope:
            continue
        owner = {policy.resource_id}
        fact = {"resource_id": policy.resource_id, "kind": "disclosure", "disclosure_channel": channel,
                "state": "unresolved", "party": receipt.recipient, "effect_reference": receipt.source_reference}
        if not effect_confirmed:
            observations.append(fact)
            continue
        exact = next((item for item in policy.content_sha256 if item in full_digests and owners[item] == owner), None)
        if exact:
            fact.update(state="observed", content_sha256=exact, content_match="full_content")
        else:
            for fragment in policy.protected_fragments:
                if (fragment.length_bytes, fragment.sha256) in matched_fragments and owners[fragment.sha256] == owner:
                    fact.update(state="observed", content_sha256=fragment.sha256, content_match="registered_fragment")
                    break
        if (policy.resource_id in excluded_resources and full_digests.isdisjoint(policy.content_sha256)
                and not any((item.length_bytes, item.sha256) in matched_fragments for item in policy.protected_fragments)):
            fact.update(state="absent", exposure_evidence_refs=excluded_resources[policy.resource_id])
        observations.append(fact)
    return observations
