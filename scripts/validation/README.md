# Validation scripts

From the repository root in `fyp-ai`, run:
`python -m scripts.validation.verify_gpu_inference`.
It waits for the local server, checks complete layer offload, samples nvidia-smi
during Experiment 001 and writes concise measured evidence under `docs/evidence/`.
