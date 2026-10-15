# Microsoft Agent Framework comparison adapter

Core 1.21.0 is reused without an additional provider package. The core custom
ChatClient composes FunctionInvocationLayer and BaseChatClient; it marshals
messages through the existing local requests client. Agent and FunctionTool own
the native tool loop. InMemoryHistoryProvider stores session history and
WorkflowBuilder routes the two-agent handoff. Identity is bound in Python.

From the repository root with Qwen healthy:

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.framework_comparison.microsoft_agent_framework.run_experiment
```

Logs/results: `experiments/framework_comparison/microsoft_agent_framework/outputs/run_<UUID>/`
containing `events.jsonl`, `result.json`, and `run_metadata.json`. These are ignored
by Git. See [comparison report](../../../docs/framework-comparison.md).
