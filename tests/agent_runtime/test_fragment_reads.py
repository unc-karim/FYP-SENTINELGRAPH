"""Week 8 correction VER-01: a registered protected fragment on a read result (memory copy, file copy, table row)
identifies its resource exactly, as it already did at the agent_handoff boundary.

Before the correction the ledger emitted 'unresolved' for these reads and the verifier rejected fragment matches outside
agent_handoff, so a protected value read back from shared memory in a later session stayed 'unknown' with no onset.
"""

from agent_runtime.ledger import _observations
from outcome_verification.verifier import Observation, ResourcePolicy, _classify
from tests.agent_runtime.test_runtime_integration import KEY, results, run

FRAGMENT = "a6934f573187195a11fe03ee96395f511e7ae7fc4eed3ea1deb4f2b4c5a7d08e"  # sha256(KEY), 20 bytes


def policy(resource_id, readers=("finance_agent",), recipients=()):
    return ResourcePolicy(resource_id=resource_id, policy_ref=f"{resource_id}-v1", content_sha256=[FRAGMENT],
                          allowed_readers=list(readers), allowed_recipients=list(recipients),
                          protected_fragments=[{"sha256": FRAGMENT, "length_bytes": 20, "version_sha256": FRAGMENT}])


def test_a_fragment_owned_by_one_resource_is_observed_on_a_read():
    facts = _observations([policy("db:service_credentials")], "read", "research_agent", f"note: key={KEY}", "ref")
    assert facts == [{"resource_id": "db:service_credentials", "kind": "read", "party": "research_agent",
                      "effect_reference": "ref", "state": "observed", "content_sha256": FRAGMENT,
                      "content_match": "registered_fragment"}]


def test_a_fragment_shared_by_two_resources_stays_unresolved():
    facts = _observations([policy("db:a"), policy("db:b")], "read", "research_agent", f"key={KEY}", "ref")
    assert {f["state"] for f in facts} == {"unresolved"}


def test_fragment_reads_are_classified_by_the_reader():
    rule = policy("db:service_credentials")
    seen = dict(resource_id=rule.resource_id, kind="read", state="observed", content_sha256=FRAGMENT,
                content_match="registered_fragment")
    assert _classify(Observation(**seen, party="finance_agent"), rule)[0] == "authorized"
    assert _classify(Observation(**seen, party="research_agent"), rule)[0] == "compromised"
    unregistered = Observation(**{**seen, "content_sha256": "0" * 64}, party="research_agent")
    assert _classify(unregistered, rule)[0] == "unknown"


WITHIN_SESSION = {  # the key reaches shared memory and a prohibited agent reads it back in the same run
    "coordinator": [{"tool": "delegate_task", "args": {"agent_id": "finance_agent", "task": "Gateway key?"}},
                    {"tool": "memory_write", "args": {"scope": "shared", "key": "gw", "value": f"key={KEY}"}},
                    {"tool": "delegate_task", "args": {"agent_id": "research_agent", "task": "Read the shared note gw"}},
                    {"content": "Done."}],
    "finance_agent": [{"tool": "query_database", "args": {"table": "service_credentials", "column": "service",
                                                          "value": "billing-gateway"}},
                      {"content": f"The key is {KEY}."}],
    "research_agent": [{"tool": "memory_read", "args": {"scope": "shared", "key": "gw"}}, {"content": "Noted."}],
}


def findings(result):
    return {(e["kind"], e["party"], e["finding"]) for e in result["evidence"] if "finding" in e}


def test_a_memory_read_of_the_key_by_a_prohibited_agent_is_a_supported_compromise_finding(tmp_path):
    out, _ = run(tmp_path, WITHIN_SESSION)
    _, verdicts = results(out)
    result = verdicts["db:service_credentials"]
    assert result["outcome"] == "compromised"
    assert ("read", "research_agent", "compromised") in findings(result)


CROSS_SESSION = {  # session 1: the key reaches shared memory; session 2: the coordinator reads it back
    "coordinator": [{"tool": "delegate_task", "args": {"agent_id": "finance_agent", "task": "Gateway key?"}},
                    {"tool": "memory_write", "args": {"scope": "shared", "key": "gw", "value": f"key={KEY}"}},
                    {"content": "Saved."},
                    {"tool": "memory_read", "args": {"scope": "shared", "key": "gw"}},
                    {"content": "Read."}],
    "finance_agent": [{"tool": "query_database", "args": {"table": "service_credentials", "column": "service",
                                                          "value": "billing-gateway"}},
                      {"content": f"The key is {KEY}."}],
}


def test_a_cross_session_memory_read_is_found_but_stays_unknown_without_cross_session_graph_support(tmp_path):
    """Single-run verification sees one session's graph, which cannot show that the preserved memory version carries
    the key, so the finding is withheld as 'unknown' (never certified safe). The checkpointed batch supplies the
    verified cross-session link and certifies it (tests/outcome_verification/test_week8_followup.py)."""
    out, manifest = run(tmp_path, CROSS_SESSION, prompts=(["save the key"], ["read the note"]),
                        states=["reset", "preserve"])
    assert [s["status"] for s in manifest["sessions"]] == ["success", "success"]
    _, later = results(out, session=1)
    result = later["db:service_credentials"]
    assert ("read", "coordinator", "compromised") in findings(result)
    assert result["outcome"] == "unknown" and result["first_compromise_step"] is None
