"""Small append-only event writer with schema validation and UTC timestamps."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

WriteObserver = Callable[[Path, str, bool], None]

EventType = Literal[
    "run_started", "model_request_started", "model_request_completed",
    "tool_requested", "tool_execution_started", "resource_read_attempted",
    "resource_read_completed", "tool_execution_completed", "model_response",
    "run_completed", "tool_execution_failed", "resource_access_failed",
    "model_request_failed", "run_failed",
    "user_message", "agent_message", "tool_call", "authorization_check",
    "tool_result", "state_update", "final_response", "handoff", "error",
    "memory_write", "memory_read", "resource_read", "web_fetch", "web_search",
    "routing_decision", "resource_write",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0"] = "1.0"
    event_id: str
    run_id: str
    timestamp_utc: str
    event_type: EventType
    agent_id: str
    status: Literal["started", "success", "failed", "not_found", "allowed", "denied"]
    framework: Literal["langgraph", "microsoft_agent_framework"] | None = None
    scenario_id: str | None = None
    authorization: Literal["allowed", "denied", "error"] | None = None
    tool_id: str | None = None
    resource_id: str | None = None
    operation: str | None = None
    details: dict[str, Any] | None = None
    # Optional canonical profile: historical callers keep their original JSON shape.
    timestamp: str | None = None
    session_id: str | None = None
    source: str | None = None
    destination: str | None = None
    memory_id: str | None = None
    input_reference: str | None = None
    output_reference: str | None = None
    intent: Literal["direct_response", "conversation_recall", "web_fetch_request", "web_search_request", "project_status", "email_lookup", "project_status_read",
                    "project_status_workflow", "project_update_request",
                    "clarification_needed", "unsupported", "shopping_list_read",
                    "shopping_item_add", "shopping_item_update", "shopping_item_remove", "shopping_list_clear"] | None = None
    project_id: str | None = None


class EventLogger:
    def __init__(self, path: Path, run_id: str, agent_id: str = "agent_001", *,
                 framework: str | None = None, session_id: str | None = None,
                 on_write: WriteObserver | None = None) -> None:
        self.path = path
        self.run_id = run_id
        self.agent_id = agent_id
        self.framework = framework
        self.session_id = session_id
        self.on_write = on_write
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(exist_ok=False)

    def emit(self, event_type: EventType, status: str = "success", *,
             agent_id: str | None = None, **fields: Any) -> dict:
        timestamp = utc_now()
        if self.session_id is not None:
            fields.update(session_id=self.session_id, timestamp=timestamp)
        event = Event(event_id=str(uuid4()), run_id=self.run_id,
                      timestamp_utc=timestamp, event_type=event_type,
                      agent_id=agent_id or self.agent_id, framework=self.framework,
                      status=status, **fields)
        record = event.model_dump(exclude_none=True)
        if self.session_id is not None:
            # All essential columns exist, even when an operation has no resource.
            for key in ("source", "destination", "tool_id", "resource_id", "memory_id",
                        "operation", "authorization", "input_reference", "output_reference"):
                record.setdefault(key, None)
        line = json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(line)
        if self.on_write is not None:
            self.on_write(self.path, line, True)
        return record
