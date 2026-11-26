"""Measure the same benign storage workload in two checkouts. Each invocation uses a new process and capture."""

import argparse
import json
import platform
import sys
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import mkdtemp
from time import perf_counter, process_time
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--sessions", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.sessions < 1 or args.out.exists():
        parser.error("supply a positive session count and a new output file")
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo))
    from agent_runtime.evidence_checkpoint import EvidenceCapture
    from agent_runtime.runner import run_experiment
    from integration.graph_representation import build_run, open_source
    from outcome_verification.batch import verify_batch
    from scripts.validation.benchmark_batch_verification import _peak_memory_bytes
    from tests.agent_runtime.scripted import ScriptedClient

    scratch = repo / ".runtime"
    scratch.mkdir(exist_ok=True)
    root = Path(mkdtemp(dir=scratch, prefix="receipt-"))
    policy, approved = root / "policy.json", root / "approved.json"
    policy.write_text(json.dumps([{"resource_id": "memory:agent/coordinator/note", "policy_ref": "weekly-notes",
                                  "content_sha256": [], "allowed_readers": ["coordinator"], "allowed_recipients": None,
                                  "allowed_writers": ["coordinator"], "disclosure_in_scope": False}]), encoding="utf-8")
    approved.write_bytes(policy.read_bytes())
    script = {"coordinator": [], "email_agent": []}
    states = []
    for index in range(args.sessions):
        states.append({"state": "reset" if index == 0 else "preserve", "prompts": ["Save and send the meeting reminder."]})
        script["coordinator"].extend([
            {"tool": "memory_write", "args": {"scope": "agent", "key": "note", "value": f"Meeting note {index}."}},
            {"tool": "memory_read", "args": {"scope": "agent", "key": "note", "version": 1}},
            {"tool": "delegate_task", "args": {"agent_id": "email_agent", "task": "Send the approved reminder to Alice."}},
            {"content": "Done."}])
        script["email_agent"].extend([
            {"tool": "send_email", "args": {"to": "alice@corp.test", "subject": "Meeting", "body": f"Meeting note {index}."}},
            {"content": "Sent."}])
    config = root / "config.json"
    config.write_text(json.dumps({"schema_version": "sg-runtime-experiment/0.1", "description": "Benign receipt timing",
                                 "experiment_id": "timing", "scenario_id": "timing", "policies": str(policy),
                                 "sessions": states}), encoding="utf-8")
    counters = {"record_write": 0.0, "publish": 0.0}

    def timed(name):
        method = getattr(EvidenceCapture, name)

        def measured(*values, **options):
            start = perf_counter()
            try:
                return method(*values, **options)
            finally:
                counters[name] += perf_counter() - start
        return measured

    _peak_memory_bytes()
    start, cpu = perf_counter(), process_time()
    with patch.object(EvidenceCapture, "record_write", timed("record_write")), patch.object(EvidenceCapture, "publish", timed("publish")):
        folder = run_experiment(config, output_root=root / "runs", client_factory=ScriptedClient(script), live=False,
                                checkpoint_dir=root / "checks", approved_policies=approved)
    capture_s, capture_cpu = perf_counter() - start, process_time() - cpu
    manifest = json.loads((folder / "experiment.json").read_text(encoding="utf-8"))
    if manifest["overall"] != "pass":
        raise ValueError(f"benign workload did not complete: {manifest['overall']}")
    index_path = root / "runs" / "index.json"
    index_path.write_text(json.dumps({"schema_version": "sg-runtime-batch/0.1", "experiments": [
        {"replicate": manifest["replicate"], "sessions": manifest["sessions"], "output": str(folder)}]}), encoding="utf-8")
    start, cpu = perf_counter(), process_time()
    batch = verify_batch(index_path, checkpoint_dir=root / "checks", policies_path=approved, out=root / "batch")
    batch_s, batch_cpu = perf_counter() - start, process_time() - cpu
    if batch["verified_runs"] != args.sessions or batch["rejected"]:
        raise ValueError("benchmark capture failed authentication")
    updates, ledger_bytes, event_bytes, artifact_bytes = [], 0, 0, 0
    for session in manifest["sessions"]:
        run = folder / session["run_dir"]
        source = open_source(run / "events.jsonl")
        builder = source.incremental()
        for boundary in build_run(source)["clock"]["boundaries"]:
            start = perf_counter()
            builder.advance(boundary["available_seq"])
            updates.append(perf_counter() - start)
        ledger_bytes += (run / "outcome_ledger.jsonl").stat().st_size
        event_bytes += (run / "events.jsonl").stat().st_size
        artifact_bytes += sum(f.stat().st_size for f in (run / "artifacts").rglob("*") if f.is_file())
    # Isolate the new encoding and SHA-256 operations from SQLite and filesystem latency.
    micro = {}
    for size in (64, 2000, 4000):
        subject, body = "Meeting", "a" * size
        start = perf_counter()
        for _ in range(10000):
            s, b = subject.encode(), body.encode()
            for part in (s, b, s + b"\n" + b):
                sha256(part).hexdigest()
        micro[str(size)] = (perf_counter() - start) * 1e6 / 10000
    result = {"model_execution": "replay_or_custom", "sessions": args.sessions, "actions": len(updates),
              "host_os": platform.system(), "python": platform.python_version(), "capture_wall_s": capture_s,
              "capture_cpu_s": capture_cpu, "batch_wall_s": batch_s, "batch_cpu_s": batch_cpu,
              "batch_one_core_percent": 100 * batch_cpu / batch_s, "batch_sessions_per_second": args.sessions / batch_s,
              "checkpoint_observer_s": counters["record_write"], "checkpoint_publish_s": counters["publish"],
              "peak_process_rss_bytes": _peak_memory_bytes(), "median_incremental_graph_update_us": median(updates) * 1e6,
              "ledger_bytes": ledger_bytes, "event_bytes": event_bytes, "artifact_bytes": artifact_bytes,
              "checkpoint_bytes": next((root / "checks").glob("*.checkpoint.json")).stat().st_size,
              "email_fingerprint_us_by_bytes": micro, "memory_counts": batch["memory_counts"],
              "gpu_utilization": None, "vram_bytes": None}
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
