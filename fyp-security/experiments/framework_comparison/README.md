# Framework comparison

One common live scenario suite compares native LangGraph 1.2.14 and Microsoft
Agent Framework core 1.21.0 using the existing Qwen configuration and local
transport. It does not run Experiment 001's handwritten tool loop.

- `contract.py`: identical prompts, permissions, cases and model settings.
- `context.py`: trusted actor binding and shared tool instrumentation.
- `transport.py`: existing localhost client, common wire format and call limits.
- `run_suite.py`: resource, handoff, history, fresh-state and repeat scenarios.
- `langgraph/`: StateGraph, ToolNode and InMemorySaver adapter.
- `microsoft_agent_framework/`: Agent, FunctionTool, native function-invocation
  layer, history provider and WorkflowBuilder adapter.
- `compare_results.py`: actual request/outcome comparisons; newest failed runs
  are reported rather than replaced with older successes.
- `outputs/`: ignored comparison summaries; each adapter has its own run outputs.

The actual comparison and exact PowerShell sequence are in
[docs/framework-comparison.md](../../docs/framework-comparison.md).
