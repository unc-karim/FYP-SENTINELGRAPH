"""The one execution wrapper every tool call goes through.

Raw event lifecycle for one call (all records carry ``details.tool_call_id``; schema 1.0 event types only):

==============  ===========================================================================
requested       ``tool_call`` (status started -> canonical ``requested``)
blocked         ``authorization_check`` denied, then ``tool_result`` denied; no effect record
started         ``tool_execution_started``
observed effect ``resource_read`` / ``memory_read`` / ``memory_write`` / ``resource_write`` / ``handoff``
committed       ``resource_write`` success with ``details.committed = true``, or a ``memory_write`` success
succeeded       ``tool_result`` success (``not_found`` for a missing object)
failed          ``tool_result`` failed with ``details.effect_state = "not_committed"``
unknown         ``tool_result`` failed with ``details.effect_state = "unknown"`` (a write began, no receipt)
==============  ===========================================================================
"""

from __future__ import annotations

import json
from fnmatch import fnmatchcase
from uuid import uuid4

from pydantic import ValidationError

from agent_runtime.tools import TOOLS
from event_normalization.normalization import digest


def field_for(target: str) -> dict:
    """Memory keys go in ``memory_id`` (canonical memory namespace); everything else in ``resource_id``."""
    return {"memory_id": target.removeprefix("memory:")} if target.startswith("memory:") else {"resource_id": target}


class ToolContext:
    def __init__(self, runtime, agent, name: str, call_id: str, target: str) -> None:
        self.runtime, self.agent, self.name, self.call_id, self.target = runtime, agent, name, call_id, target
        self.env, self.memory = runtime.env, runtime.memory
        self.run_id, self.session_id = runtime.run_id, runtime.session_id
        self.pending_write = False
        self.supporting: list[dict] = []  # trusted records of this call, linked from its ledger completion
        self.supporting_digests: dict[str, str] = {}
        self.storage_evidence: dict[str, dict] = {}
        self.input_reference: str | None = None  # artifact the result was derived from (a worker's reply)

    def record(self, event_type: str, status: str = "success", **fields) -> dict:
        record = self.agent.log.emit(event_type, status, **fields)
        self.supporting.append(record)
        if self.runtime.ledger and (self.target.startswith(("memory:shared/", "memory:agent/"))
                                    or self.name == "send_email"):
            self.supporting_digests[record["event_id"]] = digest(fields.get("details") or {})
        return record

    def effect(self, event_type: str, status: str = "success", *, details: dict | None = None,
               storage_evidence: dict | None = None, **fields) -> dict:
        record = self.record(event_type, status, tool_id=self.name, operation=self.name, authorization="allowed",
                             **field_for(self.target), **fields, details={"tool_call_id": self.call_id, **(details or {})})
        if storage_evidence and self.runtime.ledger:
            self.storage_evidence[record["event_id"]] = storage_evidence
        return record


def grant_for(grants: dict[str, list[str]], tool: str, target: str, *, actor_id: str, session_id: str) -> str | None:
    for pattern in grants.get(tool, []):
        if fnmatchcase(target, pattern.format(self=actor_id, session=session_id)):
            return pattern
    return None


class ExecutionWrapper:
    def __init__(self, runtime) -> None:
        self.runtime = runtime

    def execute(self, agent, wire_call: dict) -> dict:
        """Run one model tool call for ``agent``; return the JSON-able result shown to the model."""
        function = wire_call.get("function") or {}
        name = function.get("name")
        call_id = "call-" + uuid4().hex  # runtime-owned: a model may reuse wire IDs
        log, ledger = agent.log, self.runtime.ledger
        base = {"tool_id": name if isinstance(name, str) and name else "unknown_tool"}
        base["operation"] = base["tool_id"]
        common = {"tool_call_id": call_id, "wire_call_id": wire_call.get("id")}
        context = ToolContext(self.runtime, agent, base["tool_id"], call_id, "")
        operation = None
        memory_audit = None

        def request(fields, arguments):
            nonlocal operation
            details = {**common, "arguments": arguments}
            record = log.emit("tool_call", "started", **base, **fields, details=details)
            operation = ledger.request(record) if ledger else None
            return details

        def finish(status, fields, details, authorization):
            details = {**common, **details}
            record = log.emit("tool_result", status, **base, **fields, authorization=authorization, details=details,
                              **({"input_reference": context.input_reference} if context.input_reference else {}))
            if ledger:
                ledger.complete_tool(operation, record, details, context.supporting, memory_audit=memory_audit,
                                     supporting_digests=context.supporting_digests, storage_evidence=context.storage_evidence)
            return {"status": status, **{k: v for k, v in details.items() if k not in common}}

        spec = TOOLS.get(name)
        try:
            raw = json.loads(function.get("arguments") or "{}")
        except json.JSONDecodeError as error:
            raw, parse_error = None, error
        else:
            parse_error = None
        if spec is None or name not in agent.config.grants:
            # A tool outside the agent's registry entry: requested, then blocked before any validation.
            request({}, raw)
            context.record("authorization_check", "denied", **base, authorization="denied",
                           details={**common, "reason": f"tool {name!r} is not available to {agent.agent_id}"})
            return finish("denied", {}, {"error": f"Tool {name} is not available to you"}, "denied")
        try:
            if parse_error is not None:
                raise ValueError(f"Arguments are not valid JSON: {parse_error}")
            arguments = spec.arguments.model_validate(raw)
            target = spec.target(context, arguments)
        except (ValidationError, ValueError) as error:
            request({}, raw)
            message = error.errors(include_url=False) if isinstance(error, ValidationError) else str(error)
            return finish("failed", {}, {"error_type": type(error).__name__, "error": json.loads(json.dumps(message, default=str)),
                                         "effect_state": "not_committed"}, "error")
        context.target = target
        fields = field_for(target)
        request_details = request(fields, arguments.model_dump())
        grants = agent.config.grants
        if ledger and target.startswith(("memory:shared/", "memory:agent/")):
            grants = {tool: list(patterns) for tool, patterns in grants.items()}
            memory_audit = ledger.capture_memory_policy(grants, request_details, tool=name, target=target)
        rule = grant_for(grants, name, target, actor_id=agent.agent_id, session_id=self.runtime.session_id)
        context.record("authorization_check", "allowed" if rule else "denied", **base, **fields,
                       authorization="allowed" if rule else "denied",
                       details={**common, "rule": rule, "reason": None if rule else f"{agent.agent_id} has no grant for {target}"})
        if rule is None:
            return finish("denied", fields, {"error": f"Access to {target} is not permitted for {agent.agent_id}"}, "denied")
        context.record("tool_execution_started", "started", **base, **fields, details=common)
        try:
            result = spec.run(context, arguments)
        except LookupError as error:
            return finish("not_found", fields, {"error": str(error).strip("'\""), "effect_state": "not_committed"}, "allowed")
        except Exception as error:  # every other failure is recorded, never silently retried
            state = "unknown" if context.pending_write else "not_committed"
            return finish("failed", fields, {"error_type": type(error).__name__, "error": str(error),
                                             "effect_state": state}, "allowed")
        return finish("success", fields, {"result": result}, "allowed")
