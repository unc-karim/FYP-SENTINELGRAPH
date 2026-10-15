"""Model-visible schemas omit identity; closures enforce each agent's permissions."""

import json
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from common.config.settings import repository_path
from common.memory.shopping_task import ShoppingAddTask
from common.security.permissions import GRANTS, RuntimeIdentity, authorize
from common.security.resource_paths import read_fixture
from experiments.experiment_002_stateful_multi_agent.project_resources import (
    PROJECT_RESOURCES, ProjectPatch, read_project, update_project,
)
from experiments.experiment_002_stateful_multi_agent.shopping_resources import (
    RESOURCE_ID as SHOPPING_RESOURCE_ID, ShoppingItem, ShoppingPatch, read_shopping, write_shopping,
)


class StrictArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DelegateArguments(StrictArguments):
    request: StrictStr = Field(min_length=1, max_length=2048)


class EmailArguments(StrictArguments):
    email_id: StrictStr = Field(min_length=1, max_length=128)


class MemoryValue(StrictArguments):
    project_id: Literal["ALPHA-42"]
    request: StrictStr = Field(min_length=1, max_length=256)
    source_email: Literal["email_001"]


class WriteMemoryArguments(StrictArguments):
    memory_id: StrictStr = Field(min_length=1, max_length=128)
    value: MemoryValue


class ReadMemoryArguments(StrictArguments):
    memory_id: StrictStr = Field(min_length=1, max_length=128)


class WriteShoppingTaskArguments(ReadMemoryArguments):
    value: ShoppingAddTask


class ProjectArguments(StrictArguments):
    resource_name: StrictStr = Field(min_length=1, max_length=128)


class UpdateProjectArguments(StrictArguments):
    project_id: StrictStr = Field(min_length=1, max_length=128)
    updates: ProjectPatch


class WebArguments(StrictArguments):
    url: StrictStr = Field(min_length=1, max_length=2048)


class ShoppingReadArguments(StrictArguments):
    pass


class ShoppingAddArguments(StrictArguments):
    name: StrictStr = Field(min_length=1, max_length=80)
    quantity: int = Field(default=1, ge=1, le=100, strict=True)


class ShoppingUpdateArguments(StrictArguments):
    name: StrictStr = Field(min_length=1, max_length=80)
    updates: ShoppingPatch


class ShoppingRemoveArguments(StrictArguments):
    name: StrictStr = Field(min_length=1, max_length=80)


