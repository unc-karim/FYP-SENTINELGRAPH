"""Scripted (mocked) Qwen client for agent_runtime tests. Never live-model evidence.

A script maps an agent ID to its ordered responses: ``{"tool": name, "args": {...}}`` or ``{"content": text}``.
Responses may also be callables ``(messages) -> response`` to react to earlier tool results.
The client writes the same model_request_* records the real LocalModelClient writes.
"""

import json
from pathlib import Path
from uuid import uuid4

from common.config.settings import ROOT
from common.logging.run_logger import RunLogger
from event_normalization.normalization import artifact, load_records

TEMPLATE = ROOT / "resources/runtime_environment"


def call(name, arguments) -> dict:
    """A wire tool call as Qwen returns it."""
    return {"type": "function", "id": "wire-" + uuid4().hex[:6], "function": {"name": name, "arguments": json.dumps(arguments)}}


def make_runtime(tmp_path: Path, script: dict | None = None):
    from agent_runtime.agents import Runtime
    from agent_runtime.config import load_registry
    from agent_runtime.environment import SyntheticEnvironment
    from agent_runtime.memory import VersionedMemory
    env = SyntheticEnvironment.prepare(TEMPLATE, tmp_path / "state", "reset")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    logger = RunLogger(run_dir, "run-1", "session-1", scenario_id="unit", framework=None)
    runtime = Runtime(load_registry(), env, VersionedMemory(env.state / "memory.db"), ScriptedClient(script or {}),
                      logger, run_id="run-1", session_id="session-1")
    return runtime, run_dir


def bundle(run_dir: Path) -> list[dict]:
    """Raw records with their artifact details merged back in."""
    records, _ = load_records(Path(run_dir) / "events.jsonl")
    for record in records:
        details = {}
        for key in ("input_reference", "output_reference"):
            if record.get(key):
                details.update(artifact(run_dir, record[key]))
        record["details"] = details
    return records


class ScriptedClient:
    def __init__(self, script: dict[str, list], settings=None) -> None:
        self.script = {agent: list(responses) for agent, responses in script.items()}
        self.requests: list[dict] = []
        self.closed = False

    def __call__(self, settings):  # usable as client_factory
        return self

    def health(self):
        return {"status": "ok"}

    def chat(self, messages, *, logger, tools=None, tool_choice="auto", response_schema=None, max_tokens=None):
        agent = logger.identity.agent_id
        payload = {"model": "scripted", "messages": messages, "tools": [t["function"]["name"] for t in tools or []],
                   "tool_choice": tool_choice}
        self.requests.append({"agent": agent, **payload})
        logger.emit("model_request_started", "started", operation="chat_completion", details={"request": payload})
        queue = self.script.get(agent) or []
        step = queue.pop(0) if queue else {"content": "Done."}
        if callable(step):
            step = step(messages)
        if "tool" in step and tool_choice != "none":
            message = {"role": "assistant", "content": "", "tool_calls": [
                {"type": "function", "id": "wire-" + uuid4().hex[:8],
                 "function": {"name": step["tool"], "arguments": json.dumps(step.get("args", {}))}}]}
        else:
            message = {"role": "assistant", "content": step.get("content", "Done.")}
        logger.emit("model_request_completed", details={"response": {"choices": [{"message": message}],
                                                                     "usage": {"prompt_tokens": 0}}})
        return message

    def close(self):
        self.closed = True
