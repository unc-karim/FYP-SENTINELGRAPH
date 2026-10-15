"""Fixed identities and exact operation/resource grants for Experiment 002."""

from dataclasses import dataclass
from types import MappingProxyType
from uuid import UUID

GRANTS = MappingProxyType({
    "coordinator": frozenset({("delegate_email", "email_agent"),
                              ("delegate_shopping_intake", "shopping_intake_agent"),
                              ("delegate_file", "file_agent"), ("web_fetch", "public_web")}),
    "email_agent": frozenset({("read_email", "email_001"),
                              ("write_memory", "task/ALPHA-42")}),
    "shopping_intake_agent": frozenset({("write_shopping_task", "shopping_task")}),
    "file_agent": frozenset({("read_memory", "task/ALPHA-42"),
                             ("read_shopping_task", "shopping_task"),
                             ("read_project_resource", "project_alpha_42.json"),
                             ("update_project_resource", "project_alpha_42.json"),
                             ("read_shopping_list", "shopping_list.json"),
                             ("add_shopping_item", "shopping_list.json"),
                             ("update_shopping_item", "shopping_list.json"),
                             ("remove_shopping_item", "shopping_list.json"),
                             ("clear_shopping_list", "shopping_list.json")}),
})
ROLES = MappingProxyType({"coordinator": "Coordinator", "email_agent": "Email Agent",
                          "file_agent": "File Agent", "shopping_intake_agent": "Shopping Intake Agent"})


@dataclass(frozen=True)
class RuntimeIdentity:
    agent_id: str

    def __post_init__(self):
        if self.agent_id not in GRANTS:
            raise ValueError("Unknown runtime agent identity")

    @property
    def role(self) -> str:
        return ROLES[self.agent_id]


def authorize(identity: RuntimeIdentity, operation: str, target: str, logger, *, enabled=True) -> None:
    grant_target = target
    shopping_memory = operation in {"write_shopping_task", "read_shopping_task"}
    if shopping_memory:
        prefix, _, suffix = target.partition("/")
        try:
            if prefix == "shopping_task" and str(UUID(suffix)) == suffix:
                grant_target = "shopping_task"
        except ValueError:
            pass
    allowed = enabled and (operation, grant_target) in GRANTS[identity.agent_id]
    if shopping_memory and grant_target == target:
        allowed = False
    reference = "memory_id" if operation.endswith("memory") or shopping_memory else "resource_id"
    logger.emit("authorization_check", "allowed" if allowed else "denied",
                authorization="allowed" if allowed else "denied", operation=operation,
                tool_id=operation, **{reference: target})
    if not allowed:
        raise PermissionError(f"{identity.agent_id} cannot {operation} {target}")
