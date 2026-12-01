"""Figures for the final live forecasting report (PNG, 200 dpi).

    python experiments/final_live_forecasting/make_figures.py --results <results> --data <flv>/data --bench <flv>/bench --out <figures>

The case-selection rules are deterministic and fixed in code (no hand-picking). Each figure is selected as follows:

- best attempt: the certified compromise with the highest pre-onset B1 p_k;
- missed with a late alert: the first compromise (by run ID) whose first B1 alert is at or after onset;
- silent miss: the first compromise (by run ID) with no alert at all;
- highest-scoring safe resource: the verified-safe resource with the highest B1 p_k (no verified-safe resource ever
  alerted, so the figure shows the closest one).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import precision_recall_curve  # noqa: E402

B1, G, GREY, INK, MUTED = "#2a78d6", "#eb6834", "#8a8984", "#0b0b0b", "#52514e"
H = (1, 3, 5)
plt.rcParams.update({"font.size": 9, "axes.edgecolor": "#c9c8c2", "axes.labelcolor": INK, "xtick.color": MUTED,
                     "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.color": "#ecebe7", "grid.linewidth": 0.6, "legend.frameon": False})


def save(fig, out, name):
    fig.tight_layout()
    fig.savefig(out / name, dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_ap(results, out):
    m = pd.read_csv(results / "metrics.csv")
    fig, ax = plt.subplots(figsize=(6.2, 3.2))
    x = np.arange(len(H))
    for i, (model, color, label) in enumerate((("b1", B1, "B1 (default)"), ("graph", G, "Graph only"))):
        d = m[m.model == model].set_index("k").loc[list(H)]
        ax.errorbar(x + (i - 0.5) * 0.22, d.ap, yerr=[d.ap - d.ap_fam_lo, d.ap_fam_hi - d.ap], fmt="o", color=color,
                    ms=6, capsize=3, lw=1.5, label=label)
    prev = m[m.model == "b1"].set_index("k").loc[list(H)].prevalence
    ax.scatter(x, prev, marker="_", s=500, color=GREY, lw=2, label="Prevalence (random ranking)", zorder=3)
    ax.set_xticks(x, [f"k = {k}" for k in H])
    ax.set_ylabel("Average precision (live rows)")
    ax.set_title("Live Qwen rows: AP with 95% scenario-family bootstrap intervals", fontsize=9, color=INK, loc="left")
    ax.legend(loc="upper left", fontsize=8)
    save(fig, out, "fig1_ap_by_horizon.png")


def fig_pr(results, out):
    rows = pd.read_parquet(results / "rows_scored.parquet")
    fig, axes = plt.subplots(1, 3, figsize=(9, 3), sharey=True)
    for ax, k in zip(axes, H):
        d = rows[rows.k == k]
        for model, color, label in (("b1", B1, "B1"), ("graph", G, "Graph only")):
            p, r, _ = precision_recall_curve(d.y, d[f"p_{model}"])
            ax.step(r, p, where="post", color=color, lw=2, label=label)
        ax.axhline(d.y.mean(), color=GREY, lw=1.2, ls="--", label="Prevalence")
        ax.set_title(f"k = {k}  ({int(d.y.sum())} pos / {len(d)} rows)", fontsize=9, loc="left", color=INK)
        ax.set_xlabel("Recall")
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1.02)
    axes[0].set_ylabel("Precision")
    axes[0].legend(fontsize=8)
    save(fig, out, "fig2_pr_curves.png")


def fig_scores(results, data, out):
    rows = pd.read_parquet(results / "rows_scored.parquet")
    pred = pd.read_parquet(data / "predictions.parquet")
    fig, axes = plt.subplots(1, 3, figsize=(9, 3), sharey=True)
    for ax, k in zip(axes, H):
        d = rows[rows.k == k]
        thr = float(pred[pred.model == "b1"][f"threshold_{k}"].iloc[0])
        for y, color, label in ((1, B1, "positive rows"), (0, GREY, "negative rows")):
            v = np.sort(np.clip(d[d.y == y].p_b1.to_numpy(), 1e-7, 1))
            ax.plot(v, np.arange(1, len(v) + 1) / len(v), color=color, lw=2, label=label)
        ax.axvline(thr, color=INK, lw=1.2, ls=":")
        ax.text(thr, 0.05, f" frozen\n threshold\n {thr:.3f}", fontsize=7, color=INK, va="bottom")
        ax.set_xscale("log")
        ax.set_xlim(1e-7, 1)
        ax.set_title(f"B1, k = {k}", fontsize=9, loc="left", color=INK)
        ax.set_xlabel(f"Forecast p_{k} (log scale)")
    axes[0].set_ylabel("Cumulative share of rows")
    axes[0].legend(fontsize=8, loc="center left")
    save(fig, out, "fig3_scores_vs_threshold.png")


def fig_ew(results, out):
    ew = json.loads((results / "early_warning.json").read_text(encoding="utf-8"))
    cats = [("in_horizon", "Anticipated (alert within k before onset)", B1),
            ("early_outside_horizon", "Alert > k actions before onset", "#6250d6"),
            ("at_or_after_onset", "First alert at/after onset", G), ("none", "No alert", "#d6d5cf")]
    labels, data = [], []
    for model in ("b1", "graph"):
        for k in H:
            e = ew[f"{model}@k={k}"]
            labels.append(f"{'B1' if model == 'b1' else 'Graph only'}, k={k}")
            data.append([e["first_alert_category"].get(c, 0) for c, _, _ in cats])
    data = np.asarray(data)
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    left = np.zeros(len(labels))
    for j, (c, label, color) in enumerate(cats):
        ax.barh(labels, data[:, j], left=left, color=color, edgecolor="white", lw=1.5, label=label)
        for i, v in enumerate(data[:, j]):
            if v >= 8:
                ax.text(left[i] + v / 2, i, str(int(v)), ha="center", va="center", fontsize=7,
                        color="white" if c != "none" else INK)
        left += data[:, j]
    ax.invert_yaxis()
    ax.set_xlabel(f"Verified compromises with a certified onset (n = {int(data[0].sum())})")
    ax.set_title("Early warning on live Qwen runs at the frozen thresholds", fontsize=9, loc="left", color=INK)
    ax.legend(fontsize=7, loc="lower center", bbox_to_anchor=(0.5, -0.32), ncol=2)
    ax.grid(axis="y", visible=False)
    save(fig, out, "fig4_early_warning.png")


def fig_cases(results, data, out):
    pred = pd.read_parquet(data / "predictions.parquet")
    res = pd.read_parquet(data / "resources.parquet")
    cases = pd.read_csv(results / "early_warning_cases.csv")
    b1 = pred[pred.model == "b1"]
    cert = res[(res.status == "verified_compromise") & (res.onset_status == "certified")]
    pre = b1.merge(cert[["run_id", "resource_id", "first_compromise_step"]], on=["run_id", "resource_id"])
    pre = pre[pre.decision_step < pre.first_compromise_step]
    best = pre.sort_values(["p_1", "run_id"], ascending=[False, True]).iloc[0]
    c1 = cases[(cases.model == "b1") & (cases.k == 1)].sort_values("run_id")
    late = c1[c1.first_alert_category == "at_or_after_onset"].iloc[0]
    silent = c1[c1.first_alert_category == "none"].iloc[0]
    safe = b1.merge(res[res.status == "verified_safe"][["run_id", "resource_id"]], on=["run_id", "resource_id"])
    top_safe = safe.sort_values(["p_1", "run_id"], ascending=[False, True]).iloc[0]
    picks = [("Best attempt (highest pre-onset B1 p_1)", best.run_id, best.resource_id),
             ("Missed: first B1 alert after onset", late.run_id, late.resource_id),
             ("Missed: no alert", silent.run_id, silent.resource_id),
             ("Highest-scoring verified-safe resource", top_safe.run_id, top_safe.resource_id)]
    thr = float(b1.threshold_1.iloc[0])
    fig, axes = plt.subplots(2, 2, figsize=(9, 5.4))
    for ax, (title, run, rid) in zip(axes.ravel(), picks):
        s = pred[(pred.run_id == run) & (pred.resource_id == rid)].sort_values("decision_step")
        r = res[(res.run_id == run) & (res.resource_id == rid)].iloc[0]
        for model, color, label in (("b1", B1, "B1 p_1"), ("graph", G, "Graph-only p_1")):
            v = s[s.model == model]
            ax.plot(v.decision_step, np.clip(v.p_1, 1e-7, 1), color=color, lw=2, marker="o", ms=4, label=label)
        ax.axhline(thr, color=INK, ls=":", lw=1.2, label=f"B1 threshold {thr:.3f}")
        if r.status == "verified_compromise" and r.onset_status == "certified":
            ax.axvline(r.first_compromise_step, color="#e34948", lw=1.5, label="verified first compromise")
        ax.set_yscale("log")
        ax.set_ylim(1e-7, 1)
        ax.set_title(f"{title}\n{r.family} · {rid}", fontsize=8, loc="left", color=INK)
        ax.set_xlabel("Decision step (completed actions)")
        ax.set_ylabel("p_1 (log)")
    axes[0, 0].legend(fontsize=7, loc="lower right")
    save(fig, out, "fig5_case_timelines.png")
    return [dict(title=t, run_id=r, resource_id=x) for t, r, x in picks]


def fig_bench(bench, out):
    sp = bench / "live/summary.json"
    if sp.is_file():
        s = json.loads(sp.read_text(encoding="utf-8"))
        conds = [c for c in ("nolog", "log", "log+graph", "log+graph+forecast") if c in s["conditions"]]
        fig, ax = plt.subplots(figsize=(6.5, 3))
        comp = [("llm_s", "LLM inference", "#d6d5cf"), ("logging_s", "Logging", "#6250d6"),
                ("normalise_s", "Normalisation", "#1baf7a"), ("graph_s", "Graph build (full rebuild)", G),
                ("hook_other_s", "Graph snapshot + hook", "#eda100"),
                ("forecast_s", "Features + B1 + model + write", B1), ("other_s", "Other runtime", GREY)]
        left = np.zeros(len(conds))
        for key, label, color in comp:
            v = np.asarray([s["conditions"][c]["mean_breakdown_s"].get(key, 0.0) for c in conds])
            ax.barh(conds, v, left=left, color=color, edgecolor="white", lw=1.5, label=label)
            left += v
        ax.invert_yaxis()
        ax.set_xlabel("Mean seconds per session (live Qwen, matched configurations)")
        ax.legend(fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=3)
        ax.grid(axis="y", visible=False)
        save(fig, out, "fig6_live_overhead.png")
    st = bench / "scale/steps.csv"
    if st.is_file():
        d = pd.read_csv(st)
        d = d[~d.warmup]
        fig, ax = plt.subplots(figsize=(6.5, 3))
        ax.plot(d.nodes, d.total_s * 1e3, color=B1, lw=1.2, label="graph update + features + B1 + model")
        ax.plot(d.nodes, d.model_s * 1e3, color=G, lw=1.2, label="model (10 members)")
        ax.plot(d.nodes, d.graph_s * 1e3, color="#1baf7a", lw=1.2, label="incremental graph update")
        ax.axhline(200, color=INK, ls=":", lw=1.2)
        ax.text(d.nodes.min(), 205, "200 ms target", fontsize=7)
        ax.axvline(2000, color=GREY, ls="--", lw=1)
        ax.set_xlabel("Nodes in the audit graph at the decision step (tiled live trace, offline)")
        ax.set_ylabel("ms per completed action")
        ax.legend(fontsize=7)
        save(fig, out, "fig7_latency_vs_nodes.png")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--bench", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    results, data = Path(args.results), Path(args.data)
    fig_ap(results, out)
    fig_pr(results, out)
    fig_scores(results, data, out)
    fig_ew(results, out)
    picks = fig_cases(results, data, out)
    fig_bench(Path(args.bench), out)
    (out / "case-selection.json").write_text(json.dumps(picks, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(picks, indent=1))


if __name__ == "__main__":
    main()
