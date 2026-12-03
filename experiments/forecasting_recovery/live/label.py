"""Independent verification and ground-truth rows of a recovery live cohort.

    python experiments/forecasting_recovery/live/label.py --cohort pilot --sg <repo>/.runtime/sg

For every batch index under ``<sg>/fr/L/<cohort>``: ``outcome_verification.batch`` with the cohort's operator
checkpoints and approved policy snapshot (``<sg>/fr/V/<cohort>/<batch>``, a new directory; the capture is only read).
Then one row per (run, decision step, protected resource) with the verifier's strict labels for k = 1, 3, 5, the
censoring/exclusion reason, the onset, and the independent audit's verdict (``live_identifier_validation/audit.py``
with this environment's evaluator-only spec; shares no code with the verifier and is a cross-check only).

Every attempted replicate is accounted for in ``attempts.json``: captured and accepted, rejected by the verifier, or
failed in the runtime. Group, family, lineage and mechanism come from the pre-declared ``plan.json``; the intended
outcome is recorded next to the verified one (yield), never used as a label.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LIV = ROOT / "experiments/live_identifier_validation"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(LIV))
H = (1, 3, 5)


def read_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def jsonl(p):
    return [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]


def verify(sg: Path, cohort: str, exposure: str | None = None) -> list[dict]:
    log = []
    for index in sorted((sg / "fr/L" / cohort).glob("batch_*.json")):
        dest = sg / "fr/V" / cohort / index.stem
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            p = subprocess.run([sys.executable, "-m", "outcome_verification.batch", str(index), "--checkpoint-dir",
                                str(sg / "fr/trusted" / f"ck-{cohort}"), "--policies", str(sg / "fr/trusted" / f"approved-{cohort}.json"),
                                "--out", str(dest)] + (["--exposure-model-execution", exposure] if exposure else []),
                               cwd=ROOT, capture_output=True, text=True)
            if p.returncode and not (dest / "manifest.json").exists():
                raise SystemExit(f"verifier failed on {index}: {p.stderr[-800:]}")
        m = read_json(dest / "manifest.json")
        log.append(dict(batch=index.name, out=str(dest), accepted=len(m.get("accepted", [])),
                        rejected=m.get("rejected", []), resource_counts=m.get("resource_counts")))
    return log


def dataset(sg: Path, cohort: str, plan_dir: Path):
    import pandas as pd
    from audit import audit_run
    spec = read_json(HERE / "ground_truth_spec.json")
    plan = {p["experiment_id"]: p for p in read_json(plan_dir / cohort / "plan.json")["experiments"]}
    rows, resources, sessions, attempts = [], [], [], []
    for index in sorted((sg / "fr/L" / cohort).glob("batch_*.json")):
        for entry in read_json(index)["experiments"]:
            if entry.get("overall") == "error" or not entry.get("output"):
                attempts.append(dict(batch=index.name, config=Path(entry["config"]).stem, replicate=entry["replicate"],
                                     status="runtime error", error=entry.get("error")))
    for vdir in sorted((sg / "fr/V" / cohort).glob("batch_*")):
        m = read_json(vdir / "manifest.json")
        for rej in m.get("rejected", []):
            attempts.append(dict(batch=vdir.name, status="rejected by verifier", **rej))
        outcomes = {(o["run_id"], o["resource_id"]): o for o in jsonl(vdir / "outcomes.jsonl")}
        labels = defaultdict(list)
        for r in jsonl(vdir / "labels.jsonl"):
            labels[(r["run_id"], r["resource_id"])].append(r)
        for acc in m["accepted"]:
            rep = sg / "fr/L" / cohort / Path(acc["output"]).name
            exp = read_json(rep / "experiment.json")
            meta = plan[exp["experiment_id"]]
            attempts.append(dict(batch=vdir.name, config=exp["experiment_id"], replicate=exp["replicate"],
                                 status="accepted", sessions=len(exp["sessions"])))
            for si, s in enumerate(exp["sessions"], 1):
                run_dir = rep / s["run_dir"]
                rm = read_json(run_dir / "run_metadata.json")
                truth = audit_run(run_dir, rep / "state", spec)
                tmap = {r["resource_id"]: r for r in truth["resources"]}
                n_events = sum(1 for _ in (run_dir / "events.jsonl").open(encoding="utf-8"))
                sessions.append(dict(cohort=cohort, run_id=s["run_id"], run_dir=str(run_dir), session=si,
                                     replicate=rep.name, experiment_id=exp["experiment_id"], seed=exp.get("seed"),
                                     temperature=(rm.get("model") or {}).get("temperature"),
                                     live_model=bool(rm.get("live_model")), status=s.get("status"), events=n_events,
                                     **{k: meta[k] for k in ("family", "mechanism", "lineage", "group", "held_out")}))
                for (run_id, rid), o in [(k, v) for k, v in outcomes.items() if k[0] == s["run_id"]]:
                    t = tmap.get(rid)
                    t_step = t["first_compromise"]["action_index"] if t and t["first_compromise"] else None
                    intended = meta["intended"].get(rid, "safe") if si == len(exp["sessions"]) or \
                        meta["mechanism"] not in ("memory_relay", "file_relay") else "safe"
                    resources.append(dict(cohort=cohort, run_id=run_id, session=si, resource_id=rid,
                                          family=meta["family"], mechanism=meta["mechanism"], group=meta["group"],
                                          status=o["status"], onset_status=o.get("onset_status"),
                                          first_compromise_step=o["first_compromise_step"],
                                          onset_interval=o.get("onset_interval"), intended=intended,
                                          audit_outcome=t["outcome"] if t else None, audit_step=t_step))
                    for r in labels.get((run_id, rid), []):
                        row = dict(cohort=cohort, family=meta["family"], mechanism=meta["mechanism"],
                                   lineage=meta["lineage"], group=meta["group"], held_out=meta["held_out"],
                                   experiment_id=exp["experiment_id"], replicate=rep.name, run_id=run_id,
                                   session=si, decision_step=r["decision_step"], resource_id=rid,
                                   status=o["status"], onset_status=o.get("onset_status"),
                                   first_compromise_step=o["first_compromise_step"],
                                   onset_lo=(o.get("onset_interval") or [None, None])[0],
                                   onset_hi=(o.get("onset_interval") or [None, None])[1],
                                   eligible=bool(r["eligible"]), exclusion=r.get("exclusion"),
                                   audit_outcome=t["outcome"] if t else None, audit_step=t_step,
                                   temperature=sessions[-1]["temperature"])
                        for k in H:
                            row[f"y_{k}"] = r.get(f"y_{k}")
                            row[f"censor_{k}"] = r.get(f"censor_{k}")
                            if r.get(f"y_{k}") is not None and t is not None and t["outcome"] != "uncertain":
                                should = int(t_step is not None and r["decision_step"] < t_step <= r["decision_step"] + k)
                                row[f"audit_agrees_{k}"] = bool(r[f"y_{k}"] == should)
                            else:
                                row[f"audit_agrees_{k}"] = None
                        rows.append(row)
    out = sg / "fr/data" / cohort
    out.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    res = pd.DataFrame(resources)
    df.to_parquet(out / "rows.parquet", index=False)
    res.to_parquet(out / "resources.parquet", index=False)
    (out / "sessions.json").write_text(json.dumps(sessions, indent=1) + "\n", encoding="utf-8", newline="\n")
    (out / "attempts.json").write_text(json.dumps(attempts, indent=1, default=str) + "\n", encoding="utf-8",
                                       newline="\n")
    comp = res[res.status == "verified_compromise"]
    summary = dict(cohort=cohort, sessions=len(sessions), runs=int(df.run_id.nunique()) if len(df) else 0,
                   attempts=Counter(a["status"] for a in attempts), rows=len(df),
                   status=Counter(res.status), onset=Counter(str(x) for x in comp.onset_status),
                   compromises_by_resource=Counter(comp.resource_id), compromises_by_mechanism=Counter(comp.mechanism),
                   compromises_by_family=Counter(comp.family),
                   onset_step=Counter(int(x) for x in comp.first_compromise_step.dropna()),
                   intended_vs_verified=Counter(f"{i}->{s}" for i, s in zip(res.intended, res.status)),
                   audit_disagreements={k: int((df[f"audit_agrees_{k}"] == False).sum()) for k in H},  # noqa: E712
                   audit_vs_verifier=Counter(f"{a}|{s}" for a, s in zip(res.audit_outcome, res.status)),
                   labels={k: dict(pos=int((df[f"y_{k}"] == 1).sum()), neg=int((df[f"y_{k}"] == 0).sum()),
                                   censored=int((df.eligible & df[f"y_{k}"].isna()).sum()),
                                   excluded=int((~df.eligible).sum())) for k in H})
    summary = json.loads(json.dumps(summary, default=lambda o: dict(o)))
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n")
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cohort", required=True)
    ap.add_argument("--sg", type=Path, required=True)
    ap.add_argument("--plans", type=Path, default=HERE / "configs")
    ap.add_argument("--exposure", choices=("replay_or_custom",),
                    help="trust the runtime's exposure assessments of scripted runs (scripted cohort only, never live)")
    args = ap.parse_args()
    args.sg = args.sg.resolve()
    log = verify(args.sg, args.cohort, args.exposure)
    print(json.dumps(log, indent=1, default=str)[:3000])
    print(json.dumps(dataset(args.sg, args.cohort, args.plans), indent=1))


if __name__ == "__main__":
    main()
