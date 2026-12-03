# Model storage

The frozen forecasting bundles are committed in `forecasting/` (see `forecasting/README.md`).

One model is stored here, excluded from Git:
`qwen3-8b/Qwen3-8B-Q4_K_M.gguf` (5,027,783,488 bytes, about 4.68 GiB).

Publisher: Qwen. License: Apache-2.0. Source:
[official Qwen repository](https://huggingface.co/Qwen/Qwen3-8B-GGUF).
The pinned revision and SHA-256 are in `configs/model/artifact-manifest.json`.

Absolute workstation path:
`C:\Users\yaa49\Desktop\FYP\fyp-security\models\qwen3-8b\Qwen3-8B-Q4_K_M.gguf`.
No separate Hugging Face weight cache is used by this implementation.

Redownload from the project root:

```powershell
conda run --no-capture-output -n fyp-ai python scripts/setup/download_artifacts.py --component model
```

Existing complete files are hash checked rather than downloaded again.
