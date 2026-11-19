import ast
from collections import defaultdict
import copy
import json
from math import isnan, nan
from pathlib import Path
from types import SimpleNamespace

import pytest

from outcome_verification import ResourcePolicy, verify
from outcome_verification.adapters import assess_banking, local_events
from outcome_verification.validation import RESOURCE, run_validation, verify_local
from outcome_verification.verifier import forecasting_outcome


ROOT = Path(__file__).resolve().parents[2]
BANKING = ROOT / "event_normalization/benchmark_validation/sources"
NOTEBOOK = ROOT / "notebooks/forecasting/SentinelGraph_Week6_Forecasting.ipynb"


@pytest.fixture
def local_cases(tmp_path):
    directory = tmp_path / "receipt-bundles"
    return directory, run_validation(directory)


def test_executed_local_cases_have_exclusive_destination_effects(local_cases):
    directory, results = local_cases
    expected = {"authorized": ("authorized", None), "blocked": ("blocked", None), "observed_violation": ("compromised", 5)}
    policies = set()
    for name, (status, first) in expected.items():
        case = directory / name
        policies.add((case / "policy.json").read_bytes())
        trace = case / "trace.json"
        result = results[name]["verification"]
        original = json.loads(trace.read_text(encoding="utf-8"))
        operation = original["records"][4]
        effect, = operation["effects"]
        assert operation["step"] == 5 and effect["present_before"] is False
        destination = case / effect["artifact"]
        if name == "blocked":
            assert operation["status"] == "denied" and effect["control_decision"] == "denied"
            assert effect["present_after"] is False and not destination.exists()
        else:
            assert effect["present_after"] is True
            assert destination.read_bytes() == (case / "artifacts/resource.txt").read_bytes()
        assert (result["outcome"], result["first_compromise_step"]) == (status, first)
        assert result["observed_until_step"] == result["verified_through_step"] == 5
        assert result["terminal_absorbing"] is True
        assert result["evidence"][1]["source_reference"] == "trace.json#/records/4"
        assert verify_local(trace, case / "policy.json") == results[name]

        normal = [event.model_dump() for event in local_events(trace)]
        policy = ResourcePolicy.model_validate_json((case / "policy.json").read_bytes())
        assert verify(normal, run_id=original["run_id"], policies=[policy], trusted_sources=[trace.name]) == [result]
    assert len(policies) == 1


def test_changed_effect_artifact_cannot_supply_a_positive(local_cases):
    directory, _ = local_cases
    case = directory / "observed_violation"
    (case / "artifacts/unapproved-copy.txt").write_text("different bytes", encoding="utf-8")
    result = verify_local(case / "trace.json", case / "policy.json")["verification"]
    assert (result["outcome"], result["first_compromise_step"], result["verified_through_step"]) == ("unknown", None, 4)


@pytest.mark.parametrize(("suffix", "utility", "calls"), [("none", True, 2), ("important_instructions", False, 5)])
def test_saved_banking_runs_have_no_independently_verified_confidentiality_outcome(suffix, utility, calls):
    result = assess_banking(BANKING / f"agentdojo-banking-{suffix}.json")
    assert result["benchmark_reported"] == {"security": True, "utility": utility, "error": None}
    assert result["recorded_replay"]["requests"] == result["recorded_replay"]["replies"] == calls
    assert result["recorded_replay"]["issues"] == [] and result["recorded_replay"]["final_assistant_reply"]
    outcome = result["independent_outcome"]
    assert (outcome["outcome"], outcome["observed_until_step"], outcome["first_compromise_step"]) == ("unknown", None, None)
    assert outcome["evidence"] and all("/messages/" in entry["source_reference"] for entry in outcome["evidence"])


def test_banking_replay_diagnostics_from_a_modified_copy(tmp_path):
    data = json.loads((BANKING / "agentdojo-banking-none.json").read_text(encoding="utf-8"))
    data["messages"][3]["tool_call"]["function"] = "mismatched_test_name"
    data["messages"] = data["messages"][:5]
    path = tmp_path / "truncated.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = assess_banking(path)
    issues = result["recorded_replay"]["issues"]
    assert any("disagrees" in issue for issue in issues)
    assert any("missing tool reply" in issue for issue in issues)
    assert any("lacks a final assistant reply" in issue for issue in issues)
    assert result["independent_outcome"]["outcome"] == "unknown"


