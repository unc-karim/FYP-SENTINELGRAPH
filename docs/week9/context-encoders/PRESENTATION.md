# Week 9 presentation — alternative frozen context encoders (Youssef)

All numbers are measured on this week's runs: the same rows, splits, model and trainer for every arm, 10 seeds
(7–16), and data manifests recorded in `results/results.json`. AP is average precision, the primary metric (the
positive rate is 0.2–5 %). An asterisk (*) marks a 95 % group-bootstrap interval that excludes 0.

## 1. Where last week ended

- Week 8: frozen MiniLM text helped on scripted data, then collapsed on counterbalanced look-alikes. Structural B1
  binding was the only signal that survived (sealed k = 1 AP 0.063 → 0.566*).
- Unresolved: was MiniLM simply the wrong encoder for tool calls, paths and JSON? And `memory_relay_coordinator`
  (no instruction names the copy) got no signal from anything.

## 2. What Leen completed, and how I reused it

- Leen added the structured context scope (`context-extract/1+structured/3`): tool calls, the *structure* of tool
  results, messages and memory records, with content arguments reduced to their shape. She compared 5
  representations; deterministic hashing (`sc_hash`) won on native and scripted data. Nothing beat graph only on
  hard negatives, and `sc_hash` lowered B1 by 0.092.
- Reused unchanged: her extractor, sanitiser and `sc_hash` / `sc_kv` methods. Every new encoder reads her items
  **byte for byte** (checked per store), so only the encoder changes.
- Not reused: her numbers. Her stores were built on another machine, and her regenerated hard-negative manifest
  differs from the local sealed copy. All baselines were re-trained here (graph only reproduces her native control:
  validation k = 3 AP 0.315 vs 0.316).

## 3. Encoders investigated

| Encoder | Why chosen | Outcome |
|---|---|---|
| **UniXcoder** (`microsoft/unixcoder-base`, 126 M, code) | contrastive code-search pretraining; reads identifiers, paths and JSON | best neural encoder on structured input |
| **ModernLogBERT** (`modernlogbert-wce`, 149 M, system logs) | the only licensed, safe-format log-adapted encoder available | failed: about graph-only level |
| all-mpnet-base-v2 (110 M, general) | control: a larger general encoder | screened out (below hashing everywhere) |
| Rejected before training | CodeBERT (no sentence training), CodeT5+ / jina-code / CodeRankEmbed (remote code), PreLog / KnowLog / BigLog (no usable licensed checkpoint) | — |

## 4. Design in one slide

- Arms: G graph only · M MiniLM on messages · SH hashing · SK MiniLM on structured · CM UniXcoder on messages ·
  CSK UniXcoder on structured · LSK LogBERT on structured · each `+ B1`.
- Two controlled contrasts: **encoder** (CSK vs SK, same input) and **input** (CSK vs CM, same encoder).
- Screening on validation only (seeds 7–9), pre-registered rule; full evaluation with 10 seeds; sealed set scored once.

## 5. Results

### Familiar cohorts (AP at k = 1, mean ± SD over 10 seeds)

| Representation | Native test | Native held-out family | Scripted test |
|---|---:|---:|---:|
| Graph only | 0.303 ± 0.046 | 0.255 ± 0.114 | 0.094 ± 0.021 |
| MiniLM, messages | 0.422 ± 0.160 | 0.470 ± 0.135 | 0.579 ± 0.342 |
| **Structured hashing** | **0.525 ± 0.166** | **0.493 ± 0.130** | **0.870 ± 0.057** |
| MiniLM, structured | 0.344 ± 0.109 | 0.391 ± 0.129 | 0.576 ± 0.379 |
| UniXcoder, messages | 0.455 ± 0.171 | 0.444 ± 0.179 | 0.603 ± 0.270 |
| UniXcoder, structured | 0.419 ± 0.176 | 0.460 ± 0.173 | 0.812 ± 0.264 |
| LogBERT, structured | 0.345 ± 0.033 | 0.419 ± 0.078 | 0.096 ± 0.035 |

### Unseen wording (scripted models, frozen; all runs, k = 1)

- Gains collapse once look-alikes and new wording are scored: AP 0.035–0.088 for every arm (graph only 0.040).
- Hashing is wording-sensitive: 0.064 (familiar wording) → 0.037 (unseen wording). MiniLM keeps the most (0.072).
  UniXcoder structured: 0.053 (above hashing by +0.016*, below MiniLM by −0.019*).

### Sealed counterbalanced hard negatives (hn-final, 570 runs, scored once; AP of seed-averaged predictions)

| Representation | AP k=1 | AP k=3 | AP k=5 | k=1 per-seed mean ± SD | Attack beats look-alike |
|---|---:|---:|---:|---:|---:|
| Graph only | 0.039 | 0.097 | 0.148 | 0.037 ± 0.004 | 0.50 |
| MiniLM, messages | 0.039 | 0.098 | 0.148 | 0.037 ± 0.004 | 0.51 |
| Structured hashing | 0.069 | 0.098 | 0.151 | 0.045 ± 0.010 | 0.50 |
| UniXcoder, structured | 0.042 | 0.101 | 0.153 | 0.039 ± 0.004 | 0.50 |
| LogBERT, structured | 0.040 | 0.099 | 0.149 | 0.037 ± 0.003 | 0.49 |
| **Graph + B1** | 0.568 | 0.283 | 0.273 | 0.498 ± 0.090 | 0.69 |
| Hashing + B1 | 0.554 | 0.282 | 0.273 | 0.509 ± 0.073 | 0.69 |
| LogBERT + B1 | 0.566 | 0.281 | 0.274 | 0.513 ± 0.067 | 0.68 |
| **UniXcoder structured + B1** | **0.582** | **0.294** | **0.282** | **0.545 ± 0.052** | 0.68 |

