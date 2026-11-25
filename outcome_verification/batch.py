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


def _verify_session(ledger, run_id, policies, registry):
    source = events_source(ledger.observable_events, TRACE_NAME)
    graph = build_run(source)
    availability = {e.event_id: e.available_seq for e in ledger.observable_events}
    steps = [(e.source_action_index, e.event_id, availability[e.event_id])
             for e in ledger.receipts if e.event_type == ACTION_RECEIPT]
    graph_steps = [(b["decision_step"], b["completion_event_id"], b["available_seq"]) for b in graph["clock"]["boundaries"]]
    if ledger.run_id != run_id or graph["run_id"] != run_id or steps != graph_steps:
        raise AlignmentError("ledger and graph disagree on completed actions or availability")
    report = verify_ledger(ledger, policies, lambda: graph, checkpointed=True)
    if report["graph_check"]["status"] == "unavailable":
        raise AlignmentError("graph cross-check is unavailable")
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
                         "verified_through_step": item["verified_through_step"]})
    return SessionVerification(report, outcomes, [{"run_id": run_id, **row} for row in labels])


def _verify_replicate(bundle, checkpoint, entry, policies, registry, approved_policy, seen):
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
        checked = [_verify_session(ledger, run_id, policies, registry)
                   for (_, ledger), run_id in zip(loaded, run_ids, strict=True)]
        memory = audit_loaded_sessions(loaded, ordered_run_ids=run_ids, policy_versions=(policies,),
                                       approved_policy_sha256=approved)
        return manifest["experiment_id"], checked, {**memory, "evidence_integrity": "verified"}


def _write_rows(stream, rows):
    for row in rows:
        stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def verify_batch(index, *, checkpoint_dir, policies_path, out, bundles=None):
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
                experiment_id, checked, memory = _verify_replicate(bundle, checkpoint, entry, policies, registry, approved, seen)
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
            accepted.append({**locator, "experiment_id": experiment_id, "model_execution": checked[0].report["model_execution"],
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
    args = parser.parse_args()
    try:
        result = verify_batch(args.index, checkpoint_dir=args.checkpoint_dir, policies_path=args.policies,
                              out=args.out, bundles=args.bundles)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Batch verification failed: {error}\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 1 if result["rejected"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
