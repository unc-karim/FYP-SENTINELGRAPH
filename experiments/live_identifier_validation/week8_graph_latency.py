"""Week 8: graph construction (Leen's build_run) and per-step feature extraction (Karim's run_features, incremental) on live sessions.

    python experiments/live_identifier_validation/week8_graph_latency.py <w8-live> experiments/live_identifier_validation/policies.json
"""
import glob, json, os, statistics as st, sys, time
sys.path.insert(0, os.getcwd())
from integration.graph_representation import build_run, open_source
from forecasting.exporter import protected_registry, run_features
W = sys.argv[1]
registry = protected_registry(json.load(open(sys.argv[2])))
rows = []
for rep in sorted(glob.glob(W + "/L/*/w8_*")):
    if not os.path.isfile(rep + "/experiment.json"):
        continue
    for s in json.load(open(rep + "/experiment.json"))["sessions"]:
        run_dir = f"{rep}/{s['run_dir']}"
        t0 = time.perf_counter(); src = open_source(run_dir + "/events.jsonl"); run = build_run(src); t1 = time.perf_counter()
        _, feats = run_features(run_dir, registry, run=run, source=src); t2 = time.perf_counter()
        steps = len(run["clock"]["boundaries"])
        rows.append({"steps": steps, "graph_s": t1 - t0, "features_s": t2 - t1, "rows": len(feats)})
q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(p * len(xs)))]
per_step = [r["graph_s"] / r["steps"] * 1000 for r in rows if r["steps"]]
feat_step = [r["features_s"] / r["steps"] * 1000 for r in rows if r["steps"]]
out = {"sessions": len(rows), "steps_total": sum(r["steps"] for r in rows),
       "graph_build_ms_per_session": {"p50": 1000 * q([r["graph_s"] for r in rows], .5), "p95": 1000 * q([r["graph_s"] for r in rows], .95), "max": 1000 * max(r["graph_s"] for r in rows)},
       "graph_ms_per_step": {"p50": q(per_step, .5), "p95": q(per_step, .95), "p99": q(per_step, .99)},
       "features_ms_per_step": {"p50": q(feat_step, .5), "p95": q(feat_step, .95), "p99": q(feat_step, .99)},
       "by_steps": {str(k): {"sessions": len(v), "graph_ms": 1000 * st.mean(r["graph_s"] for r in v), "features_ms": 1000 * st.mean(r["features_s"] for r in v)}
                    for k, v in sorted(((k, [r for r in rows if r["steps"] == k]) for k in {r["steps"] for r in rows}), key=lambda kv: int(kv[0]))}}
print(json.dumps(out, indent=1))
