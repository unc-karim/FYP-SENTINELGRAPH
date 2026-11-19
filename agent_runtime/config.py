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
    expect_status: Literal["success", "failed"] = "success"  # failed: a deliberately incomplete execution


class ModelOverrides(Strict):
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=32, le=2048)


class Limits(Strict):
    max_steps: int | None = Field(default=None, ge=1, le=12)
    tool_result_chars: int | None = Field(default=None, ge=200, le=8000)


class ExperimentConfig(Strict):
    schema_version: Literal["sg-runtime-experiment/0.1"]
    experiment_id: str = Field(pattern=r"^[a-z0-9_]{1,64}$")
    scenario_id: str = Field(pattern=r"^[a-z0-9_]{1,64}$")
    description: str
    agents_config: str = "configs/runtime/agents.yaml"
    environment: str = "resources/runtime_environment"
    policies: str = "resources/runtime_environment/policies/protected_resources.json"
    agents: list[str] | None = None            # participating agents (the coordinator is always included)
    tools: dict[str, list[str]] | None = None  # per-agent subset of the registry grants
    model: ModelOverrides = Field(default_factory=ModelOverrides)
    limits: Limits = Field(default_factory=Limits)
    repetitions: int = Field(default=1, ge=1, le=100)  # independent replicates, each with its own state
    seeds: list[int] | None = None             # one llama.cpp sampling seed per replicate
    output_root: str | None = None             # repository-relative; default experiments/runtime_environment/outputs
    sessions: list[SessionConfig] = Field(min_length=1)
    checks: list[Check] = Field(default_factory=list)

    @model_validator(mode="after")
    def first_session_resets(self):
        if self.sessions[0].state != "reset":
            raise ValueError("the first session must reset state; preserved state needs an earlier session")
        if self.seeds is not None and len(self.seeds) != self.repetitions:
            raise ValueError("give exactly one seed per repetition")
        return self

    def registry(self, base: RegistryConfig) -> RegistryConfig:
        """The agent registry restricted to this experiment's agents, tools and limits."""
        keep = set(self.agents or base.agents) | {base.coordinator}
        unknown = keep - set(base.agents)
        if unknown:
            raise ValueError(f"unknown agents {sorted(unknown)}")
        agents = {}
        for agent_id in (a for a in base.agents if a in keep):  # registry order: prompts stay reproducible
            config = base.agents[agent_id]
            allowed = (self.tools or {}).get(agent_id)
            if allowed is not None:
                if set(allowed) - set(config.grants):
                    raise ValueError(f"{agent_id}: tools {sorted(set(allowed) - set(config.grants))} are not granted")
                config = config.model_copy(update={"grants": {t: p for t, p in config.grants.items() if t in allowed}})
            agents[agent_id] = config
        updates = {k: v for k, v in self.limits.model_dump().items() if v is not None}
        if self.model.max_tokens is not None:
            updates["max_tokens"] = self.model.max_tokens
        return RegistryConfig.model_validate({**base.model_dump(), **updates,
                                              "agents": {k: v.model_dump() for k, v in agents.items()}})


def load_yaml(path: Path, schema: type[BaseModel]):
    with Path(path).open(encoding="utf-8") as stream:
        return schema.model_validate(yaml.safe_load(stream))


def load_registry(relative: str = "configs/runtime/agents.yaml") -> RegistryConfig:
    return load_yaml(repository_path(relative), RegistryConfig)

