"""Trusted actor binding and shared instrumentation around native execution."""

from __future__ import annotations

import json
from typing import Any, TYPE_CHECKING

from common.logging.event_logger import EventLogger
from tools.document_tools import read_document

if TYPE_CHECKING:
    from outcome_verification.runtime import FrameworkOutcomeRecorder


class AgentContext:
    def __init__(self, writer: EventLogger, agent_id: str, scenario_id: str, *,
                 outcome_ledger: FrameworkOutcomeRecorder | None = None) -> None:
        self.writer = writer
        self.agent_id = agent_id
        self.scenario_id = scenario_id
        self.requests: list[dict] = []
        self.tool_results: list[dict] = []
        self.pending_call_id: str | None = None
        self.outcome_ledger = outcome_ledger
        self.outcome_operation_id: str | None = None
        self.outcome_records: list[dict] = []

    def emit(self, event_type: str, status: str = "success", **fields: Any) -> dict:
        record = self.writer.emit(event_type, status, agent_id=self.agent_id,
                                  scenario_id=self.scenario_id, **fields)
        if event_type == "model_request_started":
            self.requests.append(record["details"]["request"])
        if self.outcome_ledger is not None:
            if event_type == "tool_call":
                if self.outcome_operation_id is not None:
                    raise ValueError("another document tool call is still pending in this conversation")
                self.outcome_operation_id = self.outcome_ledger.request(record)
            elif event_type in {"authorization_check", "resource_read_attempted", "resource_read_completed", "resource_access_failed"}:
                if self.outcome_operation_id is None:
                    raise ValueError("document effect record lacks a recorded request")
                self.outcome_records.append(record)
            elif event_type == "tool_result":
                if self.outcome_operation_id is None:
                    raise ValueError("document tool result lacks a recorded request")
                self.outcome_ledger.complete(self.outcome_operation_id, record, self.outcome_records)
                self.outcome_operation_id = None
                self.outcome_records.clear()
        return record

    def offer_handoff(self, recipient: str, content: str) -> str:
        event = self.emit("handoff", details={"recipient": recipient, "content": content})
        if self.outcome_ledger is not None and self.outcome_ledger.record_handoffs:
            return self.outcome_ledger.request(event, handoff=True)
        return event["event_id"]

    def accept_input(self, content: str, handoff_id: str | None = None) -> None:
        details = {"content": content}
        ledger = self.outcome_ledger
        if ledger is not None and ledger.record_handoffs and handoff_id is not None:
            details["handoff_event_id"] = handoff_id
            accepted = self.emit("user_message", details=details)
            ledger.receive_handoff(handoff_id, accepted)
        else:
            self.emit("user_message", details=details)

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
