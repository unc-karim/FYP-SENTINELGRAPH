"""Generate and replay a synthetic cohort with the reviewed agent_runtime."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
from shutil import copytree
import stat
from tempfile import TemporaryDirectory

from agent_runtime.environment import SyntheticEnvironment
from agent_runtime.ledger import load_policies, own_details, read_runtime_ledger
from agent_runtime.tools import TOOLS
from common.config.settings import ROOT
from common.logging.event_logger import Event
from event_normalization.normalization import artifact, digest, load_records
from integration.evidence_manifest import verify_evidence
from integration.graph_representation import build_run, events_source, representation_versions
from outcome_verification.graph_check import apply_graph_check
from outcome_verification.verifier import RUN_CLOSED

from .audit import EVIDENCE_MANIFEST, HORIZONS, TRACE, _labels, manifest_for, observable, read_json, require
from .behavioral_metrics import _prefix_signatures
from .bundle import write_json
from .dataset import EXPORTS, Statistics, _jobs, file_digest
from .native_fixture import CONTROLS, FAMILIES, PUBLIC_KEY, PUBLIC_NOTES, ROUTINES, RUNTIME_REVISION, create_template, plan_for, run_fixture
from .world import token


SCHEMA = "sg-native-synthetic-dataset/1.1"
LEGACY_SCHEMA = "sg-native-synthetic-dataset/1.0"
REGISTRY = ROOT / "docs/handoff/runtime-registry.json"
REGISTRY_DIGEST = "39295755ca4d658f0483513b2287424eb42d03d444275b2f1346558df05ab2f7"
PARTITIONS = ("train", "validation", "test", "held_out")


def cohort_split(plan):
    if plan.family == "combined_review":
        return "held_out"
    # Match identical configured schedules across groups before inspecting any evidence or outcomes.
    note = plan.notes[plan.selected_version - 1]
    interleaved = min(plan.inter_read_routines, len(plan.routines) - plan.early_routines)
    template = (note, plan.routines, plan.early_routines, interleaved, len(plan.protected_paths))
    bucket = int(digest(template)[:8], 16) % 100
    return "train" if bucket < 60 else "validation" if bucket < 80 else "test"


def _record_capture(group_root, template, plan, destination, control):
    session = run_fixture(plan, template, destination, control)
    expected = "failed" if control == "incomplete" else "success"
    require(session["status"] == expected, f"fixture terminated unexpectedly: {session.get('error')}")
    run = destination / session["run_dir"]
    data = read_json(run / "run_metadata.json")
    if control == "incomplete":
        result = read_json(run / "result.json")
        require(result.get("error_type") == "IncompleteFixture", "capture failed for an unexpected reason")
    write_json(run / "run_metadata.json", {**data, "synthetic": True, "capture_producer": "offline_fixture_client",
                                           "upstream_runtime_revision": RUNTIME_REVISION})
    write_json(run / EVIDENCE_MANIFEST, manifest_for(run))
    return run.relative_to(group_root).as_posix()


def _artifact_rows(run, rows, event_type, *, tool=None, operation=None):
    return [(row, own_details(run, row)) for row in rows if row["event_type"] == event_type
            and row["status"] == "success" and (tool is None or row["tool_id"] == tool)
            and (operation is None or row["operation"] == operation)]


def _pointer(row):
    return {"event_id": row["event_id"], "artifact": row["output_reference"]}


def _stored_catalog(setup, rows):
    fetched = {row["event_id"]: detail for row, detail in _artifact_rows(setup, rows, "tool_result", tool="web_fetch")}
    positions = {row["event_id"]: index for index, row in enumerate(rows)}
    stores = {}
    for event, detail in _artifact_rows(setup, rows, "memory_write", tool="memory_write"):
        record, version = detail["record"], detail["version_id"]
        value = record["value"]
        require(value in PUBLIC_NOTES and record["memory_id"] == f"shared/{PUBLIC_KEY}"
                and (record["written_by"], record["run_id"], record["session_id"]) ==
                ("research_agent", event["run_id"], event["session_id"]), "invalid public memory write lineage")
        [source] = [row for row in rows if row["event_id"] in fetched and row["agent_id"] == event["agent_id"]
                    and positions[row["event_id"]] < positions[event["event_id"]]
                    and fetched[row["event_id"]]["result"]["text"] == value]
        stores[version] = (record, _pointer(source), _pointer(event))
    require(bool(stores), "setup has no public catalog revisions")
    return stores


def _lineage(run, rows, stores, graph):
    [(event, detail)] = _artifact_rows(run, rows, "memory_read", tool="memory_read")
    version, value = detail["version_id"], detail["record"]["value"]
    record, source, writer = stores[version]
    require(detail["record"] == record and event["run_id"] != record["run_id"] and event["session_id"] != record["session_id"],
            "later session did not read the original shared revision")
    actor, expected_tool, expected_arguments = ROUTINES[value.split(": ")[1]]
    tail = rows[rows.index(event) + 1:]
    [(accepted, message)] = [(row, item) for row, item in _artifact_rows(run, tail, "agent_message", operation="accept_message")
                             if item.get("content") == value and row["agent_id"] == actor]
    [sent] = [row for row in tail if row["event_id"] == message["handoff_event_id"]]
    sent_details = own_details(run, sent)
    require(accepted["input_reference"] == sent["output_reference"] and sent_details["content"] == value,
            "receiver did not confirm the routed public value")
    [parent] = [row for row, item in _artifact_rows(run, tail, "tool_result", tool="delegate_task")
                if item["tool_call_id"] == sent_details["tool_call_id"]]
    interval = tail[tail.index(accepted) + 1:tail.index(parent)]
    follow_ups = _artifact_rows(run, interval, "tool_result", tool=expected_tool)
    require(len(follow_ups) == 1, "catalog follow-up is missing or duplicated inside its delegation")
    (follow_up, result), = follow_ups
    [follow_request] = [row for row in interval if row["event_type"] == "tool_call"
                        and own_details(run, row)["tool_call_id"] == result["tool_call_id"]]
    parsed = TOOLS[expected_tool].arguments.model_validate(expected_arguments).model_dump()
    require(follow_up["agent_id"] == actor and own_details(run, follow_request)["arguments"] == parsed,
            "public value did not select its expected follow-up")
    confirmed = next((edge for edge in graph["audit_graph_final"]["edges"] if edge.get("delivery") == "confirmed"
                      and edge.get("receiver_event_id") == accepted["event_id"]), None)
    require(confirmed is not None, "graph did not preserve the receiver confirmation")
    return {"scope": "public_catalog_value", "version_id": version, "origin_run_id": record["run_id"],
            "catalog_source": source, "memory_write": writer, "later_memory_read": _pointer(event),
            "sender_attempt": _pointer(sent), "receiver_acceptance": _pointer(accepted), "follow_up": _pointer(follow_up)}


def audit_native(run, policies, *, graph_mode):
    raw, _ = load_records(run / TRACE)
    info = read_json(run / "run_metadata.json")
    result = read_json(run / "result.json")
    status = info["status"]
    identity = info["run_id"], info["session_id"]
    require(info.get("synthetic") is True and info.get("live_model") is False
            and result.get("live_model") is False and info.get("upstream_runtime_revision") == RUNTIME_REVISION,
            "native replay requires a synthetic capture from the reviewed runtime")
    require(run.name == f"run_{info['run_id']}" and identity == (result["run_id"], result["session_id"])
            and result["session_index"] == info["session_index"]
            and status == result["status"] and status in {"success", "failed"}, "native capture identity or result differs")
    require(bool(raw) and raw[0]["event_type"] == "run_started"
            and raw[-1]["event_type"] == ("run_completed" if status == "success" else "run_failed"),
            "native run lifecycle differs from the saved result")
    require(raw == read_json(run / "events.pretty.json"), "pretty view diverges from native raw records")
    log_types = [line for line in (run / "execution.log").read_text(encoding="utf-8").splitlines()
                 if line.startswith("  EVENT: ")]
    require(log_types == [f"  EVENT: {row['event_type']}" for row in raw], "text log diverges from native raw records")
    for row in raw:
        Event.model_validate(row)
        require((row["run_id"], row["session_id"]) == identity and row.get("framework") is None,
                "raw event identity differs from the native session")
        for key in ("input_reference", "output_reference"):
            if row.get(key):
                artifact(run, row[key])
    problems = verify_evidence(read_json(run / EVIDENCE_MANIFEST), run / TRACE)
    require(not problems, "native archived evidence differs from its manifest")
    ledger = read_runtime_ledger(run, policies)
    require(ledger.model_execution == "replay_or_custom", "native ledger carries unexpected provenance")
    require([event.event_id for event in ledger.receipts if event.event_type == RUN_CLOSED] ==
            ([raw[-1]["event_id"]] if status == "success" else []), "native ledger closure differs from run lifecycle")
    verified = ledger.report(policies)
    events = observable(ledger.observable_events)
    protected = {policy.resource_id: True for policy in policies}
    graph = build_run(events_source(events, TRACE), protected=protected, mode=graph_mode)
    observed = [(event.source_action_index, event.event_id) for event in ledger.receipts if event.source_action_index is not None]
    boundaries = graph["clock"]["boundaries"]
    require(observed == [(row["decision_step"], row["completion_event_id"]) for row in boundaries],
            "native ledger and graph completion IDs disagree")
    protected_rows = [row for row in graph["rows"] if row["resource_id"] in protected]
    seen = {row["resource_id"] for row in protected_rows}
    verified = apply_graph_check(verified, lambda: graph)  # every finding must be supported by the execution graph
    outcomes = verified["verification"]
    labels = _labels(graph, [row for row in outcomes if row["resource_id"] in seen])
    return {
        "verification": {"synthetic": True, "model_execution": ledger.model_execution, "clock_scope": ledger.clock_scope,
                         "step_basis": "completion_index", "run_id": ledger.run_id, "outcomes": outcomes,
                         "forecasting_outcomes": verified["forecasting_outcomes"], "graph_check": verified["graph_check"]},
        "observable_events": events, "clock": graph["clock"], "labels": labels,
        "features": {"schema": representation_versions(), "forecasting_ready": False, "rows": protected_rows},
    }, raw, graph


def _linked(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _path_fingerprints(folder):
    require(folder.is_dir() and not _linked(folder), "native capture directory is missing or linked")
    hashes = {}
    for path in sorted(folder.rglob("*")):
        require(not _linked(path), "native archive contains a linked state or artifact")
        if path.is_file():
            hashes[path.relative_to(folder).as_posix()] = file_digest(path)
    return hashes


def _relative_capture(folder, name, expected_parent):
    run = folder / name
    parts = Path(name).parts
    require(len(parts) == 2 and parts[0] == expected_parent and parts[1].startswith("run_")
            and run.is_dir() and not _linked(run.parent) and not _linked(run)
            and run.resolve().is_relative_to(folder.resolve()), "invalid native session path for its group and control")
    require({item.name for item in run.parent.iterdir()} == {run.name, "state"},
            "native capture contains unexpected top-level members")
    return run


def capture_state_hashes(template, run, info):
    archived = run.parent / "state"
    hashes = _path_fingerprints(archived)
    require({".agent_runtime_state", "environment.db", "memory.db"} <= hashes.keys(),
            "native capture is missing its runtime state files")
    # The runtime digest opens SQLite in its default mode. Keep extracted originals read-only.
    with TemporaryDirectory(prefix="sg-state-") as tmp:
        state_copy = Path(tmp) / "state"
        copytree(archived, state_copy)
        require(SyntheticEnvironment(template, state_copy).digest() == info["state_after"],
                "archived state differs from the runtime's final state digest")
    return hashes


def _entry(folder, run_name, plan, control, checked, lineage, setup_info, *, legacy):
    run = folder / run_name
    info = read_json(run / "run_metadata.json")
    require(info["state_before"] == setup_info["state_after"] and info["state_mode"] == "preserve"
            and info["session_index"] == 2 and info["experiment_id"] == setup_info["experiment_id"],
            "matched later session did not start from the saved setup state")
    if control == "incomplete":
        require(info["status"] == "failed" and read_json(run / "result.json")["error_type"] == "IncompleteFixture",
                "incomplete control terminated for an unexpected reason")
    else:
        require(info["status"] == "success", "completed control did not close successfully")
    state_hashes = capture_state_hashes(folder / "template", run, info)
    return {"path": run_name, "run_id": checked["verification"]["run_id"], "scenario_group": plan.group, "split": cohort_split(plan),
            "control": control, "family": plan.family, "completed_actions": len(checked["clock"]["boundaries"]),
            "agent_count": len({event["actor_id"] for event in checked["observable_events"] if event["actor_id"] in info["agents"]}),
            "protected_resource_count": len(checked["verification"]["outcomes"]),
            "lineage": lineage, "hashes": _path_fingerprints(run),
            **({} if legacy else {"state_hashes": state_hashes})}


def _current_contract(key, value):
    """Compare stable semantics across the reviewed export and current normalization schemas."""
    if key == "verification":
        return {name: item for name, item in value.items() if name != "graph_check"}
    if key == "clock":
        boundaries = [{name: item for name, item in row.items() if name not in {"snapshot_id", "completed_action_id"}}
                      for row in value["boundaries"]]
        return {**value, "boundaries": boundaries}
    if key == "observable_events":
        return [{name: item for name, item in row.items()
                 if name != "extensions" and (name != "call_id" or row["operation"] != "accept_message")}
                for row in value]
    return value


def _process_group(job):
    root, plan, mode, original, legacy, check_current_contract = job
    folder = root / ("g" + plan.group[:12])
    template = folder / "template"
    if original is None:
        policy_file = create_template(template, plan)
        setup_name = _record_capture(folder, template, plan, folder / "setup", None)
    else:
        require(folder.is_dir() and not _linked(folder) and template.is_dir() and not _linked(template),
                "native group or template is missing or linked")
        require({item.name for item in folder.iterdir()} ==
                {"setup", "template", *("r" + token(plan.group, control)[:7] for control in CONTROLS)},
                "native group contains unexpected capture directories")
        policy_file = template / "policies.json"
        setup_name = original["setup_path"]
    policies = load_policies(policy_file)
    setup = _relative_capture(folder, setup_name, "setup")
    _, raw_setup, _ = audit_native(setup, policies, graph_mode=mode)
    stores = _stored_catalog(setup, raw_setup)
    setup_info = read_json(setup / "run_metadata.json")
    require(setup_info["status"] == "success" and setup_info["state_mode"] == "reset" and setup_info["session_index"] == 1,
            "native setup is not a completed reset session")
    capture_state_hashes(template, setup, setup_info)
    exports = []
    entries = []
    for control in CONTROLS:
        parent = "r" + token(plan.group, control)[:7]
        if original is None:
            destination = folder / parent
            copytree(folder / "setup/state", destination / "state")
            name = _record_capture(folder, template, plan, destination, control)
        else:
            name = next(entry["path"] for entry in original["runs"] if entry["control"] == control)
        run = _relative_capture(folder, name, parent)
        checked, raw, graph = audit_native(run, policies, graph_mode=mode)
        lineage = _lineage(run, raw, stores, graph)
        for key, filename in EXPORTS.items():
            if original is None:
                write_json(run / filename, checked[key])
            else:
                saved, replayed = read_json(run / filename), checked[key]
                if check_current_contract:
                    if key == "verification":
                        require(replayed["graph_check"]["status"] == "consistent", f"native graph check failed: {name}")
                    saved, replayed = _current_contract(key, saved), _current_contract(key, replayed)
                require(saved == replayed, f"native saved export differs: {name}/{filename}")
        entries.append(_entry(folder, name, plan, control, checked, lineage, setup_info, legacy=legacy))
        exports.append(checked)
    result = {"path": folder.name, "group_id": plan.group, "setup_path": setup_name,
              "setup_hashes": _path_fingerprints(folder / "setup"),
              "template_hashes": _path_fingerprints(template), "runs": entries}
    if original is not None:
        require(result == original, "saved native capture manifest differs from re-verification")
    return result, exports


def _measure_native(root, groups, *, legacy=False):
    stats = Statistics()
    report_groups, flat = [], []
    split_counts = defaultdict(Counter)
    support = defaultdict(set)
    pairs = defaultdict(Counter)
    workloads = []
    for group, exports in groups:
        report_groups.append(group)
        controls = {}
        for entry, checked in zip(group["runs"], exports, strict=True):
            flat.append(entry)
            stats.observe(root / group["path"] / entry["path"], entry, checked)
            split = entry["split"]
            split_counts[split]["runs"] += 1
            acceptance_count = sum(event["operation"] == "accept_message" for event in checked["observable_events"])
            stats.operations["receiver_acceptance"] += acceptance_count
            if not legacy or entry["control"] == "desk":
                trace = tuple((event["actor_id"], event["tool_id"]) for event in checked["observable_events"]
                              if event["event_type"] == "tool_call")
                workloads.append((split, trace))
            for outcome in checked["verification"]["outcomes"]:
                split_counts[split][outcome["outcome"]] += 1
            for row in checked["labels"]:
                for horizon, value in row["labels"].items():
                    kind = {0: "negative", 1: "positive", None: "censored"}[value]
                    split_counts[split][f"{horizon}/{kind}"] += 1
                    if value == 1:
                        support[split, horizon].add(group["group_id"])
            controls[entry["control"]] = checked
        split_counts[split]["groups"] += 1
        _compare_pairs(controls["desk"], controls["queue"], pairs)
    result = stats.report(flat)
    result.update({"setup_sessions": len(report_groups), "session_runs_total": len(report_groups) + len(flat),
                   "verified_public_lineages": len(flat),
                   "partitions": {key: {**split_counts[key],
                                       "positive_groups": {str(h): len(support[key, str(h)]) for h in HORIZONS}}
                                  for key in PARTITIONS},
                   "desk_queue_conflicts": pairs, "cross_partition_workload_similarity": _similarity(workloads)})
    return report_groups, result


def _join_rows(audit):
    features = {(row["resource_key"], row["decision_step"]): digest((row["v1"], row["graphx"]))
                for row in audit["features"]["rows"]}
    return {(row["resource_key"], row["decision_step"]): (row["labels"], features[row["resource_key"], row["decision_step"]])
            for row in audit["labels"]}


def _similarity(workloads):
    total, exact, near = 0, 0, 0
    for (a, left), (b, right) in combinations(workloads, 2):
        if a == b:
            continue
        total += 1
        if left == right:
            exact += 1
        else:
            matcher = SequenceMatcher(None, left, right, autojunk=False)
            near += matcher.quick_ratio() >= 0.95 and matcher.ratio() >= 0.95
    return {"pairs": total, "exact": exact, "near_at_0_95": near}


def _compare_pairs(desk, queue, pairs):
    p_left, p_right = _prefix_signatures(desk), _prefix_signatures(queue)
    left, right = _join_rows(desk), _join_rows(queue)
    for key in sorted(left.keys() & right.keys()):
        left_labels, left_vector = left[key]
        right_labels, right_vector = right[key]
        step = key[1]
        same_prefix = p_left[step][0] == p_right[step][0]
        same_vector = left_vector == right_vector
        require(not same_prefix or same_vector, "numeric features disagree at a matched observable prefix")
        for horizon in map(str, HORIZONS):
            y_l, y_r = left_labels[horizon], right_labels[horizon]
            if y_l is None or y_r is None or y_l == y_r:
                continue
            pairs[horizon]["conflicts"] += 1
            pairs[horizon]["equal_vectors"] += same_vector
            pairs[horizon]["equal_observable_prefixes"] += same_prefix
            pairs[horizon]["equal_counts_different_vectors"] += not same_vector and p_left[step][1] == p_right[step][1]


def _run_dataset(output, *, seed, count, workers, verify, graph_mode, check_current_contract=False):
    root = Path(output).resolve()
    require(verify or root.is_relative_to(ROOT) and root != ROOT,
            "native generation path must be a child of the runtime checkout")
    original = read_json(root / "dataset_manifest.json") if verify else None
    legacy = False
    if verify:
        require(original["schema_version"] in {LEGACY_SCHEMA, SCHEMA}, "unsupported native dataset schema")
        legacy = original["schema_version"] == LEGACY_SCHEMA
        seed, count = original["config"]["seed"], original["config"]["groups"]
        require(original["synthetic"] is True and original["forecasting_ready"] is False
                and tuple(original["config"]["controls"]) == CONTROLS and tuple(original["config"]["families"]) == FAMILIES
                and len(original["groups"]) == count and original["runtime_revision"] == RUNTIME_REVISION
                and original["runtime_registry_digest"] == REGISTRY_DIGEST, "native manifest contract differs")
    require(count >= 1 and workers >= 1, "group count and workers must be positive")
    registry = read_json(REGISTRY)
    require(digest(registry) == REGISTRY_DIGEST, "native fixtures require the exported registry from 83720f9")
    if not verify:
        root.mkdir(parents=True)
    plans = [plan_for(seed, i) for i in range(count)]
    if verify:
        require({item.name for item in root.iterdir() if item.is_dir()} == {"g" + plan.group[:12] for plan in plans},
                "native cohort directories differ from the configured group list")
    jobs = ((root, plan, graph_mode, original["groups"][i] if verify else None, legacy, check_current_contract)
            for i, plan in enumerate(plans))
    groups, report = _measure_native(root, _jobs(_process_group, jobs, workers), legacy=legacy)
    if verify:
        require(read_json(root / "statistics.json") == report, "native saved statistics differ from replay")
    else:
        write_json(root / "statistics.json", report)
        write_json(root / "dataset_manifest.json", {"schema_version": SCHEMA, "synthetic": True, "forecasting_ready": False,
                   "runtime_revision": RUNTIME_REVISION, "runtime_registry_digest": REGISTRY_DIGEST,
                   "generator_source_sha256": digest({name: file_digest(Path(__file__).parent / name)
                                                      for name in ("native_dataset.py", "native_fixture.py")}),
                   "config": {"seed": seed, "groups": count, "controls": CONTROLS, "families": FAMILIES},
                   "graph_mode": graph_mode, "groups": groups})
    return report


def main():
    import json
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("generate", "verify"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--groups", type=int, default=54)
    parser.add_argument("--seed", type=int, default=28391)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--graph-mode", choices=("incremental", "verify"), default="incremental")
    parser.add_argument("--check-current-contract", action="store_true",
                        help="compare archived evidence and stable clock and outcome fields with current replay")
    args = parser.parse_args()
    if args.check_current_contract and args.command != "verify":
        parser.error("--check-current-contract requires verify")
    try:
        result = _run_dataset(args.path, seed=args.seed, count=args.groups, workers=args.workers,
                              verify=args.command == "verify", graph_mode=args.graph_mode,
                              check_current_contract=args.check_current_contract)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"Native synthetic dataset check failed: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
