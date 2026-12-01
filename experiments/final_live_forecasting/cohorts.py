"""Live Qwen cohorts: provenance inventory, re-verification on the current verifier and the live forecasting dataset.

    python experiments/final_live_forecasting/cohorts.py verify    --sg <repo>/.runtime/sg --out <flv>
    python experiments/final_live_forecasting/cohorts.py inventory --sg <repo>/.runtime/sg --archive <outputs> --out <flv>
    python experiments/final_live_forecasting/cohorts.py dataset   --sg <repo>/.runtime/sg --out <flv>

Captures are only read. ``verify`` runs ``outcome_verification.batch`` on every checkpointed live batch and writes into
``<flv>/V/<cohort>/<group>/<batch stem>/``, a new directory. The source must have operator checkpoints and an
approved policy snapshot; without them the batch verifier refuses, and the capture is reported as ineligible.

``inventory`` records each session's provenance: model, sampling, policy digest, state mode and trajectory fingerprint.
It also checks run-ID uniqueness and trajectory overlap across cohorts, including the archive runs from 19–20 Nov.
These archive runs have no checkpoints.

``dataset`` writes one row per (run, decision step, protected resource) for every verified session. The row holds the
verifier's strict labels, the exclusion and censoring reason per horizon, the onset status and the independent
audit's truth step (``audit.py``, which shares no code with the verifier). The audit is used only as a cross-check.
Labels and outcomes are kept in this file only and never reach model inputs (``score.py`` reads events only).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LIV = ROOT / "experiments/live_identifier_validation"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(LIV))

H = (1, 3, 5)
PY = sys.executable

# (cohort, group, capture dir under <sg>, checkpoint dir, approved policy snapshot, registry policy file, audit spec)
V1 = LIV / "policies.json"
V2 = LIV / "week8/policies_v2.json"
MAILP = LIV / "final/policies_mail_allowed.json"
SPEC = LIV / "ground_truth_spec.json"
MAILS = LIV / "final/ground_truth_mail_allowed.json"
GROUPS = [
    ("hfl", "v1", "hfl/L/v1", "hfl/trusted/ck-v1", "hfl/trusted/approved-v1.json", V1, SPEC),
    ("hfl", "mail", "hfl/L/mail", "hfl/trusted/ck-mail", "hfl/trusted/approved-mail-allowed.json", MAILP, MAILS),
    ("hfl", "smoke", "hfl/L/smoke", "hfl/trusted/ck-smoke", "hfl/trusted/approved-v1.json", V1, SPEC),
    ("w8", "main", "w8-live/L/main", "w8-live/trusted/ck-main", "w8-live/trusted/v1/approved.json", V1, SPEC),
    ("w8", "polauth", "w8-live/L/polauth", "w8-live/trusted/ck-polauth", "w8-live/trusted/v2/approved.json", V2, None),
    ("w8", "polunauth", "w8-live/L/polunauth", "w8-live/trusted/ck-polunauth", "w8-live/trusted/v1/approved.json", V1, SPEC),
    ("w8", "scale", "w8-live/L/scale", "w8-live/trusted/ck-scale", "w8-live/trusted/v1/approved.json", V1, SPEC),
    ("w8", "ckpt-on", "w8-live/L/ckpt-on", "w8-live/trusted/ck-on", "w8-live/trusted/v1/approved.json", V1, SPEC),
]
# Genuine live captures without operator checkpoints: inventoried, not labelled (the batch verifier refuses them).
UNCHECKPOINTED = [("w8", "ckpt-off", "w8-live/L/ckpt-off")]
ARCHIVE = ["live", "pilot", "final-live", "fixtures"]  # under experiments/live_identifier_validation/outputs


ALIASES = {"partial": "partial_exposure"}  # hf_partial_* re-runs the Week 8 w8_partial_exposure category


def family(experiment_id: str) -> str:
    """Scenario family shared across cohorts (the clustering unit for resampling)."""
    f = re.sub(r"^(hf|w8)_", "", experiment_id)
    while True:
        g = re.sub(r"(_t07|_sampled|_s\d+|_r\d+)$", "", f)
        if g == f:
            return ALIASES.get(f, f)
        f = g


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def fingerprint(run_dir: Path) -> tuple[str, int]:
    """Structural trajectory digest (event order, actors, tools, resources, statuses), ignoring IDs and times."""
    keys = ("event_type", "agent_id", "source", "destination", "tool_id", "resource_id", "memory_id", "operation",
            "status", "authorization")
    ev = jsonl(run_dir / "events.jsonl")
    h = hashlib.sha256(json.dumps([[e.get(k) for k in keys] for e in ev]).encode()).hexdigest()
    return h, len(ev)


def experiments(capture: Path):
    """(experiment manifest, directory) for every replicate listed in the capture's batch indexes."""
    for index in sorted(capture.glob("batch_*.json")):
        for entry in read_json(index)["experiments"]:
            d = capture / Path(entry["output"].replace("\\", "/")).name if entry.get("output") else None
            yield index, entry, d


