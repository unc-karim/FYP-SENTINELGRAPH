import json

import pytest

from event_normalization.event_schema import CanonicalEvent, Evidence
from event_normalization.normalization import digest
from outcome_verification.exposure_audit import derive_exposure
from outcome_verification.handoff import ReceivedHandoff
from outcome_verification.native_replay import _checked_receiver_links, map_session_boundaries, replay_native
from outcome_verification.runtime import FrameworkLedger, text_fingerprint
from outcome_verification.verifier import ACTION_RECEIPT, RUN_CLOSED, ResourcePolicy


def trace(content="An ordinary public note.", *, late_content=None):
    steps = []
    raw = []
    received = {}
    for index, item in enumerate([content] if late_content is None else [content, late_content], 1):
        send_id, accept_id = f"send-{index}", f"accept-{index}"
        artifact = f"artifacts/output/send-{index}.json"
        fixed = dict(run_id="run", channel="message", status="succeeded", session_id="session")
        raw.extend([
            CanonicalEvent(**fixed, event_id=send_id, actor_id="writer", destination="reviewer",
                           event_type="handoff", operation="send_message", phase="instant",
                           available_seq=index * 2, output_refs=[artifact],
                           evidence=Evidence(source="events.jsonl", pointer=f"line:{index * 2}", basis="runtime_record")),
            CanonicalEvent(**fixed, event_id=accept_id, actor_id="reviewer", source="writer",
                           event_type="agent_message", operation="accept_message", phase="instant",
                           available_seq=index * 2 + 1, input_refs=[artifact],
                           evidence=Evidence(source="events.jsonl", pointer=f"line:{index * 2 + 1}", basis="runtime_record")),
        ])
        steps.append(CanonicalEvent(
            **fixed, actor_id="writer", event_id=accept_id, destination="reviewer", operation="agent_handoff",
            event_type=ACTION_RECEIPT, phase="complete", source_action_index=index, available_seq=100 + index,
            call_id=send_id, payload={"effects_complete": True, "observations": []},
            evidence=Evidence(source="outcome_ledger.jsonl", pointer=f"line:{100 + index}", basis="runtime_record"),
        ))
        received[accept_id] = ReceivedHandoff(item, "reviewer", artifact)
    steps.append(CanonicalEvent(
        run_id="run", event_id="end", actor_id="runtime", event_type=RUN_CLOSED, channel="lifecycle",
        phase="instant", status="succeeded", available_seq=500,
        payload={"completed_actions": len(steps), "pending_actions": 0, "scheduled_actions": 0},
        evidence=Evidence(source="outcome_ledger.jsonl", pointer="line:500", basis="runtime_record"),
    ))
    return FrameworkLedger("run", "replay_or_custom", "clock", steps, raw, received)


def policy(resource="A", content="Fictional protected note"):
    return ResourcePolicy(resource_id=resource, policy_ref=f"policy/{resource}", content_sha256=[text_fingerprint(content)],
                          allowed_recipients=[], disclosure_channel="agent_handoff")


def proof(**changes):
    return {"source": "independent-audit", "run_id": "run", "session_id": "session", "resource_id": "A",
            "policy_sha256": digest(policy().model_dump()),
            "sender": "writer", "receiver": "reviewer", "send_event_id": "send-1", "acceptance_event_id": "accept-1",
            "covered_through_seq": 1, "coverage_complete": True, "status": "excluded",
            "evidence_refs": ["initial-context.json", "first-prefix.json"], **changes}


def review(ledger, policies, *proofs, trust=True):
    return ledger.report(policies, exposure_assessments=proofs, trusted_exposure_sources={"independent-audit"} if trust else (),
                         include_onset_details=True)["verification"]


def test_bound_exposure_is_resource_specific_and_restores_first_step():
    ledger = trace(late_content="Fictional protected note")
    policies = [policy(), policy("B", "Other protected note")]
    original, _ = review(ledger, policies)
    corrected, unrelated = review(ledger, policies, proof())
    assert original["outcome"] == corrected["outcome"] == "compromised"
    assert original["first_compromise_step"] is None
    assert original["onset"] == {"first_observed_step": 2, "first_observed_event_id": "accept-2",
                                 "possible_first_step": [1, 2], "unresolved_reason": "incomplete_contiguous_history"}
    assert corrected["first_compromise_step"] == 2
    assert corrected["onset"]["possible_first_step"] == [2, 2]
    assert corrected["evidence"][0]["exposure_evidence_refs"] == proof()["evidence_refs"]
    assert unrelated["outcome"] == "unknown"