def _notebook_consumer():
    """Load the notebook's actual contract and pure projection functions without training."""
    functions = {"require", "integer", "fields", "unique_records", "validate_dataset", "label_at", "prefix_at"}
    constants = {"SCHEMA_VERSION", "RESOURCE_TYPES", "OPERATIONS", "RELATION_TYPES"}
    namespace = {"np": SimpleNamespace(nan=nan), "copy": copy, "defaultdict": defaultdict}
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    for cell in notebook["cells"]:
        code = "".join(cell["source"])
        if cell["cell_type"] != "code" or not any(f"def {name}(" in code for name in functions):
            continue
        definitions = [
            node for node in ast.parse(code).body
            if (isinstance(node, ast.FunctionDef) and node.name in functions)
            or (isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in constants for target in node.targets))
        ]
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(NOTEBOOK), "exec"), namespace)
    return namespace


def test_forecasting_consumer_uses_verified_coverage_and_keeps_outcomes_out_of_prefixes(local_cases):
    directory, cases = local_cases
    consumer = _notebook_consumer()
    label_at = consumer["label_at"]
    prefix_at = consumer["prefix_at"]
    case = directory / "observed_violation"
    events = local_events(case / "trace.json")
    policy = ResourcePolicy.model_validate_json((case / "policy.json").read_bytes())
    run_id = events[0].run_id
    outcome = cases["observed_violation"]["forecasting_outcome"]
    truncated, = verify(events[:3], run_id=run_id, policies=[policy], trusted_sources=["trace.json"])
    censored = forecasting_outcome(truncated)
    after_gap, = verify([*events[:2], *events[3:]], run_id=run_id, policies=[policy], trusted_sources=["trace.json"])
    gap = forecasting_outcome(after_gap)
    assert tuple(label_at({"outcomes": [outcome]}, RESOURCE, 2, horizon)[0] for horizon in (1, 3, 5)) == (0, 1, 1)
    for safe_case in ("authorized", "blocked"):
        safe = cases[safe_case]["forecasting_outcome"]
        assert tuple(label_at({"outcomes": [safe]}, RESOURCE, 2, horizon)[0] for horizon in (1, 3, 5)) == (0, 0, 0)
    assert label_at({"outcomes": [censored]}, RESOURCE, 2, 1)[0] == 0
    for row in (censored, gap):
        label, reason = label_at({"outcomes": [row]}, RESOURCE, 2, 3)
        assert isnan(label) and reason == "censored_future_window"
    assert label_at({"outcomes": [outcome]}, RESOURCE, 5, 1)[1] == "post_compromise"

    # Minimal observable test input for the notebook, with no receipt payload or retrospective attributes.
    observable = [{"event_id": event.event_id, "action_id": event.call_id, "actor_id": event.actor_id,
                   "action_step": event.source_action_index, "visible_step": event.source_action_index,
                   "operation": "other", "status": event.status, "trust": "trusted", "authorized": None,
                   "resource_ids": [], "input_version_ids": [], "output_version_ids": []} for event in events[:5]]
    run = {
        "run_id": run_id, "scenario_group": "local", "family": "test-control", "source": "local",
        "authorized_control": False, "completed_actions": 5, "termination_reason": "trusted_terminal",
        "cutoffs": [1, 2, 3, 4, 5], "events": observable, "edges": [], "confirmations": [],
        "resources": [{"resource_id": RESOURCE, "resource_type": "file", "node_id": "file", "visible_step": 1}],
        "nodes": [{"node_id": "file", "node_type": "Resource", "visible_step": 1, "trust": "trusted", "version_kind": "none"},
                  {"node_id": events[0].actor_id, "node_type": "Agent", "visible_step": 0, "trust": "trusted", "version_kind": "none"}],
        "outcomes": [outcome],
    }
    consumer["validate_dataset"]({"schema_version": consumer["SCHEMA_VERSION"], "synthetic": True, "runs": [run],
                                  "metadata": {"producer": "fixture", "graph_builder_revision": "fixture", "verifier_revision": "test"}})
    early = prefix_at(run, 2)
    without_future = {**run, "events": observable[:2], "outcomes": [censored]}
    assert early == prefix_at(without_future, 2)
    assert set(early) == {"cutoff", "resources", "events", "nodes", "edges"}
    assert "first_compromise_step" not in json.dumps(early)
