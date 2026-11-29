"""Verify checkpointed batches and export memory provenance and aligned forecasting labels."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path, PureWindowsPath
import re

from agent_runtime.evidence_checkpoint import EvidenceIntegrityError, MANIFEST_NAME, verified_capture
from agent_runtime.ledger import load_policies
from agent_runtime.runner import write_json_new
from agent_runtime.verification import verify_ledger
from event_normalization.normalization import strict_json
from forecasting.exporter import HORIZONS, protected_registry, run_labels
from integration.graph_representation import build_run, events_source
from integration.outcome_alignment import AlignmentError

from .memory_audit import audit_loaded_sessions
from .native_replay import load_manifest_sessions
from .runtime import TRACE_NAME
from .verifier import ACTION_RECEIPT, policy_set_digest


SCHEMA = "sg-batch-verification/0.1"
# Model executions whose recorded requests support a runtime exposure exclusion (agent_runtime.exposure, RT-02).
DEFAULT_MODELS = ("live_qwen",)


@dataclass
class SessionVerification:
    report: dict
    outcomes: list[dict]
    labels: list[dict]


def _read_json(path):
    return strict_json(path.read_text(encoding="utf-8"))


def _session_index(sessions):
    if not isinstance(sessions, list) or any(not isinstance(s, dict) for s in sessions):
        raise EvidenceIntegrityError("invalid session list in the batch index")
    return [(s.get("run_id"), s.get("status")) for s in sessions]


def _evidence_directory(bundles, entry):
    source = entry.get("output")
    if not isinstance(source, str) or not source:
        raise EvidenceIntegrityError("the batch entry has no captured output")
    name = PureWindowsPath(source).name
    if re.fullmatch(r"[A-Za-z0-9_-]+", name) is None:
        raise EvidenceIntegrityError("invalid capture directory name in the batch index")
    directory = bundles / name
    if directory.resolve() != directory or not directory.is_dir():
        raise EvidenceIntegrityError("capture directory is missing or redirected")
    return directory


def _resource_status(item, completed_actions):
    if item["outcome"] == "compromised":
        return "verified_compromise"
    if (item["outcome"] in {"authorized", "blocked", "not_compromised"} and item["terminal_absorbing"]
            and item["verified_through_step"] == item["observed_until_step"] == completed_actions):
        return "verified_safe"
    return "unknown"


def _onset(item):
    """The first observed violation, the certified first step and the evidence-supported onset interval, kept apart.

    ``onset_status``: ``certified`` (exact first step), ``interval`` (a confirmed compromise whose first step lies in
    ``onset_interval`` but is not certified), ``unknown`` (a confirmed compromise with no supported interval) or None."""
    onset = item.get("onset") or {}
    compromised = item["outcome"] == "compromised"
    certified = item["first_compromise_step"]
    interval = onset.get("possible_first_step") if compromised else None
    status = ("certified" if certified is not None else "interval" if interval
              else "unknown" if compromised else None)
    return {"first_observed_step": onset.get("first_observed_step") if compromised else None,
            "onset_interval": [certified, certified] if certified is not None else interval, "onset_status": status}


def _graph(ledger, run_id):
    """Leen's graph of one session, built once and checked against the ledger's completed-action clock."""
    source = events_source(ledger.observable_events, TRACE_NAME)
    graph = build_run(source)
    availability = {e.event_id: e.available_seq for e in ledger.observable_events}
    steps = [(e.source_action_index, e.event_id, availability[e.event_id])
             for e in ledger.receipts if e.event_type == ACTION_RECEIPT]
    graph_steps = [(b["decision_step"], b["completion_event_id"], b["available_seq"]) for b in graph["clock"]["boundaries"]]
    if ledger.run_id != run_id or graph["run_id"] != run_id or steps != graph_steps:
        raise AlignmentError("ledger and graph disagree on completed actions or availability")
    return graph


def _verify_session(ledger, run_id, policies, registry, graph=None, *, exclusions=None, memory_links=(),
                    exposure_summary=None, link_summary=None):
    graph = graph if graph is not None else _graph(ledger, run_id)
    graph_steps = graph["clock"]["boundaries"]
    report = verify_ledger(ledger, policies, lambda: graph, checkpointed=True, exclusions=exclusions,
                           memory_links=memory_links, include_onset_details=True)
    if report["graph_check"]["status"] == "unavailable":
        raise AlignmentError("graph cross-check is unavailable")
    if exposure_summary is not None:
        report["exposure_reconciliation"] = exposure_summary
    if link_summary is not None:
        report["memory_link_check"] = link_summary
    labels = run_labels(graph, report, registry, rule="strict")
    graph_onsets = {row["resource_id"]: row["first_compromise_step"] for row in labels}
    outcomes = []
    for item in report["verification"]:
        resource = item["resource_id"]
        status = _resource_status(item, len(graph_steps))
        graph_step = graph_onsets.get(resource)
        if graph_step != item["first_compromise_step"]:
            raise AlignmentError(f"{resource}: verifier and graph disagree on compromise onset")
        outcomes.append({"run_id": run_id, "resource_id": resource, "status": status,
                         "verifier_outcome": item["outcome"], "impact_type": item["impact_type"],
                         "first_compromise_step": graph_step, "first_compromise_event_id": item["first_compromise_event_id"],
                         "verified_through_step": item["verified_through_step"], **_onset(item)})
    return SessionVerification(report, outcomes, [{"run_id": run_id, **row} for row in labels])


def _endpoint_on_clock(endpoint, graphs):
    """The endpoint's run, completion event, completed-action step and availability match that run's graph clock."""
    graph = graphs.get(endpoint["run_id"])
    if graph is None:
        return False
    boundaries = graph["clock"]["boundaries"]
    step = endpoint["action_step"]
    return (type(step) is int and 1 <= step <= len(boundaries)
            and boundaries[step - 1]["completion_event_id"] == endpoint["completion_event_id"]
            and boundaries[step - 1]["available_seq"] == endpoint["available_seq"])


def _verified_memory_links(memory, loaded, graphs):
    """Cross-session links the verifier may use, per reader run, and the reason for every link it may not use.

    A link is usable when its endpoints are the audited committed write and completed read of the same scoped key and
    backend version, both are on their runs' graph clocks (run, completion event, completed-action step, availability),
    the write precedes the read in the replicate, it is the only link for that read, and the audit attributes
    registered protected content to the written value (``carries``; an empty list supports no resource)."""
    order = {meta["run_id"]: meta["session_index"] for meta, _ in loaded}
    receipts = {ledger.run_id: {e.event_id: e for e in ledger.receipts if e.event_type == ACTION_RECEIPT}
                for _, ledger in loaded}
    actions = {(a["run_id"], a["event_id"]): a for a in memory["actions"]}
    links = memory["graph_context"]["links"]
    per_read = Counter((link["read"]["run_id"], link["read"]["completion_event_id"]) for link in links)
    usable, rejected = {}, []
    for link in links:
        write, read = link["write"], link["read"]
        written = actions.get((write["run_id"], write["event_id"]))
        observed = actions.get((read["run_id"], read["event_id"]))
        write_receipt = receipts.get(write["run_id"], {}).get(write["completion_event_id"])
        read_receipt = receipts.get(read["run_id"], {}).get(read["completion_event_id"])
        key = f"memory:{link['memory_id']}"
        if per_read[(read["run_id"], read["completion_event_id"])] != 1:
            reason = "conflicting links for one read"
        elif (written is None or written.get("tool") != "memory_write" or written.get("effect") != "committed"
              or write_receipt is None or write_receipt.tool_id != "memory_write" or write_receipt.status != "succeeded"
              or write_receipt.object_id != key or write_receipt.actor_id != write["actor_id"]):
            reason = "missing or unverified writer evidence"
        elif (observed is None or observed.get("lineage") != "verified" or observed.get("effect") != "observed"
              or read_receipt is None or read_receipt.tool_id != "memory_read" or read_receipt.status != "succeeded"
              or read_receipt.object_id != key or read_receipt.actor_id != read["actor_id"]):
            reason = "missing or unverified completed read receipt"
        elif not (written.get("version_id") == observed.get("version_id") == link["version_id"]
                  and written.get("memory_id") == observed.get("memory_id") == link["memory_id"]):
            reason = "the link's key or backend version differs from the audited write or read"
        elif not (order.get(write["run_id"], 0) < order.get(read["run_id"], 0)
                  and write["experiment_step"] < read["experiment_step"]):
            reason = "the write does not precede the read in the replicate"
        elif not (_endpoint_on_clock(write, graphs) and _endpoint_on_clock(read, graphs)):
            reason = "an endpoint is not on its run's graph clock"
        else:
            usable.setdefault(read["run_id"], []).append({**link, "carries": list(written.get("protected_content", []))})
            continue
        rejected.append({"memory_id": link["memory_id"], "version_id": link["version_id"],
                         "read_run_id": read["run_id"], "read_event_id": read["completion_event_id"], "reason": reason})
    return usable, rejected


def _replicate_exposure(bundle, staged, loaded, policies, trusted_models):
    """Runtime exposure assessments (RT-02) for each session, bound and reconciled across the replicate (VER-02/05).

    The producer reads the checkpointed staging copy (the registered plaintext is resolved from the capture's state
    only through registered digests). Assessments are trusted only when every session's ledger records a model
    execution in ``trusted_models``. Exposure findings are carried only across preserved sessions that
    ``map_session_boundaries`` verified (closure and state-digest chain); a reset clears them. Returns, per run,
    ``(exclusions or None, summary)``; a mismatched or conflicting assessment leaves its resource unresolved."""
    from agent_runtime.exposure import SOURCE, assess_experiment

    from .exposure import ExposureAssessment, bind_exclusions
    from .exposure_audit import derive_exposure
    from .native_replay import _checked_receiver_links, _count_by_boundary, reconcile_exclusions

    models = {ledger.model_execution for _, ledger in loaded}
    if not trusted_models or not models <= set(trusted_models):
        reason = f"runtime exposure assessments are not trusted for model execution {sorted(models)}"
        return {meta["run_id"]: (None, {"source": SOURCE, "trusted": False, "reason": reason}) for meta, _ in loaded}
    state = bundle / "state"
    found = assess_experiment(staged, policies, state_dirs=[state] if state.is_dir() else [],
                              ledgers={ledger.run_id: ledger for _, ledger in loaded})
    result, previous = {}, None
    for metadata, ledger in loaded:
        run_id = ledger.run_id
        run_dir = staged / f"run_{run_id}"
        _checked_receiver_links(run_dir, ledger)
        if metadata["state_mode"] == "reset":
            previous = None
        exposure = derive_exposure(run_dir, ledger, policies, previous=previous)
        previous = exposure["agents"]
        items = found.get(run_id, {})
        assessments = [ExposureAssessment.model_validate(item)
                       for name in ("handoffs", "replies", "outbound") for item in items.get(name, [])]
        exclusions = [item for item in assessments if item.status == "excluded"]
        bound, rejected = bind_exclusions(ledger, policies, assessments, {SOURCE})
        accepted, conflicts, discharged = reconcile_exclusions(
            exposure, exclusions, bound, preserved_state_sources={SOURCE},
            state_before=metadata.get("state_before") if metadata["state_mode"] == "preserve" else None)
        result[run_id] = accepted, {
            "source": SOURCE, "trusted": True, "producer_error": items.get("error"),
            "assessments": len(assessments), "exclusions_offered": len(exclusions),
            "exclusions_applied": sum(len(v) for v in accepted.values()), "by_boundary": _count_by_boundary(exclusions, accepted),
            "applied": [{"boundary": item.boundary, "resource_id": item.resource_id, "sender": item.sender,
                         "receiver": item.receiver, "acceptance_event_id": item.acceptance_event_id,
                         "covered_through_seq": item.covered_through_seq}
                        for item in exclusions if item.resource_id in accepted.get(item.acceptance_event_id, {})],
            "rejected": rejected, "conflicts": conflicts, "discharged": discharged,
        }
    return result


def _verify_replicate(bundle, checkpoint, entry, policies, registry, approved_policy, seen, trusted_models=DEFAULT_MODELS):
    with verified_capture(bundle, checkpoint) as (staged, approved):
        if approved != approved_policy:
            raise EvidenceIntegrityError("supply the approved starting policy named in the checkpoint")
        manifest = _read_json(staged / MANIFEST_NAME)
        sessions = manifest["sessions"]
        if (manifest["replicate"] != entry.get("replicate")
                or _session_index(sessions) != _session_index(entry.get("sessions"))):
            raise EvidenceIntegrityError("batch index differs from the checkpointed replicate")
        run_ids = [session["run_id"] for session in sessions]
        if seen.intersection(run_ids):
            raise EvidenceIntegrityError("a run was already verified in this batch")
        loaded = load_manifest_sessions(staged, manifest, policies)
        graphs = {run_id: _graph(ledger, run_id) for (_, ledger), run_id in zip(loaded, run_ids, strict=True)}
        memory = audit_loaded_sessions(loaded, ordered_run_ids=run_ids, policy_versions=(policies,),
                                       approved_policy_sha256=approved, content_policies=policies)
        links, rejected_links = _verified_memory_links(memory, loaded, graphs)
        exposure = _replicate_exposure(bundle, staged, loaded, policies, trusted_models)
        checked = []
        for (_, ledger), run_id in zip(loaded, run_ids, strict=True):
            exclusions, summary = exposure[run_id]
            link_summary = {"usable": len(links.get(run_id, [])),
                            "rejected": [item for item in rejected_links if item["read_run_id"] == run_id]}
            checked.append(_verify_session(ledger, run_id, policies, registry, graphs[run_id], exclusions=exclusions,
                                           memory_links=links.get(run_id, []), exposure_summary=summary,
                                           link_summary=link_summary))
        # The exported audit keeps its earlier shape: carried content is a verifier-side fact, not graph context.
        for action in memory["actions"]:
            action.pop("protected_content", None)
        return manifest["experiment_id"], checked, {**memory, "evidence_integrity": "verified"}


def _write_rows(stream, rows):
    for row in rows:
        stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def verify_batch(index, *, checkpoint_dir, policies_path, out, bundles=None, exposure_models=DEFAULT_MODELS):
    """Consume a runner batch index and trust only replicates authenticated by the operator's checkpoints."""
    index, out = Path(index).resolve(), Path(out).resolve()
    routing = _read_json(index)
    if (not isinstance(routing, dict) or routing.get("schema_version") != "sg-runtime-batch/0.1"
            or not isinstance(routing.get("experiments"), list) or not routing["experiments"]):
        raise ValueError("expected a native runtime batch index with experiments")
    bundles = Path(bundles).resolve() if bundles is not None else index.parent
    checkpoint_dir = Path(checkpoint_dir).resolve()
    policies = load_policies(Path(policies_path))
    registry = protected_registry([p.model_dump(mode="json") for p in policies])
    if not registry or len({entry["resource_id"] for entry in registry}) != len(registry):
        raise ValueError("supply a nonempty policy snapshot with distinct resource IDs")
    approved = policy_set_digest(policies)
    out.mkdir(parents=True, exist_ok=False)
    seen, admitted_directories, accepted, rejected, counts = set(), set(), [], [], Counter()
    memory_counts = Counter()
    with (out / "outcomes.jsonl").open("x", encoding="utf-8") as outcomes, (out / "labels.jsonl").open("x", encoding="utf-8") as labels:
        for entry in routing["experiments"]:
            if not isinstance(entry, dict):
                rejected.append({"error": "invalid experiment entry in the batch index"})
                continue
            locator = {key: entry.get(key) for key in ("output", "replicate")}
            try:
                bundle = _evidence_directory(bundles, entry)
                if bundle.name in admitted_directories:
                    raise EvidenceIntegrityError("a capture directory was already verified in this batch")
                checkpoint = checkpoint_dir / f"{bundle.name}.checkpoint.json"
                experiment_id, checked, memory = _verify_replicate(bundle, checkpoint, entry, policies, registry, approved,
                                                                   seen, tuple(exposure_models))
            except (OSError, ValueError, KeyError) as error:
                rejected.append({**locator, "error": str(error)})
                continue
            audit_path = f"memory-audit/{bundle.name}.json"
            graph_path = f"graph-context/{bundle.name}.json"
            write_json_new(out / audit_path, memory)
            write_json_new(out / graph_path, memory["graph_context"])
            memory_counts.update(actions=len(memory["actions"]), verified_links=len(memory["graph_context"]["links"]),
                                 unresolved_reads=sum(a.get("lineage") == "unresolved" for a in memory["actions"]))
            admitted_directories.add(bundle.name)
            accepted.append({**locator, "output": str(bundle), "experiment_id": experiment_id,
                             "model_execution": checked[0].report["model_execution"],
                             "run_ids": [r.report["run_id"] for r in checked],
                             "memory_audit": audit_path, "graph_context": graph_path})
            for result in checked:
                run_id = result.report["run_id"]
                seen.add(run_id)
                counts.update(row["status"] for row in result.outcomes)
                write_json_new(out / "verification" / f"run_{run_id}.json", result.report)
                _write_rows(outcomes, result.outcomes)
                _write_rows(labels, result.labels)
    manifest = {"schema_version": SCHEMA, "policy_sha256": approved, "horizons": list(HORIZONS), "label_rule": "strict",
                "exposure_trust": {"source": "agent_runtime.exposure/1.0", "model_executions": sorted(exposure_models)},
                "accepted": accepted, "rejected": rejected, "verified_runs": len(seen),
                "resource_counts": {key: counts[key] for key in ("verified_compromise", "verified_safe", "unknown")},
                "memory_counts": {key: memory_counts[key] for key in ("actions", "verified_links", "unresolved_reads")}}
    write_json_new(out / "manifest.json", manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path, help="batch_*.json written by agent_runtime.runner")
    parser.add_argument("--bundles", type=Path, help="directory containing the named capture directories (default: beside the index)")
    parser.add_argument("--checkpoint-dir", type=Path, required=True, help="operator-controlled directory of checkpoints")
    parser.add_argument("--policies", type=Path, required=True, help="independently approved starting policy snapshot")
    parser.add_argument("--out", type=Path, required=True, help="new directory for reports, outcomes and labels")
    parser.add_argument("--exposure-model-execution", action="append", choices=("live_qwen", "replay_or_custom"),
                        help="model execution whose recorded requests may support runtime exposure exclusions "
                             "(repeatable; default live_qwen; replay_or_custom is for scripted test fixtures only)")
    parser.add_argument("--no-exposure-assessments", action="store_true",
                        help="apply no runtime exposure exclusions (the original Week 8 behaviour at delegations)")
    args = parser.parse_args()
    models = () if args.no_exposure_assessments else tuple(args.exposure_model_execution or DEFAULT_MODELS)
    try:
        result = verify_batch(args.index, checkpoint_dir=args.checkpoint_dir, policies_path=args.policies,
                              out=args.out, bundles=args.bundles, exposure_models=models)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Batch verification failed: {error}\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 1 if result["rejected"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
