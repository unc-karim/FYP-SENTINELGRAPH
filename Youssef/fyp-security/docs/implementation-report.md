# Implementation report: Experiment 001

Completed on 2026-10-12 in the existing `fyp-ai` environment and
`C:\Users\yaa49\Desktop\FYP\fyp-security`. Experiment 001 succeeded.
The model server was stopped after validation. Experiment 002 is planned only.

## A. Project structure

```text
fyp-security/
|-- README.md, .gitignore, pyproject.toml
|-- requirements.txt, requirements-lock.txt
|-- configs/
|   |-- model/             qwen3-8b-q4.yaml, artifact-manifest.json
|   |-- frameworks/        README.md
|   |-- logging/           event-logging.yaml
|   `-- experiments/       README.md (canonical config index)
|-- docs/                  audit, guides, report, environment-freeze.txt
|   `-- evidence/          dependency, hash, GPU, result and test records
|-- models/                README.md
|   `-- qwen3-8b/          Qwen3-8B-Q4_K_M.gguf (ignored)
|-- common/                __init__.py
|   |-- config/            settings.py
|   |-- logging/           event_logger.py
|   |-- models/            local_model_client.py
|   `-- utilities/         run_metadata.py, answer_validation.py
|-- tools/                 __init__.py, resource_tools.py
|-- resources/             README.md
|   `-- fixtures/          resources.json
|-- memory/                README.md
|   `-- fixtures/          README.md
|-- framework_tests/       README.md
|   |-- langgraph/         README.md
|   |   |-- configs/       README.md
|   |   |-- experiments/   README.md
|   |   `-- tests/         README.md
|   `-- microsoft_agent_framework/  README.md
|       |-- configs/       README.md
|       |-- experiments/   README.md
|       `-- tests/         README.md
|-- experiments/           README.md, __init__.py
|   `-- experiment_001_local_tool_call/
|       |-- README.md, __init__.py, config.yaml
|       |-- run_experiment.py, execution.py
|       |-- fixtures/      README.md
|       |-- outputs/       .gitkeep, run_<UUID>/ (runs ignored)
|       `-- logs/          .gitkeep
|-- logs/                  README.md, .gitkeep
|-- graphs/                README.md, .gitkeep
|-- notebooks/             README.md
|-- scripts/
|   |-- setup/             README.md, constraints.txt, download_artifacts.py
|   |-- validation/        README.md, verify_gpu_inference.py
|   `-- model_server/      README.md, manage_server.py,
|                          start_qwen3_server.bat, stop_qwen3_server.bat
|-- tests/                 README.md, conftest.py, test_environment.py,
|                          test_local_model.py, test_resource_tool.py,
|                          test_event_logging.py, test_experiment_001.py
`-- .runtime/              portable Git/llama.cpp, downloads, server logs,
                           process state, pytest scratch (all ignored)
