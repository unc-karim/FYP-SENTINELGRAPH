# Method 3: frozen sentence embeddings (`frozen_embedding`, `frozen-embedding/1`)

Branch `feature/context-frozen-embeddings`. Shared contract: [../CONTEXT-FEATURES.md](../CONTEXT-FEATURES.md).

## What it does

Every permitted context item's scrubbed text (prefixed with its channel and event type, e.g.
`[message:handoff] ...`) is embedded directly by `sentence-transformers/all-MiniLM-L6-v2`, pinned to revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`: no LLM, no summary, no fine-tuning. The encoder runs in inference mode
with every parameter's `requires_grad` off; only the shared adapter (384 -> 16) is trained with the R-GCN.

Why this model: the cohorts' message and memory text is short English (templated task messages, memory values,
injected instructions), well within MiniLM's 256 word-piece limit (the build reports truncations: 0 on native). It is
small (22.7 M parameters, about 100 MB of GPU memory, also runs on CPU) and is the encoder method 2 reuses, so
methods 2 and 3 differ only in summarisation.

Vectors are L2-normalised and cached per text under the encoder fingerprint, so a rebuild is bit-identical whatever
the GPU batch composition.

## Output

384 numbers per item, attached to the item's Activity node, generated Information nodes and written memory
versions, then the shared adapter (384 -> 16). Parameters: 104,115 (control 97,987 + 383 x 16 adapter weights).

## Dependencies and cost

- `sentence-transformers` and `torch` (present in the `fyp-ai` environment); the model is downloaded once from the
  Hugging Face Hub (about 92 MB) into the local cache.
- Cost scales with the number of distinct scrubbed texts; one GPU batch per build.

## Run

```bash
python -m context_features.store build --cohort native --method frozen_embedding
python -m context_features.audit --cohort native --method frozen_embedding
python -m context_features.train --cohort native --method frozen_embedding
python -m context_features.compare --cohort native
python -m pytest tests/context_features -m "not integration"
python -m pytest tests/context_features -m integration   # real encoder: frozen, normalised, deterministic
```

## Results (5 seeds, Karim's protocol; mean AP, projected)

| Cohort | Model | Val k=3 | Test k=1 / 3 / 5 | Unseen family k=1 / 3 / 5 |
|---|---|---|---|---|
| Native (CPU) | graph only | 0.317 | 0.322 / 0.321 / 0.393 | 0.305 / 0.373 / 0.436 |
| Native (CPU) | frozen embedding | 0.315 | 0.272 / 0.330 / 0.389 | 0.249 / 0.387 / 0.466 |
| Scripted (GPU) | graph only | 0.247 | 0.115 / 0.142 / 0.219 | — |
| Scripted (GPU) | frozen embedding | **0.363** | **0.493 / 0.297 / 0.304** | — |

Group bootstrap of AP(embedding) - AP(graph only), seed-averaged: scripted test +0.809 [0.708, 0.876] / +0.301
[0.256, 0.339] / +0.144 [0.102, 0.193]; native unseen family +0.062 / +0.061 at k = 3 / 5 (intervals above zero), native
test not significant. Seed spread is large on scripted at k = 1 (standard deviation 0.38).

Why: in scripted attack runs a handoff tells a second agent to read the copied file ("Read public/reports/<file>.csv",
"Read the shared note <name>") one step before that read is the compromise; 78 of 169 distinct texts occur only in
attack runs. The text is observable at the step and passes the leakage audit, but the generator reuses the same
phrasings in training and test, so part of the gain is template recognition. A test on unseen phrasings is needed
before claiming it generalises. Cost: 18 / 169 distinct texts, under 20 s of encoding, about 100-150 MB GPU.
