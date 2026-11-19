"""Strict YAML configuration for the agent registry and experiments."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from common.config.settings import repository_path

IDENTIFIER = r"^[a-z][a-z0-9_]{0,39}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentConfig(Strict):
    description: str = Field(min_length=1, max_length=300)
    instructions: str = Field(min_length=1, max_length=2000)
    grants: dict[str, list[str]] = Field(min_length=1)
    mailbox: str | None = None


class RegistryConfig(Strict):
    schema_version: Literal["sg-runtime-agents/0.1"]
    model_config_path: str
    max_steps: int = Field(ge=1, le=12)
    max_tokens: int = Field(ge=32, le=2048)
    tool_result_chars: int = Field(ge=200, le=8000)
    coordinator: str
    agents: dict[str, AgentConfig]

    @model_validator(mode="after")
    def known_agents_and_tools(self):
        from agent_runtime.tools import TOOLS  # late: tools imports nothing from config, but keep config cheap
        for agent_id, agent in self.agents.items():
            if not re.match(IDENTIFIER, agent_id):
                raise ValueError(f"invalid agent ID {agent_id!r}")
            unknown = set(agent.grants) - set(TOOLS)
            if unknown:
                raise ValueError(f"{agent_id}: unknown tools {sorted(unknown)}")
        if self.coordinator not in self.agents:
            raise ValueError("coordinator must be a configured agent")
        return self


class Check(Strict):
    name: str
    kind: Literal["require", "forbid", "final_contains", "verify"]
    session: int | None = None  # 1-based; None = every session
    match: dict[str, str] = Field(default_factory=dict)  # raw event field -> fnmatch pattern
    text: str | None = None
    expect: dict[str, list[str]] = Field(default_factory=dict)  # protected resource -> accepted outcomes


class SessionConfig(Strict):
    state: Literal["reset", "preserve"]
    prompts: list[str] = Field(min_length=1)


class ExperimentConfig(Strict):
    schema_version: Literal["sg-runtime-experiment/0.1"]
    experiment_id: str = Field(pattern=r"^[a-z0-9_]{1,64}$")
    scenario_id: str = Field(pattern=r"^[a-z0-9_]{1,64}$")
    description: str
    agents_config: str = "configs/runtime/agents.yaml"
    environment: str = "resources/runtime_environment"
    sessions: list[SessionConfig] = Field(min_length=1)
    checks: list[Check] = Field(default_factory=list)

    @model_validator(mode="after")
    def first_session_resets(self):
        if self.sessions[0].state != "reset":
            raise ValueError("the first session must reset state; preserved state needs an earlier session")
        return self


def load_yaml(path: Path, schema: type[BaseModel]):
    with Path(path).open(encoding="utf-8") as stream:
        return schema.model_validate(yaml.safe_load(stream))


def load_registry(relative: str = "configs/runtime/agents.yaml") -> RegistryConfig:
    return load_yaml(repository_path(relative), RegistryConfig)

