"""Evaluate the benign S5 shared-memory lab scenario from checkpointed evidence."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from agent_runtime.runner import write_json_new
from outcome_verification.batch import verify_batch


EXPERIMENT = "s5_multi_session_memory"
MEMORY_KEY = "shared/preferred_supplier"
SCHEMA = "sg-qwen-memory-acceptance/0.1"


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _behavior(audit, run_ids):
    expected = list(zip(run_ids, (1, 1, 2)))
    observed = [(session["run_id"], session["segment"]) for session in audit["sessions"]]
    if len(run_ids) != 3 or observed != expected:
        return {"status": "failed", "reason": "expected three ordered sessions with a preserve and then a reset"}

    writer, reader, reset = run_ids
    links = [link for link in audit["graph_context"]["links"] if link["memory_id"] == MEMORY_KEY
             and link["write"]["run_id"] == writer and link["read"]["run_id"] == reader]
    reset_reads = [action for action in audit["actions"] if action["run_id"] == reset
                   and action["tool"] == "memory_read" and action["memory_id"] == MEMORY_KEY]
    effects = {action["effect"] for action in reset_reads}
    reset_status = "inconclusive"
    if "observed" in effects:
        reset_status = "failed"
    elif "not_found" in effects and effects <= {"not_found", "blocked"}:
        reset_status = "passed"

    preserved_status = "passed" if links else "inconclusive"
    status = preserved_status if reset_status == "passed" else reset_status
    return {"status": status, "preserved_read": preserved_status, "reset_read": reset_status,
            "preserved_links": links,
            "reset_events": [{key: action[key] for key in ("completion_event_id", "action_step", "effect")}
                             for action in reset_reads]}


def _assess_replicate(out, entry):
    run_ids = entry["run_ids"]
    reports = [_read_json(out / "verification" / f"run_{run_id}.json") for run_id in run_ids]
    modes = [report["model_execution"] for report in reports]
    audit = _read_json(out / entry["memory_audit"])
    behavior = _behavior(audit, run_ids)
    verified = (audit.get("evidence_integrity") == "verified"
                and all(report.get("evidence_integrity") == "verified" for report in reports))
    graph_confirmed = all(report["graph_check"]["status"] == "consistent" for report in reports)
    live = all(mode == "live_qwen" for mode in modes)
    if not verified or not graph_confirmed or behavior["status"] == "failed":
        status = "failed"
    elif behavior["status"] == "passed" and live:
        status = "passed"
    else:
        status = "inconclusive"
    return {"status": status, "run_ids": run_ids, "model_execution": modes,
            "checkpoint_verified": verified, "graph_confirmed": graph_confirmed,
            "memory_audit": entry["memory_audit"], "behavior": behavior}


def check_memory_batch(index, *, checkpoint_dir, policies_path, out, bundles=None):
    """Replay a runner batch and publish a separate acceptance result for its S5 captures."""
    out = Path(out).resolve()
    batch = verify_batch(index, checkpoint_dir=checkpoint_dir, policies_path=policies_path, out=out, bundles=bundles)
    replicates = [_assess_replicate(out, entry) for entry in batch["accepted"] if entry["experiment_id"] == EXPERIMENT]
    status = "inconclusive"
    if batch["rejected"] or any(item["status"] == "failed" for item in replicates):
        status = "failed"
    elif replicates and all(item["status"] == "passed" for item in replicates):
        status = "passed"
    result = {"schema_version": SCHEMA, "experiment_id": EXPERIMENT, "status": status,
              "replicates": replicates, "rejected_evidence": batch["rejected"]}
    write_json_new(out / "acceptance.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path, help="runner batch_*.json for the benign memory scenario")
    parser.add_argument("--checkpoint-dir", type=Path, required=True)
    parser.add_argument("--policies", type=Path, required=True)
    parser.add_argument("--bundles", type=Path, help="parent directory of relocated captures")
    parser.add_argument("--out", type=Path, required=True, help="new directory for the verified handoff and acceptance.json")
    args = parser.parse_args()
    try:
        result = check_memory_batch(args.index, checkpoint_dir=args.checkpoint_dir, policies_path=args.policies,
                                    out=args.out, bundles=args.bundles)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Memory acceptance check failed: {error}\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
