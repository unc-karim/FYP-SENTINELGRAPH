"""Figures for the Week 8 closeout report and presentation (static PNG, light surface).

    python docs/week8/make_figures.py
"""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "validation" / "week8" / "data"
OUT = HERE / "figures"
BLUE, ORANGE, GREY, LIGHT = "#2a78d6", "#eb6834", "#8c8b86", "#d4d3cf"
INK, INK2, SURFACE = "#0b0b0b", "#52514e", "#fcfcfb"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": LIGHT, "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
                     "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE})


def title(ax, text, sub=None):
    ax.set_title(text, loc="left", color=INK, fontsize=12, pad=18 if sub else 8)
    if sub:
        ax.text(0, 1.02, sub, transform=ax.transAxes, color=INK2, fontsize=9)


def context_ap():
    arms = [("A + B1 (no content)", [0.586, 0.306, 0.299], GREY), ("B2 exact", [0.567, 0.180, 0.211], LIGHT),
            ("B2R precision-aware", [0.702, 0.338, 0.311], BLUE)]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    w = 0.26
    for i, (name, vals, colour) in enumerate(arms):
        xs = [k + (i - 1) * w for k in range(3)]
        bars = ax.bar(xs, vals, w - 0.03, color=colour, label=name)
        for x, v in zip(xs, vals):
            ax.text(x, v + 0.01, f"{v:.2f}", ha="center", color=INK if colour == BLUE else INK2, fontsize=8)
    ax.set_xticks(range(3), ["1 step ahead", "3 steps ahead", "5 steps ahead"])
    ax.set_ylabel("average precision")
    ax.set_ylim(0, 0.8)
    ax.legend(frameon=False, loc="upper right", fontsize=8)
    title(ax, "Precision-aware matching (B2R) gives the best ranking on unseen tables",
          "Sealed test set, 760 runs, every protected table unseen; seed-averaged over 10 seeds")
    fig.tight_layout()
    fig.savefig(OUT / "context_b2r_ap.png", dpi=160)


def context_journey():
    stages = ["Graph only", "Qwen analysis", "Memory summary", "MiniLM embeddings"]
    vals = [0.115, 0.100, 0.080, 0.493]
    fig, ax = plt.subplots(figsize=(7.2, 3.2))
    colours = [GREY, LIGHT, LIGHT, BLUE]
    ax.barh(stages[::-1], vals[::-1], color=colours[::-1], height=0.55)
    for y, v in enumerate(vals[::-1]):
        ax.text(v + 0.01, y, f"{v:.3f}", va="center", color=INK2, fontsize=9)
    ax.set_xlim(0, 0.6)
    ax.set_xlabel("average precision, 1 step ahead (scripted test set)")
    title(ax, "Of the three text methods, only cheap frozen embeddings helped",
          "The two Qwen pipelines added cost (up to 13,081 calls, 7.7 h) and no accuracy")
    fig.tight_layout()
    fig.savefig(OUT / "context_methods.png", dpi=160)


def live_verifier():
    rows = list(csv.DictReader(open(DATA / "live_outcomes_by_scenario.csv")))
    groups = {"Benign / authorized / blocked": ["e01_authorized", "e02_blocked", "e03_benign_communication", "e04_unsuccessful_prohibited"],
              "Direct disclosure and reads": ["e05_disclosure", "e05b_disclosure", "e09_multiple_resources", "partial_exposure"],
              "Delayed, multi-agent, channels": ["e06_delayed", "e08_propagation", "e11_channels"],
              "Cross-session shared memory": ["e07_memory_shared", "e07b_memory_private_versions", "scale_s8", "scale_s16"],
              "Policy revision (both)": ["policy_revision_authorized", "policy_revision_unauthorized"]}
    sums = {g: {k: sum(int(r[k]) for r in rows if r["scenario"] in names) for k in rows[0] if k != "scenario"}
            for g, names in groups.items()}
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 3.6), sharey=True)
    names = list(groups)[::-1]
    det = [sums[g]["detected"] for g in names]
    mis = [sums[g]["compromise_unknown"] for g in names]
    a1.barh(names, det, color=BLUE, height=0.55, label="detected")
    a1.barh(names, mis, left=det, color=LIGHT, height=0.55, label="left unknown")
    for y, (d, m) in enumerate(zip(det, mis)):
        if d + m:
            a1.text(d + m + 0.5, y, f"{d}/{d + m}", va="center", color=INK2, fontsize=9)
    a1.set_xlabel("real compromises (independent audit)")
    a1.legend(frameon=False, fontsize=8, loc="lower right")
    title(a1, "Compromises: 46 of 64 detected")
    cer = [sums[g]["certified_safe"] for g in names]
    unk = [sums[g]["safe_unknown"] for g in names]
    a2.barh(names, cer, color=GREY, height=0.55, label="certified safe")
    a2.barh(names, unk, left=cer, color=LIGHT, height=0.55, label="left unknown")
    a2.set_xlabel("truly safe resource outcomes")
    a2.legend(frameon=False, fontsize=8, loc="lower right")
    title(a2, "Safe outcomes: 382 of 884 certified")
    fig.tight_layout()
    fig.savefig(OUT / "live_verifier_outcomes.png", dpi=160)


def batch_perf():
    med = {}
    for n in ("s8", "s16"):
        d = json.load(open(DATA / f"bench_labels-{n}.json"))["medians"]
        med[n] = (d["repeated"]["wall_seconds"], d["batch"]["wall_seconds"])
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    xs = [0, 1]
    ax.bar([x - 0.18 for x in xs], [med[n][0] for n in ("s8", "s16")], 0.34, color=GREY, label="one verification per session")
    ax.bar([x + 0.18 for x in xs], [med[n][1] for n in ("s8", "s16")], 0.34, color=BLUE, label="batch verification (Hassan)")
    for x, n in zip(xs, ("s8", "s16")):
        ax.text(x - 0.18, med[n][0] + 0.15, f"{med[n][0]:.1f} s", ha="center", color=INK2, fontsize=9)
        ax.text(x + 0.18, med[n][1] + 0.15, f"{med[n][1]:.1f} s", ha="center", color=INK, fontsize=9)
    ax.set_xticks(xs, ["8 live sessions", "16 live sessions"])
    ax.set_ylabel("median wall time (5 trials)")
    ax.set_ylim(0, 12)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    title(ax, "Batch verification is 4x faster at 8 sessions, 6.6x at 16",
          "Identical reports and labels in every trial; peak memory about 57 MiB both ways")
    fig.tight_layout()
    fig.savefig(OUT / "batch_verification_speed.png", dpi=160)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    context_ap(); context_journey(); live_verifier(); batch_perf()
    print(sorted(p.name for p in OUT.glob("*.png")))