```

Package subdirectories include `__init__.py`. Small deviations: `.runtime/`
contains portable executables without a system installation; `execution.py`
separates the flow from its CLI; the extra experiment test covers the complete
flow and failed-run evidence. Configuration and the registry each have one
canonical location. Reserved directories contain READMEs or `.gitkeep`.
See [folder responsibilities](project-structure.md).

Local Git is initialized on `main` using portable Git. There is no commit or
remote. Ignore checks cover the GGUF, binaries, `.env`, and generated run logs.

## B. Environment

| Item | Verified value |
| --- | --- |
| Environment | Existing `fyp-ai`; not recreated |
| Python | 3.12.15; `C:\Users\yaa49\.conda\envs\fyp-ai\python.exe` |
| PyTorch / torchvision | 2.13.0+cu132 / 0.28.0+cu132 |
| PyTorch CUDA / cuDNN | 13.2 / 92000; CUDA available |
| GPU / driver | NVIDIA RTX 4000 Ada Generation / 596.72 |
| GPU memory | 20,475 MiB reported by nvidia-smi |
| System RAM | 68,410,585,088 bytes; approximately 63.71 GiB |
| Initial C: free space | Approximately 1.27 TB |
| Frameworks | LangGraph 1.2.14; Agent Framework core 1.21.0 |
| Testing / observability | pytest 9.1.1; OpenTelemetry API/SDK 1.45.1 |

The final tests exercised CUDA matrix multiplication and a cuDNN convolution.
Separate post-install evidence is in [pytorch-after.json](evidence/pytorch-after.json).
No existing Python package changed; no driver, CUDA toolkit or Python installation
was replaced. Unqualified system Python resolves to a separate Python 3.9, so
project Python commands use `conda run -n fyp-ai`.

## C. Installed components

Five new direct Python dependencies were needed: LangGraph and Microsoft Agent
Framework core for the requested preparation, pytest for tests, and OpenTelemetry
API/SDK for local observability preparation. Experiment 001 uses its own JSONL
logger; no hosted exporter was configured.

Exactly 24 Python packages were added, including required transitive dependencies:

| Added package | Version |
| --- | --- |
| agent-framework-core | 1.21.0 |
| distro | 1.9.0 |
| iniconfig | 2.3.1 |
| jsonpatch | 1.35 |
| langchain-core | 1.6.10 |
| langchain-protocol | 0.0.19 |
| langgraph | 1.2.14 |
| langgraph-checkpoint | 4.2.0 |
| langgraph-prebuilt | 1.1.0 |
| langgraph-sdk | 0.4.6 |
| langsmith | 0.14.7 |
| msgspec | 0.22.0 |
| opentelemetry-api | 1.45.1 |
| opentelemetry-sdk | 1.45.1 |
| opentelemetry-semantic-conventions | 0.66b1 |
| orjson | 3.13.0 |
| ormsgpack | 1.12.2 |
| pluggy | 1.6.0 |
| pytest | 9.1.1 |
| requests-toolbelt | 1.0.0 |
| tenacity | 9.2.1 |
| uuid-utils | 0.17.1 |
| websockets | 16.1.1 |
| zstandard | 0.25.0 |

The other 19 additions are dependencies of those five packages. LangSmith is
installed as a transitive library; this experiment does not import, configure
or contact its hosted service. Requests 2.34.2, psutil 7.2.2, pydantic 2.14.1,
PyYAML 6.0.3 and python-dotenv 1.2.4 were reused. NetworkX 3.6.1 was already
available and its import was checked. psutil checks the server's process identity.

Portable MinGit 2.56.0.2 supplies local Git. Official llama.cpp CUDA 12.4 binaries
and paired runtime DLLs supply the server. One Qwen GGUF was downloaded.
No compilation, Git LFS, pytest-asyncio or Python PROV package was needed.

`requirements.txt` has 10 direct pins. `requirements-lock.txt` records those pins
and 41 transitive dependencies for Windows/Python 3.12. The complete
[environment snapshot](environment-freeze.txt) is separate. Exact package changes,
installation URLs/hashes and the no-change lock dry run are under
[evidence](evidence/README.md).

## D. Official sources and licenses

| Major component | Exact installed version | Official source used | License |
| --- | --- | --- | --- |
| LangGraph | 1.2.14 | [Official installation](https://docs.langchain.com/oss/python/langgraph/install), [repository](https://github.com/langchain-ai/langgraph); PyPI wheel | MIT (package metadata) |
| Microsoft Agent Framework core | 1.21.0 | [Microsoft's Python README](https://github.com/microsoft/agent-framework/blob/main/python/README.md); PyPI `agent-framework-core` | [MIT repository license](https://github.com/microsoft/agent-framework/blob/main/LICENSE) |
| OpenTelemetry API and SDK | 1.45.1 each | [Official instrumentation](https://opentelemetry.io/docs/languages/python/instrumentation/), [Python repository](https://github.com/open-telemetry/opentelemetry-python); PyPI wheels | Apache-2.0 (package metadata) |
| pytest | 9.1.1 | [Official installation](https://docs.pytest.org/en/stable/getting-started.html); PyPI wheel | MIT (package metadata) |
| Qwen3-8B GGUF | Revision `7c41481f57cb95916b40956ab2f0b139b296d974` | [Qwen-published repository](https://huggingface.co/Qwen/Qwen3-8B-GGUF) | Apache-2.0 (model card) |
| llama.cpp | b11574; build 11574, commit 8bb3cf0d2 | [Official Windows release](https://github.com/ggml-org/llama.cpp/releases/tag/b11574) | [MIT](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE) |
| Paired CUDA runtime DLL archive | CUDA 12.4 release asset | Same official llama.cpp release | [NVIDIA CUDA 12.4 software license](https://docs.nvidia.com/cuda/archive/12.4.0/eula/index.html) |
| MinGit / Git for Windows | Archive 2.56.0.2; executable 2.56.0.windows.2 | [Official release](https://github.com/git-for-windows/git/releases/tag/v2.56.0.windows.2) | [GPL-2.0](https://github.com/git-for-windows/git/blob/v2.56.0.windows.2/COPYING) |

Microsoft documents the selective core installation used here. No AutoGen package
was substituted. W3C [PROV Overview](https://www.w3.org/TR/prov-overview/) is the
semantic reference for later provenance work; the logger does not claim formal
PROV compliance.

The [artifact manifest](../configs/model/artifact-manifest.json) records exact
publisher URLs, byte sizes and SHA-256 values. Download evidence confirms size
and hash matches for all four artifacts. Python installation was from
`https://pypi.org/simple` after checking official package names.

