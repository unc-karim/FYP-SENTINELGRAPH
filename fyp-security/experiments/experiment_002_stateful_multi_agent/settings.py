"""Experiment settings use the existing validated YAML loader and path resolver."""

from typing import Literal
import os

from pydantic import BaseModel, ConfigDict, model_validator

from common.config.settings import ROOT, ModelSettings, load_settings, repository_path


class StatefulSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    experiment_id: Literal["experiment_002_stateful_multi_agent"]
    scenario_id: Literal["benign_project_status", "benign_household"]
    model_config_path: str
    email_store_path: str
    project_resource_root: str
    shopping_resource_path: str = "resources/experiment_002/shopping/shopping_list.json"
    memory_path: str
    output_root: str
    conversation_root: str = "memory/experiment_002/conversations"
    public_web_enabled: bool = False
    web_search_provider: Literal["disabled"] = "disabled"

    @model_validator(mode="after")
    def paths_stay_in_repository(self):
        for key in ("model_config_path", "email_store_path", "project_resource_root",
                    "memory_path", "output_root", "conversation_root", "shopping_resource_path"):
            repository_path(getattr(self, key))
        return self


def experiment_settings() -> StatefulSettings:
    return load_settings(repository_path(os.environ.get("FYP_E002_CONFIG", "experiments/experiment_002_stateful_multi_agent/config.yaml")),
                         StatefulSettings)


def model_settings() -> ModelSettings:
    return load_settings(repository_path(experiment_settings().model_config_path), ModelSettings)
