# Local Qwen model

| Setting | Value |
| --- | --- |
| Model / publisher | Qwen3-8B / Qwen |
| Official repository | [Qwen/Qwen3-8B-GGUF](https://huggingface.co/Qwen/Qwen3-8B-GGUF) |
| Revision | `7c41481f57cb95916b40956ab2f0b139b296d974` |
| Artifact | `Qwen3-8B-Q4_K_M.gguf` |
| Quantization | Q4_K_M |
| Size | 5,027,783,488 bytes; approximately 5.03 GB / 4.68 GiB |
| SHA-256 | `d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785` |
| License | Apache-2.0, as specified by the official model card |
| Local location | `models/qwen3-8b/Qwen3-8B-Q4_K_M.gguf` |
| Serving software | llama.cpp release b11574; executable reports 0.6.0-dev, build 11574, commit 8bb3cf0d2 |
| Binary | `.runtime/llama.cpp/b11574/llama-server.exe` |
| Endpoint | `http://127.0.0.1:8080` |

The current official model card documents `llama serve -hf
Qwen/Qwen3-8B-GGUF:Q4_K_M`, and also `llama-server -hf ...` for prebuilt binaries.
This project uses a pinned download and `--model` local path for reproducible,
offline startup. See the [official release](https://github.com/ggml-org/llama.cpp/releases/tag/b11574)
and [server documentation at the pinned revision](https://github.com/ggml-org/llama.cpp/blob/b11574/tools/server/README.md).
llama.cpp is MIT licensed. Its release's CUDA runtime DLL archive is extracted
beside the executable; no system CUDA installation is changed.
The NVIDIA runtime libraries are covered by NVIDIA's
[CUDA 12.4 software license](https://docs.nvidia.com/cuda/archive/12.4.0/eula/index.html),
separate from llama.cpp's MIT license.

## Launch command

The Python launcher builds this argument list, with absolute model/binary paths:

```text
llama-server.exe --model models/qwen3-8b/Qwen3-8B-Q4_K_M.gguf
  --alias qwen3-8b-q4-k-m --host 127.0.0.1 --port 8080
  --ctx-size 4096 --parallel 1 --n-gpu-layers 99 --device CUDA0
  --jinja --reasoning off --reasoning-budget 0 --temp 0.0 --seed 42
  --offline --no-ui --no-agent --verbosity 4
  --cors-origins http://127.0.0.1:8080 --no-cors-credentials
```

Use `scripts/model_server/start_qwen3_server.bat`, which constructs the argument
list on Windows. Stop with the corresponding stop script. The background
process is launched without a visible window; its saved executable path and
creation time are checked before stopping it.

| Argument | Purpose |
| --- | --- |
| `--model` | Local, hash-verified GGUF; no inference-time download |
| `--alias` | Stable model ID checked by the HTTP client |
| `--host`, `--port` | Bind IPv4 localhost on port 8080 |
| `--ctx-size 4096` | Conservative initial context |
| `--parallel 1` | One active request slot |
| `--n-gpu-layers 99` | Request all model layers on the GPU |
| `--device CUDA0` | Explicit GPU; launcher checks it is advertised |
| `--jinja` | Render the model's embedded chat/tool template |
| `--reasoning off` | Current server control for non-thinking mode; requests also set `reasoning_effort=none` |
| `--reasoning-budget 0` | Disable the thinking budget |
| `--temp 0.0`, `--seed 42` | Repeatable validation settings; no cross-platform determinism claim |
| `--offline` | Offline serving after downloads |
| `--no-ui` | Disable the unnecessary web interface |
| `--no-agent` | Explicitly disable the server's built-in agent/tools |
| `--verbosity 4` | Include GPU layer-offload and buffer evidence in local startup logs |
| `--cors-origins` | Advertise only the specified loopback origin for browser CORS |
| `--no-cors-credentials` | Do not enable credentialed browser CORS requests |

Requests cap generation at 256 tokens and use a 120-second timeout. The server
environment explicitly selects GPU 0 and clears inherited `LLAMA_ARG_*` overrides.
CUDA 12.4 runtime selection keeps this portable server separate from PyTorch's
CUDA 13.2 runtime.
The downloaded binary reports a Clang 20.1.8 Windows x86_64 build and advertises
`CUDA0: NVIDIA RTX 4000 Ada Generation`. See `docs/evidence/llama-runtime.json`.

## Measured validation

Measured results are recorded after inference in `docs/evidence/gpu-inference.json`
and summarized in [implementation report](implementation-report.md). The record
contains GPU memory before startup, memory after load, sampled inference utilization
and the server's full layer-offload message. Aggregate nvidia-smi memory includes
desktop applications; it is not an exact per-process memory measurement under WDDM.

Validated on 2026-10-12: 857 MiB before startup, 6,191 MiB with the model loaded,
peak sampled utilization 100% during Experiment 001, and 37/37 layers offloaded.
The server reported a 4,455.34 MiB CUDA model buffer, 576 MiB KV buffer and
108.01 MiB compute buffer. The healthy endpoint, tool flow and final answer passed
the live tests. The server was stopped after validation.

## Interact with the model

From the repository root, start the model and check readiness:

```powershell
.\scripts\model_server\start_qwen3_server.bat
Invoke-RestMethod http://127.0.0.1:8080/health
```

When the health response is `ok`, send a prompt. Edit `content` for your question:

```powershell
$body = @{
  model = 'qwen3-8b-q4-k-m'
  messages = @(@{ role = 'user'; content = 'Say hello in one short sentence.' })
  temperature = 0
  seed = 42
  max_tokens = 256
  reasoning_effort = 'none'
} | ConvertTo-Json -Depth 6

$reply = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/v1/chat/completions -ContentType 'application/json' -Body $body
$reply.choices[0].message.content
```

Each example request is a fresh conversation. For continued conversation, send
the earlier user and assistant messages in the `messages` array on the next call.
No API key is needed. This sends a plain chat request; the controlled Python
metadata tool is dispatched by the Experiment 001 runner:

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_001_local_tool_call.run_experiment
```

Stop the model and release its GPU allocation when finished:

```powershell
.\scripts\model_server\stop_qwen3_server.bat
```
