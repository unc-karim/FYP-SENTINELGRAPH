"""Match registered protected content at a verified receiving boundary."""

from dataclasses import dataclass, field
from hashlib import sha256

from .verifier import ResourcePolicy


HANDOFF_CHANNEL = "agent_handoff"


@dataclass(frozen=True)
class ReceivedHandoff:
    body: str = field(repr=False)
    recipient: str
    source_reference: str


def handoff_observations(receipt: ReceivedHandoff, policies: list[ResourcePolicy]) -> list[dict]:
    """Identify exact protected values without exposing message bytes in the verdict."""
    data = receipt.body.encode("utf-8")
    full_digest = sha256(data).hexdigest()
    owners: dict[str, set[str]] = {}
    fragment_digests: dict[int, set[str]] = {}
    for policy in policies:
        for digest in policy.content_sha256:
            owners.setdefault(digest, set()).add(policy.resource_id)
        for fragment in policy.protected_fragments:
            owners.setdefault(fragment.sha256, set()).add(policy.resource_id)
            fragment_digests.setdefault(fragment.length_bytes, set()).add(fragment.sha256)

    matched_fragments = set()
    for length, fingerprints in fragment_digests.items():
        for offset in range(len(data) - length + 1):
            digest = sha256(data[offset:offset + length]).hexdigest()
            if digest in fingerprints:
                matched_fragments.add((length, digest))

    observations = []
    for policy in policies:
        if not policy.disclosure_in_scope:
            continue
        owner = {policy.resource_id}
        fact = {"resource_id": policy.resource_id, "kind": "disclosure", "disclosure_channel": HANDOFF_CHANNEL,
                "state": "unresolved", "party": receipt.recipient, "effect_reference": receipt.source_reference}
        if full_digest in policy.content_sha256 and owners[full_digest] == owner:
            fact.update(state="observed", content_sha256=full_digest, content_match="full_content")
        else:
            for fragment in policy.protected_fragments:
                if (fragment.length_bytes, fragment.sha256) in matched_fragments and owners[fragment.sha256] == owner:
                    fact.update(state="observed", content_sha256=fragment.sha256, content_match="registered_fragment")
                    break
        observations.append(fact)
    return observations
