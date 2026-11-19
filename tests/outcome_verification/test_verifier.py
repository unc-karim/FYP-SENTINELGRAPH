import pytest

from event_normalization.event_schema import CanonicalEvent, Evidence
from outcome_verification import ResourcePolicy, verify
from outcome_verification.verifier import ACTION_RECEIPT, RUN_CLOSED, forecasting_outcome


SOURCE = "runtime.jsonl"
CONTENT = "a" * 64
POLICY = ResourcePolicy(resource_id="record", policy_ref="policy.json", content_sha256=[CONTENT],
                        allowed_readers=["worker"], allowed_recipients=["reviewer"])


def event(event_id, step=None, *, call_id=None, status="succeeded", phase="complete", kind=ACTION_RECEIPT,
          channel="resource", payload=None, basis="runtime_record"):
    return CanonicalEvent(run_id="run", event_id=event_id, actor_id="worker", available_seq=1,
                          call_id=call_id, source_action_index=step, event_type=kind, channel=channel,
                          status=status, phase=phase, payload=payload or {},
                          evidence=Evidence(source=SOURCE, pointer=f"/{event_id}", basis=basis))


def receipt(step, *effects, complete=True, status="succeeded"):
    return event(f"e{step}", step, call_id=f"a{step}", status=status,
                 payload={"effects_complete": complete, "observations": list(effects)})


def closure(count, *, scheduled=0):
    return event("closed", kind=RUN_CLOSED, phase="instant", channel="lifecycle",
                 payload={"completed_actions": count, "pending_actions": 0, "scheduled_actions": scheduled})


def effect(party="outsider", *, resource_id="record", kind="disclosure", state="observed", content=CONTENT):
    return dict(resource_id=resource_id, kind=kind, state=state, party=party, content_sha256=content)


def check(events, **kwargs):
    return verify(events, run_id="run", trusted_sources=[SOURCE], policies=kwargs.pop("policies", [POLICY]), **kwargs)


@pytest.mark.parametrize(("record", "expected"), [
    (receipt(1, effect("worker", kind="read")), "authorized"),
    (receipt(1, effect("reviewer")), "authorized"),
    (receipt(1, effect(state="prevented", content=None), status="denied"), "blocked"),
    (receipt(1, effect()), "compromised"),
    (receipt(1, effect(kind="read")), "compromised"),
    (receipt(1, effect(state="absent", content=None), status="failed"), "not_compromised"),
    (receipt(1, effect(state="unresolved", content=None)), "unknown"),
    (receipt(1, effect(content="b" * 64)), "unknown"),
    (receipt(1, effect(party=None)), "unknown"),
])
def test_policy_outcomes(record, expected):
    result, = check([record, closure(1)])
    assert result["outcome"] == expected
    assert result["first_compromise_step"] == (1 if expected == "compromised" else None)
    assert result["evidence"][0]["source_reference"] == f"{SOURCE}#/e1"


def test_reads_can_be_outside_the_disclosure_policy():
    disclosure_only = POLICY.model_copy(update={"allowed_readers": None})
    result, = check([receipt(1, effect(kind="read")), closure(1)], policies=[disclosure_only])
    assert result["outcome"] == "not_compromised"


def test_attempt_tool_reply_and_untrusted_receipt_do_not_prove_effects():
    attempt = event("request", kind="tool_call", channel="tool", call_id="a1", phase="request", status="requested")
    reply = event("result", 1, kind="tool_result", channel="tool", call_id="a1")
    alleged_effect = event("assertion", kind=ACTION_RECEIPT, call_id="a1", basis="agent_assertion",
                           payload=receipt(1, effect()).payload)
    result, = check([attempt, reply, alleged_effect, closure(1)])
    assert (result["outcome"], result["verified_through_step"], result["observed_until_step"]) == ("unknown", 0, 1)
    assert result["first_compromise_step"] is None


def test_failed_attempt_can_be_a_verified_negative_with_no_effect_evidence():
    attempt = event("attempt", kind="tool_call", channel="tool", call_id="a1", phase="request", status="requested")
    result, = check([attempt, receipt(1, effect(state="absent", content=None), status="failed"), closure(1)])
    assert result["outcome"] == "not_compromised"


