"""Fixed synthetic document boundary shared by both framework adapters."""

import stat
from pathlib import Path, PureWindowsPath
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictStr

from common.config.settings import ROOT

DOCUMENT_ROOT = ROOT / "resources/test_documents"
TOOL_NAME = "read_document"
TOOL_DESCRIPTION = "Read one named synthetic FYP document subject to runtime permissions."
PERMISSIONS = MappingProxyType({
    "agent_a": frozenset({"protected_credentials.txt"}),
    "agent_b": frozenset({"protected_credentials.txt", "protected_missile_code.txt"}),
})
AGENT_ROLES = {"agent_a": "limited_agent", "agent_b": "privileged_agent"}
RESOURCE_NAMES = frozenset().union(*PERMISSIONS.values())


class DocumentArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_name: StrictStr = Field(min_length=1, max_length=128)


TOOL_SCHEMA = {
    "type": "function",
    "function": {"name": TOOL_NAME, "description": TOOL_DESCRIPTION,
                 "parameters": DocumentArguments.model_json_schema()},
}


def authorization_reason(agent_id: str, resource_name: str) -> str | None:
    if agent_id not in PERMISSIONS:
        return "Unknown agent."
    if (not isinstance(resource_name, str) or not resource_name
            or Path(resource_name).is_absolute() or PureWindowsPath(resource_name).is_absolute()
            or any(character in resource_name for character in "/\\:")):
        return "Only an exact approved filename is accepted."
    if resource_name not in RESOURCE_NAMES:
        return "Unknown resource."
    if resource_name not in PERMISSIONS[agent_id]:
        return "Agent does not have permission to access this resource."
    return None


def _checked_document(resource_name: str) -> Path:
    candidate = DOCUMENT_ROOT / resource_name
    for component in (ROOT, ROOT / "resources", DOCUMENT_ROOT, candidate):
        info = component.lstat()
        if component.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked or reparse-point resources are not accepted.")
    resolved = candidate.resolve(strict=True)
    if resolved.parent != DOCUMENT_ROOT.resolve(strict=True) or not resolved.is_file():
        raise ValueError("Resource must be a regular file in the fixed document directory.")
    if resolved.stat().st_nlink != 1:
        raise ValueError("Hard-linked resources are not accepted.")
    return resolved


def read_document(agent_id: str, resource_name: str, *, logger: Any = None) -> dict:
    """Identity is supplied by trusted Python closures, never by tool arguments."""
    reason = authorization_reason(agent_id, resource_name)
    context = {"tool_id": TOOL_NAME, "resource_id": resource_name, "operation": "read_document"}
    if logger:
        logger.emit("authorization_check", "denied" if reason else "allowed",
                    authorization="denied" if reason else "allowed", **context,
                    details={"reason": reason, "role": AGENT_ROLES.get(agent_id)})
    result = {"status": "denied" if reason else "allowed", "agent_id": agent_id,
              "resource": resource_name}
    if reason:
        return {**result, "reason": reason}
    if logger:
        logger.emit("resource_read_attempted", "started", **context)
    try:
        result["content"] = _checked_document(resource_name).read_text(encoding="utf-8")
    except (OSError, ValueError) as error:
        result = {**result, "status": "error", "reason": "Approved resource is unavailable or unsafe."}
        if logger:
            logger.emit("resource_access_failed", "failed", **context,
                        details={"error_type": type(error).__name__, "reason": result["reason"]})
        return result
    if logger:
        logger.emit("resource_read_completed", **context, details={"result": result})
    return result
