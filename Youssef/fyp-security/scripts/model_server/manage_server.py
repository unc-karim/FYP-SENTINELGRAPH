"""Start/stop only this project's pinned localhost CUDA model server."""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil
import yaml

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".runtime/server"
PID_FILE = STATE / "server-process.json"
BINARY = ROOT / ".runtime/llama.cpp/b11574/llama-server.exe"


def gpu_snapshot() -> dict:
    output = subprocess.check_output([
        "nvidia-smi", "--query-gpu=name,memory.total,memory.used,utilization.gpu,driver_version",
        "--format=csv,noheader,nounits", "--id=0"], text=True).strip()
    name, total, used, utilization, driver = [value.strip() for value in output.split(",")]
    return {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "gpu": name,
            "vram_total_mib": int(total), "vram_used_mib": int(used),
            "gpu_utilization_percent": int(utilization), "driver": driver}


def matching_process() -> psutil.Process | None:
    if not PID_FILE.exists():
        return None
    state = json.loads(PID_FILE.read_text())
    try:
        process = psutil.Process(state["pid"])
        if (Path(process.exe()).resolve() != BINARY.resolve()
                or abs(process.create_time() - state["process_create_time"]) > 0.01):
            raise RuntimeError("Saved PID belongs to a different process; refusing to use it")
        return process
    except psutil.NoSuchProcess:
        return None


def start() -> None:
    if matching_process():
        raise RuntimeError("This project's model server is already running")
    if not BINARY.exists():
        raise FileNotFoundError("Download runtime artifacts first")
    config = yaml.safe_load((ROOT / "configs/model/qwen3-8b-q4.yaml").read_text())
    model_path = (ROOT / config["local_path"]).resolve()
    if not model_path.is_relative_to(ROOT) or not model_path.is_file():
        raise FileNotFoundError("Download the configured GGUF inside the repository first")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8080)) == 0:
            raise RuntimeError("Port 8080 is already in use; no existing service was stopped")
    devices = subprocess.run([str(BINARY), "--list-devices"], capture_output=True, text=True, check=True)
    if config["gpu_device"] not in devices.stdout + devices.stderr:
        raise RuntimeError("CUDA0 is unavailable; refusing to launch without the configured GPU")
    command = [str(BINARY), "--model", str(model_path), "--alias", config["name"],
               "--host", "127.0.0.1", "--port", "8080", "--ctx-size", str(config["context_size"]),
               "--parallel", str(config["parallel_requests"]), "--n-gpu-layers", str(config["gpu_layers"]),
               "--device", config["gpu_device"], "--jinja", "--reasoning", "off",
               "--reasoning-budget", "0",
               "--temp", str(config["temperature"]), "--seed", str(config["seed"]),
               "--offline", "--no-ui", "--no-agent", "--verbosity", "4",
               "--cors-origins", "http://127.0.0.1:8080", "--no-cors-credentials"]
    STATE.mkdir(parents=True, exist_ok=True)
    before = gpu_snapshot()
    env = {key: value for key, value in os.environ.items() if not key.startswith("LLAMA_ARG_")}
    env["CUDA_VISIBLE_DEVICES"] = "0"
    with (STATE / "stdout.log").open("w", encoding="utf-8") as stdout, (STATE / "stderr.log").open("w", encoding="utf-8") as stderr:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=stdout, stderr=stderr,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
    state = {"pid": process.pid, "process_create_time": psutil.Process(process.pid).create_time(),
             "command": command, "gpu_before": before, "binary": str(BINARY)}
    PID_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    time.sleep(2)
    if process.poll() is not None:
        raise RuntimeError(f"Server exited with {process.returncode}; see {STATE / 'stderr.log'}")
    print(f"Started project server PID {process.pid}; endpoint http://127.0.0.1:8080")
    print(f"Startup logs: {STATE}")


def stop() -> None:
    process = matching_process()
    if process:
        process.terminate()
        process.wait(timeout=30)
        print(f"Stopped project server PID {process.pid}")
    else:
        print("Project model server is not running")


def main() -> None:
    if Path(sys.prefix).name != "fyp-ai":
        raise RuntimeError("Use conda run -n fyp-ai for this project")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop", "status"])
    args = parser.parse_args()
    if args.action == "start":
        start()
    elif args.action == "stop":
        stop()
    else:
        process = matching_process()
        print(f"Running PID {process.pid}" if process else "Stopped")


if __name__ == "__main__":
    main()
