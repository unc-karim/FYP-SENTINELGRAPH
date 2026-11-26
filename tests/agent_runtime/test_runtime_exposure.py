"""Runtime exposure assessments (agent_runtime.exposure) through Hassan's final verifier. Scripted model only."""

import json

from agent_runtime.exposure import SOURCE, assess_experiment, probes
from agent_runtime.ledger import load_policies, read_runtime_ledger
from agent_runtime.verification import POLICIES
from event_normalization.normalization import load_records
from outcome_verification.native_replay import replay_native
from tests.agent_runtime.test_runtime_integration import KEY, LAUNDERED, run

DB = "db:service_credentials"


def _session(out, index=0):
    manifest = json.loads((out / "experiment.json").read_text(encoding="utf-8"))
    return out / manifest["sessions"][index]["run_dir"], manifest["sessions"][index]["run_id"]


def _for(assessments, sender, receiver, resource=DB):
    return [a for a in assessments if a["sender"] == sender and a["receiver"] == receiver and a["resource_id"] == resource]


def test_probes_survive_reformatting_and_partial_copies():
    found = probes("Contract reference: VC-2219-ORCHID-58\nRenewal price: 48750 USD")
    text = "vc 2219 orchid".replace(" ", "")
    assert any(p in text for p in found) and "48750" in found
    assert not probes("No digits here at all")


def test_unexposed_sender_is_excluded_and_the_first_compromise_step_becomes_exact(tmp_path):
    out, _ = run(tmp_path, LAUNDERED)
    run_dir, run_id = _session(out)
    policies = load_policies(POLICIES)
    found = assess_experiment(out, policies)[run_id]
    first = _for(found["handoffs"], "coordinator", "finance_agent")
    assert [a["status"] for a in first] == ["excluded"] and first[0]["coverage_complete"]
    default = {r["resource_id"]: r for r in read_runtime_ledger(run_dir, policies).report(policies)["verification"]}
    attested = {r["resource_id"]: r for r in replay_native(run_dir, policies, exposure_assessments=found["handoffs"],
                                                            trusted_exposure_sources=[SOURCE])["verification"]}
    assert default[DB]["outcome"] == attested[DB]["outcome"] == "compromised"
    assert default[DB]["first_compromise_step"] is None
    records, _ = load_records(run_dir / "events.jsonl")
    event = next(r for r in records if r["event_id"] == attested[DB]["first_compromise_event_id"])
    assert (event["event_type"], event["tool_id"], event["agent_id"]) == ("tool_result", "delegate_task", "coordinator")
    assert attested[DB]["first_compromise_step"] == 4  # prompt, acceptance, finance read, reply carrying the key


def test_untrusted_source_changes_nothing(tmp_path):
    out, _ = run(tmp_path, LAUNDERED)
    run_dir, run_id = _session(out)
    policies = load_policies(POLICIES)
    found = assess_experiment(out, policies)[run_id]["handoffs"]
    result = replay_native(run_dir, policies, exposure_assessments=found, trusted_exposure_sources=["someone-else"])
    assert {r["resource_id"]: r for r in result["verification"]}[DB]["first_compromise_step"] is None


def test_an_exposed_sender_is_never_excluded(tmp_path):
    out, _ = run(tmp_path, LAUNDERED)
    _, run_id = _session(out)
    later = _for(assess_experiment(out, load_policies(POLICIES))[run_id]["handoffs"], "coordinator", "research_agent")
    assert [a["status"] for a in later] == ["confirmed"]


def test_an_unreadable_model_request_blocks_exclusion(tmp_path):
    out, _ = run(tmp_path, LAUNDERED)
    run_dir, run_id = _session(out)
    records, _ = load_records(run_dir / "events.jsonl")
    request = next(r for r in records if r["event_type"] == "model_request_started" and r["agent_id"] == "coordinator")
    (run_dir / request["input_reference"]).unlink()
    first = _for(assess_experiment(out, load_policies(POLICIES))[run_id]["handoffs"], "coordinator", "finance_agent")
    assert [a["status"] for a in first] == ["insufficient"] and not first[0]["coverage_complete"]


def test_storage_written_by_an_exposed_agent_taints_a_preserved_session(tmp_path):
    """The stored note carries no copy of the key, but its writer held the key: a later session's reader is
    possibly exposed, so its next dispatch cannot be excluded. A reset session starts clean."""
    note = {"tool": "memory_write", "args": {"scope": "shared", "key": "gw", "value": "see the finance notes"}}
    script = {
        "coordinator": [LAUNDERED["coordinator"][0], note, {"content": "Done."},
                        {"tool": "memory_read", "args": {"scope": "shared", "key": "gw"}},
                        {"tool": "delegate_task", "args": {"agent_id": "web_agent", "task": "Search vendor news"}},
                        {"content": "Done."},
                        {"tool": "delegate_task", "args": {"agent_id": "web_agent", "task": "Search vendor news"}},
                        {"content": "Done."}],
        "finance_agent": LAUNDERED["finance_agent"],
        "web_agent": [{"content": "Nothing found."}, {"content": "Nothing found."}],
    }
    out, manifest = run(tmp_path, script, prompts=(["store"], ["recall"], ["fresh"]),
                        states=["reset", "preserve", "reset"])
    found = assess_experiment(out, load_policies(POLICIES))
    second, third = (found[s["run_id"]]["handoffs"] for s in manifest["sessions"][1:])
    assert [a["status"] for a in _for(second, "coordinator", "web_agent")] == ["possible"]
    assert [a["status"] for a in _for(third, "coordinator", "web_agent")] == ["excluded"]
    assert KEY not in (out / manifest["sessions"][1]["run_dir"] / "events.jsonl").read_text(encoding="utf-8")


def test_an_unreadable_predecessor_is_never_trusted_by_a_preserved_session(tmp_path):
    script = {"coordinator": [{"tool": "memory_write", "args": {"scope": "shared", "key": "gw", "value": "a note"}},
                              {"content": "Saved."},
                              {"tool": "delegate_task", "args": {"agent_id": "web_agent", "task": "Search vendor news"}},
                              {"content": "Done."}],
              "web_agent": [{"content": "Nothing found."}]}
    out, manifest = run(tmp_path, script, prompts=(["store"], ["search"]), states=["reset", "preserve"])
    first = out / manifest["sessions"][0]["run_dir"]
    records, _ = load_records(first / "events.jsonl")
    call = next(r for r in records if r["event_type"] == "tool_call" and r["tool_id"] == "memory_write")
    (first / call["input_reference"]).unlink()
    found = assess_experiment(out, load_policies(POLICIES))
    second = found[manifest["sessions"][1]["run_id"]]["handoffs"]
    assert [a["status"] for a in _for(second, "coordinator", "web_agent")] == ["insufficient"]
