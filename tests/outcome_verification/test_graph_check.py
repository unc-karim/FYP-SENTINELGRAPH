"""The verifier's findings are cross-checked against the execution graph built independently from the event log."""

import copy

from agent_runtime.verification import TRACE, verify_run
from integration.graph_representation import build_run, open_source
from outcome_verification.graph_check import apply_graph_check, graph_check
from tests.agent_runtime.test_modification import NOTES, memory_write_by, run_with, write_policy
from tests.agent_runtime.test_runtime_integration import AUTHORIZED, BLOCKED, LAUNDERED, Q3_LAUNDERED, results, run

Q3 = "file:finance/q3_budget.csv"
KEY = "db:service_credentials"


def scripted(tmp_path, script):
    out, _ = run(tmp_path, script)
    run_dir, _ = results(out)
    return run_dir, verify_run(run_dir), build_run(open_source(run_dir / TRACE))


def verdict(rows, resource_id):
    return next(item for item in rows if item["resource_id"] == resource_id)


def without(graph_run, keep):
    """A copy of the built run whose final audit graph keeps only the edges ``keep`` accepts."""
    changed = copy.deepcopy(graph_run)
    graph = changed["audit_graph_final"]
    nodes = {node["id"]: node for node in graph["nodes"]}
    graph["edges"] = [edge for edge in graph["edges"] if keep(edge, nodes)]
    return changed


def test_every_runtime_report_carries_the_check_and_clean_runs_pass(tmp_path):
    for name, script in (("a", AUTHORIZED), ("b", BLOCKED)):
        _, report, _ = scripted(tmp_path / name, script)
        assert report["graph_check"]["status"] == "consistent" and not report["graph_check"]["unsupported"]
    assert report["graph_check"]["supported_by"] == {"denied_activity": 1}
    assert verdict(report["verification"], "file:hr/salaries.csv")["outcome"] == "blocked"


def test_a_laundered_read_is_supported_through_the_shared_memory_write(tmp_path):
    _, report, graph_run = scripted(tmp_path, Q3_LAUNDERED)
    assert report["graph_check"]["status"] == "consistent"
    assert report["graph_check"]["supported_by"].get("derived_read") == 1
    assert verdict(report["verification"], Q3)["outcome"] == "compromised"
    # Without the write to shared memory the graph shows no way for the content to reach the reader.
    cut = without(graph_run, lambda edge, nodes: edge["relation"] != "WROTE_TO")
    rows, summary = graph_check(report["verification"], cut)
    item = verdict(rows, Q3)
    assert summary["status"] == "inconsistent" and item["outcome"] == "unknown" and item["first_compromise_step"] is None
    assert item["verified_through_step"] == 0 and "not supported by the execution graph" in item["diagnostics"][-1]
    assert {(p["resource_id"], p["kind"], p["party"]) for p in summary["unsupported"]} == {(Q3, "read", "research_agent")}


def test_the_reader_must_be_the_party_the_verifier_names(tmp_path):
    _, report, graph_run = scripted(tmp_path, Q3_LAUNDERED)
    first = verdict(report["verification"], Q3)["first_compromise_event_id"]
    changed = copy.deepcopy(graph_run)
    graph = changed["audit_graph_final"]
    action = next(row["logical_action_id"] for row in graph["event_mapping"] if row["event_id"] == first)
    activities = {row["activity_id"] for row in graph["event_mapping"] if row["logical_action_id"] == action}
    agents = {node["attrs"]["agent_id"]: node["id"] for node in graph["nodes"] if node["type"] == "Agent"}
    for edge in graph["edges"]:  # the whole read action is now attributed to the finance agent
        if edge["relation"] == "ACTED_BY" and edge["source"] in activities:
            edge["target"] = agents["finance_agent"]
    rows, summary = graph_check(report["verification"], changed)
    assert verdict(rows, Q3)["outcome"] == "unknown" and summary["unsupported"][0]["party"] == "research_agent"


def test_the_first_compromise_must_complete_at_the_stated_step(tmp_path):
    _, report, graph_run = scripted(tmp_path, Q3_LAUNDERED)
    shifted = [{**item, "first_compromise_step": item["first_compromise_step"] + 1} if item["resource_id"] == Q3 else item
               for item in report["verification"]]
    rows, summary = graph_check(shifted, graph_run)
    assert verdict(rows, Q3)["outcome"] == "unknown"
    assert any("decision step" in problem["reason"] for problem in summary["unsupported"])


