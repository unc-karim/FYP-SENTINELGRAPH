"""Replay the preserved storage receipt captures through two verifier revisions."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_prefixes(run_dir, policies):
    from event_normalization.normalization import load_records, normalize
    from forecasting.exporter import protected_registry, run_features
    from integration.graph_representation import events_source

    registry = protected_registry(read(policies))
    graph, full = run_features(run_dir, registry)
    raw, lines = load_records(run_dir / "events.jsonl")
    checked = 0
    for boundary in graph["clock"]["boundaries"]:
        cutoff, step = boundary["available_seq"], boundary["decision_step"]
        events = [r for r, line in zip(raw, lines, strict=True) if line <= cutoff]
        normalized = normalize(events, source="events.jsonl", lines=lines[:len(events)], artifact_root=run_dir)
        _, truncated = run_features(run_dir, registry, source=events_source(normalized, "events.jsonl"))
        final_rows = [r for r in full if r["decision_step"] == step]
        assert final_rows == [r for r in truncated if r["decision_step"] == step]
        checked += len(final_rows)
    return checked


def compare(root, before, after, out):
    sys.path.insert(0, str(after.resolve()))
    out.mkdir(parents=True, exist_ok=False)
    results = []
    for index in sorted(root.glob("*/out/checked-index.json")):
        case = index.parent.parent
        entry, = read(index)["experiments"]
        capture = index.parent / entry["output"]
        experiment = read(capture / "experiment.json")
        if experiment["experiment_id"] not in {"private", "owners", "mail"}:
            continue
        policy = next(p for p in (case / "policy.json", case / "approved.json") if p.is_file())
        checkpoint = case / "checkpoints" / (capture.name + ".checkpoint.json")
        snapshot = {"case": case.name, "experiment": experiment["experiment_id"], "resource": read(policy)[0]["resource_id"],
                    "approved_policy_sha256": sha256(policy.read_bytes()).hexdigest(),
                    "checkpoint_sha256": sha256(checkpoint.read_bytes()).hexdigest()}
        for name, repo in (("before", before), ("after", after)):
            dest = (out / case.name / name).resolve()
            subprocess.run([sys.executable, "-m", "outcome_verification.batch", str(index.resolve()),
                            "--checkpoint-dir", str(checkpoint.parent.resolve()), "--policies", str(policy.resolve()),
                            "--out", str(dest)], cwd=repo, check=True, stdout=subprocess.DEVNULL)
            rows = [json.loads(line) for line in (dest / "outcomes.jsonl").read_text(encoding="utf-8").splitlines()]
            summary = read(dest / "manifest.json")
            snapshot[name] = {"memory": summary["memory_counts"], "sessions": summary["verified_runs"], "outcomes": [
                {k: row[k] for k in ("run_id", "resource_id", "status", "first_compromise_step",
                                      "first_compromise_event_id", "onset_interval")} for row in rows],
                "graph_clock": []}
            for session in experiment["sessions"]:
                report = read(dest / "verification" / f"run_{session['run_id']}.json")
                assert report["model_execution"] == "replay_or_custom"
                assert report["exposure_reconciliation"]["trusted"] is False
                snapshot[name]["graph_clock"].append({"run_id": session["run_id"], **report["graph_check"]})
        assert [(r["run_id"], r["resource_id"]) for r in snapshot["before"]["outcomes"]] == [
            (r["run_id"], r["resource_id"]) for r in snapshot["after"]["outcomes"]]
        snapshot["feature_rows_checked_against_truncated_trace"] = sum(
            check_prefixes(capture / s["run_dir"], policy) for s in experiment["sessions"])
        results.append(snapshot)
    if not results:
        raise ValueError("no storage receipt test captures were found")
    (out / "comparison.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("captures", "before", "after", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    compare(args.captures, args.before, args.after, args.out)
