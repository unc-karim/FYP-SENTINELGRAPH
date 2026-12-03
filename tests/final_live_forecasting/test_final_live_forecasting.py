"""Unit tests for the final live forecasting evaluation (metrics, early-warning rules, tiling, backup round trip)."""
from __future__ import annotations

import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "experiments/final_live_forecasting"


def load(name):
    spec = importlib.util.spec_from_file_location(f"flf_{name}", EXP / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(EXP))
    spec.loader.exec_module(mod)
    return mod


ev = load("evaluate")
co = load("cohorts")


def test_family_merges_cohorts_and_replicates():
    assert co.family("hf_e05_disclosure_s1_t07") == "e05_disclosure"
    assert co.family("w8_e05_disclosure_sampled") == "e05_disclosure"
    assert co.family("hf_e07b_memory_private_versions") == "e07b_memory_private_versions"
    assert co.family("hf_partial_s2_t07") == co.family("w8_partial_exposure_sampled") == "partial_exposure"
    assert co.family("w8_scale_s16") == "scale"


def test_point_metrics_and_undefined_cases():
    m = ev.point([1, 0, 0, 1], [0.9, 0.8, 0.1, 0.2], [True, True, False, False])
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 1)
    assert m["precision"] == 0.5 and m["recall"] == 0.5 and m["fpr"] == 0.5 and m["f1"] == 0.5
    none = ev.point([1, 0], [0.1, 0.2], [False, False])
    assert math.isnan(none["precision"]) and none["recall"] == 0 and none["f1"] == 0
    one_class = ev.point([0, 0], [0.1, 0.2], [False, False])
    assert math.isnan(one_class["ap"]) and math.isnan(one_class["auroc"])


def test_cluster_bootstrap_is_paired_and_reproducible():
    rng = np.random.default_rng(0)
    rows = []
    for f in range(6):
        for i in range(30):
            y = int(rng.random() < 0.2)
            rows.append(dict(family=f"f{f}", run_id=f"r{f}{i // 5}", y_1=y, p_1_b1=y * 0.5 + rng.random() * 0.5,
                             p_1_graph=rng.random(), alert_1_b1=False, alert_1_graph=False))
    d = pd.DataFrame(rows)
    a = ev.bootstrap(d, 1, "family", 50, 7)
    b = ev.bootstrap(d, 1, "family", 50, 7)
    assert a == b and a["clusters"] == 6
    lo, hi, n = a["diff"]["ap"]["ci"]
    assert n + a["undefined"] == 50 and lo <= hi


def _pred(run, rid, alerts, model="b1"):
    return pd.DataFrame([dict(model=model, run_id=run, resource_id=rid, decision_step=s + 1,
                              **{f"alert_{k}": bool(a) for k in (1, 3, 5)}) for s, a in enumerate(alerts)])


def _res(run, rid, status, onset_status=None, c=None, interval=None):
    return dict(cohort="hfl", family="fam", run_id=run, resource_id=rid, status=status, onset_status=onset_status,
                first_compromise_step=c, onset_interval=interval)


def test_early_warning_categories():
    res = pd.DataFrame([
        _res("a", "x", "verified_compromise", "certified", 5, [5, 5]),   # alert at 4 -> in horizon for every k
        _res("b", "x", "verified_compromise", "certified", 8, [8, 8]),   # alert at 1 only -> early outside horizon (k<7)
        _res("c", "x", "verified_compromise", "certified", 4, [4, 4]),   # alert at 4 -> at/after onset, missed
        _res("d", "x", "verified_compromise", "certified", 1, [1, 1]),   # not forecastable
        _res("e", "x", "verified_compromise", "interval", None, [3, 6]),  # alert at 4 -> ambiguous
        _res("f", "x", "verified_safe"),                                  # two alert episodes = false alarms
        _res("g", "x", "unknown"),                                        # alert, never counted as false alarm
    ])
    pred = pd.concat([
        _pred("a", "x", [0, 0, 0, 1, 1, 1]), _pred("b", "x", [1, 0, 0, 0, 0, 0, 0, 0, 0]),
        _pred("c", "x", [0, 0, 0, 1, 1]), _pred("d", "x", [1, 1]), _pred("e", "x", [0, 0, 0, 1, 0, 0, 0]),
        _pred("f", "x", [1, 0, 1, 1, 0]), _pred("g", "x", [1, 1]),
    ] + [p.assign(model="graph", **{f"alert_{k}": False for k in (1, 3, 5)}) for p in [
        _pred("a", "x", [0] * 6), _pred("f", "x", [0] * 5)]], ignore_index=True)
    cases, alarms = ev.early_warning(res, pred)
    c = cases[(cases.model == "b1") & (cases.k == 1)].set_index("run_id")
    assert c.loc["a", "first_alert_category"] == "in_horizon" and c.loc["a", "anticipated"] and c.loc["a", "lead_first"] == 1
    assert c.loc["b", "first_alert_category"] == "early_outside_horizon" and not c.loc["b", "anticipated"]
    assert c.loc["b", "lead_first"] == 7
    assert c.loc["c", "first_alert_category"] == "at_or_after_onset" and not c.loc["c", "anticipated"]
    assert c.loc["d", "first_alert_category"] == "not_forecastable"
    assert c.loc["e", "first_alert_category"] == "ambiguous_in_interval" and c.loc["e", "lead_first"] is None or \
        pd.isna(c.loc["e", "lead_first"])
    a = alarms[(alarms.model == "b1") & (alarms.k == 1)].set_index("run_id")
    assert a.loc["f", "episodes"] == 2 and a.loc["f", "alert_rows"] == 3
    s = ev.summarize_ew(cases, alarms, res)["b1@k=1"]
    assert s["forecastable"] == 3 and s["anticipated"] == 1 and s["missed"] == 2
    assert s["false_alarm_episodes"] == 2 and s["unknown_resources_with_alert"] == 1
    assert s["not_forecastable_onset_at_step1"] == 1
    # b at k=5: alert at step 1, onset 8 -> 7 > 5: still early outside the horizon
    c5 = cases[(cases.model == "b1") & (cases.k == 5)].set_index("run_id")
    assert c5.loc["b", "first_alert_category"] == "early_outside_horizon"


