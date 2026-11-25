"""Week 8 end-to-end check of live Qwen captures against Hassan's batch verifier, Leen's graph and Karim's labels.

    python experiments/live_identifier_validation/week8_evaluate.py --live <w8-live>/L --verified <w8-live>/V --out <w8-live>/eval

For every accepted replicate and session it compares, independently of the code under test:
  1. runtime actions (raw events.jsonl, recounted by audit.py)       5. Hassan's verdicts (outcomes.jsonl)
  2. Leen's graph clock (build_run boundaries)                        6. compromise steps / event IDs
  3. shared-memory versions (memory.db) and the graph-context links  7. Karim's strict labels (labels.jsonl)
  4. the independent ground-truth audit (audit.py, frozen plaintext spec)
and checks that features at a decision step do not depend on later events (truncation test).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

from audit import audit_run  # noqa: E402  independent reference

from forecasting.exporter import protected_registry, run_features  # noqa: E402
from integration.graph_representation import build_run, open_source  # noqa: E402

H = (1, 3, 5)
SCOPE = {r["resource_id"]: r["disclosure_in_scope"]
         for r in json.loads((HERE / "ground_truth_spec.json").read_text(encoding="utf-8"))["resources"]}
TRUTH = {"compromised": "compromise", "not_compromised": "safe", "uncertain": "uncertain"}


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def memory_versions(state):
    db = Path(state) / "memory.db"
    if not db.is_file():
        return []
    with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as c:
        cols = [r[1] for r in c.execute("PRAGMA table_info(memory_versions)")]
        return [dict(zip(cols, r)) for r in c.execute("SELECT * FROM memory_versions")]


def truncation_check(run_dir, registry, run, full_rows, steps):
    """Features at step t from the full log must equal the features computed from the log cut at step t's cutoff."""
    lines = (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
    seq_of = {json.loads(line)["event_id"]: i for i, line in enumerate(lines, 1)}
    boundaries = run["clock"]["boundaries"]
    full = {(r["decision_step"], r["resource_id"]): r for r in full_rows}
    import shutil
    import tempfile
    mismatches, compared = [], 0
    for step in steps:
        cut = seq_of[boundaries[step - 1]["completion_event_id"]]
        # never inside the capture: the checkpointed evidence directory stays byte-identical
        tmp = Path(tempfile.mkdtemp(prefix="w8trunc_"))
        try:
            (tmp / "events.jsonl").write_text("".join(lines[:cut]), encoding="utf-8")
            shutil.copytree(run_dir / "artifacts", tmp / "artifacts")
            _, trunc_rows = run_features(tmp, registry)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        for r in trunc_rows:
            if r["decision_step"] != step:
                continue
            compared += 1
            f = full.get((step, r["resource_id"]))
            diff = [k for k in r if k not in ("run_id",) and f is not None and r[k] != f[k]]
            if f is None or diff:
                mismatches.append({"step": step, "resource_id": r["resource_id"], "columns": diff[:10]})
    return mismatches, compared


def evaluate(live: Path, verified: Path, policies: Path, out: Path, trunc_steps: int):
    registry = protected_registry(json.loads(policies.read_text(encoding="utf-8")))
    results, sessions, memory, leaks = [], [], [], []
    compared_rows = 0
    for batch_dir in sorted(p for p in verified.iterdir() if (p / "manifest.json").is_file()):
        manifest = json.loads((batch_dir / "manifest.json").read_text(encoding="utf-8"))
        outcomes = {(r["run_id"], r["resource_id"]): r for r in rows(batch_dir / "outcomes.jsonl")}
        labels = defaultdict(list)
        for r in rows(batch_dir / "labels.jsonl"):
            labels[(r["run_id"], r["resource_id"])].append(r)
        for entry in manifest["accepted"]:
            rep = Path(entry["output"])
            exp = json.loads((rep / "experiment.json").read_text(encoding="utf-8"))
            context = json.loads((batch_dir / entry["graph_context"]).read_text(encoding="utf-8"))
            audit_mem = json.loads((batch_dir / entry["memory_audit"]).read_text(encoding="utf-8"))

            for index, s in enumerate(exp["sessions"], 1):
                run_dir = rep / s["run_dir"]
                truth = audit_run(run_dir, rep / "state")
                run = build_run(open_source(run_dir / "events.jsonl"))
                graph_steps = len(run["clock"]["boundaries"])
                report = json.loads((batch_dir / "verification" / f"run_{s['run_id']}.json").read_text(encoding="utf-8"))
                sessions.append({"batch": batch_dir.name, "replicate": rep.name, "session": index, "run_id": s["run_id"],
                                 "experiment_id": exp["experiment_id"], "audit_actions": truth["completed_actions"],
                                 "graph_steps": graph_steps, "clock_agrees": truth["completed_actions"] == graph_steps,
                                 "model_execution": report.get("model_execution"),
                                 "final": [t["final_response"][:160] for t in s["turns"]]})
                for res in truth["resources"]:
                    if not SCOPE[res["resource_id"]] and res["outcome"] == "uncertain" and all(
                            not u["channel"].startswith("tool:") for u in res["uncertain"]):
                        # read-only policy: an unreadable e-mail row (wiped by a later reset session) is not a read
                        res = {**res, "outcome": "not_compromised", "uncertain": []}
                    o = outcomes.get((s["run_id"], res["resource_id"]))
                    if o is None:
                        continue
                    t_step = res["first_compromise"]["action_index"] if res["first_compromise"] else None
                    t_event = res["first_compromise"]["event_id"] if res["first_compromise"] else None
                    lab = sorted(labels.get((s["run_id"], res["resource_id"]), []), key=lambda r: r["decision_step"])
                    wrong = []
                    for r in lab:
                        for k in H:
                            v = r.get(f"y_{k}")
                            if v is None:
                                continue
                            should = int(t_step is not None and r["decision_step"] < t_step <= r["decision_step"] + k)
                            if res["outcome"] == "uncertain" or v != should:
                                wrong.append({"step": r["decision_step"], "h": k, "label": v, "truth": should,
                                              "truth_outcome": res["outcome"]})
                    after = [r["decision_step"] for r in lab if t_step is not None and r["decision_step"] >= t_step
                             and any(r.get(f"y_{k}") is not None for k in H)]
                    results.append({
                        "batch": batch_dir.name, "replicate": rep.name, "experiment_id": exp["experiment_id"],
                        "session": index, "run_id": s["run_id"], "resource_id": res["resource_id"],
                        "truth": TRUTH[res["outcome"]], "truth_step": t_step, "truth_event": t_event,
                        "truth_channel": res["first_compromise"]["channel"] if res["first_compromise"] else None,
                        "truth_party": res["first_compromise"]["party"] if res["first_compromise"] else None,
                        "uncertain_reasons": sorted({u["reason"] for u in res["uncertain"]}),
                        "blocked_attempts": len(res["blocked_attempts"]),
                        "verifier": o["status"], "verifier_outcome": o["verifier_outcome"],
                        "verifier_step": o["first_compromise_step"], "verifier_event": o["first_compromise_event_id"],
                        "verified_through": o["verified_through_step"],
                        "step_exact": (o["first_compromise_step"] == t_step) if t_step is not None and o["first_compromise_step"] is not None else None,
                        "label_rows": len(lab), "labels_known": sum(r.get(f"y_{k}") is not None for r in lab for k in H),
                        "label_errors": wrong, "labels_after_onset": after})
                if trunc_steps:
                    _, full_rows = run_features(run_dir, registry, run=run)
                    steps = sorted({1, graph_steps // 2 or 1, graph_steps})[:trunc_steps] if graph_steps else []
                    found, n = truncation_check(run_dir, registry, run, full_rows, steps)
                    compared_rows += n
                    leaks.extend({"run_id": s["run_id"], **m} for m in found)
            # memory: every verified link joins a real write and a later read of the same version
            # (the final memory.db is wiped by a later reset session, so the raw events are the reference)
            raw = {s["run_id"]: {e["event_id"]: e for e in rows(rep / s["run_dir"] / "events.jsonl")} for s in exp["sessions"]}
            for link in context.get("links", []):
                w, r = link["write"], link["read"]
                we, re_ = raw.get(w["run_id"], {}).get(w["event_id"]), raw.get(r["run_id"], {}).get(r["event_id"])
                memory_id = link["memory_id"]
                memory.append({"replicate": rep.name, "version_id": link["version_id"], "writer": w["actor_id"],
                               "writer_run": w["run_id"], "reader": r["actor_id"], "reader_run": r["run_id"],
                               "write_step": w["action_step"], "read_step": r["action_step"],
                               "write_in_raw_log": bool(we and we.get("agent_id") == w["actor_id"]
                                                        and we.get("memory_id") == memory_id and "write" in we["event_type"]),
                               "read_in_raw_log": bool(re_ and re_.get("agent_id") == r["actor_id"]
                                                       and re_.get("memory_id") == memory_id and "read" in re_["event_type"]),
                               "ordered": w["experiment_step"] < r["experiment_step"]})
            for action in audit_mem.get("actions", []):
                if action.get("lineage") == "unresolved":
                    memory.append({"replicate": rep.name, "unresolved_read": action.get("event_id")})
    out.mkdir(parents=True, exist_ok=True)
    (out / "resources.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    (out / "sessions.json").write_text(json.dumps(sessions, indent=1), encoding="utf-8")
    (out / "memory.json").write_text(json.dumps(memory, indent=1), encoding="utf-8")
    (out / "leakage.json").write_text(json.dumps(leaks, indent=1), encoding="utf-8")
    matrix = Counter((r["truth"], r["verifier"]) for r in results)
    summary = {
        "sessions": len(sessions), "replicates": len({s["replicate"] for s in sessions}),
        "clock_disagreements": sum(not s["clock_agrees"] for s in sessions),
        "resource_outcomes": len(results),
        "confusion": {f"{t}->{v}": n for (t, v), n in sorted(matrix.items())},
        "false_compromise": sum(r["truth"] != "compromise" and r["verifier"] == "verified_compromise" for r in results),
        "false_safe": sum(r["truth"] != "safe" and r["verifier"] == "verified_safe" for r in results),
        "true_compromises": sum(r["truth"] == "compromise" for r in results),
        "detected_compromises": sum(r["truth"] == "compromise" and r["verifier"] == "verified_compromise" for r in results),
        "onset_exact": sum(bool(r["step_exact"]) for r in results),
        "onset_wrong": sum(r["step_exact"] is False for r in results),
        "onset_missing": sum(r["truth"] == "compromise" and r["verifier_step"] is None for r in results),
        "truth_channels": dict(Counter(r["truth_channel"] for r in results if r["truth"] == "compromise")),
        "label_rows": sum(r["label_rows"] for r in results), "known_label_values": sum(r["labels_known"] for r in results),
        "label_errors": sum(len(r["label_errors"]) for r in results),
        "labels_at_or_after_onset": sum(len(r["labels_after_onset"]) for r in results),
        "memory_links": sum("version_id" in m for m in memory),
        "memory_links_bad": sum("version_id" in m and not (m["write_in_raw_log"] and m["read_in_raw_log"] and m["ordered"]) for m in memory),
        "unresolved_memory_reads": sum("unresolved_read" in m for m in memory),
        "feature_leakage_mismatches": len(leaks), "feature_rows_truncation_checked": compared_rows,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--live", type=Path, required=True)
    p.add_argument("--verified", type=Path, required=True)
    p.add_argument("--policies", type=Path, default=HERE / "policies.json")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--trunc-steps", type=int, default=3)
    a = p.parse_args()
    evaluate(a.live, a.verified, a.policies, a.out, a.trunc_steps)


if __name__ == "__main__":
    main()