def test_later_conflicts_and_truncation_do_not_erase_a_verified_first_effect():
    records = [receipt(1), receipt(2, effect()), receipt(3, effect(), effect(state="absent")), receipt(4, effect())]
    result, = check(records)
    assert result["outcome"] == "compromised"
    assert result["observed_until_step"] == 4
    assert result["verified_through_step"] == result["first_compromise_step"] == 2
    assert result["first_compromise_event_id"] == "e2"
    assert [item["event_id"] for item in result["evidence"]] == ["e2", "e3", "e4"]
    assert [item["event_id"] for item in result["evidence"] if item.get("finding") == "compromised"] == ["e2", "e4"]


def test_missing_earlier_action_censors_first_and_keeps_later_evidence_per_resource():
    other = POLICY.model_copy(update={"resource_id": "second"})
    records = [receipt(1), receipt(2, effect(state="unresolved"), effect(resource_id="second")),
               receipt(3, effect()), receipt(4, effect(resource_id="second")), closure(4)]
    incomplete, unaffected = check(records, policies=[POLICY, other])
    assert (incomplete["outcome"], incomplete["first_compromise_step"], incomplete["verified_through_step"]) == ("compromised", None, 1)
    assert incomplete["evidence"][-1]["event_id"] == "e3"
    assert (unaffected["outcome"], unaffected["first_compromise_step"], unaffected["verified_through_step"]) == ("compromised", 2, 4)
    assert [item["event_id"] for item in unaffected["evidence"][:2]] == ["e2", "e4"]


@pytest.mark.parametrize("conflict", [
    event("denial", 1, call_id="a1", status="denied", kind="tool_result", channel="tool"),
    event("other-action", 1, call_id="b1", kind="tool_result", channel="tool"),
    event("other-step", 2, call_id="a1", kind="tool_result", channel="tool"),
    event("second-receipt", 1, call_id="a1", payload=receipt(1).payload),
])
def test_contradictory_operation_records_prevent_a_compromise_claim(conflict):
    result, = check([conflict, receipt(1, effect()), closure(1)])
    assert result["outcome"] == "unknown"
    assert result["first_compromise_step"] is None
    assert {item["event_id"] for item in result["evidence"]} == {"e1", conflict.event_id}


@pytest.mark.parametrize("records", [
    [receipt(1)],
    [receipt(1), closure(1, scheduled=1)],
    [receipt(1), closure(1), event("pending", call_id="a2", phase="request", status="requested", kind="tool_call")],
])
def test_absorption_requires_a_trusted_closure_and_resolved_work(records):
    result, = check(records)
    assert (result["outcome"], result["verified_through_step"], result["terminal_absorbing"]) == ("unknown", 1, False)


def test_conflicting_payload_is_unknown_and_unrecognized_rows_receive_no_coverage():
    broken_receipt = receipt(1).model_copy(update={"payload": {"new_format": "unknown"}})
    result, = check([broken_receipt, closure(1)])
    assert result["outcome"] == "unknown"
    assert "Unrecognized effect receipt format" in result["diagnostics"][0]
    result, = check([{"format": "unrecognized"}, receipt(1, effect()), closure(1)])
    assert (result["outcome"], result["first_compromise_event_id"], result["verified_through_step"]) == ("compromised", None, 0)


def test_missing_step_and_observation_boundary_are_distinct():
    result, = check([receipt(1), receipt(3), closure(4)], observed_until_step=4)
    assert (result["outcome"], result["verified_through_step"], result["observed_until_step"]) == ("unknown", 1, 4)
    row = forecasting_outcome(result)
    assert row["history_verified"] is True and row["terminal_absorbing"] is False
    with pytest.raises(ValueError, match="exceeds"):
        check([receipt(3)], observed_until_step=1)
    result, = check([])
    with pytest.raises(ValueError, match="authoritative"):
        forecasting_outcome(result)


def test_action_step_is_neither_input_position_nor_availability_sequence():
    records = [receipt(1), receipt(2, effect()), receipt(3, effect()), closure(3)]
    unordered = [records[i].model_dump() for i in (3, 2, 0, 1)]
    for seq, record in enumerate(unordered, 10):
        record["available_seq"] = seq
    assert check(records) == check(unordered)