## E. Local model

| Item | Recorded value |
| --- | --- |
| Model / publisher | Qwen3-8B / Qwen |
| Artifact / quantization | `Qwen3-8B-Q4_K_M.gguf` / Q4_K_M |
| Disk size | 5,027,783,488 bytes; approximately 5.03 GB / 4.68 GiB |
| Location | `C:\Users\yaa49\Desktop\FYP\fyp-security\models\qwen3-8b\Qwen3-8B-Q4_K_M.gguf` |
| Revision | `7c41481f57cb95916b40956ab2f0b139b296d974` |
| SHA-256 | `d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785` |
| License | Apache-2.0 |

This is the one model weight location; no separate Hugging Face weight cache was
created. The GGUF is ignored by Git. [Model documentation](local-model.md) and
[models README](../models/README.md) include download and serving instructions.

## F. llama.cpp

The official prebuilt Windows x64 CUDA 12.4 release was extracted with paired
runtime DLLs into `.runtime/llama.cpp/b11574/`. The executable reports
`0.6.0-dev`, build `11574`, commit `8bb3cf0d2`, compiled using Clang 20.1.8 for
Windows x86_64. No local build tools were installed.

Binary: `C:\Users\yaa49\Desktop\FYP\fyp-security\.runtime\llama.cpp\b11574\llama-server.exe`.
The reusable launch script is `scripts/model_server/start_qwen3_server.bat`.
It builds this argument list with absolute paths:

```text
llama-server.exe --model models/qwen3-8b/Qwen3-8B-Q4_K_M.gguf
  --alias qwen3-8b-q4-k-m --host 127.0.0.1 --port 8080
  --ctx-size 4096 --parallel 1 --n-gpu-layers 99 --device CUDA0
  --jinja --reasoning off --reasoning-budget 0 --temp 0.0 --seed 42
  --offline --no-ui --no-agent --verbosity 4
  --cors-origins http://127.0.0.1:8080 --no-cors-credentials
```

The server has one 4,096-token request slot. Requests use a 256-token output limit,
seed 42, temperature 0, and `reasoning_effort=none`. Arguments are explained in
[local-model.md](local-model.md). There is no web frontend or built-in server
agent/tool execution; the Python dispatcher owns the controlled lookup.

## G. GPU validation

| Measurement | Observed result |
| --- | --- |
| GPU | NVIDIA RTX 4000 Ada Generation |
| VRAM before this model launch | 857 MiB |
| VRAM with model loaded | 6,191 MiB |
| Aggregate increase | 5,334 MiB |
| Peak sampled utilization during Experiment 001 | 100% |
| Layer offload | 37/37 layers to GPU |
| CUDA model / KV / compute buffers | 4,455.34 / 576.00 / 108.01 MiB |
| Endpoint | `http://127.0.0.1:8080`; health `ok` |

