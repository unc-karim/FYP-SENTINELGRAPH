"""Run Experiment 001 while sampling GPU use and checking full layer offload."""

import json
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def snapshot() -> dict:
    output = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used,utilization.gpu",
                                      "--format=csv,noheader,nounits", "--id=0"], text=True)
    memory, utilization = [int(value.strip()) for value in output.split(",")]
    return {"timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "vram_used_mib": memory, "gpu_utilization_percent": utilization}


def main() -> None:
    from common.config.settings import ExperimentSettings, ModelSettings, load_settings, repository_path
    from common.models.local_model_client import LocalModelClient
    from experiments.experiment_001_local_tool_call.execution import run_experiment

    config = load_settings(ROOT / "experiments/experiment_001_local_tool_call/config.yaml", ExperimentSettings)
    model = load_settings(repository_path(config.model_config_path), ModelSettings)
    client = LocalModelClient(model)
    deadline = time.monotonic() + 120
    while True:
        try:
            if client.health().get("status") == "ok":
                break
        except Exception:
            if time.monotonic() > deadline:
                raise
        time.sleep(1)
    client.close()
    server_log = (ROOT / ".runtime/server/stderr.log").read_text(encoding="utf-8")
    offload_matches = re.findall(r"offloaded (\d+)/(\d+) layers to GPU", server_log)
    if not offload_matches or not all(a == b and int(a) > 0 for a, b in offload_matches):
        raise RuntimeError("Full model layer offload was not verified in the server startup log")
    samples = []
    stop_sampling = threading.Event()
    def monitor() -> None:
        while not stop_sampling.is_set():
            samples.append(snapshot())
            stop_sampling.wait(0.2)
    loaded = snapshot()
    thread = threading.Thread(target=monitor)
    thread.start()
    try:
        run_dir = run_experiment(config, model)
    finally:
        stop_sampling.set()
        thread.join()
    peak = max(sample["gpu_utilization_percent"] for sample in samples)
    if peak <= 0:
        raise RuntimeError("No GPU utilization observed during inference")
    state = json.loads((ROOT / ".runtime/server/server-process.json").read_text())
    result = {"gpu_before": state["gpu_before"], "gpu_after_model_load": loaded,
              "peak_gpu_utilization_during_experiment_percent": peak,
              "samples": samples, "offloaded_layers": offload_matches,
              "server_log_evidence": [line for line in server_log.splitlines()
                 if any(word in line for word in ["CUDA0", "offloaded", "compute capability", "listening on"])],
              "run_directory": str(run_dir), "server_command": state["command"]}
    (ROOT / "docs/evidence/gpu-inference.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key not in {"samples", "server_command", "server_log_evidence"}}, indent=2))


if __name__ == "__main__":
    main()
