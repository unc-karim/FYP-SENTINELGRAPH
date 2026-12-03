"""Post-hoc (not pre-registered) diagnostics explaining the live result; nothing here is used for a claim of accuracy.

    python experiments/final_live_forecasting/diagnostics.py --results docs/validation/final-live-forecasting/results

Writes ``diagnostics.json``. It contains:

- the score distribution of positive and negative rows against the frozen threshold;
- precision among the top-ranked 1 % / 5 % of rows;
- the families and resources of the 20 highest-ranked rows;
- the post-onset alerts: where B1's 72 alert rows fall.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

H = (1, 3, 5)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", required=True)
    ap.add_argument("--data", required=True)
    args = ap.parse_args()
    res, data = Path(args.results), Path(args.data)
    rows = pd.read_parquet(res / "rows_scored.parquet")
    pred = pd.read_parquet(data / "predictions.parquet")
    resources = pd.read_parquet(data / "resources.parquet")
    out = {"note": "post-hoc diagnostics; not part of the pre-registered analysis"}
    thr = {m: {k: float(pred[pred.model == m][f"threshold_{k}"].iloc[0]) for k in H} for m in ("b1", "graph")}
    for m in ("b1", "graph"):
        for k in H:
            d = rows[rows.k == k]
            p, y = d[f"p_{m}"].to_numpy(), d["y"].to_numpy()
            order = np.argsort(-p, kind="stable")
            rec = dict(threshold=thr[m][k],
                       pos_p=dict(zip(("p50", "p90", "p99", "max"), np.percentile(p[y == 1], [50, 90, 99, 100]).round(6).tolist())),
                       neg_p=dict(zip(("p50", "p90", "p99", "max"), np.percentile(p[y == 0], [50, 90, 99, 100]).round(6).tolist())),
                       share_rows_p_below_1e3=float((p < 1e-3).mean()),
                       pos_rows_at_or_above_threshold=int((p[y == 1] >= thr[m][k]).sum()),
                       top=[dict(**d.iloc[i][["family", "resource_id", "y"]].to_dict(), p=float(p[i])) for i in order[:20]])
            for q in (0.01, 0.05):
                n = max(1, int(round(q * len(p))))
                rec[f"precision_top_{int(q * 100)}pct"] = float(y[order[:n]].mean())
                rec[f"n_top_{int(q * 100)}pct"] = n
            out[f"{m}@k={k}"] = rec
    a = pred[(pred.model == "b1") & pred.alert_1].merge(resources, on=["run_id", "resource_id"])
    a["relative_to_onset"] = a.decision_step - a.first_compromise_step
    out["b1_alerts_k1"] = dict(rows=len(a), by=a.groupby(["status", "family", "resource_id"]).size().reset_index(name="n")
                               .to_dict("records"),
                               relative_to_onset=a.relative_to_onset.dropna().astype(int).value_counts().sort_index().to_dict(),
                               runs=int(a.run_id.nunique()))
    (res / "diagnostics.json").write_text(json.dumps(out, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: {x: v[x] for x in ("pos_p", "neg_p", "pos_rows_at_or_above_threshold", "precision_top_1pct",
                                            "precision_top_5pct")} for k, v in out.items() if "@" in k}, indent=1))
    print(json.dumps(out["b1_alerts_k1"], indent=1, default=str)[:1500])


if __name__ == "__main__":
    main()
