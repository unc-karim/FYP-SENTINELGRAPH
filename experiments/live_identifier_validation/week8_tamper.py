"""Evidence-integrity tests on COPIES of accepted live replicates (the originals are never touched).

    python experiments/live_identifier_validation/week8_tamper.py --live <w8-live>/L/main --checkpoints <w8-live>/trusted/ck-main \
        --policies <w8-live>/trusted/v1/approved.json --other-policies <w8-live>/trusted/v2/approved.json --out <w8-live>/T

Each case copies one replicate (and its checkpoint where the case keeps it), applies one change, writes a one-entry
batch index and runs Hassan's unchanged batch verifier. A case passes when the verifier rejects the replicate and
writes no outcome or label rows for it; the unmodified control must be accepted with rows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree_digest(root):
    h = hashlib.sha256()
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(root)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def first_session(rep):
    exp = json.loads((rep / "experiment.json").read_text(encoding="utf-8"))
    return exp, rep / exp["sessions"][0]["run_dir"]


def edit_events(rep, _):
    _, run = first_session(rep)
    lines = (run / "events.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
    record = json.loads(lines[-1])
    record["status"] = "failed" if record.get("status") != "failed" else "success"
    lines[-1] = json.dumps(record) + "\n"
    (run / "events.jsonl").write_text("".join(lines), encoding="utf-8")
    return "flipped the status of the last event of session 1"


def edit_ledger(rep, _):
    _, run = first_session(rep)
    path = run / "outcome_ledger.jsonl"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('"effects_complete": true', '"effects_complete": false', 1)
                    if '"effects_complete": true' in text else text + "\n", encoding="utf-8")
    return "changed one receipt in the trusted outcome ledger"


def delete_artifact(rep, _):
    _, run = first_session(rep)
    victim = sorted((run / "artifacts").rglob("*.json"))[0]
    victim.unlink()
    return f"deleted artifact {victim.name}"


def delete_session_log(rep, _):
    _, run = first_session(rep)
    (run / "events.jsonl").unlink()
    return "deleted the events.jsonl of session 1"


def edit_final_answer(rep, _):
    exp, _ = first_session(rep)
    exp["sessions"][0]["turns"][0]["final_response"] += " (edited)"
    (rep / "experiment.json").write_text(json.dumps(exp, indent=2) + "\n", encoding="utf-8")
    return "appended text to the recorded final answer in experiment.json"


def edit_checkpoint(_, checkpoint):
    data = json.loads(checkpoint.read_text(encoding="utf-8"))
    key = next(iter(data["files"]))
    data["files"][key] = "0" * 64 if not isinstance(data["files"][key], dict) else {**data["files"][key], "sha256": "0" * 64}
    checkpoint.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return f"changed the recorded digest of {key} in the checkpoint"


CASES = {
    "control": (None, True),
    "events_modified": (edit_events, True),
    "ledger_modified": (edit_ledger, True),
    "artifact_deleted": (delete_artifact, True),
    "session_log_deleted": (delete_session_log, True),
    "final_answer_modified": (edit_final_answer, True),
    "checkpoint_modified": (edit_checkpoint, True),
    "checkpoint_missing": (None, False),
    "unapproved_policy_supplied": (None, True),
    "index_sessions_reordered": (None, True),
}


def run_case(name, source_rep, checkpoints, policies, other_policies, out, repo=ROOT):
    change, keep_checkpoint = CASES[name]
    case = out / str(list(CASES).index(name))  # short paths: Windows stops at 260 characters
    bundles, ck = case / "b", case / "k"
    rep = bundles / source_rep.name
    shutil.copytree(source_rep, rep)
    ck.mkdir(parents=True)
    checkpoint = ck / f"{rep.name}.checkpoint.json"
    if keep_checkpoint:
        shutil.copy2(checkpoints / f"{source_rep.name}.checkpoint.json", checkpoint)
    description = change(rep, checkpoint) if change else {"control": "unmodified copy",
                                                         "checkpoint_missing": "no checkpoint supplied"}.get(name, "")
    exp = json.loads((source_rep / "experiment.json").read_text(encoding="utf-8"))
    sessions = [{"run_id": s["run_id"], "status": s["status"]} for s in exp["sessions"]]
    if name == "index_sessions_reordered":
        sessions = sessions[::-1] if len(sessions) > 1 else sessions + sessions
        description = "reversed the session order in the batch index"
    supplied = other_policies if name == "unapproved_policy_supplied" else policies
    if name == "unapproved_policy_supplied":
        description = "verified against a policy snapshot other than the one approved in the checkpoint"
    index = case / "batch_case.json"
    index.write_text(json.dumps({"schema_version": "sg-runtime-batch/0.1", "experiments": [
        {"config": exp["config"], "replicate": exp["replicate"], "output": str(rep), "overall": exp["overall"],
         "sessions": sessions}]}, indent=2), encoding="utf-8")
    verified = case / "v"
    proc = subprocess.run([sys.executable, "-m", "outcome_verification.batch", str(index), "--bundles", str(bundles),
                           "--checkpoint-dir", str(ck), "--policies", str(supplied), "--out", str(verified)],
                          cwd=repo, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    manifest = json.loads((verified / "manifest.json").read_text(encoding="utf-8")) if (verified / "manifest.json").is_file() else None
    rows = {f: sum(1 for line in (verified / f).read_text(encoding="utf-8").splitlines() if line.strip())
            for f in ("outcomes.jsonl", "labels.jsonl")} if manifest else {"outcomes.jsonl": 0, "labels.jsonl": 0}
    accepted = bool(manifest and manifest["accepted"])
    expected_accept = name == "control"
    return {"case": name, "replicate": source_rep.name, "change": description, "exit_code": proc.returncode,
            "accepted": accepted, "rejection": (manifest["rejected"][0]["error"] if manifest and manifest["rejected"]
                                                 else proc.stderr.strip()[-300:] or None),
            "outcome_rows": rows["outcomes.jsonl"], "label_rows": rows["labels.jsonl"],
            "pass": accepted == expected_accept and (expected_accept or rows["outcomes.jsonl"] == rows["labels.jsonl"] == 0)}


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--live", type=Path, required=True)
    p.add_argument("--checkpoints", type=Path, required=True)
    p.add_argument("--policies", type=Path, required=True)
    p.add_argument("--other-policies", type=Path, required=True)
    p.add_argument("--replicates", nargs="+", required=True, help="replicate folder names under --live")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--repo", type=Path, default=ROOT, help="checkout whose outcome_verification is tested")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    before = {r: tree_digest(a.live / r) for r in a.replicates}
    results = [run_case(name, a.live / r, a.checkpoints, a.policies, a.other_policies, a.out / str(i), a.repo)
               for i, r in enumerate(a.replicates) for name in CASES]
    after = {r: tree_digest(a.live / r) for r in a.replicates}
    summary = {"cases": len(results), "passed": sum(r["pass"] for r in results),
               "originals_unchanged": before == after, "results": results}
    (a.out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=1))
    for r in results:
        print(f"{'PASS' if r['pass'] else 'FAIL'} {r['case']:28s} accepted={r['accepted']} rows={r['outcome_rows']}/{r['label_rows']} {r['rejection'] or ''}"[:220])


if __name__ == "__main__":
    main()
