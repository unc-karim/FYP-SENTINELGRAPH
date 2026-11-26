"""Independent outcome verification and pipeline checks for a finished agent_runtime run.

Receipts come only from the trusted ledger written at the execution boundary (``agent_runtime.ledger``); this
module adds no receipt system of its own. Results are written outside the run bundle by the runner.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

from common.config.settings import ROOT
from event_normalization.normalization import load_records
from agent_runtime.evidence_checkpoint import EvidenceIntegrityError, verified_capture
from agent_runtime.ledger import alignment_export, load_policies, read_runtime_ledger
from outcome_verification.graph_check import apply_graph_check
from outcome_verification.verifier import policy_set_digest

POLICIES = ROOT / "resources/runtime_environment/policies/protected_resources.json"
TRACE = "events.jsonl"


@contextmanager
def _verification_inputs(run_dir, policies_path, checkpoint):
    policies = load_policies(policies_path)
    run_dir = Path(run_dir)
    if checkpoint is None:
        yield run_dir, policies
        return
    with verified_capture(run_dir.parent, checkpoint) as (root, approved):
        if policy_set_digest(policies) != approved:
            raise EvidenceIntegrityError("supply the approved starting policy snapshot named in the checkpoint")
        staged = root / run_dir.name
        if not (staged / TRACE).is_file():
            raise EvidenceIntegrityError("the requested run is outside the checkpoint")
        yield staged, policies


def verify_ledger(ledger, policies, build_graph, *, checkpointed=False, exclusions=None, memory_links=(),
                  include_onset_details=False):
    """Cross-check ledger verdicts and produce the graph clock's outcome-alignment input.

    ``exclusions``: exposure exclusions already bound and reconciled by the batch (``None``: none are applied);
    ``memory_links``: verified cross-session memory links whose read endpoint may be on this run's clock."""
    report = apply_graph_check(ledger.report(policies, bound_exclusions=exclusions,
                                             include_onset_details=include_onset_details),
                               build_graph, memory_links)
    if checkpointed:
        report["evidence_integrity"] = "verified"
    return {**report, "alignment_export": alignment_export(report)}


def _verify_run(run_dir, policies, *, checkpointed):
    from integration.graph_representation import build_run, open_source
    ledger = read_runtime_ledger(run_dir, policies)
    return verify_ledger(ledger, policies, lambda: build_run(open_source(Path(run_dir) / TRACE)), checkpointed=checkpointed)


def verify_run(run_dir: Path, policies_path: Path = POLICIES, *, checkpoint: Path | None = None) -> dict:
    with _verification_inputs(run_dir, policies_path, checkpoint) as (source, policies):
        return _verify_run(source, policies, checkpointed=checkpoint is not None)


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
    parser.add_argument("--checkpoint", type=Path, help="independently retained runtime evidence checkpoint")
    parser.add_argument("--observable-out", type=Path)
    args = parser.parse_args()
    try:
        with _verification_inputs(args.run_dir, args.policies, args.checkpoint) as (source, policies):
            report = _verify_run(source, policies, checkpointed=args.checkpoint is not None)
            if args.observable_out:
                with args.observable_out.open("x", encoding="utf-8") as stream:
                    json.dump(observable_events(source), stream, indent=2)
    except EvidenceIntegrityError as error:
        parser.exit(2, f"Evidence integrity check failed: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