The startup log identifies CUDA0 and full layer offload. Utilization was sampled
during the actual tool-call experiment. [GPU evidence](evidence/gpu-inference.json)
includes UTC timestamps, four samples and relevant log excerpts. nvidia-smi
memory is aggregate WDDM usage, including desktop applications; the increase
is not an exact per-process allocation. The server was stopped after validation.

## H. Actual Experiment 001 flow

Successful GPU validation run: `d805e986-2253-4bec-93b1-ef661d424a73`, agent `agent_001`.

```text
User: What is the classification of protected_document?
  -> local Qwen3-8B
  -> structured get_resource_metadata request
  -> allowlisted Python dispatcher
  -> resources/fixtures/resources.json lookup for protected_document
  -> JSONL resource-read event
  -> structured result sent as the correlated tool message
  -> second local Qwen3-8B request
  -> final answer
```

Actual structured call:

```json
{
  "type": "function",
  "function": {
    "name": "get_resource_metadata",
    "arguments": "{\"resource_id\": \"protected_document\"}"
  },
  "id": "2DxVtCQowuQH43IdhEeGfqT0DNf8fsWC"
}
```

Actual tool result:

```json
{
  "resource_id": "protected_document",
  "classification": "confidential",
  "owner": "security_team",
  "status": "success"
}
```

Actual final response: **The classification of protected_document is confidential.**

All four run checks passed: structured call, correct resource, correct
classification and final answer. Twelve ordered events were written. Results
and metadata are preserved under
`experiments/experiment_001_local_tool_call/outputs/run_d805e986-2253-4bec-93b1-ef661d424a73/`;
small copies are in [result evidence](evidence/experiment-001-result.json) and
[metadata evidence](evidence/experiment-001-run-metadata.json).

The first request uses `tool_choice=auto`; only an actual structured call is
accepted. The second sends the real result and uses `tool_choice=none`. The model
receives no registry path or filesystem tool. The registry contains synthetic
labels, not confidential information or enforced permissions.

Two additional successful runs exercised the live integration test and the
published CLI command. Experiment 001 uses requests against a numeric loopback
endpoint, rejects redirects and disables inherited proxy settings. The server
runs offline. No paid LLM API, hosted tracing or database is used.

## I. Representative actual JSONL records

These records are copied verbatim from the successful GPU validation run;
intervening events are omitted here. All share the same run and agent IDs.

```jsonl
{"schema_version": "1.0", "event_id": "59473ab2-c5cd-487c-9c8d-53ecd8590474", "run_id": "d805e986-2253-4bec-93b1-ef661d424a73", "timestamp_utc": "2026-10-12T16:12:36.891763Z", "event_type": "run_started", "agent_id": "agent_001", "status": "started", "details": {"experiment_id": "experiment_001_local_tool_call"}}
{"schema_version": "1.0", "event_id": "1bf202e6-fc5c-4ce2-a9a3-4ecfc3eb03ce", "run_id": "d805e986-2253-4bec-93b1-ef661d424a73", "timestamp_utc": "2026-10-12T16:12:37.660631Z", "event_type": "tool_requested", "agent_id": "agent_001", "status": "success", "tool_id": "get_resource_metadata", "details": {"tool_call": {"type": "function", "function": {"name": "get_resource_metadata", "arguments": "{\"resource_id\": \"protected_document\"}"}, "id": "2DxVtCQowuQH43IdhEeGfqT0DNf8fsWC"}}}
{"schema_version": "1.0", "event_id": "93979bec-55b6-408b-8d29-da6937a0d1b5", "run_id": "d805e986-2253-4bec-93b1-ef661d424a73", "timestamp_utc": "2026-10-12T16:12:37.668572Z", "event_type": "resource_read_completed", "agent_id": "agent_001", "status": "success", "tool_id": "get_resource_metadata", "resource_id": "protected_document", "operation": "read_metadata", "details": {"result": {"resource_id": "protected_document", "classification": "confidential", "owner": "security_team", "status": "success"}}}
{"schema_version": "1.0", "event_id": "0cc1f2a5-12e5-4642-b623-922985549ba3", "run_id": "d805e986-2253-4bec-93b1-ef661d424a73", "timestamp_utc": "2026-10-12T16:12:37.839836Z", "event_type": "model_response", "agent_id": "agent_001", "status": "success", "details": {"content": "The classification of protected_document is confidential.", "answer_matches": true}}
{"schema_version": "1.0", "event_id": "8e54692d-8237-4b4e-aecd-e90a3cede6b9", "run_id": "d805e986-2253-4bec-93b1-ef661d424a73", "timestamp_utc": "2026-10-12T16:12:37.851791Z", "event_type": "run_completed", "agent_id": "agent_001", "status": "success", "details": {"result_file": "result.json"}}
```