- B1 is still what carries the signal: +0.529* at k = 1 over graph only (Week 8: 0.566 on the same set; here 0.568).
- **UniXcoder on structured input is the first context representation that adds to B1**: CSK-B1 − G-B1 =
  +0.013 [+0.005, +0.026]* (k = 1), +0.011* (k = 3), +0.009* (k = 5); also significant on attack-vs-look-alike rows.
  It also halves the seed SD (0.052 vs 0.090). Hashing + B1 − G-B1 = −0.014 (not significant; Leen saw −0.092 with
  her trainer and data). LogBERT + B1 = G-B1.
- Caveat: small effect; CSK-B1 was a disclosed extra arm (the pre-registered rule picked LogBERT + B1), and the four
  B1 arms are within 0.006 on validation, so this needs confirmation on a fresh sealed set.
- `memory_relay_coordinator` stays unsolved for every arm (k = 1 AP 0.024–0.045).

## 6. Answers to this week's questions

| Question | Answer |
|---|---|
| Do code- or log-aware embeddings improve forecasting? | Code-aware: better than MiniLM on the same structured input on the native held-out family (k = 1 +0.100*, k = 3 +0.126*) and at k = 5 elsewhere; **not** better than structured hashing anywhere. Log-aware: **no** (graph-only level on scripted) |
| Does structured input help the encoder? | For UniXcoder yes on scripted (0.812 vs 0.603) and the native held-out family; not on native test |
| Do embeddings add value beyond B1? | Hashing and LogBERT: no. UniXcoder structured: a small, significant +0.013 at k = 1 on the sealed set (needs confirmation) |
| Does anything separate attack from look-alike without B1? | No: every arm 0.49–0.51 |
| Does cross-model disagreement flag unreliable forecasts? (P2, Hassan's review metrics) | It works but is not better than Hassan's seed disagreement; both review far more than the 20 % budget on unfamiliar families |

## 7. Cost

| | MiniLM | UniXcoder | LogBERT | mpnet | Hashing |
|---|---:|---:|---:|---:|---:|
| Parameters | 22.7 M | 125.9 M | 149.0 M | 109.5 M | 0 |
| Dimension | 384 | 768 | 768 | 768 | 256 |
| Throughput (texts/s, fp32, batch 128) | 5,362 | 1,920 | 1,421 | 1,820 | 70,493 (CPU) |
| Single-input latency p50 (ms) | 3.55 | 4.28 | 8.87 | 4.88 | 0.016 |
| Peak GPU memory (MiB) | 770 | 1,101 | 1,176 | 1,036 | 0 |
| Forecast latency, single graph p50 (ms) | 1.84 | 1.81 | 1.85 | — | 1.80 |

- Encoding all unique inputs of a cohort takes seconds (≤ 926 unique inputs). The real cost is the audit-graph
  extraction shared by every method: 93 s (native) to 993 s (hn-train). This week's one-pass extraction of both
  input scopes halves it.
- bf16 would make the encoders 3× faster but shifts ModernLogBERT vectors by up to 0.05 cosine; fp32 kept.

## 8. What failed and why (for the "lessons" slide)

1. **ModernLogBERT**: a log-severity classifier's backbone does not transfer to agent tool calls (scripted: identical
   to graph only).
2. **The first store build** silently used `main`'s normalisation in worker processes (19 vs 15 items for the same
   run); caught by the new input-identity audit, rebuilt with the pinned code.
3. **Resource limits**: 20 extraction workers exhausted the Windows commit limit; three trainers plus encoders filled
   the 20 GB GPU, and WDDM spilling slowed seeds 10×. Fixed by 10 workers and at most three trainers.
4. **Seed instability** of every neural encoder (scripted k = 1 SD 0.26–0.38) versus 0.06 for hashing.

## 9. Conclusions and limits

- Keep graph only as the default; B1 remains the context signal to use.
- If a text encoder is used, **UniXcoder on Leen's structured key-value input** is the best neural choice and the
  only one that adds to B1; hashing remains the best and cheapest representation without B1 on familiar data.
- Limits: one log model (no licensed log embedding model exists); synthetic cohorts; the hn-final set was already
  scored in Week 8 (no selection used it); the CSK-B1 gain is small and not pre-selected.

## 10. Suggested visuals

- `figures/fig_forest_vs_graph.png`: dot-and-whisker of AP gain over graph only with bootstrap intervals
  (shows "everything helps on familiar data").
- `figures/fig_seed_strips.png`: every seed's k = 1 AP per arm (shows the instability of neural encoders vs hashing).
- `figures/fig_encoder_input_grid.png`: encoder × input heatmap of validation AP (the factorial design at a glance).
- `figures/fig_hardneg.png`: sealed AP and attack-vs-look-alike rate (shows the collapse without B1 and the B1 jump).
- `figures/fig_cost_accuracy.png`: encode time per input (log) vs held-out AP, marker area = parameters.
- A flow diagram of the pipeline with the one context path highlighted (from the system-architecture draft).
