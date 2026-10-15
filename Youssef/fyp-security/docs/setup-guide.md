# Windows setup guide

## Existing environment

This setup targets the already working `fyp-ai` Conda environment with Python
3.12 and CUDA-enabled PyTorch 2.13.0+cu132. It does not bootstrap a new GPU stack.
On another machine, verify that prerequisite separately before following these commands.

Use PowerShell without a profile (`powershell.exe -NoProfile`) on this workstation.
The default unqualified `python` resolves to a different installation.

```powershell
Set-Location C:\Users\yaa49\Desktop\FYP\fyp-security
conda env list
conda run -n fyp-ai python -c "import sys,torch; print(sys.executable); print(torch.__version__,torch.cuda.is_available(),torch.version.cuda)"
nvidia-smi
conda run -n fyp-ai python -m pip check
```

## Dependencies

Official package names were verified first; see [framework dependencies](framework-dependencies.md).
The original dry run was:

```powershell
conda run -n fyp-ai python -m pip install --dry-run --report docs/evidence/dependency-plan.json --index-url https://pypi.org/simple -c scripts/setup/constraints.txt langgraph agent-framework-core pytest opentelemetry-api opentelemetry-sdk
```

The reviewed result was converted to `requirements-lock.txt`. Install that pinned
set, preserving the GPU stack:

```powershell
conda run -n fyp-ai python -m pip install --index-url https://pypi.org/simple -c scripts/setup/constraints.txt -r requirements-lock.txt --report docs/evidence/dependency-install.json
conda run -n fyp-ai python -m pip check
conda run -n fyp-ai python -c "import agent_framework; from langgraph.graph import StateGraph; import opentelemetry.sdk.trace"
```

`requirements.txt` lists direct dependencies. The project lock records directly
requested dependencies and their complete transitive closure for this Windows
Python 3.12 environment. It was completed from installed metadata after the
reviewed installation; a second dry run confirmed it requires no changes here.
The entire workstation is recorded in `docs/environment-freeze.txt`. The snapshot
is evidence, not an instruction to overwrite another workstation's GPU packages.

## Official portable software and model

```powershell
conda run --no-capture-output -n fyp-ai python scripts/setup/download_artifacts.py --component all
.\.runtime\git\cmd\git.exe --version
.\.runtime\llama.cpp\b11574\llama-server.exe --version
.\.runtime\llama.cpp\b11574\llama-server.exe --list-devices
```

The downloader uses the pinned official URLs, checks sizes and SHA-256 values,
then extracts portable Git and CUDA llama.cpp under `.runtime/`. The only GGUF
is under `models/qwen3-8b/`. Downloads can be resumed; model downloads use bounded
HTTP byte ranges. No Conda environment, driver or CUDA toolkit is replaced.

Initialize local Git only if this project has no repository yet:

```powershell
if (-not (Test-Path .git)) { .\.runtime\git\cmd\git.exe init -b main }
.\.runtime\git\cmd\git.exe status --short
```

No remote or commit identity is required. Git LFS is unnecessary because weights
are downloaded over HTTPS and excluded from Git.

## Start, validate, run, stop

```powershell
.\scripts\model_server\start_qwen3_server.bat
Invoke-RestMethod http://127.0.0.1:8080/health
conda run --no-capture-output -n fyp-ai python -m scripts.validation.verify_gpu_inference
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_001_local_tool_call.run_experiment
conda run --no-capture-output -n fyp-ai python -m pytest -m "not integration" -q
conda run --no-capture-output -n fyp-ai python -m pytest -m integration -q
.\scripts\model_server\stop_qwen3_server.bat
```

Loading takes time; retry the health query until its status is `ok`. The validation
script waits up to 120 seconds for readiness, verifies full GPU layer offload,
and records utilization during the real Experiment 001 run. It fails if that
evidence is absent. Integration tests require the already running server and
fail on an unavailable endpoint rather than silently passing.

Inference runs with offline mode and no API keys. Internet is needed for initial
PyPI/GitHub/Hugging Face downloads only. See [local model](local-model.md) for all
launch arguments and [troubleshooting](troubleshooting.md) for observed issues.