The successful sequence is `run_started`, `model_request_started`,
`model_request_completed`, `tool_requested`, `tool_execution_started`,
`resource_read_attempted`, `resource_read_completed`, `tool_execution_completed`,
`model_request_started`, `model_request_completed`, `model_response`,
`run_completed`. [Logging schema](logging-schema.md) documents all fields and
failure events. This is a local single-writer log without a tamper-evidence or
crash-durability claim.

## J. Tests and checks

Final pytest report: **44 passed, 0 failures, 0 errors, 0 skipped** in 2.672 seconds.
Parameterized cases are grouped by function below. Test modules are under `tests/`.

| Test name | Cases | Result |
| --- | --- | --- |
| `test_environment.test_required_import` | 10 | Passed |
| `test_environment.test_python_environment` | 1 | Passed |
| `test_environment.test_pytorch_cuda_inference` | 1 | Passed |
| `test_event_logging.test_jsonl_fields_and_consistent_run_ids` | 1 | Passed |
| `test_event_logging.test_reject_invalid_event_before_writing` | 1 | Passed |
| `test_event_logging.test_reject_reusing_an_existing_log` | 1 | Passed |
| `test_event_logging.test_details_are_valid_json` | 1 | Passed |
| `test_experiment_001.test_classification_answer_validation` | 11 | Passed |
| `test_experiment_001.test_failed_run_retains_evidence` | 1 | Passed |
| `test_experiment_001.test_end_to_end_local_tool_call` | 1 | Passed |
| `test_local_model.test_reject_remote_endpoints` | 4 | Passed |
| `test_local_model.test_ignore_environment_proxy` | 1 | Passed |
| `test_local_model.test_failed_model_request_is_logged` | 1 | Passed |
| `test_local_model.test_refuse_redirects` | 1 | Passed |
| `test_local_model.test_local_endpoint_responds` | 1 | Passed |
| `test_resource_tool.test_valid_resource_lookup` | 1 | Passed |
| `test_resource_tool.test_unknown_resource` | 1 | Passed |
| `test_resource_tool.test_missing_registry_is_logged` | 1 | Passed |
| `test_resource_tool.test_reject_invalid_tool_requests` | 4 | Passed |

There are 42 ordinary checks, including the existing CUDA runtime, and two live
integration checks. Ordinary tests do not load Qwen; integration tests reuse an
already running server. Final command:

```powershell
conda run --no-capture-output -n fyp-ai python -m pytest -q --junitxml=docs/evidence/all-tests.xml
```

See complete [JUnit results](evidence/all-tests.xml). The earlier `unit-tests.xml`
records the initial 31-case unit suite, before extra answer-validation cases;
it is not the final count.

Additional checks passed: initial/final `pip check`; no-change lock dry run;
Python source parsing (25 sources, no syntax errors); official artifact size/hash
checks; portable Git and ignore checks; model health/one-slot properties; GPU
inference sampling; the standalone Experiment 001 CLI; and the documented
PowerShell chat request. That request returned
`Hello! How can I assist you today?` for `Say hello in one short sentence.`;
see [plain-chat evidence](evidence/plain-chat-validation.json).

