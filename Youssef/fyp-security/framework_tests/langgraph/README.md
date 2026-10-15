# LangGraph preparation

Version: 1.2.14. Official sources:
[installation docs](https://docs.langchain.com/oss/python/langgraph/install) and
[langchain-ai/langgraph](https://github.com/langchain-ai/langgraph).

Installed with the reviewed shared lock:

```powershell
conda run -n fyp-ai python -m pip install --index-url https://pypi.org/simple -c scripts/setup/constraints.txt -r requirements-lock.txt
```

Status: import and native local-Qwen comparison passed. The isolated
[comparison adapter](../../experiments/framework_comparison/langgraph/README.md)
uses StateGraph, ToolNode and InMemorySaver; see
[measured comparison](../../docs/framework-comparison.md).
The larger Coordinator/Email/File Experiment 002 remains unimplemented.
