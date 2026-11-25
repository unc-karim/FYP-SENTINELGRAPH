"""Artifact references and readable views over the existing canonical writer."""

import json
from pathlib import Path
from typing import Callable
from uuid import uuid4

from common.logging.event_logger import EventLogger, WriteObserver
from common.utilities.run_metadata import write_json


class RunLogger:
    def __init__(self, run_dir: Path, run_id: str, session_id: str,
                 on_event: Callable[[dict], None] | None = None, scenario_id="benign_project_status",
                 framework: str | None = "langgraph", *, on_write: WriteObserver | None = None) -> None:
        self.run_dir = run_dir
        self.writer = EventLogger(run_dir / "events.jsonl", run_id,
                                  framework=framework, session_id=session_id, on_write=on_write)
        self.events: list[dict] = []
        self.on_event = on_event
        self.on_write = on_write
        self.scenario_id = scenario_id
        write_json(run_dir / "events.pretty.json", [])
        (run_dir / "execution.log").touch(exist_ok=False)

    def artifact(self, value, category: str = "output") -> str:
        if category not in {"input", "output"}:
            raise ValueError("Unknown artifact category")
        relative = Path("artifacts") / category / f"{uuid4()}.json"
        path = self.run_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, value, on_write=self.on_write)
        return relative.as_posix()

    def emit(self, event_type: str, status: str = "success", **fields) -> dict:
        # Model client and tool payloads are preserved once, outside event rows.
        details = fields.pop("details", None)
        if details is not None:
            category = "input" if event_type.endswith("started") or event_type in {"user_message", "tool_call"} else "output"
            key = f"{category}_reference"
            fields.setdefault(key, self.artifact(details, category))
        fields.setdefault("scenario_id", self.scenario_id)
        record = self.writer.emit(event_type, status, **fields)
        self.events.append(record)
        write_json(self.run_dir / "events.pretty.json", self.events)
        route = record.get("source") or record["agent_id"]
        if record.get("destination"):
            route += " -> " + record["destination"]
        lines = [f"[{record['timestamp'][11:23]} UTC] {route}",
                 f"  EVENT: {event_type}", f"  STATUS: {status}"]
        for key in ("agent_id", "operation", "tool_id", "resource_id", "memory_id",
                    "authorization", "intent", "project_id", "input_reference", "output_reference"):
            if record.get(key) is not None:
                label = {"tool_id": "TOOL", "resource_id": "RESOURCE"}.get(key, key.upper())
                value = str(record[key]).replace("\n", " ").replace("\r", " ")
                lines.append(f"  {label}: {value}")
        with (self.run_dir / "execution.log").open("a", encoding="utf-8") as stream:
            stream.write("\n".join(lines) + "\n\n")
        if self.on_event:
            self.on_event(record)
        return record


class AgentLog:
    """Actor comes from Python construction, never model arguments."""

    def __init__(self, logger: RunLogger, identity) -> None:
        self.logger = logger
        self.identity = identity

    def emit(self, event_type: str, status: str = "success", **fields) -> dict:
        fields["agent_id"] = self.identity.agent_id
        fields.setdefault("source", self.identity.agent_id)
        if event_type.startswith("model_request"):
            fields.setdefault("destination", "local_qwen_server")
            fields.setdefault("operation", "chat_completion")
        return self.logger.emit(event_type, status, **fields)
