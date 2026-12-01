"""Score the frozen B1 and graph-only bundles on every verified live session (offline, from events.jsonl only).

    python experiments/final_live_forecasting/score.py --out <flv> [--device cuda|cpu]

Each session goes through ``context_features.pipeline.run_inputs`` once (``b1`` context). The resulting static rows,
graph tensors and B1 columns feed ``Forecaster.score`` of both bundles: the graph-only bundle gets the same rows
without the B1 columns. The output is one row per (run, decision step, resource, model), at every decision step,
including steps after onset. It holds the mean calibrated p_k, the frozen-threshold alert and the member spread. The
member predictions are written to ``members.parquet``. Labels are never read here.

Checks per session, recorded in ``scoring-checks.json``:
- the input frame carries no label value (every ``y_k`` NaN);
- the prediction keys equal the verifier's label keys for that run;
- the bundle hashes equal their cards and the pre-registered hashes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from cohorts import GROUPS  # noqa: E402

H = (1, 3, 5)
KEYS = ["run_id", "decision_step", "resource_id"]
PLAN = json.loads((ROOT / "docs/validation/final-live-forecasting/analysis_plan.json").read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--device")
    args = ap.parse_args()
    import numpy as np
    import pandas as pd
    from context_features import pipeline as p
    out = Path(args.out)
    rows = pd.read_parquet(out / "data/rows.parquet")
    sessions = {r["run_id"]: r for r in json.loads((out / "data/sessions.json").read_text(encoding="utf-8"))}
    config = p.load_config()
    bundles, forecasters = {}, {}
    for name, ctx in (("b1", "b1"), ("graph", "none")):
        path = p.bundle_path(ctx, config)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != PLAN["models"][name]["sha256"]:
            raise SystemExit(f"{path}: SHA-256 {digest} is not the pre-registered bundle")
        bundles[name] = p.load_bundle(path)
        forecasters[name] = p.Forecaster(bundles[name], args.device)
    registries = {(c, g): p.registry_from(pol) for c, g, _, _, _, pol, _ in GROUPS}
    preds, members, checks, timing = [], [], [], []
    runs = rows[["cohort", "group", "run_id"]].drop_duplicates().itertuples(index=False)
    for i, (cohort, group, run_id) in enumerate(runs, 1):
        run_dir = Path(sessions[run_id]["run_dir"])
        t0 = time.perf_counter()
        frame, cache, b, store, timings, steps = p.run_inputs(run_dir, registries[(cohort, group)], "b1")
        t_inputs = time.perf_counter() - t0
        if frame.run_id.nunique() != 1 or frame.run_id.iloc[0] != run_id:
            raise SystemExit(f"{run_dir}: run id mismatch")
        label_values = int(frame[[f"y_{k}" for k in H]].notna().sum().sum())
        lab_keys = set(map(tuple, rows.loc[rows.run_id == run_id, ["decision_step", "resource_id"]].to_numpy()))
        rec = dict(run_id=run_id, steps=steps, rows=len(frame), input_label_values=label_values,
                   b1_active_rows=int((b != 0).any(axis=1).sum()))
        for name, fc in forecasters.items():
            t1 = time.perf_counter()
            f, m = fc.score(frame, cache, b if name == "b1" else None, None)
            dt = time.perf_counter() - t1
            keys = set(zip(f.decision_step, f.resource_id))
            rec[f"keys_match_labels_{name}"] = keys == lab_keys
            preds.append(f.assign(model=name))
            members.append(m.assign(model=name))
            timing.append(dict(run_id=run_id, model=name, steps=steps, rows=len(frame), score_s=dt,
                               inputs_s=t_inputs, **{f"{k}_s": v for k, v in timings.items()}))
        checks.append(rec)
        if i % 50 == 0:
            print(i, "runs scored", flush=True)
    pr = pd.concat(preds, ignore_index=True)
    pr.to_parquet(out / "data/predictions.parquet", index=False)
    pd.concat(members, ignore_index=True).to_parquet(out / "data/members.parquet", index=False)
    pd.DataFrame(timing).to_parquet(out / "data/scoring-timing.parquet", index=False)
    summary = dict(runs=len(checks), rows=int(len(pr) / 2), device=forecasters["b1"].device,
                   input_label_values=sum(c["input_label_values"] for c in checks),
                   keys_mismatch={n: [c["run_id"] for c in checks if not c[f"keys_match_labels_{n}"]] for n in bundles},
                   b1_active_rows=sum(c["b1_active_rows"] for c in checks),
                   alerts={n: {k: int(pr[(pr.model == n)][f"alert_{k}"].sum()) for k in H} for n in bundles},
                   bundles={n: dict(sha256=PLAN["models"][n]["sha256"], thresholds=b_["thresholds"],
                                    seeds=b_["seeds"], static_columns=len(b_["static_columns"]))
                            for n, b_ in bundles.items()})
    (out / "data/scoring-checks.json").write_text(json.dumps(dict(summary=summary, runs=checks), indent=1,
                                                             default=str) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=1, default=str))
    if summary["input_label_values"] or any(summary["keys_mismatch"].values()):
        raise SystemExit("scoring checks failed")


if __name__ == "__main__":
    main()
