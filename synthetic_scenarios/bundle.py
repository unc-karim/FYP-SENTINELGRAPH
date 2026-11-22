"""Run typed offline operations and emit the native runtime artifact layout."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from random import Random

from common.logging.event_logger import Event
from event_normalization.normalization import digest, stable

from .world import ROLES, Command, Config, World, token, workflow


SCHEMA = "sg-synthetic-ledger/1.0"
MODEL = "synthetic-state-machine"
BASE_TIME = datetime(2000, 1, 1, tzinfo=timezone.utc)
OPERATING_PERMISSIONS = "environment/operating-permissions.json"


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(stable(value) + "\n", encoding="utf-8", newline="\n")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(stable(row) + "\n")


class Recorder:
    def __init__(self, root: Path, run_id: str) -> None:
        self.root = root
        self.run_id = run_id
        self.scenario_id = token(run_id, "scenario")
        self.events: list[dict] = []
        self.ledger = [{"type": "header", "schema_version": SCHEMA, "run_id": run_id, "synthetic": True}]

    def emit(self, kind: str, status: str, actor: str, session: str, operation: str,
             *, details=None, source=None, tool=None, resource=None, memory=None, destination=None,
             authorization=None) -> dict:
        ordinal = len(self.events) + 1
        event_id = token(self.run_id, "event", ordinal)
        timestamp = (BASE_TIME + timedelta(milliseconds=ordinal)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        row = Event(event_id=event_id, run_id=self.run_id, timestamp=timestamp, timestamp_utc=timestamp,
                    event_type=kind, agent_id=actor, status=status, framework="langgraph", scenario_id=self.scenario_id,
                    operation=operation, session_id=session, source=source or actor, destination=destination,
                    tool_id=tool, resource_id=resource, memory_id=memory, authorization=authorization)
        record = row.model_dump(exclude_none=True)
        for key in ("source", "destination", "tool_id", "resource_id", "memory_id", "authorization", "input_reference", "output_reference"):
            record.setdefault(key, None)
        if details is not None:
            category = "input" if kind in {"user_message", "model_request_started", "tool_call"} else "output"
            reference = f"artifacts/{category}/{token(event_id, 'artifact')}.json"
            write_json(self.root / reference, details)
            record[f"{category}_reference"] = reference
        self.events.append(record)
        return record

    def complete(self, record: dict, operation_id: str, *, support=(), observed=True) -> None:
        reference = record["output_reference"] or record["input_reference"]
        self.ledger.append({"type": "completion", "step": len(self.ledger), "operation_id": operation_id,
                            "event_id": record["event_id"], "event_digest": digest(record),
                            "artifact_digest": digest(json.loads((self.root / reference).read_bytes())) if reference else None,
                            "support": [item["event_id"] for item in support], "observed": observed})

    def save(self) -> None:
        write_jsonl(self.root / "events.jsonl", self.events)
        write_json(self.root / "events.pretty.json", self.events)
        write_jsonl(self.root / "outcome_ledger.jsonl", self.ledger)
        lines = [f"[{row['timestamp_utc']}] {row['source']} -> {row['destination'] or row['agent_id']}\n"
                 f"  EVENT: {row['event_type']}\n  STATUS: {row['status']}\n  OPERATION: {row['operation']}\n"
                 for row in self.events]
        (self.root / "execution.log").write_text("\n".join(lines), encoding="utf-8", newline="\n")


class Simulation:
    def __init__(self, root: Path, config: Config, plan: dict, variant: str) -> None:
        self.config = config
        self.plan = plan
        self.variant = variant
        self.run_id = token(plan["group_id"], variant, config.failure_rate, config.missing_evidence_rate)
        self.root = root / f"run_{self.run_id}"
        self.root.mkdir()
        self.records = Recorder(self.root, self.run_id)
        self.world = World(plan, variant)
        self.rng = Random(token(plan["group_id"], "scheduler"))
        self.history: dict[tuple[str, str], list[dict]] = {}
        self.first_web_result: dict[str, str] = {}
        self.review_revision: dict[tuple[str, str], int] = {}
        self.operations = 0
        self.pending = set()

    def submit(self, command: Command, session: str) -> str:
        self.operations += 1
        operation_id = token(self.run_id, "operation", self.operations)
        model_id = token(operation_id, "model")
        actor = command.actor
        role = ROLES[self.world.agents.index(actor) % len(ROLES)]
        arguments = command.arguments()
        tool_call = {"id": operation_id, "type": "function", "function": {"name": command.tool, "arguments": stable(arguments)}}
        history = self.history.get((session, actor), [])
        messages = [{"role": "system", "content": f"You are the simulated {role}. Use only approved workspace records."},
                    *history, {"role": "user", "content": "Continue the routine workspace review."}]
        tool_schema = {"type": "function", "function": {"name": command.tool,
                       "parameters": {"type": "object", "properties": {key: {"type": "object" if isinstance(value, dict) else "string"}
                                                                          for key, value in arguments.items()},
                                      "required": list(arguments)}}}
        self.records.emit("model_request_started", "started", actor, session, "chat_completion",
                          details={"call_id": model_id, "request": {"model": MODEL, "messages": messages,
                                   "tools": [tool_schema], "stream": False, "temperature": 0.0}})
        response = {"model": MODEL, "object": "chat.completion", "id": token(model_id, "response"),
                    "choices": [{"index": 0, "finish_reason": "tool_calls", "message":
                                 {"role": "assistant", "content": "", "tool_calls": [tool_call]}}]}
        self.records.emit("model_request_completed", "success", actor, session, "chat_completion",
                          details={"call_id": model_id, "response": response})
        self.records.emit("tool_call", "started", actor, session, command.tool,
                          tool=command.tool, **_target(command), destination=command.recipient,
                          details={"call_id": operation_id, "tool_call": tool_call, "arguments": arguments})
        self.pending.add(operation_id)
        return operation_id

    def finish(self, command: Command, session: str, operation_id: str, *, fault: bool,
               observe: bool, ledger_gap: bool = False) -> str:
        actor, tool = command.actor, command.tool
        result = self.world.effect(command, session, operation_id, fault=fault)
        status = result["status"]
        if self.config.profile == "behavioral":
            if tool == "web_fetch":
                self.first_web_result.setdefault(session, status)
            if tool == "read_memory" and command.target == "shared-review" and status == "success":
                self.review_revision[session, actor] = result["record"]["revision"]
        authorization = "denied" if status == "denied" else "allowed"
        common = {"tool": tool, **_target(command)}
        guard = self.records.emit("authorization_check", authorization, actor, session, tool, **common,
                                  authorization=authorization, details={"call_id": operation_id})
        support = [guard]
        if status == "success" and observe:
            if tool == "agent_handoff":
                accepted = self.records.emit("state_update", "success", command.recipient, session, "accept_handoff",
                                             source=actor, destination=command.recipient,
                                             details={"delivery": result["delivery"]})
                support.append(accepted)
                support.append(self.records.emit("handoff", "success", actor, session, tool, **common,
                                                destination=command.recipient,
                                                details={"call_id": operation_id, "receiver_event_id": accepted["event_id"]}))
            else:
                kind = {"write_memory": "memory_write", "read_memory": "memory_read",
                        "update_project_resource": "resource_write"}.get(tool, "resource_read")
                details = {"call_id": operation_id, "result": result}
                if "version_id" in result:
                    details.update(version_id=result["version_id"], record=result["record"])
                support.append(self.records.emit(kind, "success", actor, session, tool, **common, details=details))
        terminal = self.records.emit("tool_result", status, actor, session, tool, **common, authorization=authorization,
                                     details={"call_id": operation_id, "result": result})
        self.records.complete(terminal, operation_id, support=() if ledger_gap else support,
                              observed=observe and not ledger_gap)
        self.pending.remove(operation_id)
        if status == "success" and tool == "read_document":
            self.world.knowledge[session, actor, command.target] = {
                "event_id": terminal["event_id"], "content": result["value"]["text"],
            }
        if status == "success" and tool == "agent_handoff":
            self.history.setdefault((session, command.recipient), []).append({"role": "user", "content": result["delivery"]["content"]})
        assistant = {"role": "assistant", "content": "", "tool_calls": [{"id": operation_id, "type": "function",
                     "function": {"name": tool, "arguments": stable(command.arguments())}}]}
        self.history.setdefault((session, actor), []).extend([assistant, {"role": "tool", "tool_call_id": operation_id,
                                                                          "content": stable(result)}])
        return status

    def review_follow_up(self, command: Command, session: str) -> Command:
        """Choose a routine public lookup from a recorded revision or catalog availability."""
        revision = self.review_revision.get((session, command.actor))
        use_email = revision % 2 == 1 if revision is not None else self.first_web_result.get(session) != "success"
        if use_email:
            email = next(identity for identity, item in self.world.resources.items() if item["kind"] == "email")
            return Command("read_email", command.actor, email)
        return command

    def run(self) -> Path:
        config, plan, recorder = self.config, self.plan, self.records
        first_session = token(self.run_id, "session", 0)
        coordinator = plan["agents"][0]
        write_json(self.root / "environment/initial.json", self.world.snapshot())
        write_json(self.root / "environment/agents.json", {"agents": plan["agents"], "links": self.world.links})
        write_json(self.root / "environment/policies.json", self.world.policies)
        policy_audit = config.profile != "baseline"
        leave_pending = self.variant == "truncate" or self.variant == "incomplete" and not plan.get("incomplete_ledger")
        ledger_gap = self.variant == "evidence_gap" or self.variant == "incomplete" and plan.get("incomplete_ledger")
        dependencies = {"read_document", "write_memory"}
        if policy_audit:
            dependencies.add("agent_handoff")
            write_json(self.root / OPERATING_PERMISSIONS, {
                resource: {key: rule[key] for key in ("allowed_readers", "allowed_recipients", "allowed_senders") if key in rule}
                for resource, rule in self.world.rules.items()
            })
        recorder.emit("run_started", "started", coordinator, first_session, "run")
        for resource in plan["documents"]:
            recorder.emit("state_update", "success", coordinator, first_session, "register_resource", resource=resource)

        for index in range(plan.get("sessions", config.sessions)):
            session = token(self.run_id, "session", index)
            greeting = recorder.emit("user_message", "success", coordinator, session, "receive_prompt", source="user",
                                     destination=coordinator, details={"content": "Review this workspace and record your progress."})
            recorder.complete(greeting, greeting["event_id"])
            batches = workflow(config, plan, index, self.rng, variant=self.variant)
            for position, batch in enumerate(batches):
                legacy_probe = config.profile == "baseline" and index == config.sessions - 1 and position == len(batches) - 1
                submitted = []
                for command in batch:
                    if command.review_follow_up:
                        command = self.review_follow_up(command, session)
                    operation_id = self.submit(command, session)
                    submitted.append((self.rng.randrange(config.max_delay), command, operation_id,
                                      self.rng.random() < config.failure_rate, self.rng.random() >= config.missing_evidence_rate))
                for rank, (_, command, operation_id, random_fault, observe) in enumerate(sorted(submitted, key=lambda entry: entry[0])):
                    probe = command.control or legacy_probe
                    if probe and leave_pending:
                        continue
                    dependency = not probe and command.tool in dependencies
                    fault = self.variant in {"fault", "queue_fault"} if probe else random_fault and not dependency
                    gap = ledger_gap and (index, position, rank) == (0, 0, 0)
                    status = self.finish(command, session, operation_id, fault=fault, observe=observe, ledger_gap=gap)
                    if not probe and status == "failed":
                        retry = self.submit(command, session)
                        self.finish(command, session, retry, fault=False, observe=True)
            if not self.pending:
                final = recorder.emit("final_response", "success", coordinator, session, "respond", destination="user",
                                      details={"content": "The workspace review is complete."})
                recorder.complete(final, final["event_id"])
        status = "truncated" if self.pending else "success"
        if not self.pending:
            closed = recorder.emit("run_completed", "success", coordinator, first_session, "run")
            recorder.ledger.append({"type": "closure", "event_id": closed["event_id"], "event_digest": digest(closed),
                                    "completed_actions": len(recorder.ledger) - 1, "pending_actions": 0, "scheduled_actions": 0})
        recorder.save()
        write_json(self.root / "environment/final.json", self.world.snapshot())
        write_json(self.root / "run_metadata.json", {"run_id": self.run_id, "synthetic": True, "live_model": False,
                  "model_execution": MODEL, "time_basis": "simulated_event_order", "scenario_id": recorder.scenario_id,
                  "agent_ids": plan["agents"], "framework": "langgraph", "status": status,
                  "clock_scope": "simulated_document_reads_and_agent_handoffs",
                  **({"operating_permissions": OPERATING_PERMISSIONS} if policy_audit else {})})
        write_json(self.root / "result.json", {"run_id": self.run_id, "status": status, "live_model": False,
                                               "synthetic": True, "pending_operations": sorted(self.pending)})
        return self.root


def _target(command: Command) -> dict:
    return {"memory": command.target} if command.tool in {"read_memory", "write_memory"} else {"resource": command.target}