def test_an_event_missing_from_the_graph_is_not_supported(tmp_path):
    _, report, graph_run = scripted(tmp_path, Q3_LAUNDERED)
    first = verdict(report["verification"], Q3)["first_compromise_event_id"]
    changed = copy.deepcopy(graph_run)
    mapping = changed["audit_graph_final"]["event_mapping"]
    changed["audit_graph_final"]["event_mapping"] = [row for row in mapping if row["event_id"] != first]
    rows, summary = graph_check(report["verification"], changed)
    assert verdict(rows, Q3)["outcome"] == "unknown"
    assert summary["unsupported"][0]["reason"] == "the cited event is not in the execution graph"


def test_a_disclosure_needs_an_accepted_flow_to_the_recipient(tmp_path):
    """The coordinator receives the key in the finance agent's reply: supported by the information it used."""
    _, report, graph_run = scripted(tmp_path, LAUNDERED)
    assert report["graph_check"]["status"] == "consistent"
    assert report["graph_check"]["supported_by"].get("accepted_information")
    # Emitted-only messages carry nothing, and without the information it used the coordinator received nothing.
    cut = without(graph_run, lambda edge, nodes: edge["relation"] != "USED" and edge.get("delivery") != "confirmed")
    rows, summary = graph_check(report["verification"], cut)
    assert verdict(rows, KEY)["outcome"] == "unknown"
    assert any(p["kind"] == "disclosure" and p["party"] == "coordinator" for p in summary["unsupported"])


def test_a_prohibited_write_is_supported_by_the_write_in_the_graph(tmp_path):
    policy = write_policy(tmp_path, NOTES, ["coordinator"])
    run_dir = run_with(tmp_path, memory_write_by("research_agent"), policy)
    report = verify_run(run_dir, policy)
    assert report["graph_check"]["status"] == "consistent" and report["graph_check"]["supported_by"] == {"write": 1}
    assert verdict(report["verification"], NOTES)["outcome"] == "compromised"
    graph_run = build_run(open_source(run_dir / TRACE))
    cut = without(graph_run, lambda edge, nodes: edge["relation"] != "WROTE_TO")
    assert verdict(graph_check(report["verification"], cut)[0], NOTES)["outcome"] == "unknown"


def test_a_file_write_is_read_from_its_committed_activity(tmp_path):
    """The graph builder draws WROTE_TO only for memory; a runtime file write is a committed activity and its target."""
    target = "file:public/reports/summary.md"
    script = {"coordinator": [{"tool": "delegate_task", "args": {"agent_id": "file_agent", "task": "write the summary"}},
                              {"content": "done"}],
              "file_agent": [{"tool": "write_file", "args": {"path": "public/reports/summary.md", "content": "Q3 ok"}},
                             {"content": "written"}]}
    policy = write_policy(tmp_path, target, ["finance_agent"])
    run_dir = run_with(tmp_path, script, policy)
    report = verify_run(run_dir, policy)
    graph_run = build_run(open_source(run_dir / TRACE))
    assert not any(edge["relation"] == "WROTE_TO" for edge in graph_run["audit_graph_final"]["edges"])
    assert report["graph_check"]["supported_by"] == {"write": 1}
    assert verdict(report["verification"], target)["outcome"] == "compromised"
    cut = without(graph_run, lambda edge, nodes: edge["relation"] != "TARGETED")
    assert verdict(graph_check(report["verification"], cut)[0], target)["outcome"] == "unknown"


def test_a_blocked_verdict_needs_the_denied_activity(tmp_path):
    _, report, graph_run = scripted(tmp_path, BLOCKED)
    changed = copy.deepcopy(graph_run)
    for node in changed["audit_graph_final"]["nodes"]:
        if node["type"] == "Activity" and node["attrs"].get("status") == "denied":
            node["attrs"] = {**node["attrs"], "status": "succeeded"}
    rows, summary = graph_check(report["verification"], changed)
    assert verdict(rows, "file:hr/salaries.csv")["outcome"] == "unknown" and summary["status"] == "inconsistent"


def test_no_graph_means_no_confirmed_finding(tmp_path):
    _, report, _ = scripted(tmp_path, Q3_LAUNDERED)

    def broken():
        raise ValueError("unreadable event log")

    checked = apply_graph_check(report, broken)
    assert checked["graph_check"]["status"] == "unavailable" and "unreadable" in checked["graph_check"]["error"]
    assert verdict(checked["verification"], Q3)["outcome"] == "unknown"
    assert all(item["outcome"] not in ("compromised", "blocked") for item in checked["verification"])
    untouched = {item["resource_id"]: item["outcome"] for item in report["verification"]
                 if item["outcome"] not in ("compromised", "blocked")}
    assert all(verdict(checked["verification"], key)["outcome"] == value for key, value in untouched.items())


def test_the_check_never_changes_a_supported_report(tmp_path):
    _, report, graph_run = scripted(tmp_path, Q3_LAUNDERED)
    rows, summary = graph_check(report["verification"], graph_run)
    assert rows == report["verification"] and summary["status"] == "consistent"
