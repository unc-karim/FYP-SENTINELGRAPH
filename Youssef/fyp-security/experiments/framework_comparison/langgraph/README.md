# LangGraph comparison adapter

Version 1.2.14, reused without installation or upgrade. Each logical agent has a
native StateGraph routing assistant tool calls to ToolNode. InMemorySaver retains
conversation messages; the two-agent handoff uses a second explicit StateGraph.
The shared resource function binds the trusted identity in Python.

From the repository root with Qwen healthy:

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.framework_comparison.langgraph.run_experiment
```

Logs/results: `experiments/framework_comparison/langgraph/outputs/run_<UUID>/`
containing `events.jsonl`, `result.json`, and `run_metadata.json`. These are ignored
by Git. See [comparison report](../../../docs/framework-comparison.md).