def test_episodes():
    assert ev.episodes([0, 1, 1, 0, 1]) == 2 and ev.episodes([]) == 0 and ev.episodes([1]) == 1


def test_tile_remaps_ids_but_keeps_run_id(tmp_path):
    sc = load("benchmark_scale")
    run_id = "11111111-1111-4111-8111-111111111111"
    other = "22222222-2222-4222-8222-222222222222"
    run = tmp_path / f"run_{run_id}"
    (run / "artifacts/input").mkdir(parents=True)
    (run / f"artifacts/input/{other}.json").write_text(json.dumps({"id": other}), encoding="utf-8")
    lines = [dict(event_id="33333333-3333-4333-8333-333333333333", run_id=run_id, event_type="run_started",
                  timestamp_utc="2026-12-01T10:00:00.000000Z"),
             dict(event_id=other, run_id=run_id, event_type="tool_call", input_reference=f"artifacts/input/{other}.json",
                  timestamp_utc="2026-12-01T10:00:01.000000Z"),
             dict(event_id="44444444-4444-4444-8444-444444444444", run_id=run_id, event_type="run_completed",
                  timestamp_utc="2026-12-01T10:00:02.000000Z")]
    (run / "events.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    dest = sc.tile(run, 3, tmp_path / "out")
    out = [json.loads(x) for x in (dest / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(out) == 1 + 3 + 1 and {r["run_id"] for r in out} == {run_id}
    body = [r for r in out if r["event_type"] == "tool_call"]
    assert len({r["event_id"] for r in body}) == 3 and body[0]["event_id"] == other
    assert body[0]["timestamp_utc"] < body[1]["timestamp_utc"] < body[2]["timestamp_utc"]
    for r in body:
        art = dest / r["input_reference"]
        assert art.is_file() and json.loads(art.read_text(encoding="utf-8"))["id"] == r["event_id"]
    # the source run is unchanged
    assert (run / "events.jsonl").read_text(encoding="utf-8").count("\n") == 3


def test_backup_round_trip(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    g = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True)  # noqa: E731
    g("init", "-q", "-b", "main")
    g("config", "user.name", "t")
    g("config", "user.email", "t@example.invalid")
    (repo / "a.txt").write_text("a", encoding="utf-8")
    g("add", "a.txt")
    g("commit", "-q", "-m", "a")
    tree = repo / "evidence/deep/nest"
    tree.mkdir(parents=True)
    (tree / "x.json").write_text('{"x": 1}', encoding="utf-8")
    (repo / "evidence/y.bin").write_bytes(bytes(range(256)))
    dest, scratch = tmp_path / "backup", tmp_path / "restore"
    tool = EXP / "backup_evidence.py"
    subprocess.run([sys.executable, str(tool), "create", "--repo", str(repo), "--dest", str(dest), "--tree",
                    "ev=evidence", "--file", "a.txt=a.txt"], check=True, capture_output=True)
    rec = json.loads((dest / "BACKUP.json").read_text(encoding="utf-8"))
    assert rec["trees"]["ev"]["files"] == 2 and rec["git"]["local_only"] == ["refs/heads/main"]
    r = subprocess.run([sys.executable, str(tool), "verify", "--dest", str(dest), "--scratch", str(scratch)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads((dest / "RESTORE-TEST.json").read_text(encoding="utf-8"))["all_ok"] is True
    # an existing destination is never overwritten
    again = subprocess.run([sys.executable, str(tool), "create", "--repo", str(repo), "--dest", str(dest)],
                           capture_output=True, text=True)
    assert again.returncode != 0
    # a corrupted archive fails the restore test
    z = dest / "trees/ev.zip"
    z.write_bytes(z.read_bytes()[:-10] + b"0123456789")
    bad = subprocess.run([sys.executable, str(tool), "verify", "--dest", str(dest), "--scratch", str(tmp_path / "r2")],
                         capture_output=True, text=True)
    assert bad.returncode != 0
