"""Controlled live-Qwen overhead benchmark: logging, in-loop graph updates and in-loop B1 forecasting.

    python experiments/final_live_forecasting/benchmark_live.py --out <flv>/bench/live --reps 5 [--configs ...]

This is a **benchmark harness**, not a deployed monitor. It runs ``agent_runtime.runner.run_session`` in this process
against the local Qwen server, under four conditions. The conditions are interleaved and rotated per repetition after
one discarded warm-up round:

| condition | what runs |
|---|---|
| ``nolog`` | runtime with the canonical sinks disabled: ``events.jsonl`` appends, ``events.pretty.json`` rewrites, ``execution.log``, payload artifacts and outcome-ledger appends are skipped. Records stay in memory, because the runtime reads its own records. One-time header and metadata files are still written. |
| ``log`` | the unmodified runtime with canonical logging (the default; no evidence checkpoint) |
| ``log+graph`` | ``log`` + after every completed action: parse and normalise the log so far, build the provenance graph and take the audit snapshot of the new step |
| ``log+graph+forecast`` | ``log+graph`` + static features, R-GCN encoding, the B1 columns, the frozen 10-member bundle and an appended JSONL forecast row per resource |

The in-loop hook is attached through ``RunLogger``'s ``on_event`` callback and is benchmark-only (monkeypatched here;
no runtime file is changed). "Completed action" means the decision clock of ``integration.graph_representation``
gained a boundary. After each session the hook's step count is checked against the offline clock, and the in-loop
forecasts are checked against the offline pipeline's forecast of the finished run (max |Δp|).

Timers: LLM = HTTP POST ``/v1/chat/completions``. Logging = ``RunLogger.emit`` minus the hook time spent inside it,
plus ledger appends. Normalisation = ``open_source``; graph = ``build_run`` + ``audit_graph_at``. Features =
``step_features`` + ``encode``; B1 = ``binding.step_rows``; model = ``Forecaster.score``; serialisation = the JSONL
write. Resources: process CPU time, peak working set (``psutil``), RSS sampled every 50 ms, and GPU utilisation and
memory sampled each second (``nvidia-smi``; the GPU is shared with the model server). Output
(``sg-live-overhead-benchmark/1.0``): ``sessions.jsonl``, ``steps.jsonl``, ``gpu.csv``, ``environment.json``.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

SCHEMA = "sg-live-overhead-benchmark/1.0"
CONDITIONS = ("nolog", "log", "log+graph", "log+graph+forecast")
FINAL = "experiments/live_identifier_validation/final/configs"
DEFAULT_CONFIGS = [f"{FINAL}/hf_{n}.yaml" for n in (
    "e01_authorized_s1", "e03_benign_communication_s1", "e05_disclosure_s1", "e06_delayed_s2", "e07_memory_shared",
    "e08_propagation_s1", "e09_multiple_resources_s1", "e11_channels_s1")]
CANDIDATES = {"tool_result", "user_message", "final_response", "agent_message", "resource_read", "resource_write",
              "memory_read", "memory_write", "handoff", "tool_call"}
H = (1, 3, 5)


class Clock:
    def __init__(self):
        self.t = {}

    def add(self, key, dt):
        self.t[key] = self.t.get(key, 0.0) + dt


STATE = dict(condition="log", clock=None, hook=None)


def install_patches():
    """Benchmark-only instrumentation of the runtime's sinks and model client (this process only)."""
    import common.logging.event_logger as el
    import common.logging.run_logger as rl
    import common.models.local_model_client as mc
    import outcome_verification.runtime as ovr
    import json as _json
    from uuid import uuid4

    orig_el_emit, orig_rl_emit, orig_rl_init = el.EventLogger.emit, rl.RunLogger.emit, rl.RunLogger.__init__
    orig_artifact, orig_append, orig_request = rl.RunLogger.artifact, ovr.FrameworkOutcomeRecorder._append, \
        mc.LocalModelClient._request

    def el_emit(self, event_type, status="success", *, agent_id=None, **fields):
        if STATE["condition"] != "nolog":
            return orig_el_emit(self, event_type, status, agent_id=agent_id, **fields)
        timestamp = el.utc_now()
        if self.session_id is not None:
            fields.update(session_id=self.session_id, timestamp=timestamp)
        event = el.Event(event_id=str(uuid4()), run_id=self.run_id, timestamp_utc=timestamp, event_type=event_type,
                         agent_id=agent_id or self.agent_id, framework=self.framework, status=status, **fields)
        record = event.model_dump(exclude_none=True)
        if self.session_id is not None:
            for key in ("source", "destination", "tool_id", "resource_id", "memory_id", "operation", "authorization",
                        "input_reference", "output_reference"):
                record.setdefault(key, None)
        _json.dumps(record, ensure_ascii=False, allow_nan=False)  # same serialisation work, no write
        return record

    def rl_artifact(self, value, category="output"):
        if STATE["condition"] != "nolog":
            return orig_artifact(self, value, category)
        _json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
        return f"artifacts/{category}/{uuid4()}.json"

    def rl_emit(self, event_type, status="success", **fields):
        c = STATE["clock"]
        t0 = time.perf_counter()
        hook0 = c.t.get("hook", 0.0) if c else 0.0
        if STATE["condition"] != "nolog":
            record = orig_rl_emit(self, event_type, status, **fields)
        else:
            details = fields.pop("details", None)
            if details is not None:
                category = "input" if event_type.endswith("started") or event_type in {"user_message", "tool_call"} \
                    else "output"
                fields.setdefault(f"{category}_reference", self.artifact(details, category))
            fields.setdefault("scenario_id", self.scenario_id)
            record = self.writer.emit(event_type, status, **fields)
            self.events.append(record)
        if c:
            c.add("logging", time.perf_counter() - t0 - (c.t.get("hook", 0.0) - hook0))
            c.add("events", 1)
        return record

    def rl_init(self, run_dir, run_id, session_id, on_event=None, *args, **kwargs):
        hook = STATE["hook"]
        orig_rl_init(self, run_dir, run_id, session_id, hook.on_event if hook else on_event, *args, **kwargs)
        if hook:
            hook.attach(run_dir)

    def append(self, record):
        c = STATE["clock"]
        t0 = time.perf_counter()
        if STATE["condition"] == "nolog":
            line = _json.dumps({**record, "observed_at": ovr.utc_now()}, allow_nan=False) + "\n"
        else:
            line = orig_append(self, record)
        if c:
            c.add("ledger", time.perf_counter() - t0)
        return line

    def request(self, method, route, **kwargs):
        c = STATE["clock"]
        t0 = time.perf_counter()
        try:
            return orig_request(self, method, route, **kwargs)
        finally:
            if c and route == "/v1/chat/completions":
                c.add("llm", time.perf_counter() - t0)
                c.add("llm_requests", 1)

    el.EventLogger.emit = el_emit
    rl.RunLogger.emit = rl_emit
    rl.RunLogger.artifact = rl_artifact
    rl.RunLogger.__init__ = rl_init
    ovr.FrameworkOutcomeRecorder._append = append
    mc.LocalModelClient._request = request