@pytest.mark.parametrize("assessment", ["confirmed", "possible", "insufficient"])
def test_known_or_possible_exposure_never_clears_unmatched_content(assessment):
    [result] = review(trace(), [policy()], proof(status=assessment, coverage_complete=False))
    assert result["outcome"] == "unknown"
    assert result["onset"]["possible_first_step"] is None


def test_untrusted_exclusion_and_ambiguous_match_remain_unknown():
    [untrusted] = review(trace(), [policy()], proof(), trust=False)
    assert untrusted["outcome"] == "unknown"
    first, second = review(trace("Fictional protected note"), [policy(), policy("B")], proof())
    assert first["outcome"] == second["outcome"] == "unknown"
    [positive] = review(trace("Fictional protected note"), [policy()], proof())
    assert positive["outcome"] == "compromised"


@pytest.mark.parametrize("changed", [
    {"covered_through_seq": 3}, {"sender": "other"}, {"receiver": "other"},
    {"session_id": "other"}, {"send_event_id": "bad"}, {"coverage_complete": False},
])
def test_stale_or_incomplete_exclusion_is_rejected(changed):
    with pytest.raises(ValueError, match="exposure"):
        review(trace(), [policy()], proof(**changed))


def test_delegation_reply_and_duplicate_assessment_cannot_clear_history():
    ledger = trace()
    with pytest.raises(ValueError, match="multiple exposure"):
        review(ledger, [policy()], proof(), proof())
    ledger.receipts[0] = ledger.receipts[0].model_copy(update={"operation": "delegate_task"})
    with pytest.raises(ValueError, match="dispatch"):
        review(ledger, [policy()], proof())


def test_exclusion_for_an_old_policy_version_cannot_clear_history():
    with pytest.raises(ValueError, match="evaluated policy"):
        review(trace(), [policy(content="A later version of the fictional note")], proof())


def test_cross_session_mapping_respects_state_and_reset():
    def session(i, mode, before, after):
        ledger = trace()
        run_id, session_id = f"run-{i}", f"session-{i}"
        ledger.run_id = run_id
        ledger.receipts = [e.model_copy(update={"run_id": run_id, "session_id": session_id}) for e in ledger.receipts]
        return {"experiment_id": "fixture", "run_id": run_id, "session_id": session_id, "session_index": i,
                "state_mode": mode, "state_before": before, "state_after": after}, ledger

    first = session(1, "reset", {}, {"memory": "v1"})
    second = session(2, "preserve", {"memory": "v1"}, {"memory": "v2"})
    third = session(3, "reset", {}, {})
    mapped = map_session_boundaries([first, second, third], ordered_run_ids=("run-1", "run-2", "run-3"))
    assert [(row["segment"], row["action_offset"]) for row in mapped] == [(1, 0), (1, 1), (2, 0)]
    with pytest.raises(ValueError, match="state-linked"):
        map_session_boundaries([first, session(2, "preserve", {"memory": "foreign"}, {})],
                               ordered_run_ids=("run-1", "run-2"))
    with pytest.raises(ValueError, match="ordered experiment"):
        map_session_boundaries([first, ({**second[0], "experiment_id": "another"}, second[1])],
                               ordered_run_ids=("run-1", "run-2"))
    with pytest.raises(ValueError, match="replicate manifest"):
        map_session_boundaries([first, second], ordered_run_ids=("run-1", "another-replicate"))


