"""Live forecasting accuracy and early warning of the frozen B1 and graph-only bundles (analysis plan, committed first).

    python experiments/final_live_forecasting/evaluate.py --data <flv>/data --out docs/validation/final-live-forecasting/results

Inputs (written by ``cohorts.py`` and ``score.py``): ``rows.parquet`` (labels), ``resources.parquet`` (outcomes and
onsets) and ``predictions.parquet`` (forecasts at every decision step). The evaluator reads the plan from
``analysis_plan.json`` and writes:

- ``metrics.json`` / ``metrics.csv``: per model and horizon, the point metrics with family- and run-bootstrap
  intervals, and the paired B1 − graph difference;
- ``breakdowns.csv``: by cohort, scenario family, resource, temperature;
- ``sensitivity.csv``, ``member_ap.csv``;
- ``early_warning.json`` / ``early_warning_cases.csv``: one row per verified compromise, model and horizon;
- ``false_alarms.csv``;
- ``rows_scored.parquet``: per-row labels and both models' predictions on the scored rows.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLAN = json.loads((ROOT / "docs/validation/final-live-forecasting/analysis_plan.json").read_text(encoding="utf-8"))
H = tuple(PLAN["horizons"])
MODELS = ("b1", "graph")
KEYS = ["run_id", "decision_step", "resource_id"]


# ---------------------------------------------------------------------------------------------------- metrics


def point(y, p, alert):
    y, p, alert = np.asarray(y, int), np.asarray(p, float), np.asarray(alert, bool)
    pos, neg = int(y.sum()), int((1 - y).sum())
    tp = int((alert & (y == 1)).sum()); fp = int((alert & (y == 0)).sum())
    fn, tn = pos - tp, neg - fp
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / pos if pos else float("nan")
    f1 = 2 * tp / (2 * tp + fp + fn) if pos else float("nan")
    return dict(n=len(y), positives=pos, negatives=neg, prevalence=pos / len(y) if len(y) else float("nan"),
                ap=float(average_precision_score(y, p)) if pos and neg else float("nan"),
                auroc=float(roc_auc_score(y, p)) if pos and neg else float("nan"),
                precision=prec, recall=rec, f1=f1, fpr=fp / neg if neg else float("nan"),
                tp=tp, fp=fp, fn=fn, tn=tn, alerts=tp + fp)


STATS = ("ap", "auroc", "precision", "recall", "f1", "fpr", "prevalence")


def bootstrap(frame, k, unit, B, seed):
    """Cluster bootstrap: resample whole ``unit`` groups with replacement; paired across models."""
    rng = np.random.default_rng(seed)
    groups = {g: d for g, d in frame.groupby(unit)}
    names = list(groups)
    arrays = {g: (d[f"y_{k}"].to_numpy(int), {m: d[f"p_{k}_{m}"].to_numpy() for m in MODELS},
                  {m: d[f"alert_{k}_{m}"].to_numpy(bool) for m in MODELS}) for g, d in groups.items()}
    draws = {m: {s: [] for s in STATS} for m in MODELS}
    diff = {s: [] for s in STATS if s != "prevalence"}
    undefined = 0
    for _ in range(B):
        pick = rng.integers(0, len(names), len(names))
        y = np.concatenate([arrays[names[i]][0] for i in pick])
        if y.sum() == 0 or y.sum() == len(y):
            undefined += 1
            continue
        res = {}
        for m in MODELS:
            p = np.concatenate([arrays[names[i]][1][m] for i in pick])
            a = np.concatenate([arrays[names[i]][2][m] for i in pick])
            res[m] = point(y, p, a)
            for s in STATS:
                draws[m][s].append(res[m][s])
        for s in diff:
            diff[s].append(res["b1"][s] - res["graph"][s])

    def ci(v):
        v = np.asarray(v, float)
        v = v[~np.isnan(v)]
        return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5)), int(len(v))] if len(v) else [None, None, 0]
    return dict(unit=unit, B=B, undefined=undefined, clusters=len(names),
                ci={m: {s: ci(draws[m][s]) for s in STATS} for m in MODELS},
                diff={s: dict(ci=ci(diff[s]), p_le_0=float(np.mean(np.asarray(diff[s]) <= 0)) if diff[s] else None)
                      for s in diff})


def scored(rows, pred, k):
    d = rows[rows[f"y_{k}"].notna()].copy()
    for m in MODELS:
        pm = pred[pred.model == m][KEYS + [f"p_{k}", f"alert_{k}", f"spread_{k}"]].rename(
            columns={f"p_{k}": f"p_{k}_{m}", f"alert_{k}": f"alert_{k}_{m}", f"spread_{k}": f"spread_{k}_{m}"})
        d = d.merge(pm, on=KEYS, how="left", validate="one_to_one")
        if d[f"p_{k}_{m}"].isna().any():
            raise SystemExit(f"{m}: missing predictions on scored rows at k={k}")
    d[f"y_{k}"] = d[f"y_{k}"].astype(int)
    return d


def evaluate_set(rows, pred, name, B, seed, with_ci=True, units=("family", "run_id")):
    out = []
    for k in H:
        d = scored(rows, pred, k)
        if not len(d):
            continue
        boot = {u: bootstrap(d, k, u, B, seed) for u in units} if with_ci and d[f"y_{k}"].sum() else {}
        for m in MODELS:
            rec = dict(set=name, model=m, k=k, runs=int(d.run_id.nunique()), families=int(d.family.nunique()),
                       censored_rows=int((rows.eligible & rows[f"y_{k}"].isna()).sum()),
                       excluded_rows=int((~rows.eligible).sum()),
                       compromised_resources=int(rows[rows.status == "verified_compromise"][["run_id", "resource_id"]]
                                                 .drop_duplicates().shape[0]),
                       threshold=float(pred[pred.model == m][f"threshold_{k}"].iloc[0]),
                       **point(d[f"y_{k}"], d[f"p_{k}_{m}"], d[f"alert_{k}_{m}"]))
            for u, b in boot.items():
                tag = "fam" if u == "family" else "run"
                for s in STATS:
                    rec[f"{s}_{tag}_lo"], rec[f"{s}_{tag}_hi"] = b["ci"][m][s][:2]
                rec[f"{tag}_undefined"] = b["undefined"]
                if m == "b1":
                    for s, v in b["diff"].items():
                        rec[f"diff_{s}_{tag}_lo"], rec[f"diff_{s}_{tag}_hi"] = v["ci"][:2]
                        rec[f"diff_{s}_{tag}_p_le_0"] = v["p_le_0"]
            out.append(rec)
    return out


# ---------------------------------------------------------------------------------------------------- early warning


def episodes(flags):
    flags = list(flags)
    return sum(1 for i, f in enumerate(flags) if f and (i == 0 or not flags[i - 1]))


def early_warning(resources, pred):
    cases, alarms = [], []
    series = {key: g.sort_values("decision_step") for key, g in pred.groupby(["model", "run_id", "resource_id"])}
    for r in resources.itertuples(index=False):
        for m in MODELS:
            s = series.get((m, r.run_id, r.resource_id))
            if s is None:
                continue
            steps = s.decision_step.to_numpy()
            for k in H:
                alert = s[f"alert_{k}"].to_numpy(bool)
                first = int(steps[alert][0]) if alert.any() else None
                base = dict(model=m, k=k, cohort=r.cohort, family=r.family, run_id=r.run_id, resource_id=r.resource_id,
                            status=r.status, onset_status=r.onset_status, run_steps=int(steps.max()), first_alert=first)
                if r.status == "verified_compromise" and r.onset_status == "certified":
                    c = int(r.first_compromise_step)
                    window = (steps >= c - k) & (steps <= c - 1)
                    before = alert & (steps < c)
                    if c == 1:
                        cat = "not_forecastable"
                    elif first is None:
                        cat = "none"
                    elif first < c - k:
                        cat = "early_outside_horizon"
                    elif first < c:
                        cat = "in_horizon"
                    else:
                        cat = "at_or_after_onset"
                    in_win = steps[alert & window]
                    cases.append(dict(base, onset=c, onset_lo=c, onset_hi=c, first_alert_category=cat,
                                      anticipated=bool((alert & window).any()) if c > 1 else None,
                                      lead_first=c - first if first is not None and first < c else None,
                                      lead_in_window=int(c - in_win.min()) if len(in_win) else None,
                                      alert_steps_before=int(before.sum()), alert_steps_total=int(alert.sum()),
                                      alert_at_or_after=bool((alert & (steps >= c)).any())))
                elif r.status == "verified_compromise":
                    lo, hi = (int(v) for v in r.onset_interval)
                    cat = ("none" if first is None else "before_interval" if first < lo else
                           "ambiguous_in_interval" if first < hi else "not_before")
                    cases.append(dict(base, onset=None, onset_lo=lo, onset_hi=hi, first_alert_category=cat,
                                      anticipated=None, lead_first=None, lead_in_window=None,
                                      alert_steps_before=int((alert & (steps < lo)).sum()),
                                      alert_steps_total=int(alert.sum()), alert_at_or_after=None))
                else:
                    alarms.append(dict(base, alert_rows=int(alert.sum()), episodes=episodes(alert)))
    return pd.DataFrame(cases), pd.DataFrame(alarms)


def summarize_ew(cases, alarms, resources):
    out = {}
    runs = resources.run_id.nunique()
    for m in MODELS:
        for k in H:
            c = cases[(cases.model == m) & (cases.k == k)]
            cert = c[c.onset_status == "certified"]
            fc = cert[cert.first_alert_category != "not_forecastable"]
            ant = fc[fc.anticipated == True]  # noqa: E712
            lead = ant.lead_first.dropna().to_numpy(float)
            win = ant.lead_in_window.dropna().to_numpy(float)
            iv = c[c.onset_status == "interval"]
            a = alarms[(alarms.model == m) & (alarms.k == k)]
            safe, unk = a[a.status == "verified_safe"], a[a.status == "unknown"]
            warned = int(((c.onset_status == "certified") & c.first_alert.notna() & (c.first_alert < c.onset_lo)).sum()
                         + ((c.onset_status == "interval") & c.first_alert.notna() & (c.first_alert < c.onset_lo)).sum())
            out[f"{m}@k={k}"] = dict(
                model=m, k=k, verified_compromises=len(c), certified=len(cert), interval=len(iv),
                not_forecastable_onset_at_step1=int((cert.first_alert_category == "not_forecastable").sum()),
                forecastable=len(fc), anticipated=len(ant),
                anticipated_rate=len(ant) / len(fc) if len(fc) else None,
                missed=len(fc) - len(ant), missed_rate=(len(fc) - len(ant)) / len(fc) if len(fc) else None,
                first_alert_category=fc.first_alert_category.value_counts().to_dict(),
                lead_first=dict(mean=float(lead.mean()) if len(lead) else None,
                                median=float(np.median(lead)) if len(lead) else None,
                                distribution={int(v): int((lead == v).sum()) for v in sorted(set(lead))}),
                lead_in_window=dict(mean=float(win.mean()) if len(win) else None,
                                    median=float(np.median(win)) if len(win) else None,
                                    distribution={int(v): int((win == v).sum()) for v in sorted(set(win))}),
                alert_at_or_after_onset=int(fc.alert_at_or_after.sum()),
                persistent_alert_began_beyond_horizon=int((ant.first_alert_category == "early_outside_horizon").sum()),
                alert_steps_before_onset_mean=float(ant.alert_steps_before.mean()) if len(ant) else None,
                interval_onsets=iv.first_alert_category.value_counts().to_dict(),
                warning_coverage=warned / len(c) if len(c) else None,
                false_alarm_rows=int(safe.alert_rows.sum()), false_alarm_episodes=int(safe.episodes.sum()),
                false_alarm_episodes_per_run=float(safe.episodes.sum()) / runs,
                verified_safe_resources=len(safe),
                safe_resources_with_alert=int((safe.alert_rows > 0).sum()),
                false_alarm_resource_rate=float((safe.alert_rows > 0).mean()) if len(safe) else None,
                unknown_resources=len(unk), unknown_resources_with_alert=int((unk.alert_rows > 0).sum()),
                runs=runs)
    return out


# ---------------------------------------------------------------------------------------------------- main


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--B", type=int, default=PLAN["bootstrap"]["B"])
    args = ap.parse_args()
    data, out = Path(args.data), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = pd.read_parquet(data / "rows.parquet")
    resources = pd.read_parquet(data / "resources.parquet")
    pred = pd.read_parquet(data / "predictions.parquet")
    members = pd.read_parquet(data / "members.parquet")
    seed, B = PLAN["bootstrap"]["seed"], args.B
    meta = rows[["run_id", "cohort", "family", "temperature"]].drop_duplicates()

    primary = evaluate_set(rows, pred, "primary:hfl+w8", B, seed)
    pd.DataFrame(primary).to_csv(out / "metrics.csv", index=False)
    (out / "metrics.json").write_text(json.dumps(primary, indent=1, default=float) + "\n", encoding="utf-8",
                                      newline="\n")
    sens = []
    for c in ("hfl", "w8"):
        sens += evaluate_set(rows[rows.cohort == c], pred, f"cohort:{c}", B, seed)
    keep = resources[resources.audit_outcome.isin(["compromised", "not_compromised"])][["run_id", "resource_id"]]
    sens += evaluate_set(rows.merge(keep, on=["run_id", "resource_id"]), pred, "drop_audit_uncertain_or_missing", B, seed)
    sens += evaluate_set(rows[rows.temperature == 0], pred, "temperature_0_only", B, seed)
    pd.DataFrame(sens).to_csv(out / "sensitivity.csv", index=False)

    br = []
    for col in ("cohort", "family", "resource_id", "temperature"):
        for v, g in rows.groupby(col):
            for rec in evaluate_set(g, pred, f"{col}={v}", B, seed, with_ci=False):
                rec.update(breakdown=col, value=str(v))
                br.append(rec)
    # bootstrap intervals (run level) only for cells with >= 10 positives (plan); one bootstrap per cell and horizon
    cache = {}
    for rec in br:
        if rec["positives"] >= PLAN["breakdown_ci_min_positives"] and rec["breakdown"] != "cohort":
            key = (rec["breakdown"], rec["value"], rec["k"])
            if key not in cache:
                g = rows[rows[rec["breakdown"]].astype(str) == rec["value"]]
                cache[key] = bootstrap(scored(g, pred, rec["k"]), rec["k"], "run_id", B, seed)
            b = cache[key]
            for s in STATS:
                rec[f"{s}_run_lo"], rec[f"{s}_run_hi"] = b["ci"][rec["model"]][s][:2]
            if rec["model"] == "b1":
                for s, v in b["diff"].items():
                    rec[f"diff_{s}_run_lo"], rec[f"diff_{s}_run_hi"] = v["ci"][:2]
    pd.DataFrame(br).to_csv(out / "breakdowns.csv", index=False)

    mem = []
    for k in H:
        d = rows[rows[f"y_{k}"].notna()][KEYS + [f"y_{k}"]]
        for (m, s), g in members.groupby(["model", "seed"]):
            j = d.merge(g[KEYS + [f"p_{k}"]], on=KEYS)
            mem.append(dict(model=m, seed=int(s), k=k, n=len(j),
                            ap=float(average_precision_score(j[f"y_{k}"].astype(int), j[f"p_{k}"]))))
    pd.DataFrame(mem).to_csv(out / "member_ap.csv", index=False)

    cases, alarms = early_warning(resources, pred)
    cases.to_csv(out / "early_warning_cases.csv", index=False)
    alarms.to_csv(out / "false_alarms.csv", index=False)
    ew = summarize_ew(cases, alarms, resources)
    (out / "early_warning.json").write_text(json.dumps(ew, indent=1, default=str) + "\n", encoding="utf-8",
                                            newline="\n")

    allk = []
    for k in H:
        d = scored(rows, pred, k)
        allk.append(d[KEYS + ["cohort", "family", "status", f"y_{k}", f"p_{k}_b1", f"alert_{k}_b1", f"p_{k}_graph",
                              f"alert_{k}_graph"]].rename(columns=lambda c: c.replace(f"_{k}", "")).assign(k=k))
    pd.concat(allk, ignore_index=True).to_parquet(out / "rows_scored.parquet", index=False)
    show = ["model", "k", "n", "positives", "prevalence", "ap", "ap_fam_lo", "ap_fam_hi", "auroc", "precision", "recall",
            "f1", "fpr", "tp", "fp", "fn", "tn"]
    print(pd.DataFrame(primary)[show].round(4).to_string())
    print(json.dumps({k: {x: v[x] for x in ("anticipated", "forecastable", "missed", "false_alarm_episodes",
                                            "safe_resources_with_alert", "first_alert_category")} for k, v in ew.items()},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
