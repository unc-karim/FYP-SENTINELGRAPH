"""Record settings and package versions without harvesting credentials."""

import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path

from common.config.settings import ROOT, ExperimentSettings, ModelSettings
from common.logging.event_logger import WriteObserver, utc_now


def write_json(path: Path, data: dict, *, on_write: WriteObserver | None = None) -> None:
    contents = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    path.write_text(contents, encoding="utf-8", newline="\n" if on_write is not None else None)
    if on_write is not None:
        on_write(path, contents, False)


def build_run_metadata(run_id: str, experiment: ExperimentSettings, model: ModelSettings) -> dict:
    packages = ["requests", "pydantic", "PyYAML", "python-dotenv", "langgraph",
                "agent-framework-core", "opentelemetry-api", "opentelemetry-sdk", "torch"]
    return {
        "experiment_id": experiment.experiment_id, "run_id": run_id,
        "date_utc": utc_now(), "agent_id": experiment.agent_id,
        "python_version": platform.python_version(), "python_executable": sys.executable,
        "package_versions": {package: version(package) for package in packages},
        "model": model.name, "model_repository": model.repository,
        "model_revision": model.revision, "model_artifact": model.artifact,
        "model_sha256": model.sha256, "model_local_path": str(ROOT / model.local_path),
        "server": "llama.cpp", "server_version_configured": model.server_version,
        "server_url": model.base_url, "framework": None,
        "generation_settings": model.model_dump(include={"temperature", "seed", "max_tokens", "enable_thinking"}),
        "server_settings_configured": model.model_dump(include={"context_size", "parallel_requests", "gpu_device", "gpu_layers"}),
        "experiment_settings": experiment.model_dump(), "inference_transport": "HTTP loopback only",
    }
