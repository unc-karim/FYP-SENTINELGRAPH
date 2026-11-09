# Environment audit

Inspected on 2026-10-12 before installing project dependencies.

| Item | Observed initial state |
| --- | --- |
| Conda environment | `fyp-ai` exists; left in place |
| Python | 3.12.15; `C:\Users\yaa49\.conda\envs\fyp-ai\python.exe` |
| Unqualified Python | Resolves to unrelated Python 3.9; use `conda run -n fyp-ai` |
| PyTorch | 2.13.0+cu132; CUDA available; CUDA 13.2; cuDNN 92000 |
| GPU | NVIDIA RTX 4000 Ada Generation; 20,475 MiB reported by nvidia-smi |
| Driver | 596.72; driver reports CUDA 13.2 |
| GPU baseline | 1,021 MiB used; 3% utilization in initial snapshot |
| System RAM | 68,410,585,088 bytes (63.71 GiB) |
| C: disk free | Approximately 1.27 TB |
| Git / Git LFS | Not on PATH; standard Git installation path absent |
| CMake / Ninja | Not on PATH; standard CMake installation path absent |
| Visual Studio installer | Standard `vswhere.exe` path absent; compilation not needed |
| llama.cpp / Ollama | Not on PATH; checked standard user directories absent |
| Hugging Face cache | Default cache absent; no HF cache override found |
| Existing Qwen weights | None found in workspace/default cache locations checked |
| Frameworks | LangGraph and Microsoft Agent Framework absent |
| Testing / observability | pytest and OpenTelemetry packages absent |
| Existing configuration | pydantic 2.14.1, PyYAML 6.0.3, python-dotenv 1.2.4 |
| Other available packages | requests 2.34.2, huggingface-hub 1.33.0, NetworkX 3.6.1, transformers 5.19.0, accelerate 1.15.0 |

Needed: portable Git, CUDA llama.cpp binaries/runtime DLLs, one official Qwen GGUF,
LangGraph, Microsoft Agent Framework core, pytest, OpenTelemetry API/SDK and their
required dependencies. Git LFS, compilers, pytest-asyncio, formal PROV library and
database software are unnecessary for Experiment 001.

Compatibility notes: preserve torch/torchvision versions with pip constraints;
inspect the resolver before installation. Use the CUDA 12.4 llama.cpp build with
its bundled runtime DLLs instead of the newer CUDA 13.4 build. The driver reports
CUDA 13.2, and the selected CUDA 12.4 server was validated here. This does not
replace system CUDA or PyTorch CUDA.

PowerShell profile loading initially failed under the machine's execution policy.
Subsequent commands use a profile-free shell; no system policy change was made.

Full before/after package snapshots and hardware evidence are stored under
`docs/evidence/`. Final verification is recorded in `docs/implementation-report.md`.
