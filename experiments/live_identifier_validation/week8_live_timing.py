"""Week 8: live Qwen session timing from the captured event logs (first to last event of each session).

    python experiments/live_identifier_validation/week8_live_timing.py <w8-live> > live_timing.json
"""
import glob
import json
import os
import statistics as st
import sys
from datetime import datetime

W = sys.argv[1]


def t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


rows = []
for rep in glob.glob(W + "/L/*/w8_*"):
    if not os.path.isfile(rep + "/experiment.json"):
        continue
    e = json.load(open(rep + "/experiment.json", encoding="utf-8"))
    for i, s in enumerate(e["sessions"], 1):
        ev = [json.loads(line) for line in open(f"{rep}/{s['run_dir']}/events.jsonl", encoding="utf-8")]
        ts = [t(x["timestamp_utc"]) for x in ev]
        rows.append({"replicate": os.path.basename(rep), "batch": os.path.basename(os.path.dirname(rep)), "session": i,
                     "seconds": (max(ts) - min(ts)).total_seconds(),
                     "model_requests": sum(x["event_type"] == "model_request_started" for x in ev),
                     "actions": sum(x["event_type"] in ("tool_result", "user_message", "final_response")
                                    or (x["event_type"] == "agent_message" and x.get("operation") == "accept_message")
                                    for x in ev), "events": len(ev)})
secs, reqs = [r["seconds"] for r in rows], [r["model_requests"] for r in rows]


def q(xs, p):
    return sorted(xs)[min(len(xs) - 1, int(p * len(xs)))]


print(json.dumps({"summary": {"sessions": len(rows), "total_session_seconds": sum(secs),
                              "session_seconds": {"mean": st.mean(secs), "p50": q(secs, .5), "p95": q(secs, .95), "max": max(secs)},
                              "model_requests": sum(reqs), "seconds_per_model_request": sum(secs) / sum(reqs)},
                  "rows": rows}, indent=1))
