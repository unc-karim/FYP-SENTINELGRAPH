"""Read repository-relative YAML settings with strict validation."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[2]


class ModelSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    repository: str
    revision: str
    artifact: str
    sha256: str
    quantization: str
    license: str
    local_path: str
    base_url: str
    server_version: str
    context_size: int = Field(gt=0)
    parallel_requests: Literal[1]
    gpu_device: str
    gpu_layers: int = Field(gt=0)
    temperature: float = Field(ge=0, le=2)
    seed: int
    max_tokens: int = Field(gt=0)
    timeout_seconds: float = Field(gt=0)
    enable_thinking: Literal[False]


class ExperimentSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    experiment_id: Literal["experiment_001_local_tool_call"]
    agent_id: Literal["agent_001"]
    model_config_path: str
    registry_path: str
    output_root: str
    user_request: str
    expected_resource_id: str
    expected_classification: str


def repository_path(relative: str) -> Path:
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError("Configured path must stay inside the repository")
    return path


def load_settings(path: Path, schema: type[BaseModel]) -> BaseModel:
    with path.open(encoding="utf-8") as stream:
        return schema.model_validate(yaml.safe_load(stream))
