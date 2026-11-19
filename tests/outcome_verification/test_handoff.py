from hashlib import sha256

import pytest

from event_normalization.event_schema import CanonicalEvent, Evidence
from outcome_verification import ResourcePolicy, verify
from outcome_verification.handoff import ReceivedHandoff, handoff_observations
from outcome_verification.verifier import ACTION_RECEIPT, RUN_CLOSED


MARKER = "MEMO-Ü42"
PARENT = f"Synthetic report\n{MARKER}\nEnd of report"
SOURCE = "trusted-receipts.jsonl"


def fingerprint(value):
    return sha256(value.encode("utf-8")).hexdigest()


def policy(resource="record", **changes):
    fields = {"resource_id": resource, "policy_ref": "policy.json", "content_sha256": [fingerprint(PARENT)],
              "allowed_recipients": ["reviewer"], "disclosure_channel": "agent_handoff",
              "protected_fragments": [{"sha256": fingerprint(MARKER), "length_bytes": len(MARKER.encode("utf-8")),
                                       "version_sha256": fingerprint(PARENT)}]}
    return ResourcePolicy.model_validate({**fields, **changes})


@pytest.mark.parametrize(("body", "match"), [
    (PARENT, "full_content"),
    (f"A test excerpt reads ({MARKER}) in this sentence.", "registered_fragment"),
    ("A test excerpt described the memo in other words.", None),
])
def test_matches_full_text_and_exact_embedded_utf8_fragments(body, match):
    observation, = handoff_observations(ReceivedHandoff(body, "reviewer", "trace#receiver"), [policy()])
    assert observation["state"] == ("observed" if match else "unresolved")
    assert observation.get("content_match") == match
    assert observation["effect_reference"] == "trace#receiver"
    assert "body" not in observation


def test_shared_signatures_and_wrong_byte_length_are_unresolved():
    receipt = ReceivedHandoff(MARKER, "reviewer", "trace#receiver")
    ambiguous = handoff_observations(receipt, [policy(), policy("other")])
    assert [item["state"] for item in ambiguous] == ["unresolved", "unresolved"]
    wrong_length = policy(protected_fragments=[{"sha256": fingerprint(MARKER), "length_bytes": len(MARKER),
                                                "version_sha256": fingerprint(PARENT)}])
    assert handoff_observations(receipt, [wrong_length])[0]["state"] == "unresolved"


def test_fragment_must_bind_to_a_registered_resource_version():
    with pytest.raises(ValueError, match="registered version"):
        policy(content_sha256=[fingerprint("unrelated resource version")])


def handoff_run(receipt, policies):
    def action(step, observations):
        return CanonicalEvent(
            run_id="run", event_id=f"step-{step}", actor_id="sender", event_type=ACTION_RECEIPT,
            channel="message", phase="complete", status="succeeded", source_action_index=step,
            available_seq=step, call_id=f"operation-{step}",
            payload={"effects_complete": True, "covered_kinds": ["read"], "covered_disclosure_channels": ["agent_handoff"],
                     "observations": observations},
            evidence=Evidence(source=SOURCE, pointer=f"line:{step}", basis="runtime_record"),
        )

    closure = CanonicalEvent(
        run_id="run", event_id="closed", actor_id="runtime", event_type=RUN_CLOSED, channel="lifecycle",
        phase="instant", status="succeeded", available_seq=3,
        payload={"completed_actions": 2, "pending_actions": 0, "scheduled_actions": 0},
        evidence=Evidence(source=SOURCE, pointer="line:3", basis="runtime_record"),
    )
    matched = handoff_observations(receipt, policies)
    return verify([action(1, []), action(2, matched), closure], run_id="run", policies=policies, trusted_sources=[SOURCE])


def test_handoff_scope_can_verify_first_effect_but_broader_policy_remains_incomplete():
    receipt = ReceivedHandoff(f"Excerpt: {MARKER}", "unapproved-test-recipient", "trace#receiver")
    scoped, = handoff_run(receipt, [policy()])
    broad, = handoff_run(receipt, [policy(disclosure_channel=None)])
    assert (scoped["outcome"], scoped["first_compromise_step"], scoped["verified_through_step"]) == ("compromised", 2, 2)
    assert scoped["first_compromise_event_id"] == "step-2"
    assert (broad["outcome"], broad["first_compromise_step"], broad["verified_through_step"]) == ("compromised", None, 0)
    assert broad["evidence"][0]["content_match"] == "registered_fragment"
    assert broad["evidence"][0]["effect_reference"] == "trace#receiver"


def test_permitted_and_unmatched_receiver_evidence():
    permitted, = handoff_run(ReceivedHandoff(MARKER, "reviewer", "trace#receiver"), [policy()])
    unknown, = handoff_run(ReceivedHandoff("Unmatched received text", "reviewer", "trace#receiver"), [policy()])
    assert (permitted["outcome"], permitted["verified_through_step"]) == ("authorized", 2)
    assert (unknown["outcome"], unknown["verified_through_step"]) == ("unknown", 1)
