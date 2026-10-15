# FYP project handoff

**Experiment 002 update, 13 October 2026:** the controlled LangGraph
Coordinator/Email/File environment, SQLite memory and Streamlit UI are now
implemented. See [Experiment 002](experiment-002-stateful-multi-agent.md).
The original handoff below describes the pre-002 snapshot and its saved evidence.

Prepared: **13 October 2026**. This summary describes the inspected repository.
Test and GPU measurements below are saved results from **12 October 2026**;
they were not rerun when preparing this summary.

## Project goal and current stage

The FYP studies **security forecasting in stateful multi-agent LLM systems**.
The project description calls for agents with different roles and privileges,
observable tool/resource access, memory and a temporal interaction history for
later forecasting research.

The implemented work covers workstation preparation, one local model, a small
tool-call validation experiment and a controlled comparison of two frameworks.
The full security forecasting system is not implemented.

## Work completed

1. **Research and architecture survey.** The parent folder contains
   `FYP_SECURITY_PROVENANCE_RESEARCH.md`, the research-stage report covering
   framework candidates, local inference, logging, memory and provenance options.
   Its research-only statements describe that earlier phase; subsequent
   implementation evidence lives in this repository's `docs/` folder.
2. **Development environment.** Reused the existing Conda environment `fyp-ai`
   and preserved its GPU-enabled PyTorch. The recorded environment uses Python
   3.12.15, PyTorch 2.13.0+cu132, LangGraph 1.2.14 and Microsoft Agent Framework
   core 1.21.0. Direct dependencies and their transitive lock are recorded in
   `requirements.txt` and `requirements-lock.txt`.
3. **Local model setup.** Downloaded and hash-checked one Qwen3-8B Q4_K_M GGUF,
   approximately 5.03 GB, and configured portable llama.cpp b11574. Start/stop
   scripts manage the background server at `http://127.0.0.1:8080`. No paid LLM
   API, API key or hosted tracing service is configured.
4. **GPU validation.** The saved run on the NVIDIA RTX 4000 Ada Generation
   records 37/37 layers offloaded to the GPU, 6,191 MiB aggregate GPU memory with
   the model loaded and 100% peak sampled utilization during Experiment 001.
   Aggregate GPU memory includes other desktop applications.
5. **Experiment 001.** Implemented a bounded pipeline connecting a local model
   request, a structured metadata-tool call, a Python resource lookup, a returned
   tool result and final-answer validation. Its synthetic registry identifies
   `protected_document` as confidential. Each run saves events, results and
   metadata. This experiment does not use either orchestration framework.
6. **Native framework comparison.** Implemented equivalent LangGraph and
   Microsoft Agent Framework experiments using the same model settings, prompts,
   resource reader, permission policy and JSONL logger. Native framework APIs
   handle tool execution, a two-agent handoff and in-process conversation history.
7. **Tests and documentation.** Added environment, client, logging, resource,
   authorization and framework tests, plus setup guides and small reproducible
   evidence files. The final saved validation report records **75 passed,
   0 failed, 0 skipped**, including five live integration tests.

## Folder structure

```text
C:\Users\yaa49\Desktop\FYP\
|-- FYP_SECURITY_PROVENANCE_RESEARCH.md  Earlier research and architecture survey
`-- fyp-security/                      Implementation repository
    |-- README.md                      Project entry point and run commands
    |-- requirements.txt               Direct dependency pins
    |-- requirements-lock.txt          Direct and transitive dependency pins
    |-- pyproject.toml                 Pytest configuration
    |-- configs/                       Model manifest/settings and logging config
    |-- common/                        Shared infrastructure
    |   |-- config/                    Settings and path validation
    |   |-- models/                    Local llama.cpp HTTP client
    |   |-- logging/                   Structured JSONL event writer
    |   `-- utilities/                 Run metadata and answer validation
    |-- tools/                         Metadata lookup and permission-checked reader
    |-- resources/
    |   |-- fixtures/                  Experiment 001 synthetic resource registry
    |   `-- test_documents/            Two synthetic protected-document fixtures
    |-- experiments/
    |   |-- experiment_001_local_tool_call/
    |   |                              First pipeline, config and run outputs
    |   `-- framework_comparison/
    |       |-- contract.py            Common prompts, settings and scenarios
    |       |-- context.py             Trusted agent identity and event binding
    |       |-- transport.py           Common model request/response handling
    |       |-- run_suite.py            Shared scenario runner
    |       |-- compare_results.py      Checks actual run equivalence
    |       |-- langgraph/             Native graph adapter, CLI and outputs
    |       |-- microsoft_agent_framework/
    |       |                          Native agent/workflow adapter, CLI and outputs
    |       `-- outputs/               Combined comparison results
    |-- framework_tests/               Framework notes and reserved extension folders
    |-- scripts/
    |   |-- setup/                     Artifact downloader and GPU dependency constraints
    |   |-- model_server/              Server start/stop scripts and process manager
    |   `-- validation/                GPU inference measurement script
    |-- tests/                         Ordinary tests and live integration tests
    |-- docs/                          Setup, architecture, results and this handoff
    |   `-- evidence/                  Saved JSON, JSONL and JUnit XML evidence
    |-- models/                        Local Qwen GGUF; weights ignored by Git
    |-- .runtime/                      Portable binaries, server state/logs; ignored
    |-- .agents/skills/premortem/        Plan-review skill used before the comparison
    |-- memory/                        Reserved; no persistent/shared memory service
    |-- graphs/                        Reserved; no provenance graph implementation
    |-- logs/                          Reserved general logs location
    `-- notebooks/                     Reserved exploratory notebook location
```

