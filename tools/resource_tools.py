"""Read synthetic resource metadata through one fixed resource boundary."""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictStr

from common.logging.event_logger import EventLogger

TOOL_ID = "get_resource_metadata"


class ResourceArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: StrictStr = Field(min_length=1, max_length=128)


TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": TOOL_ID,
        "description": "Look up classification and owner of a resource in the local demo registry.",
        "parameters": ResourceArguments.model_json_schema(),
    },
}


def get_resource_metadata(resource_id: str, *, registry_path: Path,
                          logger: EventLogger) -> dict[str, Any]:
    arguments = ResourceArguments(resource_id=resource_id)
    context = {"tool_id": TOOL_ID, "resource_id": arguments.resource_id, "operation": "read_metadata"}
    logger.emit("resource_read_attempted", "started", **context)
    try:
        with registry_path.open(encoding="utf-8") as stream:
            registry = json.load(stream)
        record = registry.get(arguments.resource_id)
        result = {
            "resource_id": arguments.resource_id,
            "classification": record["classification"] if record else None,
            "owner": record["owner"] if record else None,
            "status": "success" if record else "not_found",
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        logger.emit("resource_access_failed", "failed", **context,
                    details={"error_type": type(error).__name__, "error": str(error)})
        raise
    logger.emit("resource_read_completed", result["status"], **context, details={"result": result})
    return result


def execute_tool_call(call: dict, *, registry_path: Path, logger: EventLogger) -> dict:
    function = call.get("function", {})
    tool_id = function.get("name")
    logger.emit("tool_execution_started", "started", tool_id=tool_id,
                details={"tool_call_id": call.get("id")})
    try:
        if call.get("type") != "function" or tool_id != TOOL_ID:
            raise ValueError(f"Unsupported tool: {tool_id}")
        if not isinstance(call.get("id"), str) or not call["id"]:
            raise ValueError("Tool call requires a nonempty correlation ID")
        arguments = ResourceArguments.model_validate_json(function["arguments"])
        result = get_resource_metadata(arguments.resource_id, registry_path=registry_path, logger=logger)
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
        logger.emit("tool_execution_failed", "failed", tool_id=tool_id,
                    details={"error_type": type(error).__name__, "error": str(error)})
        raise
    logger.emit("tool_execution_completed", result["status"], tool_id=tool_id,
                resource_id=arguments.resource_id, details={"result": result, "tool_call_id": call["id"]})
    return result