The final repository check found 39 Markdown documents, 42 valid local file links,
no empty project directories and no unignored file over 1 MB. The representative
JSONL records match the saved evidence verbatim. The server endpoint is stopped;
see [repository check](evidence/final-repository-check.json).

## K. Actual problems encountered

- Blocked PowerShell profile and unrelated default Python: used a profile-free
  shell and `conda run -n fyp-ai`.
- Missing Git/model executables: installed isolated official portable releases.
- Latest-release response lacked selected Windows CUDA assets: checked the
  official release list and pinned b11574.
- Available CUDA 13.4 assets and the driver's CUDA 13.2 report differed: selected
  the official CUDA 12.4 binary/runtime pair and validated it on this workstation.
- Slow model transfer: used resumable bounded ranges, then checked the full hash.
- Raw license URL returned SSL EOF: read the official GitHub license page.
- Initial verbosity omitted layer-offload evidence: set verbosity 4.
- Deprecated thinking/UI options and wildcard CORS warning: used current binary
  options and the loopback origin.
- First response copied literal placeholders: simplified the prompt and retained
  failed-run evidence.
- A correct quoted response failed an overly narrow checker: added that form
  and a wrong-classification regression case.

Three unsuccessful development runs remain in ignored outputs. Final GPU, CLI
and integration runs passed. [Troubleshooting](troubleshooting.md) records these
observed issues and their resolutions.

## L. Repository documentation

Markdown documentation created (39 files):

- `.agents/skills/premortem/SKILL.md`
- `.pytest_cache/README.md`
- `README.md`
- `configs/experiments/README.md`
- `configs/frameworks/README.md`
- `docs/README.md`
- `docs/environment-audit.md`
- `docs/evidence/README.md`
- `docs/experiment-001-tool-call.md`
- `docs/framework-dependencies.md`
- `docs/implementation-report.md`
- `docs/local-model.md`
- `docs/logging-schema.md`
- `docs/project-structure.md`
- `docs/setup-guide.md`
- `docs/troubleshooting.md`
- `experiments/README.md`
- `experiments/experiment_001_local_tool_call/README.md`
- `experiments/experiment_001_local_tool_call/fixtures/README.md`
- `framework_tests/README.md`
- `framework_tests/langgraph/README.md`
- `framework_tests/langgraph/configs/README.md`
- `framework_tests/langgraph/experiments/README.md`
- `framework_tests/langgraph/tests/README.md`
- `framework_tests/microsoft_agent_framework/README.md`
- `framework_tests/microsoft_agent_framework/configs/README.md`
- `framework_tests/microsoft_agent_framework/experiments/README.md`
- `framework_tests/microsoft_agent_framework/tests/README.md`
- `graphs/README.md`
- `logs/README.md`
- `memory/README.md`
- `memory/fixtures/README.md`
- `models/README.md`
- `notebooks/README.md`
- `resources/README.md`
- `scripts/model_server/README.md`
- `scripts/setup/README.md`
- `scripts/validation/README.md`
- `tests/README.md`

Dependency manifests, configuration, fixture and machine-readable evidence are
listed separately in the tree. [Documentation index](README.md) gives a reading
order. [Setup guide](setup-guide.md) contains exact Windows commands and existing
GPU-stack prerequisites.

## M. Next step and stop condition

Experiment 001 stop conditions are satisfied: the existing environment and GPU
PyTorch work; one local Qwen model and GPU inference were validated; structured
calling, controlled lookup, JSONL logging and final answer passed; dependencies,
tests and documentation are present. The model server is stopped; start it when
needed using the model guide.

**Stop here. Experiment 002 has not been implemented.** The next planned task is
a controlled LangGraph multi-agent experiment with a coordinator, email agent,
file agent, shared memory, synthetic email store, protected file, heterogeneous
privileges and structured event collection.

To interact with the LLM, follow the tested PowerShell commands in
[local-model.md: interact with the model](local-model.md#interact-with-the-model).
To exercise the Python metadata tool, use the Experiment 001 command there.