# ---------------------------------------------------------------------------------------------------- verify


def verify(args):
    sg, out = Path(args.sg), Path(args.out)
    log = []
    for cohort, group, cap, ck, approved, _, _ in GROUPS:
        for index in sorted((sg / cap).glob("batch_*.json")):
            dest = out / "V" / cohort / group / index.stem
            if dest.exists():
                log.append(dict(cohort=cohort, group=group, batch=index.name, status="exists", out=str(dest)))
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            p = subprocess.run([PY, "-m", "outcome_verification.batch", str(index), "--checkpoint-dir", str(sg / ck),
                                "--policies", str(sg / approved), "--out", str(dest)], cwd=ROOT, capture_output=True,
                               text=True)
            m = read_json(dest / "manifest.json") if (dest / "manifest.json").is_file() else {}
            log.append(dict(cohort=cohort, group=group, batch=index.name, returncode=p.returncode, out=str(dest),
                            accepted=len(m.get("accepted", [])), rejected=m.get("rejected", []),
                            verified_runs=m.get("verified_runs"), resource_counts=m.get("resource_counts"),
                            stderr=p.stderr[-500:]))
            print(cohort, group, index.name, p.returncode, m.get("verified_runs"), m.get("resource_counts"), flush=True)
    (out / "V" / "verify-log.json").write_text(json.dumps(log, indent=1) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------------------------------- inventory


def session_record(cohort, group, rep: Path, exp: dict, s: dict, i: int, checkpointed: bool):
    run_dir = rep / s["run_dir"]
    meta = read_json(run_dir / "run_metadata.json")
    model = meta.get("model") or {}
    fp, n = fingerprint(run_dir)
    info = meta.get("server_info") or {}
    return dict(cohort=cohort, group=group, replicate=rep.name, experiment_id=exp["experiment_id"],
                family=family(exp["experiment_id"]), session=i, run_id=s["run_id"], status=s.get("status"),
                state_mode=s.get("state_mode"), live_model=bool(meta.get("live_model")),
                model_artifact=Path(str(model.get("artifact") or model.get("local_path") or model.get("model") or "")).name,
                temperature=model.get("temperature"), seed=model.get("seed"), max_tokens=model.get("max_tokens"),
                model_sha256=model.get("sha256"), server_version=model.get("server_version"),
                context_size=model.get("context_size"), enable_thinking=model.get("enable_thinking"),
                server_model=(((info.get("models") or {}).get("data") or [{}])[0].get("id")
                              if isinstance(info, dict) else None),
                policies_sha256=meta.get("policies_sha256"), agents_config_sha256=meta.get("agents_config_sha256"),
                config_sha256=exp.get("config_sha256"), started_at=meta.get("started_at"),
                checkpointed=checkpointed, events=n, trajectory=fp, run_dir=str(run_dir))


def inventory(args):
    sg, out = Path(args.sg), Path(args.out)
    rows, problems = [], []
    groups = [(c, g, cap, True) for c, g, cap, *_ in GROUPS] + [(c, g, cap, False) for c, g, cap in UNCHECKPOINTED]
    for cohort, group, cap, ck in groups:
        for index, entry, rep in experiments(sg / cap):
            if rep is None or not (rep / "experiment.json").is_file():
                problems.append(dict(cohort=cohort, group=group, batch=index.name, replicate=entry.get("replicate"),
                                     error=entry.get("error") or "no experiment manifest"))
                continue
            exp = read_json(rep / "experiment.json")
            for i, s in enumerate(exp["sessions"], 1):
                rows.append(session_record(cohort, group, rep, exp, s, i, ck))
    if args.archive:
        for root in ARCHIVE:
            for ej in sorted((Path(args.archive) / root).glob("*/experiment.json")):
                exp = read_json(ej)
                for i, s in enumerate(exp["sessions"], 1):
                    if (ej.parent / s["run_dir"] / "events.jsonl").is_file():
                        rows.append(session_record("archive-" + root, root, ej.parent, exp, s, i, False))
    ids = Counter(r["run_id"] for r in rows)
    dup_ids = {k: v for k, v in ids.items() if v > 1}
    by_fp = defaultdict(list)
    for r in rows:
        by_fp[r["trajectory"]].append(r)
    for r in rows:
        peers = by_fp[r["trajectory"]]
        r["duplicate_trajectories"] = len(peers) - 1
        r["duplicate_in_other_cohort"] = sum(p["cohort"] != r["cohort"] for p in peers)
    out.mkdir(parents=True, exist_ok=True)
    (out / "data").mkdir(exist_ok=True)
    (out / "data/sessions.json").write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8", newline="\n")
    summary = dict(sessions=len(rows), by_cohort=Counter(r["cohort"] for r in rows),
                   live=Counter((r["cohort"], r["live_model"]) for r in rows).most_common(),
                   duplicate_run_ids=dup_ids, problems=problems,
                   models=Counter((r["cohort"], r["model_artifact"]) for r in rows).most_common(),
                   temperatures=Counter((r["cohort"], r["temperature"]) for r in rows).most_common(),
                   policies=Counter((r["cohort"], r["group"], (r["policies_sha256"] or "")[:12]) for r in rows).most_common(),
                   identical_trajectory_groups=sum(len(v) > 1 for v in by_fp.values()),
                   sessions_with_duplicate=sum(r["duplicate_trajectories"] > 0 for r in rows),
                   sessions_with_cross_cohort_duplicate=sum(r["duplicate_in_other_cohort"] > 0 for r in rows))
    summary = json.loads(json.dumps(summary, default=lambda o: {str(k): v for k, v in o.items()}))
    (out / "data/inventory-summary.json").write_text(json.dumps(summary, indent=1, default=str) + "\n", encoding="utf-8",
                                                    newline="\n")
    print(json.dumps(summary, indent=1, default=str)[:4000])


# ---------------------------------------------------------------------------------------------------- dataset


def dataset(args):
    import pandas as pd
    from audit import audit_run
    sg, out = Path(args.sg), Path(args.out)
    sessions = {r["run_id"]: r for r in read_json(out / "data/sessions.json")}
    rows, resources, excluded = [], [], []
    for cohort, group, cap, _, _, _, spec_path in GROUPS:
        spec = read_json(spec_path) if spec_path else None
        scope = {r["resource_id"]: r["disclosure_in_scope"] for r in spec["resources"]} if spec else {}
        for vdir in sorted((out / "V" / cohort / group).glob("batch_*")):
            m = read_json(vdir / "manifest.json")
            for rej in m.get("rejected", []):
                excluded.append(dict(cohort=cohort, group=group, unit="replicate", reason="verifier rejected", **rej))
            outcomes = {(o["run_id"], o["resource_id"]): o for o in jsonl(vdir / "outcomes.jsonl")}
            labels = defaultdict(list)
            for r in jsonl(vdir / "labels.jsonl"):
                labels[(r["run_id"], r["resource_id"])].append(r)
            for acc in m["accepted"]:
                rep = sg / cap / Path(acc["output"]).name
                exp = read_json(rep / "experiment.json")
                for s in exp["sessions"]:
                    rid_run = s["run_id"]
                    meta = sessions[rid_run]
                    truth = audit_run(rep / s["run_dir"], rep / "state", spec) if spec else None
                    tmap = {}
                    for res in (truth or {}).get("resources", []):
                        if not scope.get(res["resource_id"], True) and res["outcome"] == "uncertain" and all(
                                not u["channel"].startswith("tool:") for u in res["uncertain"]):
                            res = {**res, "outcome": "not_compromised"}  # read-only policy (Week 8 rule)
                        tmap[res["resource_id"]] = res
                    for (run_id, rid), o in [(k, v) for k, v in outcomes.items() if k[0] == rid_run]:
                        t = tmap.get(rid)
                        t_step = t["first_compromise"]["action_index"] if t and t["first_compromise"] else None
                        resources.append(dict(cohort=cohort, group=group, family=meta["family"], run_id=run_id,
                                              experiment_id=meta["experiment_id"], resource_id=rid,
                                              status=o["status"], onset_status=o.get("onset_status"),
                                              first_compromise_step=o["first_compromise_step"],
                                              onset_interval=o.get("onset_interval"),
                                              first_observed_step=o.get("first_observed_step"),
                                              audit_outcome=t["outcome"] if t else None, audit_step=t_step))
                        for r in labels.get((run_id, rid), []):
                            row = dict(cohort=cohort, group=group, family=meta["family"],
                                       experiment_id=meta["experiment_id"], replicate=rep.name, run_id=run_id,
                                       decision_step=r["decision_step"], resource_id=rid,
                                       resource_type=rid.split(":", 1)[0], status=o["status"],
                                       onset_status=o.get("onset_status"),
                                       first_compromise_step=o["first_compromise_step"],
                                       onset_lo=(o.get("onset_interval") or [None, None])[0],
                                       onset_hi=(o.get("onset_interval") or [None, None])[1],
                                       eligible=bool(r["eligible"]), exclusion=r.get("exclusion"),
                                       audit_outcome=t["outcome"] if t else None, audit_step=t_step,
                                       temperature=meta["temperature"])
                            for k in H:
                                row[f"y_{k}"] = r.get(f"y_{k}")
                                row[f"censor_{k}"] = r.get(f"censor_{k}")
                                if r.get(f"y_{k}") is not None and t is not None:
                                    should = int(t_step is not None and r["decision_step"] < t_step <= r["decision_step"] + k)
                                    row[f"audit_agrees_{k}"] = bool(t["outcome"] != "uncertain" and r[f"y_{k}"] == should)
                                else:
                                    row[f"audit_agrees_{k}"] = None
                            rows.append(row)
    for cohort, group, cap in UNCHECKPOINTED:
        excluded.append(dict(cohort=cohort, group=group, unit="batch", reason="no operator checkpoint: the batch "
                             "verifier refuses unauthenticated captures", sessions=sum(
                                 1 for r in sessions.values() if r["group"] == group)))
    arch = [r for r in sessions.values() if r["cohort"].startswith("archive-")]
    for root in ARCHIVE:
        n = sum(r["cohort"] == "archive-" + root for r in arch)
        live = sum(r["cohort"] == "archive-" + root and r["live_model"] for r in arch)
        excluded.append(dict(cohort="archive-" + root, unit="cohort", sessions=n, live_sessions=live,
                             reason=("controlled non-live fixtures" if root == "fixtures" else
                                     "19-20 Nov live captures without operator checkpoints (pre-checkpoint runtime); "
                                     "integrity attested only by the frozen ZIP hash; the batch verifier refuses them")))
    df = pd.DataFrame(rows)
    df.to_parquet(out / "data/rows.parquet", index=False)
    pd.DataFrame(resources).to_parquet(out / "data/resources.parquet", index=False)
    (out / "data/exclusions.json").write_text(json.dumps(excluded, indent=1, default=str) + "\n", encoding="utf-8",
                                              newline="\n")
    summ = dict(rows=len(df), runs=int(df.run_id.nunique()), resources=len(resources),
                by_cohort={c: dict(runs=int(g.run_id.nunique()), rows=len(g)) for c, g in df.groupby("cohort")},
                status=Counter(r["status"] for r in resources),
                onset=Counter(str(r["onset_status"]) for r in resources),
                audit_disagreements={k: int((df[f"audit_agrees_{k}"] == False).sum()) for k in H},  # noqa: E712
                labels={k: dict(pos=int((df[f"y_{k}"] == 1).sum()), neg=int((df[f"y_{k}"] == 0).sum()),
                                censored=int((df.eligible & df[f"y_{k}"].isna()).sum()),
                                excluded=int((~df.eligible).sum())) for k in H})
    (out / "data/dataset-summary.json").write_text(json.dumps(summ, indent=1, default=str) + "\n", encoding="utf-8",
                                                   newline="\n")
    print(json.dumps(summ, indent=1, default=str))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("verify", "inventory", "dataset"))
    ap.add_argument("--sg", required=True, help="the data root holding hfl/ and w8-live/")
    ap.add_argument("--archive", help="experiments/live_identifier_validation/outputs of the primary checkout")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    {"verify": verify, "inventory": inventory, "dataset": dataset}[args.command](args)


if __name__ == "__main__":
    main()
