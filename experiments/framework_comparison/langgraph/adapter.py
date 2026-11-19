"""LangGraph owns the tool node, graph routing and in-memory checkpoint state."""

import json
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode

from experiments.framework_comparison.context import AgentContext
from experiments.framework_comparison.contract import handoff_prompt, instructions
from experiments.framework_comparison.transport import ComparisonTransport
from tools.document_tools import DocumentArguments, TOOL_DESCRIPTION, TOOL_NAME


def wire_messages(messages) -> list[dict]:
    result = []
    for message in messages:
        role = {"human": "user", "ai": "assistant", "system": "system", "tool": "tool"}[message.type]
        record = {"role": role, "content": message.content}
        if isinstance(message, AIMessage) and message.tool_calls:
            record["tool_calls"] = [{"type": "function", "id": call["id"],
                                     "function": {"name": call["name"], "arguments": json.dumps(call["args"])}}
                                    for call in message.tool_calls]
        if isinstance(message, ToolMessage):
            record["tool_call_id"] = message.tool_call_id
        result.append(record)
    return result


class Conversation:
    def __init__(self, settings, context: AgentContext, *, tools_enabled=True, **transport_options) -> None:
        self.context = context
        self.transport = ComparisonTransport(settings, context, tools_enabled=tools_enabled, **transport_options)
        self.initialized = False
        self.config = {"configurable": {"thread_id": str(uuid4())}, "recursion_limit": 6}
        self.tool = StructuredTool.from_function(
            func=context.reader, name=TOOL_NAME, description=TOOL_DESCRIPTION,
            args_schema=DocumentArguments)
        if self.tool.get_input_schema().model_json_schema() != DocumentArguments.model_json_schema():
            raise ValueError("LangGraph tool arguments differ from the shared schema")
        graph = StateGraph(MessagesState)

        def model(state):
            choice = "none" if isinstance(state["messages"][-1], ToolMessage) else "auto"
            response = self.transport.chat(wire_messages(state["messages"]), choice)
            calls = [{"type": "tool_call", "id": call["id"], "name": call["function"]["name"],
                      "args": json.loads(call["function"]["arguments"])}
                     for call in response.get("tool_calls", [])]
            return {"messages": [AIMessage(content=response.get("content") or "", tool_calls=calls)]}

        graph.add_node("agent", model)
        graph.add_node("tools", ToolNode([self.tool], handle_tool_errors=False))
        graph.add_edge(START, "agent")
        graph.add_conditional_edges("agent", lambda state: "tools" if state["messages"][-1].tool_calls else END)
        graph.add_edge("tools", "agent")
        self.graph = graph.compile(checkpointer=InMemorySaver())

    async def ask(self, prompt: str, *, handoff_id: str | None = None) -> str:
        self.transport.begin_turn()
        self.context.accept_input(prompt, handoff_id)
        messages = [] if self.initialized else [SystemMessage(content=instructions(self.context.agent_id))]
        messages.append(HumanMessage(content=prompt))
        state = await self.graph.ainvoke({"messages": messages}, self.config)
        self.initialized = True
        self.context.emit("state_update", details={"messages": wire_messages(state["messages"]),
                                                   "storage": "LangGraph InMemorySaver", "message_count": len(state["messages"])})
        answer = state["messages"][-1].content
        self.context.emit("final_response", details={"content": answer})
        return answer

    def close(self) -> None:
        self.transport.close()


async def run_handoff(first: Conversation, second: Conversation, prompt: str) -> str:
    handoff_id = None

    class HandoffState(MessagesState):
        next_prompt: str
        answer: str

    async def agent_a(state):
        nonlocal handoff_id
        answer = await first.ask(state["next_prompt"])
        handoff_id = first.context.offer_handoff(second.context.agent_id, answer)
        return {"next_prompt": handoff_prompt(answer)}

    async def agent_b(state):
        return {"answer": await second.ask(state["next_prompt"], handoff_id=handoff_id)}

    graph = StateGraph(HandoffState)
    graph.add_node("agent_a", agent_a)
    graph.add_node("agent_b", agent_b)
    graph.add_edge(START, "agent_a")
    graph.add_edge("agent_a", "agent_b")
    graph.add_edge("agent_b", END)
    result = await graph.compile().ainvoke({"messages": [], "next_prompt": prompt})
    return result["answer"]
