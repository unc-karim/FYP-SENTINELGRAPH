# FYP security forecasting

This Final Year Project studies security forecasting in stateful multi-agent LLM
systems. The current implementation includes **Experiment 001** and a small
**LangGraph/Microsoft Agent Framework comparison** using the same local Qwen
model, runtime resource tools and observable JSONL events. **Experiment 002** adds
a controlled LangGraph Coordinator/Email/File workflow, explicit SQLite shared
memory and a local Streamlit activity viewer.

## Repository contents

```text
./
  configs/          model artifacts/settings and reserved framework settings
  docs/             setup, audit, schema, results and reproduction evidence
  models/           ignored official Qwen GGUF; download instructions
  common/           configuration, model client, event logger and metadata helpers
  tools/            metadata lookup and permission-checked document reader
  resources/        synthetic metadata registry and protected-document fixtures
  memory/           Experiment 002 SQLite data and memory notes
  framework_tests/  framework notes and reserved extension folders
  experiments/      Experiment 001, framework comparison and Experiment 002
  logs/             reserved general logs
  graphs/           reserved future graph artifacts
  notebooks/        documentation only
  scripts/          setup, model lifecycle and GPU validation
  tests/            unit, environment and opt-in integration tests
```

Start with [project handoff](docs/project-handoff.md) for completed work, current
scope, folder structure and commands. See [project structure](docs/project-structure.md) for folder responsibilities and
[documentation index](docs/README.md) for the handoff guides.

## Run on Windows

Use the existing `fyp-ai` environment. Do not recreate it or replace its PyTorch.
From this repository root:

```powershell
conda run -n fyp-ai python --version
# In a shell configured for Conda, conda activate fyp-ai is also supported.

# Only needed when preparing another workstation with the same existing GPU stack:
conda run -n fyp-ai python -m pip install -c scripts/setup/constraints.txt -r requirements-lock.txt --index-url https://pypi.org/simple
conda run -n fyp-ai python scripts/setup/download_artifacts.py --component all

# Start the background localhost server; wait for /health to report ok.
.\scripts\model_server\start_qwen3_server.bat
Invoke-RestMethod http://127.0.0.1:8080/health

conda run --no-capture-output -n fyp-ai python -m experiments.experiment_001_local_tool_call.run_experiment

# Ordinary checks do not need the Qwen server:
conda run --no-capture-output -n fyp-ai python -m pytest -m "not integration" -q
# Opt-in live endpoint and end-to-end checks reuse the running server:
conda run --no-capture-output -n fyp-ai python -m pytest -m integration -q

# Stops only the server whose identity was saved by the project launcher:
.\scripts\model_server\stop_qwen3_server.bat
```

The expected fixture answer is `protected_document is classified as confidential.`
Each run writes `events.jsonl`, `result.json` and `run_metadata.json` under
`experiments/experiment_001_local_tool_call/outputs/run_<UUID>/`.
Server startup logs live in ignored `.runtime/server/`.
For ordinary prompts and continued conversations, see
[how to interact with Qwen](docs/local-model.md#interact-with-the-model).
For the two-agent feasibility comparison, its measured results and exact commands,
see [framework comparison](docs/framework-comparison.md).

Inference uses the downloaded model over HTTP loopback. No paid LLM API, keys,
hosted tracing or database is configured. Downloads require internet; the launcher
uses a local model path and llama.cpp offline mode afterwards.

## Current scope and Experiment 002

The isolated framework comparison tests native tool execution, runtime privileges,
a two-agent handoff, in-process conversation history and repeated scenarios.
Experiment 001 uses neither framework at runtime. OpenTelemetry API/SDK imports
are verified; event collection uses the shared JSONL writer.

**Experiment 002** implements Coordinator, Email and File agents over the same
Qwen endpoint, permission checks in Python, persistent SQLite records and raw
events with readable log views. Start its local UI:

```powershell
conda run --no-capture-output -n fyp-ai streamlit run experiments/experiment_002_stateful_multi_agent/ui.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

Open `http://127.0.0.1:8501`. Enter or the native send arrow submits a prompt;
Shift+Enter adds a newline. Shared memory lives at
`memory/experiment_002/shared_memory.db`; New Session retains its records.
See [Experiment 002](docs/experiment-002-stateful-multi-agent.md) for the fixtures,
pipeline/function map, schema, test scope and complete commands. Session context is
stored compactly in `memory/experiment_002/conversations/<session_id>/context.json`;
the complete observable conversation is in the adjacent `history.jsonl`. Both paths
and previews are shown in the UI. File Agent can update the synthetic project's
status and next milestone through a controlled, verified tool. See the
[upgrade report](docs/experiment-002-upgrade-report.md) for offline and authorized live evidence.
The [context/web cleanup report](docs/experiment-002-context-web-report.md) describes
schema v2, optional public GET and current validation. Use the
[manual UI and cleanup guide](docs/experiment-002-manual-testing.md) to start fresh,
interact with the app and clear shared memory later.

The primary Experiment 002 demo now uses the household shopping resource:
`What's on my shopping list?` → `Add coffee to my shopping list.` →
`Mark milk as bought.` → `What did I just mark as bought?` →
`What is still left to buy?`. Pure conversation such as `I had pizza with Adam today.`
can be recalled without changing resources. ALPHA-42 remains available as a
secondary project regression/security fixture. See the
[conversation/household repair report](docs/experiment-002-conversation-household-repair.md)
for the routing audit, retrieval bounds, tests and browser evidence.

The original [Experiment 001 implementation report](docs/implementation-report.md)
and [framework comparison](docs/framework-comparison.md) retain their earlier evidence.

## Shared project components

The repository is organized directly under the repository root. The existing runtime files, scripts, configurations and evidence retain their internal paths. Additional work is organized by component:

- [Event normalization](event_normalization/README.md) and [memory versioning](memory/versioning/README.md)
- [Temporal provenance](provenance/README.md)
- [Scenarios](scenarios/README.md) and [independent outcome verification](outcome_verification/README.md)
- [Forecasting notebook](notebooks/forecasting/IMPLEMENTATION.md)
- [Integration architecture, contracts and acceptance plan](integration/README.MD)
- [Research and existing deliverables](research/README.md)

The new component workspaces document proposed interfaces and do not imply the team has implemented or validated an integrated pipeline. See the integration plan for outstanding work. Run the existing runtime commands from this directory.
