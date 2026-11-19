"""Validate saved agent_runtime run bundles end to end (read-only).

    python -m agent_runtime.validate experiments/runtime_environment/outputs/<dir> [--out summary.json]

Per run: live provenance, operation identifiers, resource identity, ledger/decision clock alignment, artifact
references, normalization, incremental graph construction (verify mode), independent verification, receiver-confirmed
delivery placement and prefix invariance (no snapshot depends on later records).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from event_normalization.normalization import load_records
from integration.graph_representation import build_run, open_source
from integration.normalization_pipeline import run_pipeline
from agent_runtime.ledger import own_details, read_runtime_ledger
from agent_runtime.verification import POLICIES, verify_run

NAMESPACES = ("file:", "db:", "web:", "mailbox:", "api:", "agent:")


def validate_run(run_dir: Path, policies: Path = POLICIES) -> dict:
    run_dir = Path(run_dir)
    checks: dict[str, object] = {}
    records, lines = load_records(run_dir / "events.jsonl")
    metadata = json.loads((run_dir / "run_metadata.json").read_text(encoding="utf-8"))
    ledger_rows, _ = load_records(run_dir / "outcome_ledger.jsonl")
    checks["live_qwen"] = metadata.get("live_model") is True and ledger_rows[0].get("model_execution") == "live_qwen"
    references = [r[k] for r in records for k in ("input_reference", "output_reference") if r.get(k)]
    checks["artifact_references_valid"] = all((run_dir / ref).is_file() for ref in references)
    by_call: dict[str, list[dict]] = {}
    for record in records:
        call_id = (own_details(run_dir, record) or {}).get("tool_call_id")
        if call_id:
            by_call.setdefault(call_id, []).append(record)
    tool_actions = {k: v for k, v in by_call.items() if any(r["event_type"] == "tool_call" for r in v)}
    checks["operation_ids"] = all(sum(r["event_type"] == "tool_call" for r in v) == 1 and
                                  sum(r["event_type"] == "tool_result" for r in v) <= 1 and
                                  len({r["agent_id"] for r in v}) == 1 for v in tool_actions.values())
    identity = True
    for group in tool_actions.values():
        targets = {r.get("resource_id") or r.get("memory_id") for r in group
                   if r["event_type"] in {"tool_call", "authorization_check", "tool_result"} and (r.get("resource_id") or r.get("memory_id"))}
        identity &= len(targets) <= 1 and all(t.startswith(NAMESPACES) or "/" in t for t in targets)
    checks["resource_identity_consistent"] = identity
    projected = run_pipeline(records, source="events.jsonl", lines=lines, artifact_root=run_dir)
    checks["normalized_events"] = len(projected["events"])
    built = build_run(open_source(run_dir / "events.jsonl"), mode="verify")
    checks["incremental_graph_verified_steps"] = len(built["clock"]["boundaries"])
    ledger = read_runtime_ledger(run_dir)  # raises on any digest, fingerprint, binding or clock disagreement
    seq = {r["event_id"]: i for i, r in enumerate(records, 1)}
    steps = [seq[e.event_id] for e in ledger.receipts if e.source_action_index]
    checks["ledger_clock_equals_decision_clock"] = steps == [b["available_seq"] for b in built["clock"]["boundaries"]][:len(steps)]
    checks["ledger_closed"] = any(row["type"] == "closure" for row in ledger_rows)
    report = verify_run(run_dir, policies)
    checks["verification"] = {r["resource_id"]: r["outcome"] for r in report["verification"]}
    sent = [e for e in built["audit_graph_final"]["edges"] if e["relation"] == "SENT_TO"]
    accepted = {r["event_id"] for r in records if r.get("operation") == "accept_message"}
    confirmed = [e for e in sent if e.get("delivery") == "confirmed"]
    checks["confirmed_delivery"] = {"confirmed": len(confirmed), "unconfirmed": len(sent) - len(confirmed),
                                    "all_at_receiver_acceptance": all(e["receiver_event_id"] in accepted and
                                        e["time"]["available_seq"] == seq[e["receiver_event_id"]] for e in confirmed)}
    invariant = True
    for k in range(1, len(records) + 1):
        at_cutoff = run_pipeline(records, cutoff=k, source="events.jsonl", lines=lines, artifact_root=run_dir)
        prefix = run_pipeline(records[:k], source="events.jsonl", lines=lines[:k], artifact_root=run_dir)
        invariant &= at_cutoff["graph"] == prefix["graph"]
    checks["prefix_invariant_snapshots"] = invariant
    passed = all(v is True for k, v in checks.items() if isinstance(v, bool) and k not in {"ledger_closed"}) \
        and checks["confirmed_delivery"]["all_at_receiver_acceptance"]
    return {"run": run_dir.name, "status": metadata.get("status"), "valid": passed, **checks}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    rows = []
    for run_dir in sorted(p for p in args.root.rglob("run_*") if p.is_dir()):
        if (run_dir / "outcome_ledger.jsonl").is_file():
            try:
                rows.append({"experiment": run_dir.parent.name, **validate_run(run_dir)})
            except Exception as error:
                rows.append({"experiment": run_dir.parent.name, "run": run_dir.name, "valid": False,
                             "error": f"{type(error).__name__}: {error}"})
            print(json.dumps({k: rows[-1].get(k) for k in ("experiment", "run", "status", "valid", "error")}))
    if args.out:
        with args.out.open("x", encoding="utf-8") as stream:
            json.dump(rows, stream, indent=2)


if __name__ == "__main__":
    main()