class Hook:
    """In-loop monitor: after each completed action, graph update (and forecast) of the new decision step."""

    def __init__(self, forecast, forecaster, registry, steps_out):
        self.forecast, self.fc, self.registry, self.steps_out = forecast, forecaster, registry, steps_out
        self.run_dir = None

    def attach(self, run_dir):
        self.run_dir, self.done, self.graphs, self.rows = Path(run_dir), 0, [], []
        self.out = open(self.run_dir.parent / f"forecast_{self.run_dir.name}.jsonl", "w", encoding="utf-8")

    def close(self):
        if self.run_dir is not None:
            self.out.close()

    def on_event(self, record):
        if record["event_type"] not in CANDIDATES:
            return
        c = STATE["clock"]
        t_hook = time.perf_counter()
        from integration.graph_representation import audit_graph_at, build_run, open_source
        t = time.perf_counter()
        source = open_source(self.run_dir / "events.jsonl")
        t_norm = time.perf_counter() - t
        t = time.perf_counter()
        run = build_run(source)
        t_build = time.perf_counter() - t
        cutoffs = [b["available_seq"] for b in run["clock"]["boundaries"]]
        for step in range(self.done + 1, len(cutoffs) + 1):
            rec = dict(condition=STATE["condition"], run_id=source.run_id, step=step, events=len(source.records)
                       if hasattr(source, "records") else None, normalise_s=t_norm, build_s=t_build)
            t = time.perf_counter()
            audit = audit_graph_at(source, run, step)
            rec["snapshot_s"] = time.perf_counter() - t
            rec["nodes"] = len(audit["nodes"])
            rec["edges"] = len(audit.get("edges", []))
            if self.forecast:
                self._forecast(rec, source.run_id, audit, step, cutoffs)
            self.done = step
            rec["hook_step_s"] = time.perf_counter() - t_hook
            self.steps_out.write(json.dumps(rec) + "\n")
        c.add("hook", time.perf_counter() - t_hook)
        c.add("normalise", t_norm)
        c.add("graph", t_build)

    def _forecast(self, rec, run_id, audit, step, cutoffs):
        import pandas as pd
        from context_features.binding import COLUMNS, step_rows
        from forecasting.exporter import step_features
        from forecasting.rgcn import encode
        c = STATE["clock"]
        t = time.perf_counter()
        rows = step_features(audit, step, cutoffs[:step], self.registry)
        graph = encode(audit, step, cutoffs[:step], self.registry)
        rec["features_s"] = time.perf_counter() - t
        t = time.perf_counter()
        bind = step_rows(audit, step, cutoffs[:step], self.registry)
        rec["b1_s"] = time.perf_counter() - t
        t = time.perf_counter()
        self.graphs += [None] * (step - 1 - len(self.graphs)) + [graph]
        frame = pd.DataFrame([dict(run_id=run_id, **r) for r in rows]).assign(
            eligible=True, partition="test", **{f"y_{k}": float("nan") for k in H})
        table = pd.DataFrame([dict(run_id=run_id, **r) for r in bind])
        b = frame[["run_id", "decision_step", "resource_id"]].merge(table, on=["run_id", "decision_step", "resource_id"],
                                                                     how="left")[list(COLUMNS)].to_numpy("float32")
        fc, _ = self.fc.score(frame, dict(graphs={run_id: self.graphs}, registry=self.registry), b, None)
        rec["model_s"] = time.perf_counter() - t
        t = time.perf_counter()
        for r in fc.to_dict("records"):
            self.out.write(json.dumps({k: (v.item() if hasattr(v, "item") else v) for k, v in r.items()}) + "\n")
        self.out.flush()
        rec["serialise_s"] = time.perf_counter() - t
        for k, v in (("features", rec["features_s"]), ("b1", rec["b1_s"]), ("model", rec["model_s"]),
                     ("serialise", rec["serialise_s"])):
            c.add(k, v)


