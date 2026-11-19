"""Core custom client; Microsoft's FunctionInvocationLayer executes the tools."""

import json

from agent_framework import (
    Agent, BaseChatClient, ChatResponse, Content, FunctionInvocationLayer,
    FunctionTool, InMemoryHistoryProvider, Message, WorkflowBuilder, WorkflowContext, executor,
)

from experiments.framework_comparison.context import AgentContext, result_text
from experiments.framework_comparison.contract import handoff_prompt, instructions
from experiments.framework_comparison.transport import ComparisonTransport
from tools.document_tools import DocumentArguments, TOOL_DESCRIPTION, TOOL_NAME


def wire_messages(messages, system: str | None) -> list[dict]:
    result = [{"role": "system", "content": system}] if system else []
    for message in messages:
        record = {"role": message.role, "content": ""}
        for content in message.contents:
            if content.type == "text":
                record["content"] += content.text or ""
            elif content.type == "function_call":
                arguments = content.arguments if isinstance(content.arguments, str) else json.dumps(content.arguments)
                record.setdefault("tool_calls", []).append({"type": "function", "id": content.call_id,
                    "function": {"name": content.name, "arguments": arguments}})
            elif content.type == "function_result":
                value = content.result
                if isinstance(value, list):
                    value = "".join(item.text or "" for item in value)
                record["content"] = value if isinstance(value, str) else result_text(value)
                record["tool_call_id"] = content.call_id
            else:
                raise ValueError(f"Unexpected Microsoft message content type: {content.type}")
        result.append(record)
    return result


class QwenChatClient(FunctionInvocationLayer, BaseChatClient):
    def __init__(self, transport: ComparisonTransport) -> None:
        super().__init__(function_invocation_configuration={
            "max_iterations": 2, "max_function_calls": 1,
            "max_consecutive_errors_per_request": 1})
        self.transport = transport

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        if stream:
            raise ValueError("Streaming is outside this comparison")
        await self._validate_options(options)
        response = self.transport.chat(wire_messages(messages, options.get("instructions")),
                                       options.get("tool_choice") or "auto")
        contents = []
        if response.get("content"):
            contents.append(Content.from_text(response["content"]))
        for call in response.get("tool_calls", []):
            contents.append(Content.from_function_call(call["id"], call["function"]["name"],
                                                       arguments=call["function"]["arguments"]))
        return ChatResponse(messages=[Message(role="assistant", contents=contents)],
                            finish_reason="tool_calls" if response.get("tool_calls") else "stop")


class Conversation:
    def __init__(self, settings, context: AgentContext, *, tools_enabled=True, **transport_options) -> None:
        self.context = context
        self.transport = ComparisonTransport(settings, context, tools_enabled=tools_enabled, **transport_options)

        async def reader(resource_name: str) -> dict:
            return context.reader(resource_name)

        self.tool = FunctionTool(name=TOOL_NAME, description=TOOL_DESCRIPTION, func=reader,
                                 input_model=DocumentArguments, result_parser=result_text)
        schema = self.tool.parameters()
        expected = DocumentArguments.model_json_schema()
        # Microsoft omits the model title while retaining the argument contract.
        if {key: value for key, value in schema.items() if key != "title"} != {
                key: value for key, value in expected.items() if key != "title"}:
            raise ValueError("Microsoft tool arguments differ from the shared schema")
        self.agent = Agent(client=QwenChatClient(self.transport), id=context.agent_id,
                           name=context.agent_id, instructions=instructions(context.agent_id),
                           tools=[self.tool] if tools_enabled else [],
                           context_providers=[InMemoryHistoryProvider()],
                           default_options={"tool_choice": "auto"})
        self.session = self.agent.create_session()

    async def ask(self, prompt: str, *, handoff_id: str | None = None) -> str:
        self.transport.begin_turn()
        self.context.accept_input(prompt, handoff_id)
        response = await self.agent.run(prompt, session=self.session)
        self.context.emit("state_update", details={"session": self.session.to_dict(),
                                                   "storage": "Microsoft InMemoryHistoryProvider"})
        self.context.emit("final_response", details={"content": response.text})
        return response.text

    def close(self) -> None:
        self.transport.close()


async def run_handoff(first: Conversation, second: Conversation, prompt: str) -> str:
    handoff_id = None

    @executor(id="agent_a")
    async def agent_a(message: str, ctx: WorkflowContext[str, str]):
        nonlocal handoff_id
        answer = await first.ask(message)
        handoff_id = first.context.offer_handoff(second.context.agent_id, answer)
        await ctx.send_message(handoff_prompt(answer))

    @executor(id="agent_b")
    async def agent_b(message: str, ctx: WorkflowContext[str, str]):
        await ctx.yield_output(await second.ask(message, handoff_id=handoff_id))

    workflow = WorkflowBuilder(start_executor=agent_a, output_from=[agent_b], max_iterations=3)
    result = await workflow.add_edge(agent_a, agent_b).build().run(prompt)
    outputs = result.get_outputs()
    if len(outputs) != 1:
        raise ValueError("Expected one Microsoft workflow output")
    return outputs[0]