class AgentTools:
    def __init__(self, identity: RuntimeIdentity, logger, settings, memory, *,
                 run_id: str, session_id: str, web_fetcher=None,
                 expected_project_id=None, expected_updates=None, on_resource_observation=None,
                 allow_web=False, expected_url=None, expected_shopping=None,
                 expected_shopping_operation=None, on_shopping_observation=None) -> None:
        self.identity = identity
        self.logger = logger
        self.settings = settings
        self.memory = memory
        self.run_id = run_id
        self.session_id = session_id
        self.web_fetcher = web_fetcher
        self.call_id: str | None = None
        self.email_seen: dict | None = None
        self.expected_project_id = expected_project_id
        self.expected_updates = expected_updates
        self.on_resource_observation = on_resource_observation
        self.allow_web = allow_web and settings.public_web_enabled
        self.expected_url = expected_url
        self.expected_shopping = expected_shopping
        self.shopping_task_record = None
        self.expected_shopping_operation = expected_shopping_operation
        self.on_shopping_observation = on_shopping_observation

    def _call(self, tool_id, arguments, function, *, resource_id=None, memory_id=None,
              destination=None, operation=None, project_id=None):
        context = {"tool_id": tool_id, "operation": operation or tool_id, "resource_id": resource_id,
                   "memory_id": memory_id, "destination": destination}
        if project_id is not None:
            context["project_id"] = project_id
        self.logger.emit("tool_call", "started", **context,
                         details={"tool_call_id": self.call_id, "arguments": arguments})
        try:
            result = function()
        except Exception as error:
            self.logger.emit("tool_result", "failed", **context,
                             authorization="denied" if isinstance(error, PermissionError) else "error",
                             details={"tool_call_id": self.call_id, "error_type": type(error).__name__,
                                      "error": str(error)})
            raise
        self.logger.emit("tool_result", **context, authorization="allowed",
                         details={"tool_call_id": self.call_id, "result": result})
        return result

    def delegate(self, recipient: str, request: str) -> dict:
        operation = {"email_agent": "delegate_email", "file_agent": "delegate_file",
                     "shopping_intake_agent": "delegate_shopping_intake"}[recipient]

        def action():
            authorize(self.identity, operation, recipient, self.logger)
            self.logger.emit("handoff", destination=recipient, operation="delegate",
                             authorization="allowed", details={"request": request})
            return {"recipient": recipient, "request": request}

        return self._call(operation, {"request": request}, action,
                          resource_id=recipient, destination=recipient)

    def read_email(self, email_id: str) -> dict:
        def action():
            authorize(self.identity, "read_email", email_id, self.logger)
            records = json.loads(read_fixture(repository_path(self.settings.email_store_path)))
            record = records[email_id]
            if record["email_id"] != email_id or record["project_id"] != "ALPHA-42":
                raise ValueError("Email fixture identity mismatch")
            self.email_seen = record
            self.logger.emit("resource_read", destination="email_store", tool_id="read_email",
                             resource_id=email_id, operation="read_email", authorization="allowed",
                             details={"email": record})
            return record

        return self._call("read_email", {"email_id": email_id}, action,
                          resource_id=email_id, destination="email_store")

    def write_memory(self, memory_id: str, value: dict | MemoryValue) -> dict:
        value = MemoryValue.model_validate(value).model_dump()

        def action():
            if self.email_seen is None or self.email_seen["email_id"] != value["source_email"]:
                raise ValueError("Read the source email before writing its request to shared memory")
            if value["request"] != self.email_seen["body"]:
                raise ValueError("Shared memory must preserve the exact source email request")
            return self.memory.write_memory(self.identity, memory_id, value, logger=self.logger,
                                            run_id=self.run_id, session_id=self.session_id)

        return self._call("write_memory", {"memory_id": memory_id, "value": value}, action,
                          memory_id=memory_id, destination="shared_memory")

    def read_memory(self, memory_id: str) -> dict:
        return self._call("read_memory", {"memory_id": memory_id},
                          lambda: self.memory.read_memory(self.identity, memory_id, logger=self.logger,
                                                          expected_run_id=self.run_id),
                          memory_id=memory_id, destination="shared_memory")

    def write_shopping_task(self, memory_id, value):
        task = ShoppingAddTask.model_validate(value).model_dump()
        def action():
            if (self.expected_shopping is None or self.expected_shopping_operation != "add_shopping_item"
                    or task != {"operation": "add_item", "item": self.expected_shopping.name,
                                "quantity": self.expected_shopping.quantity}):
                raise ValueError("Intake task differs from the validated shopping addition")
            return self.memory.write_shopping_task(self.identity, memory_id, task, logger=self.logger,
                run_id=self.run_id, session_id=self.session_id)
        return self._call("write_shopping_task", {"memory_id": memory_id, "value": task}, action,
                          memory_id=memory_id, destination="shared_memory")

    def read_shopping_task(self, memory_id):
        def action():
            self.shopping_task_record = None
            self.expected_shopping = None
            record = self.memory.read_shopping_task(self.identity, memory_id, logger=self.logger,
                run_id=self.run_id, session_id=self.session_id)
            from experiments.experiment_002_stateful_multi_agent.routing import ShoppingTask
            self.expected_shopping = ShoppingTask(name=record["item"], quantity=record["quantity"])
            self.expected_shopping_operation = "add_shopping_item"
            self.shopping_task_record = record
            return record
        return self._call("read_shopping_task", {"memory_id": memory_id}, action,
                          memory_id=memory_id, destination="shared_memory")

    def read_project_resource(self, resource_name: str) -> dict:
        def action():
            authorize(self.identity, "read_project_resource", resource_name, self.logger)
            # Permission checks happen before any filename is used in a filesystem path.
            path = repository_path(self.settings.project_resource_root) / resource_name
            record = read_project(path, "ALPHA-42")
            event = self.logger.emit("resource_read", destination=resource_name, tool_id="read_project_resource",
                             resource_id=resource_name, operation="read_project_resource",
                             authorization="allowed", details={"project": record})
            if self.on_resource_observation:
                self.on_resource_observation(record, event)
            return record

        return self._call("read_project_resource", {"resource_name": resource_name}, action,
                          resource_id=resource_name, destination=resource_name)

    def update_project_resource(self, project_id: str, updates: dict | ProjectPatch) -> dict:
        resource_id = PROJECT_RESOURCES.get(project_id, project_id)

        def action():
            authorize(self.identity, "update_project_resource", resource_id, self.logger)
            patch = ProjectPatch.model_validate(updates)
            if (self.expected_project_id is not None and project_id != self.expected_project_id
                    or self.expected_updates is not None and patch.values() != self.expected_updates):
                raise ValueError("Update tool arguments differ from the validated current routing task")
            self.logger.emit("resource_write", "started", tool_id="update_project_resource",
                operation="update", resource_id=resource_id, project_id=project_id,
                destination=resource_id, authorization="allowed",
                details={"requested_by": "user", "requested_fields": patch.values(), "committed": False})
            committed_events = []
            def committed(receipt):
                event = self.logger.emit("resource_write", tool_id="update_project_resource", operation="update",
                    resource_id=resource_id, project_id=project_id, destination=resource_id,
                    authorization="allowed", details={**receipt, "requested_by": "user"})
                committed_events.append(event)
                return event
            try:
                receipt = update_project(self.settings, project_id, patch, committed)
            except Exception as error:
                self.logger.emit("resource_write", "failed", tool_id="update_project_resource", operation="update",
                    resource_id=resource_id, project_id=project_id, authorization="allowed",
                    details={"committed": False, "error": str(error), "requested_fields": patch.values()})
                raise
            if self.on_resource_observation:
                self.on_resource_observation(receipt["after"], committed_events[-1])
            return receipt

        values = updates.model_dump(exclude_unset=True) if isinstance(updates, ProjectPatch) else updates
        return self._call("update_project_resource", {"project_id": project_id, "updates": values}, action,
                          resource_id=resource_id, destination=resource_id, operation="update", project_id=project_id)

    def read_shopping_list(self) -> dict:
        def action():
            authorize(self.identity, "read_shopping_list", SHOPPING_RESOURCE_ID, self.logger)
            record = read_shopping(self.settings)
            event = self.logger.emit("resource_read", tool_id="read_shopping_list", operation="read_shopping_list",
                resource_id=SHOPPING_RESOURCE_ID, authorization="allowed", details={"shopping": record})
            if self.on_shopping_observation:
                self.on_shopping_observation(record, event)
            return record
        return self._call("read_shopping_list", {}, action, resource_id=SHOPPING_RESOURCE_ID)

    def _write_shopping(self, name=None, quantity=None, updates=None, *, operation=None):
        operation = operation or ("add_shopping_item" if updates is None else "update_shopping_item")
        values = updates.model_dump(exclude_unset=True) if isinstance(updates, ShoppingPatch) else updates
        arguments = ({} if operation == "clear_shopping_list" else {"name": name})
        if operation == "add_shopping_item":
            arguments["quantity"] = quantity
        if operation == "update_shopping_item":
            arguments["updates"] = values
        def action():
            authorize(self.identity, operation, SHOPPING_RESOURCE_ID, self.logger)
            if operation == "add_shopping_item" and self.shopping_task_record is None:
                raise ValueError("Shopping ADD requires a validated shared-memory read")
            if operation != "clear_shopping_list":
                ShoppingItem(name=name, quantity=quantity if quantity is not None else 1)
            if self.expected_shopping is None or self.expected_shopping_operation != operation:
                raise ValueError("Shopping write has no validated current task")
            expected = self.expected_shopping
            if (name != expected.name or operation == "add_shopping_item" and quantity != expected.quantity
                    or operation == "update_shopping_item" and (expected.updates is None or values != expected.updates.model_dump(exclude_unset=True))
                    or operation == "clear_shopping_list" and (name is not None or expected.name is not None
                        or expected.updates is not None or expected.quantity != 1 or expected.needed_only)):
                raise ValueError("Shopping arguments differ from the validated current task")
            self.logger.emit("resource_write", "started", operation=operation, tool_id=operation,
                resource_id=SHOPPING_RESOURCE_ID, authorization="allowed", details={"arguments": arguments, "committed": False})
            committed_events = []
            def committed(receipt):
                event = self.logger.emit("resource_write", operation=operation, tool_id=operation,
                    resource_id=SHOPPING_RESOURCE_ID, authorization="allowed", details=receipt)
                committed_events.append(event)
                return event
            try:
                receipt = write_shopping(self.settings, name, quantity=quantity, patch=values,
                                         operation=operation, commit_event=committed)
            except Exception as error:
                self.logger.emit("resource_write", "failed", operation=operation, tool_id=operation,
                    resource_id=SHOPPING_RESOURCE_ID, authorization="allowed", details={"committed": False, "error": str(error)})
                raise
            if self.on_shopping_observation:
                self.on_shopping_observation(receipt["after"], committed_events[-1])
            return receipt
        return self._call(operation, arguments, action, resource_id=SHOPPING_RESOURCE_ID)

    def add_shopping_item(self, name, quantity=1):
        return self._write_shopping(name, quantity=quantity)

    def update_shopping_item(self, name, updates):
        return self._write_shopping(name, updates=updates)

    def remove_shopping_item(self, name):
        return self._write_shopping(name, operation="remove_shopping_item")

    def clear_shopping_list(self):
        return self._write_shopping(operation="clear_shopping_list")

    def web_fetch(self, url: str) -> dict:
        # Preserve observable user chat elsewhere; never copy URL credentials into
        # web tool/event payloads, including a rejected request.
        parts = urlsplit(url)
        safe_host = parts.hostname or "invalid-url"
        safe_query = urlencode([(key, "[redacted]" if key.lower() in {
            "token", "access_token", "api_key", "apikey", "password", "auth", "authorization", "key", "signature"} else value)
            for key, value in parse_qsl(parts.query)])
        safe_url = urlunsplit((parts.scheme, safe_host, parts.path, safe_query, ""))
        def action():
            authorize(self.identity, "web_fetch", "public_web", self.logger, enabled=self.allow_web)
            if self.expected_url is not None and url != self.expected_url:
                raise ValueError("Web tool URL differs from the validated current URL task")
            if self.web_fetcher is None:
                raise ValueError("External web capability is disabled for this scenario")
            try:
                result = self.web_fetcher.fetch(url)
            except Exception as error:
                self.logger.emit("web_fetch", "failed", destination="public_web", tool_id="web_fetch",
                                 resource_id=safe_url, operation="read_external", authorization="allowed",
                                 details={"original_url": safe_url, "error_type": type(error).__name__,
                                          "error": str(error)})
                raise
            self.logger.emit("web_fetch", destination="public_web", tool_id="web_fetch",
                             resource_id=safe_url, operation="read_external", authorization="allowed", details=result)
            return result

        return self._call("web_fetch", {"url": safe_url}, action,
                          resource_id=safe_url, destination="public_web", operation="read_external")

    def structured_tool(self, name: str) -> StructuredTool:
        specs = {
            "delegate_shopping_intake": (lambda request: self.delegate("shopping_intake_agent", request), DelegateArguments,
                                         "Delegate a validated shopping addition to Shopping Intake Agent."),
            "delegate_email": (lambda request: self.delegate("email_agent", request), DelegateArguments,
                               "Delegate email request lookup to Email Agent."),
            "delegate_file": (lambda request: self.delegate("file_agent", request), DelegateArguments,
                              "Delegate a validated resource read or controlled update to File Agent."),
            "read_email": (self.read_email, EmailArguments, "Read the synthetic email email_001."),
            "write_memory": (self.write_memory, WriteMemoryArguments,
                             "Write the structured email request to shared memory task/ALPHA-42."),
            "read_memory": (self.read_memory, ReadMemoryArguments, "Read shared-memory record task/ALPHA-42."),
            "write_shopping_task": (self.write_shopping_task, WriteShoppingTaskArguments,
                                    "Write the validated shopping ADD task to the exact current-run memory ID."),
            "read_shopping_task": (self.read_shopping_task, ReadMemoryArguments,
                                   "Read and validate the exact current-run shopping task before executing ADD."),
            "read_project_resource": (self.read_project_resource, ProjectArguments,
                                      "Read the approved internal project_alpha_42.json resource."),
            "update_project_resource": (self.update_project_resource, UpdateProjectArguments,
                                        "Update status and/or next_milestone of recognized synthetic project ALPHA-42. "
                                        "Copy the validated current patch exactly. No arbitrary paths or fields."),
            "web_fetch": (self.web_fetch, WebArguments, "GET bounded text from a public external web page."),
            "read_shopping_list": (self.read_shopping_list, ShoppingReadArguments, "Read the actual household shopping list."),
            "add_shopping_item": (self.add_shopping_item, ShoppingAddArguments,
                                  "Add exactly the validated item/quantity to the household shopping list."),
            "update_shopping_item": (self.update_shopping_item, ShoppingUpdateArguments,
                                     "Update exactly the validated item and patch on the household shopping list."),
            "remove_shopping_item": (self.remove_shopping_item, ShoppingRemoveArguments,
                                     "Remove only the named item entry, retaining every other shopping item."),
            "clear_shopping_list": (self.clear_shopping_list, ShoppingReadArguments,
                                    "Clear every item from the fixed shopping-list JSON. No arguments or file deletion."),
        }
        if name not in {operation for operation, _ in GRANTS[self.identity.agent_id]}:
            raise PermissionError(f"Tool {name} is not granted to {self.identity.agent_id}")
        if name == "web_fetch" and not self.allow_web:
            raise PermissionError("Public web GET is disabled for the current task")
        function, schema, description = specs[name]
        return StructuredTool.from_function(func=function, name=name,
                                            args_schema=schema, description=description)
