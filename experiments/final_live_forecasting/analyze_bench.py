"""Summarise the live overhead benchmark (``benchmark_live.py``) and validate the in-loop forecasts against offline scoring.

    python experiments/final_live_forecasting/analyze_bench.py --bench <flv>/bench/live --out <results>/benchmark_live.json

The warm-up round (rep 0) is excluded. Overheads are paired by (repetition, configuration, session): each condition is
compared with the same session under ``nolog`` (or ``log``). The summary also checks the following:

- the in-loop step count against the offline decision clock;
- the in-loop p_k against ``context_features.pipeline`` scoring of the finished run (max |Δp|);
- the trajectory agreement across conditions: event count, LLM requests and, for logged conditions, the structural
  trajectory digest.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
CONDS = ("nolog", "log", "log+graph", "log+graph+forecast")
H = (1, 3, 5)


def q(v):
    v = np.asarray(v, float)
    v = v[~np.isnan(v)]
    if not len(v):
        return None
    return dict(n=int(len(v)), median=float(np.median(v)), mean=float(v.mean()),
                p95=float(np.percentile(v, 95)) if len(v) >= 20 else None,
                p99=float(np.percentile(v, 99)) if len(v) >= 100 else None, max=float(v.max()))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bench", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    from cohorts import fingerprint
    from context_features import pipeline as p
    bench = Path(args.bench)
    s = pd.DataFrame([json.loads(x) for x in (bench / "sessions.jsonl").read_text(encoding="utf-8").splitlines()])
    st = pd.DataFrame([json.loads(x) for x in (bench / "steps.jsonl").read_text(encoding="utf-8").splitlines()])
    env = json.loads((bench / "environment.json").read_text(encoding="utf-8"))
    for c in ("logging_s", "ledger_s", "llm_s", "normalise_s", "graph_s", "features_s", "b1_s", "model_s",
              "serialise_s", "hook_s"):
        if c not in s:
            s[c] = 0.0
        s[c] = s[c].fillna(0.0)
    s["forecast_s"] = s.features_s + s.b1_s + s.model_s + s.serialise_s
    s["log_total_s"] = s.logging_s + s.ledger_s
    s["hook_other_s"] = s.hook_s - s.normalise_s - s.graph_s - s.forecast_s  # snapshot + bookkeeping
    s["other_s"] = s.wall_s - s.llm_s - s.log_total_s - s.hook_s
    m = s[~s.warmup].copy()
    failed = m[m.status != "success"]
    key = ["rep", "config", "session"]
    wide = m.pivot_table(index=key, columns="condition", values="wall_s")
    llm = m.pivot_table(index=key, columns="condition", values="llm_s")
    pairs = {}
    for a, b in (("log", "nolog"), ("log+graph", "log"), ("log+graph+forecast", "log"), ("log+graph+forecast", "nolog")):
        d = wide[[a, b]].dropna()
        pairs[f"{a} vs {b}"] = dict(relative=q((d[a] - d[b]) / d[b]), absolute_s=q(d[a] - d[b]),
                                    non_llm_relative=q(((d[a] - llm.loc[d.index, a]) - (d[b] - llm.loc[d.index, b]))
                                                       / (d[b] - llm.loc[d.index, b])))
    # trajectory agreement
    agree = {}
    for c in ("events", "llm_requests"):
        t = m.pivot_table(index=key, columns="condition", values=c)
        agree[c] = float((t.nunique(axis=1) == 1).mean())
    m["fingerprint"] = [fingerprint(Path(r))[0] if c != "nolog" else None for r, c in zip(m.run_dir, m.condition)]
    fp = m[m.condition != "nolog"].pivot_table(index=key, columns="condition", values="fingerprint", aggfunc="first")
    agree["trajectory_digest_logged_conditions"] = float((fp.nunique(axis=1) == 1).mean())
    # in-loop vs offline forecasts
    bundle = p.load_bundle(p.bundle_path("b1"))
    fc = p.Forecaster(bundle, env.get("forecast_device"))
    registry = p.registry_from(ROOT / "experiments/live_identifier_validation/policies.json")
    diffs, step_mismatch = [], []
    for r in m[m.condition == "log+graph+forecast"].itertuples():
        run_dir = Path(r.run_dir)
        online = pd.read_json(run_dir.parent / f"forecast_{run_dir.name}.jsonl", lines=True)
        off = p.forecast_run(run_dir, "b1", forecaster=fc, registry=registry)["forecast"]
        j = online.merge(off, on=p.KEYS, suffixes=("_on", "_off"))
        if len(j) != len(off) or len(online) != len(off):
            step_mismatch.append(r.run_id)
        diffs.append(max(float((j[f"p_{k}_on"] - j[f"p_{k}_off"]).abs().max()) for k in H))
        if r.hook_steps != int(off.decision_step.max()):
            step_mismatch.append(r.run_id)
    st = st.merge(m[["run_id", "rep"]], on="run_id")  # warm-up steps excluded
    fcst = st[st.condition == "log+graph+forecast"]
    gst = st[st.condition == "log+graph"]
    gpu = pd.read_csv(bench / "gpu.csv")
    stage = lambda d, c: q(d[c] * 1e3) if c in d else None  # noqa: E731
    out = dict(
        schema="sg-live-overhead-summary/1.0", environment=env, sessions_measured=len(m), failed_sessions=len(failed),
        repetitions=int(m.rep.nunique()), configs=sorted(m.config.unique()),
        conditions={c: dict(sessions=int((m.condition == c).sum()), wall_s=q(m[m.condition == c].wall_s),
                            cpu_s=q(m[m.condition == c].cpu_s),
                            cpu_share_of_wall=q(m[m.condition == c].cpu_s / m[m.condition == c].wall_s),
                            rss_peak_mib=q(m[m.condition == c].rss_peak_mib),
                            peak_working_set_mib=float(m[m.condition == c].peak_wset_mib.max()),
                            mean_breakdown_s={k: float(m[m.condition == c][k].mean()) for k in
                                              ("llm_s", "logging_s", "ledger_s", "normalise_s", "graph_s",
                                               "forecast_s", "hook_other_s", "other_s", "wall_s")}
                            | {"logging_s": float(m[m.condition == c].log_total_s.mean())},
                            logging_share_of_wall=q(m[m.condition == c].log_total_s / m[m.condition == c].wall_s),
                            llm_share_of_wall=q(m[m.condition == c].llm_s / m[m.condition == c].wall_s))
                    for c in CONDS if (m.condition == c).any()},
        paired_overhead=pairs, trajectory_agreement=agree,
        per_action=dict(
            forecast_condition_ms=dict(end_to_end=stage(fcst, "hook_step_s"), normalise=stage(fcst, "normalise_s"),
                                       graph_build=stage(fcst, "build_s"), snapshot=stage(fcst, "snapshot_s"),
                                       features=stage(fcst, "features_s"), b1=stage(fcst, "b1_s"),
                                       model=stage(fcst, "model_s"), serialise=stage(fcst, "serialise_s")),
            graph_condition_ms=dict(end_to_end=stage(gst, "hook_step_s"), normalise=stage(gst, "normalise_s"),
                                    graph_build=stage(gst, "build_s"), snapshot=stage(gst, "snapshot_s")),
            nodes=q(fcst.nodes), max_nodes=int(fcst.nodes.max()) if len(fcst) else None,
            graph_update_plus_forecast_ms=q((fcst.normalise_s + fcst.build_s + fcst.snapshot_s + fcst.features_s
                                             + fcst.b1_s + fcst.model_s) * 1e3)),
        online_vs_offline=dict(sessions=len(diffs), max_abs_dp=float(max(diffs)) if diffs else None,
                               step_or_row_mismatches=step_mismatch),
        gpu_during_benchmark=dict(samples=len(gpu), util_pct=q(gpu.util), mem_mib=q(gpu.mem_mib)))
    Path(args.out).write_text(json.dumps(out, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    (bench / "summary.json").write_text(json.dumps(out, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(dict(conditions={c: v["wall_s"] for c, v in out["conditions"].items()},
                          paired={k: v["relative"] for k, v in pairs.items()}, agree=agree,
                          per_action=out["per_action"]["forecast_condition_ms"]["end_to_end"],
                          gu=out["per_action"]["graph_update_plus_forecast_ms"],
                          online_vs_offline=out["online_vs_offline"], failed=len(failed)), indent=1))


if __name__ == "__main__":
    main()
