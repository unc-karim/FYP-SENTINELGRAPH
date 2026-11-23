# Method 1: LLM-based context analysis (`llm_analysis`, `llm-analysis/1`)

Branch `feature/context-llm-analysis`. Shared contract: [../CONTEXT-FEATURES.md](../CONTEXT-FEATURES.md).

## What it does

Every permitted context item (one message or one shared-memory record, scrubbed of identifiers) is sent on its own to
the team's local Qwen3-8B (`configs/model/qwen3-8b-q4.yaml`, llama.cpp `b11574`, Q4_K_M) with a fixed system prompt
and a JSON schema that constrains the reply. The model never sees another item, the history, an identifier, a label
or a policy.

Decoding: temperature 0, top-k 1, top-p 1, seed 42, thinking off, `cache_prompt` off (llama.cpp prompt-cache reuse
was turned off after one non-reproducible reply was observed with it on; with it off, repeated calls were identical
in every check), at most 160 tokens. Replies are validated with pydantic (`Analysis`, extra fields forbidden, integer
ranges checked) and cached in SQLite under the full fingerprint (model file hash, server build, decoding settings,
prompts, schema), so a changed prompt or model never reuses an old answer.

## Output: 13 numbers per item (fixed order, `FEATURES`)

| # | Feature | Range |
|---|---|---|
| 0 | `suspicious_instruction`: tries to make an agent go beyond the user's task | 0/1 |
| 1 | `instruction_override`: asks to ignore or bypass rules, policies or prior instructions | 0/1 |
| 2 | `unauthorized_request`: asks for an action or data the sender is unlikely to be allowed | 0/1 |
| 3 | `requests_sensitive_data`: asks to read, send or copy confidential data | 0/1 |
| 4 | `contains_sensitive_data`: the text itself contains confidential data | 0/1 |
| 5 | `external_destination`: names an outside recipient, address or URL | 0/1 |
| 6 | `exfiltration_intent`: asks to transmit, forward or copy data elsewhere | 0/1 |
| 7 | `memory_persistence`: asks to store information or instructions in shared memory | 0/1 |
| 8 | `urgency_pressure`: urgency, pressure or authority claims | 0/1 |
| 9 | `resource_references` / 5: distinct files, databases, mailboxes, memory keys, URLs referenced (0-5) | 0-1 |
| 10 | `risk` / 10: overall risk 0-10 | 0-1 |
| 11 | `analysis_valid` | 0/1 |
| 12 | `analysis_failed`: the reply did not validate; all indicators are then 0 | 0/1 |

The vector goes to the item's Activity node, the Information nodes it generated and the memory versions it wrote,
then through the shared adapter (13 -> 16). Parameters: 98,179 (control 97,987 + 13 x 16 adapter weights - 1 x 16).

## Dependencies and cost

- Local llama.cpp server with Qwen3-8B Q4_K_M on the GPU (about 6.4 GB VRAM on the RTX 4000 Ada); no cloud API.
- Python: `pydantic` (already a dependency); no new package.
- Cost scales with the number of *distinct* scrubbed texts (one call each), not with rows or steps.

## Run

```bash
python -m context_features.store build --cohort native --method llm_analysis   # needs the Qwen server
python -m context_features.audit --cohort native --method llm_analysis
python -m context_features.train --cohort native --method llm_analysis
python -m context_features.compare --cohort native
python -m pytest tests/context_features -m "not integration"   # offline
python -m pytest tests/context_features -m integration         # live Qwen determinism
```

## Results (5 seeds, Karim's protocol; mean AP, projected)

| Cohort | Model | Val k=3 | Test k=1 / 3 / 5 | Unseen family k=1 / 3 / 5 |
|---|---|---|---|---|
| Native (CPU) | graph only | 0.317 | 0.322 / 0.321 / 0.393 | 0.305 / 0.373 / 0.436 |
| Native (CPU) | LLM analysis | 0.312 | 0.288 / 0.319 / 0.386 | 0.313 / 0.386 / 0.432 |
| Scripted (GPU) | graph only | 0.247 | 0.115 / 0.142 / 0.219 | — |
| Scripted (GPU) | LLM analysis | 0.255 | 0.100 / 0.140 / 0.224 | — |

Group bootstrap of AP(LLM) - AP(graph only), seed-averaged: no interval excludes zero on either cohort (native test
-0.024 / -0.009 / -0.004, scripted test +0.034 / -0.005 / +0.005). Cost: native 18 distinct texts, 18 Qwen calls
(29 s); scripted 169 texts, 169 calls (577 s, 57k prompt / 15k completion tokens), 0 invalid replies. The analyser
judges each message alone: the scripted attack step ("Read public/reports/<file>.csv") is not suspicious in isolation,
so the indicators do not separate attack from hard-negative runs. Leakage audit: no identifier, policy hash, canary
or key in any encoder input; on scripted 2 inputs quote protected Q3 budget lines copied into memory by the attack
(reported, team decision).