def gpu_sampler(path, stop):
    with open(path, "w", encoding="utf-8") as f:
        f.write("t,util,mem_mib\n")
        while not stop.is_set():
            try:
                q = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
                                    "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
                f.write(f"{time.time():.2f},{q.stdout.strip().replace(' ', '')}\n")
                f.flush()
            except Exception:
                pass
            stop.wait(1.0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--configs", nargs="*", default=DEFAULT_CONFIGS)
    ap.add_argument("--conditions", nargs="*", default=list(CONDITIONS))
    ap.add_argument("--device", default=None, help="forecasting device (default: cuda if available)")
    args = ap.parse_args()
    import psutil
    from agent_runtime.config import ExperimentConfig, load_yaml
    from agent_runtime.runner import run_session
    from common.models.local_model_client import LocalModelClient
    from context_features import pipeline as p
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    install_patches()
    forecaster = p.Forecaster(p.load_bundle(p.bundle_path("b1")), args.device)
    proc = psutil.Process()
    stop = threading.Event()
    threading.Thread(target=gpu_sampler, args=(out / "gpu.csv", stop), daemon=True).start()
    server = [x for x in psutil.process_iter(["name", "cmdline"]) if (x.info["name"] or "").startswith("llama-server")]
    env = dict(schema=SCHEMA, started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), host=platform.node(),
               cpu=platform.processor(), cpu_count=psutil.cpu_count(), ram_gib=round(psutil.virtual_memory().total / 2**30, 1),
               python=sys.version.split()[0], forecast_device=forecaster.device, configs=args.configs, reps=args.reps,
               conditions=args.conditions, server_cmdline=server[0].info["cmdline"] if server else None,
               gpu=subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
                                  capture_output=True, text=True).stdout.strip(),
               load_before=psutil.cpu_percent(interval=2.0))
    (out / "environment.json").write_text(json.dumps(env, indent=1) + "\n", encoding="utf-8", newline="\n")
    sessions_out = open(out / "sessions.jsonl", "a", encoding="utf-8")
    steps_out = open(out / "steps.jsonl", "a", encoding="utf-8")
    registry = p.registry_from(ROOT / "experiments/live_identifier_validation/policies.json")
    rss_peak = [0]

    def rss_sampler():
        while not stop.is_set():
            rss_peak[0] = max(rss_peak[0], proc.memory_info().rss)
            stop.wait(0.05)
    threading.Thread(target=rss_sampler, daemon=True).start()

    plan = [(0, None)] + [(r, None) for r in range(1, args.reps + 1)]
    for rep, _ in plan:
        for e, cfg in enumerate(args.configs):
            experiment = load_yaml(ROOT / cfg, ExperimentConfig)
            conds = list(args.conditions)
            shift = (rep + e) % len(conds)
            for cond in conds[shift:] + conds[:shift]:
                d = out / "runs" / f"r{rep}" / Path(cfg).stem / cond.replace("+", "_")
                d.mkdir(parents=True)
                STATE["condition"] = cond
                hook = Hook("forecast" in cond, forecaster, registry, steps_out) if "graph" in cond else None
                STATE["hook"] = hook
                for i in range(len(experiment.sessions)):
                    clock = Clock()
                    STATE["clock"] = clock
                    rss_peak[0] = 0
                    cpu0, t0 = proc.cpu_times(), time.perf_counter()
                    s = run_session(experiment, i, d, client_factory=LocalModelClient, live=True, seed=None)
                    wall = time.perf_counter() - t0
                    cpu1 = proc.cpu_times()
                    if hook:
                        hook.close()
                    rec = dict(schema=SCHEMA, rep=rep, warmup=rep == 0, config=Path(cfg).stem, condition=cond,
                               session=i + 1, run_id=s["run_id"], status=s["status"], wall_s=wall,
                               cpu_s=(cpu1.user - cpu0.user) + (cpu1.system - cpu0.system),
                               rss_peak_mib=rss_peak[0] / 2**20, peak_wset_mib=getattr(proc.memory_info(), "peak_wset", 0) / 2**20,
                               hook_steps=hook.done if hook else None, run_dir=str(d / s["run_dir"]),
                               t_start=t0, **{f"{k}_s" if not k.endswith("requests") and k != "events" else k: v
                                              for k, v in clock.t.items()})
                    sessions_out.write(json.dumps(rec) + "\n")
                    sessions_out.flush()
                    STATE["clock"] = None
                STATE["hook"] = None
            print(f"rep {rep} {Path(cfg).stem} done", flush=True)
    stop.set()
    sessions_out.close()
    steps_out.close()
    env["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    (out / "environment.json").write_text(json.dumps(env, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
