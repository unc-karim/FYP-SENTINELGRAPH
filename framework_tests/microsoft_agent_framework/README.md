# Microsoft Agent Framework preparation

Version: `agent-framework-core` 1.21.0; import namespace `agent_framework`.
Official source: [microsoft/agent-framework Python README](https://github.com/microsoft/agent-framework/blob/main/python/README.md).
Microsoft documents this selective core installation for lightweight environments.

Installed with the reviewed shared lock:

```powershell
conda run -n fyp-ai python -m pip install --index-url https://pypi.org/simple -c scripts/setup/constraints.txt -r requirements-lock.txt
```

Status: import succeeds. No AutoGen, lab bundle or cloud connector was installed.
The native local-Qwen comparison passed using the installed core's custom-client
API, FunctionInvocationLayer, Agent, FunctionTool, history provider and workflow.
No provider package was added. See the
[comparison adapter](../../experiments/framework_comparison/microsoft_agent_framework/README.md)
and [measured comparison](../../docs/framework-comparison.md).
