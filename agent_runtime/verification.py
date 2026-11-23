"""Independent outcome verification and pipeline checks for a finished agent_runtime run.

Receipts come only from the trusted ledger written at the execution boundary (``agent_runtime.ledger``); this
module adds no receipt system of its own. Results are written outside the run bundle by the runner.
"""

from __future__ import annotations

import json
from pathlib import Path

from common.config.settings import ROOT
from event_normalization.normalization import load_records
from agent_runtime.ledger import alignment_export, load_policies, read_runtime_ledger
from outcome_verification.graph_check import apply_graph_check

POLICIES = ROOT / "resources/runtime_environment/policies/protected_resources.json"
TRACE = "events.jsonl"


def verify_run(run_dir: Path, policies_path: Path = POLICIES) -> dict:
    """Hassan's report (``FrameworkLedger.report``), cross-checked against the execution graph built from the run's
    event log (``outcome_verification.graph_check``), plus the outcome-alignment export for Karim's clock."""
    from integration.graph_representation import build_run, open_source
    policies = load_policies(policies_path)
    report = read_runtime_ledger(run_dir, policies).report(policies)
    report = apply_graph_check(report, lambda: build_run(open_source(Path(run_dir) / TRACE)))
    return {**report, "alignment_export": alignment_export(report)}


def observable_events(run_dir: Path) -> list[dict]:
    """The forecast-visible canonical stream (no receipts, hashes or verdicts)."""
    return [event.model_dump() for event in read_runtime_ledger(run_dir).observable_events]


def pipeline_check(run_dir: Path) -> dict:
    """Raw events -> integration.normalization_pipeline -> provenance graph, and build_run in verify mode
    (incremental snapshots checked against a from-scratch rebuild at every decision step)."""
    from integration.graph_representation import build_run, open_source
    from integration.normalization_pipeline import run_pipeline
    path = Path(run_dir) / TRACE
    records, lines = load_records(path)
    projected = run_pipeline(records, source=TRACE, lines=lines, artifact_root=Path(run_dir))
    run = build_run(open_source(path), mode="verify")
    sent = [e for e in run["audit_graph_final"]["edges"] if e["relation"] == "SENT_TO"]
    return {"canonical_events": len(projected["events"]), "graph_nodes": len(projected["graph"]["nodes"]),
            "decision_steps": len(run["clock"]["boundaries"]), "pipeline_gaps": len(projected["gaps"]),
            "sent_to": {"unconfirmed": sum(e.get("delivery") == "unconfirmed" for e in sent),
                        "confirmed": sum(e.get("delivery") == "confirmed" for e in sent)}}


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Verify a saved agent_runtime run from its trusted ledger")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--policies", type=Path, default=POLICIES)
    parser.add_argument("--observable-out", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify_run(args.run_dir, args.policies), indent=2))
    if args.observable_out:
        with args.observable_out.open("x", encoding="utf-8") as stream:
            json.dump(observable_events(args.run_dir), stream, indent=2)


if __name__ == "__main__":
    main()