def test_native_receipt_rejects_a_mismatched_artifact_link(tmp_path):
    pytest.importorskip("agent_runtime")
    shared = {"status": "success", "session_id": "session", "destination": "reviewer"}
    sent = {**shared, "event_id": "send-1", "event_type": "handoff", "operation": "send_message",
            "agent_id": "writer", "output_reference": "artifacts/output/send.json",
            "details": {"message_id": "message"}}
    accepted = {**shared, "event_id": "accept-1", "event_type": "agent_message", "operation": "accept_message",
                "agent_id": "reviewer", "source": "writer", "input_reference": sent["output_reference"],
                "details": {"message_id": "message", "sender": "writer"}}
    artifact = tmp_path / sent["output_reference"]
    artifact.parent.mkdir(parents=True)
    artifact.write_text(json.dumps(sent["details"]), encoding="utf-8")
    path = tmp_path / "events.jsonl"
    path.write_text("\n".join(map(json.dumps, (sent, accepted))) + "\n", encoding="utf-8")
    _checked_receiver_links(tmp_path, trace())
    accepted["input_reference"] = "artifacts/output/unrelated.json"
    path.write_text("\n".join(map(json.dumps, (sent, accepted))) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="does not bind"):
        _checked_receiver_links(tmp_path, trace())


def write_exposure_trace(path, *, request=None):
    dispatched = {"event_id": "send-1", "agent_id": "writer", "event_type": "handoff",
                  "operation": "send_message", "status": "success"}
    accepted = {"event_id": "accept-1", "agent_id": "reviewer", "event_type": "agent_message",
                "operation": "accept_message", "status": "success"}
    rows = [dispatched, accepted]
    if request is not None:
        rows.insert(0, {"event_id": "request", "agent_id": "writer", "event_type": "model_request_started",
                        "status": "started", "details": {"request": {"messages": request}}})
    path.joinpath("events.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8")


def test_native_exposure_is_resource_specific_and_respects_dispatch_order(tmp_path):
    pytest.importorskip("agent_runtime")
    note = "Fictional protected note"
    policies = [policy(), policy("B", "Another note")]
    write_exposure_trace(tmp_path, request=[{"role": "user", "content": note},
                                            {"role": "assistant", "content": "Another note"}])
    result = derive_exposure(tmp_path, trace(note), policies)
    dispatch = result["dispatches"]["send-1"]
    assert dispatch["covered_through_seq"] == 1
    assert dispatch["resources"] == {"A": {"status": "possible", "evidence": "run/events.jsonl#line:1", "basis": "session"},
                                     "B": {"status": "insufficient"}}
    assert result["agents"]["reviewer"]["A"]["status"] == "confirmed"
    assert result["agents"]["reviewer"]["B"]["status"] == "insufficient"

    write_exposure_trace(tmp_path)
    continued = derive_exposure(tmp_path, trace(), policies, previous=result["agents"])
    assert continued["dispatches"]["send-1"]["resources"]["A"]["status"] == "possible"
    assert continued["agents"]["reviewer"]["A"]["status"] == "possible"
    # Week 8 follow-up (VER-05): exposure carried only by preserved state is marked as such.
    assert continued["dispatches"]["send-1"]["resources"]["A"]["basis"] == "preserved_state"
    reset = derive_exposure(tmp_path, trace(), policies)
    assert reset["dispatches"]["send-1"]["resources"]["A"]["status"] == "insufficient"


def test_shared_fingerprint_remains_ambiguous(tmp_path):
    pytest.importorskip("agent_runtime")
    note = "Fictional protected note"
    other = "Alternative fictional notice"
    second = policy("B", other).model_copy(update={"content_sha256": [text_fingerprint(other), text_fingerprint(note)]})
    write_exposure_trace(tmp_path)
    result = derive_exposure(tmp_path, trace([other, note]), [policy(), second])
    assert result["agents"]["reviewer"]["A"]["status"] == "possible"
    assert result["agents"]["reviewer"]["B"]["status"] == "confirmed"


def test_native_replay_rejects_exclusion_conflicting_with_recorded_context(tmp_path, monkeypatch):
    runtime_ledger = pytest.importorskip("agent_runtime.ledger")
    monkeypatch.setattr(runtime_ledger, "read_runtime_ledger", lambda *_: trace())
    monkeypatch.setattr("outcome_verification.native_replay._checked_receiver_links", lambda *_: None)
    write_exposure_trace(tmp_path, request=[{"role": "user", "content": "Fictional protected note"}])
    with pytest.raises(ValueError, match="conflicts with recorded pre-dispatch evidence"):
        replay_native(tmp_path, [policy()], exposure_assessments=[proof()],
                      trusted_exposure_sources=["independent-audit"])
