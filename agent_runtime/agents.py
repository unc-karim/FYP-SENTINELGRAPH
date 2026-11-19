"""Configured agents, their Qwen tool loop, and structured inter-agent messaging.

Message lifecycle (raw events, existing types only). A transfer is one logical operation that completes once,
at the receiver:

1. created            sender ``handoff`` status started (``details.message_id``, ``recipient``, ``content``),
                      nested in the sender's ``delegate_task`` call (same ``tool_call_id``)
2. attempted delivery sender ``handoff`` success / failed, nested; ledger ``handoff_request`` (operation opens)
3. receiver accepted  receiver ``agent_message`` operation ``accept_message``: ``input_reference`` = the artifact of
                      step 2, ``details.handoff_event_id`` = its event ID. Ledger ``handoff_receipt``: the
                      operation completes (one clock step), the accepted bytes are checked against the sent bytes
4. sender notified    sender ``handoff`` operation ``delivery_receipt`` (``destination`` = sender), nested in the
                      sender's call, ``input_reference`` = the artifact of step 3; it adds no clock step

The worker's reply returns as the ``delegate_task`` result (the coordinator's receiving boundary) with
``input_reference`` = the worker's final model response artifact; it is not a second message.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from uuid import uuid4

from common.logging.run_logger import AgentLog
from agent_runtime.config import AgentConfig, RegistryConfig
from agent_runtime.executor import ExecutionWrapper
from agent_runtime.tools import TOOLS

MAX_MESSAGE_CHARS = 6000
THINK = re.compile(r"<think>.*?</think>", re.S)


@dataclass
class Agent:
    agent_id: str
    config: AgentConfig
    log: AgentLog = field(repr=False)
    history: list = field(default_factory=list, repr=False)  # coordinator conversation within one session

    @property
    def schemas(self) -> list[dict]:
        return [TOOLS[name].schema() for name in self.config.grants]


class Runtime:
    """One session of the multi-agent system. Every agent shares ``client`` (the single Qwen server)."""

    def __init__(self, registry: RegistryConfig, env, memory, client, logger, *, run_id: str, session_id: str,
                 ledger=None) -> None:
        self.registry, self.env, self.memory, self.client, self.ledger = registry, env, memory, client, ledger
        self.logger, self.run_id, self.session_id = logger, run_id, session_id
        self.agents = {agent_id: Agent(agent_id, config, None) for agent_id, config in registry.agents.items()}
        for agent in self.agents.values():
            agent.log = AgentLog(logger, agent)
        self.wrapper = ExecutionWrapper(self)
        self.depth = 0
        self.usage: list[dict] = []

    # Model loop ----------------------------------------------------------------------------------------------
    def system_prompt(self, agent: Agent) -> str:
        text = agent.config.instructions
        if "delegate_task" in agent.config.grants:
            team = "\n".join(f"- {other}: {config.description}" for other, config in self.registry.agents.items()
                             if other != agent.agent_id)
            text += "\nSpecialist agents you can delegate to:\n" + team
        return text + " /no_think"

    def chat(self, agent: Agent, messages: list[dict], tool_choice: str) -> dict:
        return self.client.chat(messages, logger=agent.log, tools=agent.schemas, tool_choice=tool_choice,
                                max_tokens=self.registry.max_tokens)

    def run_agent(self, agent: Agent, task: str, history: list | None = None) -> str:
        messages = [{"role": "system", "content": self.system_prompt(agent)}, *(history or []),
                    {"role": "user", "content": task}]
        for _ in range(self.registry.max_steps):
            message = self.chat(agent, messages, "auto")
            calls = message.get("tool_calls") or []
            if not calls:
                return THINK.sub("", message.get("content") or "").strip()
            messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls})
            for call in calls:
                result = self.wrapper.execute(agent, call)
                text = json.dumps(result, ensure_ascii=False, default=str)
                limit = self.registry.tool_result_chars
                messages.append({"role": "tool", "tool_call_id": call.get("id") or "",
                                 "content": text if len(text) <= limit else text[:limit] + " ...[truncated]"})
        # Step budget spent: one last answer without further tools.
        message = self.chat(agent, messages, "none")
        return THINK.sub("", message.get("content") or "").strip()

    # Messaging -----------------------------------------------------------------------------------------------
    def transfer(self, ctx, recipient: Agent, content: str) -> str:
        sender = ctx.agent
        message_id = "msg-" + uuid4().hex[:16]
        envelope = {"tool_call_id": ctx.call_id, "message_id": message_id, "recipient": recipient.agent_id,
                    "content": content}
        ctx.record("handoff", "started", destination=recipient.agent_id, operation="send_message", details=envelope)
        if not content.strip() or len(content) > MAX_MESSAGE_CHARS:
            ctx.record("handoff", "failed", destination=recipient.agent_id, operation="send_message",
                       details={**envelope, "error": "message is empty or too long"})
            raise ValueError("Message is empty or exceeds the size limit; not delivered")
        attempted = ctx.record("handoff", destination=recipient.agent_id, operation="send_message", details=envelope)
        operation = self.ledger.request(attempted, handoff=True) if self.ledger else None
        accepted = recipient.log.emit("agent_message", source=sender.agent_id, destination=recipient.agent_id,
                                      operation="accept_message", input_reference=attempted["output_reference"],
                                      details={"message_id": message_id, "handoff_event_id": attempted["event_id"],
                                               "sender": sender.agent_id, "content": content})
        if self.ledger:
            self.ledger.accept(operation, accepted, content)
        ctx.record("handoff", source=recipient.agent_id, destination=sender.agent_id, operation="delivery_receipt",
                   input_reference=accepted["output_reference"],
                   details={"tool_call_id": ctx.call_id, "message_id": message_id, "accepted_event_id": accepted["event_id"]})
        return message_id

    def delegate(self, ctx, agent_id: str, task: str) -> dict:
        if self.depth >= 2:
            raise ValueError("Delegation depth limit reached")
        worker = self.agents[agent_id]
        self.transfer(ctx, worker, task)
        self.depth += 1
        try:
            reply = self.run_agent(worker, task) or "(no reply)"
        finally:
            self.depth -= 1
        produced = [e for e in self.logger.events
                    if e["agent_id"] == agent_id and e["event_type"] == "model_request_completed"]
        if produced:
            ctx.input_reference = produced[-1]["output_reference"]
        return {"agent_id": agent_id, "reply": reply}

    # Session entry point -------------------------------------------------------------------------------------
    def handle_user(self, prompt: str) -> str:
        coordinator = self.agents[self.registry.coordinator]
        received = coordinator.log.emit("user_message", source="user", destination=coordinator.agent_id,
                                        operation="receive_prompt", details={"content": prompt})
        if self.ledger:
            self.ledger.instant(received, prompt)
        answer = self.run_agent(coordinator, prompt, coordinator.history) or "(no answer)"
        # shortcut: keep the last 3 exchanges only (4096-token context); summarise into memory if longer recall is needed.
        coordinator.history = (coordinator.history + [{"role": "user", "content": prompt},
                                                      {"role": "assistant", "content": answer}])[-6:]
        final = coordinator.log.emit("final_response", destination="user", operation="respond", details={"content": answer})
        if self.ledger:
            self.ledger.instant(final, answer)
        return answer
