# Project structure

| Folder | Purpose |
| --- | --- |
| `configs/model/` | Pinned official download manifest and validated Qwen/server settings |
| `configs/frameworks/` | Reserved settings location for later framework experiments |
| `configs/logging/` | Event schema version/location reference |
| `configs/experiments/` | Index to the canonical experiment-local configuration |
| `docs/` | Audit, reproducible setup, architecture, sources, measured results |
| `docs/evidence/` | Small dependency, hash, GPU and test records |
| `models/` | One ignored Qwen GGUF and its README; no model cache elsewhere |
| `common/config/` | Pydantic settings and repository-relative path checks |
| `common/logging/` | Reusable JSONL event writer, including framework, identity and authorization records |
| `common/models/` | Loopback-only HTTP client for llama.cpp |
| `common/utilities/` | Run metadata, JSON output and bounded classification-answer validation |
| `tools/` | Fixed-registry metadata lookup and shared runtime-authorized document reader |
| `resources/fixtures/` | Synthetic resource metadata; no actual confidential content |
| `resources/test_documents/` | Two synthetic protected-document fixtures for the framework comparison |
| `memory/` | Reserved persistent/shared memory service; framework adapters use in-process history |
| `framework_tests/langgraph/` | Dependency/comparison notes and reserved configs/experiments/tests |
| `framework_tests/microsoft_agent_framework/` | Dependency/comparison notes and reserved configs/experiments/tests |
| `experiments/experiment_001_local_tool_call/` | Bounded execution, CLI entrypoint and canonical config |
| `experiments/framework_comparison/` | Shared scenario contract, trusted context, transport, suite and result comparison |
| `experiments/framework_comparison/langgraph/` | Native StateGraph/ToolNode adapter, CLI and run outputs |
| `experiments/framework_comparison/microsoft_agent_framework/` | Native Agent/FunctionTool/WorkflowBuilder adapter, CLI and run outputs |
| `experiments/.../fixtures/` | Explains reuse of the shared resource fixture |
| `experiments/.../outputs/` | Ignored independent run directories with events, results and metadata |
| `experiments/.../logs/` | Reserved experiment debug log location; structured logs are in outputs |
| `logs/` | Reserved general project logs |
| `graphs/` | Reserved graph outputs; graph construction is deferred |
| `notebooks/` | Reserved exploratory notebooks; none are necessary yet |
| `scripts/setup/` | Official artifact downloader and protected GPU dependency constraints |
| `scripts/model_server/` | Background start/stop with saved process identity |
| `scripts/validation/` | Actual inference GPU sampling and offload verification |
| `tests/` | Ordinary unit/environment tests and opt-in live integration tests |
| `.runtime/` | Ignored portable Git, llama.cpp binaries/DLLs, downloads, server state and test scratch files |
| `.agents/skills/premortem/` | Plan-review skill used before the framework comparison |

The runnable framework adapters live under `experiments/framework_comparison/`.
`framework_tests/` holds notes and reserved extension locations. See
[project handoff](project-handoff.md) for the current work and recorded validation.

## Small deviations

`.runtime/` keeps portable executables inside the authorized project directory,
without a machine-wide install. `execution.py` separates the experiment flow from
its CLI. `test_experiment_001.py` adds end-to-end and failed-run evidence checks.
Python package initializers support execution with `python -m`.

One experiment configuration is maintained in the experiment folder rather than
duplicated under `configs/experiments/`. One resource registry is maintained under
`resources/fixtures/`; experiment fixtures point to it. Reserved directories have
a concise README or `.gitkeep`. No Experiment 002 implementation is included.
