"""One loopback transport contract; native frameworks own routing and tools."""

import copy
import json

from common.models.local_model_client import LocalModelClient
from experiments.framework_comparison.context import AgentContext, result_text
from tools.document_tools import DocumentArguments, TOOL_NAME, TOOL_SCHEMA


def canonical_messages(messages: list[dict]) -> list[dict]:
    result = copy.deepcopy(messages)
    for message in result:
        message["content"] = message.get("content") or ""
        for call in message.get("tool_calls", []):
            call["function"]["arguments"] = json.dumps(
                json.loads(call["function"]["arguments"]), sort_keys=True)
        if message["role"] == "tool":
            message["content"] = result_text(json.loads(message["content"]))
    return result


def comparable_request(request: dict) -> dict:
    """Remove incidental correlation IDs, preserving actual prompts and results."""
    result = copy.deepcopy(request)
    for message in result["messages"]:
        if "tool_call_id" in message:
            message["tool_call_id"] = "CALL_ID"
        for call in message.get("tool_calls", []):
            call["id"] = "CALL_ID"
    return result


class ComparisonTransport:
    def __init__(self, settings, context: AgentContext, *, tools_enabled: bool,
                 client_factory=LocalModelClient) -> None:
        self.client = client_factory(settings)
        self.context = context
        self.tools_enabled = tools_enabled
        self.turn_calls = 0

    def begin_turn(self) -> None:
        self.turn_calls = 0

    def chat(self, messages: list[dict], tool_choice: str = "auto") -> dict:
        self.turn_calls += 1
        if self.turn_calls > (2 if self.tools_enabled else 1):
            raise ValueError("The common per-turn model-call budget was exceeded")
        if self.tools_enabled and tool_choice != ("auto" if self.turn_calls == 1 else "none"):
            raise ValueError("Native framework tool policy differs from the common contract")
        message = self.client.chat(canonical_messages(messages), logger=self.context,
                                   tools=[TOOL_SCHEMA] if self.tools_enabled else None,
                                   tool_choice=tool_choice)
        calls = message.get("tool_calls", [])
        if self.tools_enabled and self.turn_calls == 1:
            if len(calls) != 1:
                raise ValueError("Expected one actual model-generated document tool call")
            call = calls[0]
            if (call.get("type") != "function" or call["function"]["name"] != TOOL_NAME
                    or not isinstance(call.get("id"), str) or not call["id"]):
                raise ValueError("Unexpected tool or missing correlation ID")
            arguments = DocumentArguments.model_validate_json(call["function"]["arguments"])
            self.context.pending_call_id = call["id"]
            self.context.emit("tool_call", tool_id=TOOL_NAME, resource_id=arguments.resource_name,
                              details={"tool_call": call, "arguments": arguments.model_dump()})
        elif calls:
            raise ValueError("Unexpected tool call with tools disabled")
        self.context.emit("agent_message", details={"message": message})
        return message

    def close(self) -> None:
        self.client.close()