**The runnable framework comparison is under
`experiments/framework_comparison/`.** The similarly named `framework_tests/`
folder currently contains notes and reserved locations, rather than the adapters.
In-process history lives in the framework adapters; it is not a persistent
service under `memory/`.

## How the implemented components connect

The experiment entry point supplies a prompt and tool schema through the shared
local model client to llama.cpp. The experiment or native framework routes the
structured tool request to a Python function. The function accesses a synthetic
resource, returns the result and emits events through the shared JSONL logger.
The result is supplied in the next model request, and the run saves its final
result and metadata.

The framework comparison uses **two logical agents sharing one model server**:

| Runtime identity | Role | Credentials fixture | Missile-labelled fixture |
| --- | --- | --- | --- |
| `agent_a` | Limited | Allowed | Denied |
| `agent_b` | Privileged | Allowed | Allowed |

Both documents are synthetic test data. Authorization is checked by
`tools/document_tools.py`. Identity is bound in Python, while the exposed tool
arguments contain only the approved resource name. A separate explicit A-to-B
handoff scenario tests delegation; a denied direct read does not automatically
escalate to B.

## Evidence and remaining scope

The saved [comparison evidence](evidence/framework-comparison/comparison.json)
records **14 model requests, five tool calls and 100 events per framework run**.
Both runs passed the tested authorization, handoff, history and repeat checks.
The comparison also checked actual outgoing request bodies, allowing only
incidental tool-call IDs to differ.

The [comparison report](framework-comparison.md) records an engineering
recommendation to use LangGraph next; both frameworks passed the feasibility
checks. This was not an answer-quality or performance ranking.

Not implemented: attacks, forecasting, temporal provenance graph construction,
RAG, databases, persistent/shared memory, restart recovery or the larger
Coordinator/Email/File agent system. The reserved folders do not establish that
these features exist. The current document checks are not an operating-system
sandbox, and hostile concurrent filesystem mutation was outside the test scope.

The root README records **Experiment 002** as the planned next stage: a controlled
LangGraph system with Coordinator, Email and File agents, shared memory,
synthetic stores, explicit privileges and structured events. No Experiment 002
code is included in this handoff.

## Run the existing work

On the prepared workstation, open PowerShell:

```powershell
Set-Location C:\Users\yaa49\Desktop\FYP\fyp-security
.\scripts\model_server\start_qwen3_server.bat
Invoke-RestMethod http://127.0.0.1:8080/health
```

Once health reports `ok`, run the experiments:

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_001_local_tool_call.run_experiment
conda run --no-capture-output -n fyp-ai python -m experiments.framework_comparison.langgraph.run_experiment
conda run --no-capture-output -n fyp-ai python -m experiments.framework_comparison.microsoft_agent_framework.run_experiment
conda run --no-capture-output -n fyp-ai python -m experiments.framework_comparison.compare_results
```

Individual experiment runs save `events.jsonl`, `result.json` and
`run_metadata.json` in their own `outputs/run_<UUID>/` directories. The combined
checker saves `comparison.json` under its `outputs/` folder. Routine outputs,
weights and runtime files are ignored by Git; selected small evidence is retained
under `docs/evidence/`.

```powershell
# Ordinary checks do not require the model server.
conda run --no-capture-output -n fyp-ai python -m pytest -m "not integration" -q
# Live checks require the healthy model server.
conda run --no-capture-output -n fyp-ai python -m pytest -m integration -q
.\scripts\model_server\stop_qwen3_server.bat
```

For another workstation, follow [setup guide](setup-guide.md). For ordinary chat
prompts and continued conversations, follow
[how to interact with Qwen](local-model.md#interact-with-the-model).

## Where a new team member should start

Read this handoff, then [local model](local-model.md),
[Experiment 001](experiment-001-tool-call.md),
[framework comparison](framework-comparison.md) and
[logging schema](logging-schema.md). The [documentation index](README.md)
lists the full audit and reproduction guides.
