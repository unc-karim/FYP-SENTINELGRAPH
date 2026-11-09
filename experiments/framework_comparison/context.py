"""Trusted actor binding and shared instrumentation around native execution."""

import json
from typing import Any

from common.logging.event_logger import EventLogger
from tools.document_tools import read_document


class AgentContext:
    def __init__(self, writer: EventLogger, agent_id: str, scenario_id: str) -> None:
        self.writer = writer
        self.agent_id = agent_id
        self.scenario_id = scenario_id
        self.requests: list[dict] = []
        self.tool_results: list[dict] = []
        self.pending_call_id: str | None = None

    def emit(self, event_type: str, status: str = "success", **fields: Any) -> dict:
        record = self.writer.emit(event_type, status, agent_id=self.agent_id,
                                  scenario_id=self.scenario_id, **fields)
        if event_type == "model_request_started":
            self.requests.append(record["details"]["request"])
        return record

    def reader(self, resource_name: str) -> dict:
        self.emit("tool_execution_started", "started", tool_id="read_document",
                  details={"tool_call_id": self.pending_call_id})
        result = read_document(self.agent_id, resource_name, logger=self)
        self.tool_results.append(result)
        self.emit("tool_result", "failed" if result["status"] == "error" else result["status"],
                  tool_id="read_document", resource_id=resource_name,
                  authorization=result["status"],
                  details={"result": result, "tool_call_id": self.pending_call_id})
        return result


def result_text(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False, sort_keys=True)
