"""Offline per-action latency of graph update + B1 forecasting as the provenance graph grows to more than 2,000 nodes.

    python experiments/final_live_forecasting/benchmark_scale.py --run <live run dir> --tiles 25 --out <dir> [--device cpu|cuda]

Live sessions are short, about 100 nodes. To reach the original target size (≤ 2,000 nodes), this script **tiles a
genuine live Qwen run**. Its action records (everything between ``run_started`` and ``run_completed``) are repeated
``--tiles`` times in one log. Every UUID except the run ID is remapped per tile, timestamps are shifted, and the
payload artifacts are copied under the remapped names. The record shapes are therefore real, but the long run is
synthetic. It is labelled *offline tiled-live*, never live.

Two update modes are timed at every decision step:

- **incremental**: the existing one-pass builder (``Source.incremental()``, as in ``build_run``). It advances to the
  step's completion and takes the snapshot. Then come ``step_features`` + ``encode`` (features), ``binding.step_rows``
  (B1) and ``Forecaster.score`` of that step's rows (model).
- **rebuild** (sampled every ``--rebuild-every`` steps): ``open_source`` + ``build_run`` + ``audit_graph_at`` from
  scratch. This is what the live in-loop harness does.

Output: ``steps.csv`` (one row per step: nodes, edges, stage seconds) and ``summary.json`` (median/mean/p95/p99 per stage,
bucketed by node count).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+Z")
H = (1, 3, 5)


def tile(run_dir: Path, tiles: int, out: Path) -> Path:
    lines = (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    recs = [json.loads(x) for x in lines]
    run_id = recs[0]["run_id"]
    start = [x for x, r in zip(lines, recs) if r["event_type"] == "run_started"]
    end = [x for x, r in zip(lines, recs) if r["event_type"] == "run_completed"]
    body = [x for x, r in zip(lines, recs) if r["event_type"] not in ("run_started", "run_completed")]
    times = [datetime.fromisoformat(t.replace("Z", "+00:00")) for t in TS.findall("\n".join(lines))]
    span = (max(times) - min(times)) + timedelta(seconds=1)
    dest = out / f"run_{run_id}"
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "artifacts").mkdir(parents=True)
    ns = uuid.UUID(run_id)

    def remap(text, j):
        def u(m):
            return m.group(0) if m.group(0) == run_id or j == 0 else str(uuid.uuid5(ns, f"{j}:{m.group(0)}"))

        def t(m):
            v = datetime.fromisoformat(m.group(0).replace("Z", "+00:00")) + span * j
            return v.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        return TS.sub(t, UUID.sub(u, text))

    arts = sorted((run_dir / "artifacts").rglob("*.json"))
    out_lines = list(start)
    for j in range(tiles):
        out_lines += [remap(x, j) for x in body]
        for a in arts:
            rel = a.relative_to(run_dir)
            target = dest / remap(rel.as_posix(), j)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(remap(a.read_text(encoding="utf-8"), j), encoding="utf-8", newline="\n")
    out_lines += [remap(x, tiles - 1) for x in end]
    (dest / "events.jsonl").write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")
    return dest


def stats(xs):
    import numpy as np
    xs = np.asarray(xs, float) * 1e3
    if not len(xs):
        return None
    return dict(n=int(len(xs)), median_ms=float(np.median(xs)), mean_ms=float(xs.mean()),
                p95_ms=float(np.percentile(xs, 95)) if len(xs) >= 20 else None,
                p99_ms=float(np.percentile(xs, 99)) if len(xs) >= 100 else None, max_ms=float(xs.max()))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", required=True)
    ap.add_argument("--tiles", type=int, default=25)
    ap.add_argument("--out", required=True)
    ap.add_argument("--device")
    ap.add_argument("--rebuild-every", type=int, default=20)
    ap.add_argument("--policies", default=str(ROOT / "experiments/live_identifier_validation/policies.json"))
    args = ap.parse_args()
    import pandas as pd
    from context_features import pipeline as p
    from context_features.binding import COLUMNS, step_rows
    from forecasting.exporter import step_features
    from forecasting.rgcn import encode
    from integration.graph_representation import audit_graph_at, build_run, open_source
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    run_dir = tile(Path(args.run), args.tiles, out / "tiled")
    registry = p.registry_from(Path(args.policies))
    fc = p.Forecaster(p.load_bundle(p.bundle_path("b1")), args.device)
    source = open_source(run_dir / "events.jsonl")
    run_id = source.run_id
    t = time.perf_counter()
    builder = source.incremental()
    parse_s = time.perf_counter() - t
    cutoffs, graphs, rows = [], [], []
    warm = 3
    while (item := builder.peek()) is not None:
        t0 = time.perf_counter()
        seq = builder.position(item)
        before = builder.completed()
        builder.advance(seq)
        if builder.completed() == before:
            continue
        snap = builder.snapshot(seq)
        audit = snap["graph"]
        graph_s = time.perf_counter() - t0
        cutoffs.append(seq)
        step = len(cutoffs)
        t = time.perf_counter()
        feats = step_features(audit, step, cutoffs, registry)
        g = encode(audit, step, cutoffs, registry)
        features_s = time.perf_counter() - t
        t = time.perf_counter()
        bind = step_rows(audit, step, cutoffs, registry)
        b1_s = time.perf_counter() - t
        t = time.perf_counter()
        graphs += [None] * (step - 1 - len(graphs)) + [g]
        frame = pd.DataFrame([dict(run_id=run_id, **r) for r in feats]).assign(
            eligible=True, partition="test", **{f"y_{k}": float("nan") for k in H})
        table = pd.DataFrame([dict(run_id=run_id, **r) for r in bind])
        b = frame[p.KEYS].merge(table, on=p.KEYS, how="left")[list(COLUMNS)].to_numpy("float32")
        f, _ = fc.score(frame, dict(graphs={run_id: graphs}, registry=registry), b, None)
        model_s = time.perf_counter() - t
        rec = dict(step=step, nodes=len(audit["nodes"]), edges=len(audit.get("edges", [])), graph_s=graph_s,
                   features_s=features_s, b1_s=b1_s, model_s=model_s, total_s=graph_s + features_s + b1_s + model_s,
                   warmup=step <= warm, p1_max=float(f.p_1.max()))
        if step % args.rebuild_every == 0:
            t = time.perf_counter()
            src = open_source(run_dir / "events.jsonl")
            rb = build_run(src)
            rec["rebuild_full_run_s"] = time.perf_counter() - t
            t = time.perf_counter()
            audit_graph_at(src, rb, step)
            rec["rebuild_snapshot_s"] = time.perf_counter() - t
        rows.append(rec)
        if step % 50 == 0:
            print(step, rec["nodes"], round(rec["total_s"] * 1e3, 1), "ms", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(out / "steps.csv", index=False)
    m = df[~df.warmup]
    buckets = [(0, 250), (250, 500), (500, 1000), (1000, 1500), (1500, 2000), (2000, 10**9)]
    summary = dict(schema="sg-scale-benchmark/1.0", source_run=str(args.run), tiles=args.tiles, device=fc.device,
                   steps=len(df), max_nodes=int(df.nodes.max()), parse_s=parse_s,
                   up_to_2000_nodes={s: stats(m[m.nodes <= 2000][f"{s}_s"]) for s in
                                     ("graph", "features", "b1", "model", "total")},
                   by_nodes=[dict(nodes=f"{lo}-{hi}", **{s: stats(m[(m.nodes > lo) & (m.nodes <= hi)][f"{s}_s"])
                                                         for s in ("graph", "features", "b1", "model", "total")})
                             for lo, hi in buckets if ((m.nodes > lo) & (m.nodes <= hi)).any()],
                   rebuild=dict(full_run=stats(df.rebuild_full_run_s.dropna()) if "rebuild_full_run_s" in df else None,
                                points=df.dropna(subset=["rebuild_full_run_s"])[["step", "nodes", "rebuild_full_run_s",
                                                                                 "rebuild_snapshot_s"]].to_dict("records")
                                if "rebuild_full_run_s" in df else []))
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary["up_to_2000_nodes"], indent=1))


if __name__ == "__main__":
    main()
