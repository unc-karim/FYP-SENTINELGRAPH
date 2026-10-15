# Observed workstation issues

| Issue observed | Resolution used |
| --- | --- |
| PowerShell tried loading a blocked network-hosted profile | Ran commands with a profile-free shell. No execution-policy change was made. |
| Unqualified `python` pointed to Python 3.9 rather than `fyp-ai` | Used `conda run -n fyp-ai` consistently. |
| Git, Git LFS, CMake, Ninja and model server were absent from PATH | Added official portable MinGit and CUDA llama.cpp inside ignored `.runtime/`. LFS and build tools were unnecessary. |
| llama.cpp's GitHub `releases/latest` returned version `v0.6.0` without the selected Windows CUDA assets | Inspected the official releases list and pinned the available Windows CUDA release `b11574` with publisher checksums. |
| Current CUDA 13 llama.cpp release assets were built for CUDA 13.4 while nvidia-smi reported driver CUDA 13.2 | Selected the official CUDA 12.4 build and its paired runtime DLL archive; existing drivers/toolkit/PyTorch were left untouched. |
| Model download transfer was slow | Added resumable bounded HTTP byte ranges for the same pinned artifact. Combined file still requires the official SHA-256 check. |
| A metadata fetch from raw.githubusercontent.com ended with an SSL EOF error | Read the same official repository license through its GitHub page. TLS verification was not disabled. |
| The initial healthy server's default verbosity omitted its layer-offload count, so GPU validation refused to continue | Enabled verbosity 4 to capture full-offload evidence before inference. |
| The running binary deprecated `enable_thinking` via template kwargs and the older web-UI flag name | Verified `--help`; changed to `--reasoning off`, per-request `reasoning_effort=none`, and `--no-ui`. |
| The initial server reported wildcard browser CORS origins | Set the allowed origin to `http://127.0.0.1:8080`, disabled credentialed CORS and explicitly disabled built-in server agents/tools. |
| The first live final response was literally `<resource_id> is classified as <classification>.`, despite the correct tool result | Removed placeholder wording from the system prompt. Added bounded validation of clear classification statements with tests rejecting placeholders, wrong values, negation and extra clauses. The unsuccessful run remains in ignored outputs. |
| A subsequent correct response used quoted resource/classification values and was rejected by the initial bounded checker | Added that valid statement form with a wrong-classification regression case, and simplified the prompt to request a direct answer. Raw responses are retained. |

Portable server diagnostics are in `.runtime/server/stderr.log` and
`.runtime/server/stdout.log`. Use the saved process identity through the project's
stop script. The `nvidia-smi` VRAM figures are aggregate WDDM GPU usage; desktop
applications also contribute to them.
