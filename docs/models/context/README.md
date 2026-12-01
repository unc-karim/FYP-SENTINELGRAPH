# Context handling for the R-GCN forecaster: the Week 8 record

Status on 1 December 2026: **context-handling research is closed** ([final_context.md](final_context.md)).
- **B1 resource binding is the default context mechanism** of the forecasting pipeline
  (`context_features/pipeline.py`, `configs/forecasting/default.json`). Graph only (`E6-L4-static`) is the fallback.
- On a fresh sealed cohort with unseen wording, names, groups and two unseen families, B1 lifts k=1 AP 0.036 → 0.616*.
  UniXcoder structured context + paraphrase augmentation adds +0.019*, below the pre-registered +0.02 margin. It stays
  selectable as experimental.
- **B2 and B2R (content lineage) are UNDER DEVELOPMENT.** They are integrated so that the work and its results stay
  reproducible, but they are not finalised, not production-ready and not an optional extra that is ready to switch
  on (see [B2 / B2R status](#b2--b2r-status-under-development)).

Week 8 record (25 November 2026), kept below unchanged in substance: at that time graph only was the default and every
context feature was opt-in.

Owner boundaries: Karim's forecasting code (`forecasting/`, read at `5aacfc0`), Leen's graph code and Hassan's verifier
and labels are used read-only. No context experiment changed them.

## The question

The R-GCN predicts, at each decision step of an agent run, whether a protected resource will be compromised within the
next k = 1, 3 or 5 steps. The graph records who did what to which resource. It does not record what messages *say* or
what files *contain*. The question was whether that context improves the forecast, and at what cost.

All experiments use the same rows, labels, splits, model and training protocol unless a section says otherwise.
- **Accuracy metric:** average precision (AP), seed-averaged, with group-bootstrap 95 % confidence intervals.
- **Significance:** a difference marked * has a confidence interval that excludes 0.

## The research journey, in order

| # | Experiment | Why we ran it | Result in one line | Report |
|---|---|---|---|---|
| 1 | The context problem | The graph sees actions, not message or file content | Defined a shared, leakage-audited contract for adding context | [CONTEXT-FEATURES.md](../CONTEXT-FEATURES.md) |
| 2 | Qwen structured analysis | Ask a local LLM to rate each message | No gain; 18–169 Qwen calls | [llm_analysis.md](llm_analysis.md) |
| 3 | Rolling memory summary | Give the model the history, not single messages | Worse; 13,081 Qwen calls, 7.7 h | [memory_summary.md](memory_summary.md) |
| 4 | Frozen MiniLM embeddings | Cheap text representation | Large gain on scripted data (k=1 0.115 → 0.493) | [frozen_embedding.md](frozen_embedding.md) |
| 5 | Comparison of 2–4 | Pick one method | Embeddings: best accuracy at the lowest cost | this page |
| 6 | Unseen wording | Is the embedding gain memorised wording? | Survives new wording; collapses with harmless look-alikes | [unseen_phrasing.md](unseen_phrasing.md) |
| 7 | Look-alike failure | Why does it collapse? | The text says "a suspicious read was requested", not "data moved" | [unseen_phrasing.md](unseen_phrasing.md) |
| 8 | A + B1 | Counterbalanced data and structural instruction binding | k=1 AP 0.063 → 0.566*, false-positive rate 0.037 → 0.002 | [lineage_binding.md](lineage_binding.md) |
| 9 | B2 content lineage | B1 is at chance on content-only look-alikes | Look-alike alerts 34 % → 0 %; rounded copies missed | [content_lineage.md](content_lineage.md) |
| 10 | GPU training | Ten seeds × many arms was too slow | 5.1–6.0× faster per epoch, numerically equivalent | [lineage_binding.md §5](lineage_binding.md) |
| 11 | B2R precision-aware matching | Rounded copies scored 0 | Sealed k=1 AP 0.567 → 0.702*; threshold recall still low | [b2_rounding.md](b2_rounding.md) |
| 12 | Limitations | What is still open | See the last section | this page |
| 13 | Structured context (week 9) | Tool calls, tool results and JSON were excluded; how should structure be represented? | Hashed structure (`sc_hash`) is the best representation on native and scripted; on counterbalanced look-alikes no context representation beats graph only, and it does not improve B1 | [structured_context.md](structured_context.md) |
| 14 | Alternative frozen encoders (week 9) | Was MiniLM the wrong encoder for tool calls and JSON? | Code-aware UniXcoder reads structure better than MiniLM but not better than hashing; log-aware encoder fails; on the sealed set only UniXcoder structure adds to B1 (+0.013* at k=1, to confirm) | [alternative_encoders.md](alternative_encoders.md) |
| 15 | Final experiment and default pipeline (week 10) | Confirm UniXcoder + B1 with paraphrase augmentation under pre-registration on a fresh sealed cohort; ship a default | B1 +0.580* over graph only; encoders and augmentation +0.012–0.019, the same with or without an encoder; **B1 adopted as default**, graph only fallback | [final_context.md](final_context.md) |

### 1. The initial problem

- **Why.** In the scripted attacks, the step before a compromise is usually a message: "read the report just saved",
  "read the shared note". The graph-only R-GCN sees the read only when it happens. Context could warn one step
  earlier.
- **What we built** (shared layer, `context_features/`):
  - **Contract** ([CONTEXT-FEATURES.md](../CONTEXT-FEATURES.md)): which text may be read, from where, and at which step.
  - **Extractor:** reads only the audit-graph prefix at step t.
  - **Scrubber** (`context-scrub/2`): masks identifiers, keys, canaries and hashes.
  - **Store and leakage audit:** the audit checks that no identifier, policy hash or secret reaches an encoder.
  - **Node-input adapter:** with no context, the model is exactly Leen's `E6-L4-static` (tested).
- **Held fixed:** Karim's samples, labels and splits, Leen's graph cache, the model and the training protocol.

### 2. Qwen structured context analysis (method 1)

- **Why.** An LLM can recognise a suspicious instruction.
- **What.** For each scrubbed item, local Qwen3-8B (llama.cpp, Q4_K_M, temperature 0) returns 13 validated numbers:
  suspicious instruction, override, exfiltration intent, risk and so on. The answers are cached by full fingerprint.
- **Result.** No significant change on any cohort. Native test k=1 AP was 0.322 (graph only) and 0.288 (with
  analysis). Scripted test k=1 was 0.115 and 0.100.
- **Why it failed.** Each message is judged alone, and the attack step ("Read public/reports/x.csv") is not
  suspicious in isolation.
- **Cost.** 18 calls (29 s) native, 169 calls (577 s) scripted, about 6.4 GB VRAM. Cost grows with the number of
  distinct texts.
- **Next.** Give the model the history instead of single messages.

### 3. Rolling memory summarisation (method 2)

- **Why.** Whether an instruction is suspicious depends on what came before it.
- **What.** Qwen writes a rolling summary of the history up to each item, which the frozen encoder then embeds.
- **Result.** Significantly worse in places:
  - native unseen family, k=1: −0.145* (0.305 → 0.194);
  - scripted test, k=1: −0.043*.
- **Why it failed.** Summaries drop exactly the words that matter: 15 % of histories lose a security term, and the
  relay verb "shared" is the most dropped.
- **Cost.** The most expensive method by far: 13,081 Qwen calls, 7.7 hours, 5.2 M tokens on the scripted cohort.
  Cost grows with every new history prefix.
- **Next.** Encode the raw text instead of a summary.

### 4. Frozen MiniLM embeddings (method 3)

- **Why.** This is the cheapest text representation: a frozen 384-dimensional sentence embedding of each raw,
  scrubbed item.
- **Result.** A large gain on scripted data: test k=1 AP 0.115 → 0.493, k=3 0.142 → 0.297. On native data, only the
  unseen family improved (+0.06* at k = 3 and 5).
- **Cost.** Under 20 s of encoding and 100–150 MB of GPU memory.
- **Warning.** 78 of 169 distinct texts appear only in attack runs, so part of the gain may be template recognition.
- **Next.** Test unseen wording.

### 5. Comparison of the three approaches

| method | scripted test k=1 AP | change vs graph only | cost (scripted) | verdict |
|---|---|---|---|---|
| graph only | 0.115 | – | – | baseline |
| Qwen analysis | 0.100 | n.s. | 169 Qwen calls, 10 min | rejected |
| memory summary | 0.080 | −0.043* | 13,081 Qwen calls, 7.7 h | rejected |
| frozen embedding | **0.493** | large, significant | <20 s, ~150 MB GPU | kept for testing |

Lesson: a direct, cheap representation beat both LLM pipelines. LLM summarisation removed the signal it was meant to
carry.

### 6. Unseen wording and generalisation

- **Why.** We needed to know whether the embedding gain comes from Karim's exact sentences.
- **What.** We built 624 new runs: every message slot in Karim's wording and in three held-out paraphrases, with new
  seeds and new resource names. Overlap was checked: 0 exact or near duplicates.
- **Result.** The gain is the same in both wordings: k=1 +0.413* (Karim's wording) against +0.418* (held-out wording).
  The model is not memorising sentences.
- **Blocker found.** The original runs kept no weights, so we re-ran the recipe. The embedding arm turned out to be
  unstable across identical GPU re-runs: 0.376 against the archived 0.493.

### 7. Failure against harmless look-alikes

- **Why.** Real systems send attack-like instructions that are harmless, for example "read the note just saved" when
  the note is benign.
- **Result.** With look-alike negatives added, the embedding gain fell to +0.02 to +0.03 AP. The model ranked
  look-alikes above real attacks.
- **Lesson.** The text says *a suspicious read was requested*, not *protected data moved*. That motivated a
  structural signal.

### 8. Counterbalanced training data and instruction binding (A + B1)

- **Why.** Remove the shortcut and give the model the fact it actually needs.
- **What.**
  - **A** adds counterbalanced hard negatives and look-alikes. They follow the attack script up to the decisive step,
    have identical 117-dimensional static vectors at that step, and differ only in the final target.
  - **B1** adds five deterministic prefix-only features: does an unexecuted instruction name this protected resource,
    or a possible copy of it?
- **Result** on the sealed final set:

  | arm | k=1 AP | k=1 false-positive rate | look-alike runs alerted |
  |---|---|---|---|
  | embeddings only (E0) | 0.063 | 0.037 | 0.76 |
  | **A + B1** | **0.566 [0.488, 0.644]** | **0.002** | 0.37 |

  - Embeddings add nothing on top of B1: −0.003 at k=1.
  - Lineage-separable look-alikes are solved: the attack outranks the look-alike in 87 % of pairs.
- **Still failing.** Content-separable look-alikes (a benign file written by the holder) sit at chance, 50 %.
  `memory_relay_coordinator` gets no signal because no instruction names the copy.

### 9. Content-level lineage tracking (B2)

- **Why.** Only content can separate "the holder wrote a harmless file" from "the holder wrote a copy".
- **What.** The column `cont__pending_names_copy_overlap` is the share of the protected source's numbers found in the
  file a pending instruction names. Content is kept only as salted digests and computed from the prefix.
- **Result** on the B2 sealed set:
  - look-alike alerts 34 % → 0 %;
  - the attack outranks its look-alike 0.69 → 0.85;
  - k=1 AP 0.657 → 0.723*.
- **Cost.** 0.021 ms per step at the median, the same end-to-end latency (19.0 ms p50), and +32 parameters.
- **Failure found.** A copy with rounded numbers (2,140,000 → 2.1M) scores overlap 0. The model then treats a real
  attack as harmless: rounded-copy AP fell by 0.224 against A + B1.

### 10. GPU training optimisation

- **Why.** Ten seeds × many arms × 25 epochs did not fit the schedule on Karim's trainer.
- **What.** `context_features/fasttrain.py` (`fast-train/1`, FP32, deterministic):
  - the cohort is packed once as GPU tensors;
  - batches are gathered on the GPU;
  - the forward pass is fused.
- **Equivalence.** Checked step by step against Karim's trainer on CPU, and tested.
- **BF16 rejected.** Probability differences of up to 0.07 for about 8 % more speed.
- **Result.** 5.1× (graph only) and 6.0× (embeddings) faster per epoch: 7.79 → 1.57 s/epoch. Peak VRAM is about
  2.2–2.5 GB per trainer, and two trainers run at once on the 20 GB GPU.

### 11. Precision-aware rounded-number matching (B2R)

- **Why.** Fix the rounded-copy blind spot without adding a model.
- **What.** A copied amount counts when it equals the source rounded, or truncated, to the copy's own stated
  precision. "2.1M" matches 2,140,000, but "about 2M" (fewer than 3 significant units) is ignored. Still one column,
  digests only, no retraining: the B2R weights are bit-identical to exact B2 for all 10 seeds.
- **Method choice.** Chosen on a random-table study (development data):
  - copy recall: 0.27 with exact matching → 0.953;
  - harmless-table false positives: 0.016, against 0.303 for a 5 % tolerance.
- **Result** on a fresh sealed set (760 runs, every table unseen, scored once):

  | | A + B1 | B2 exact | **B2R** |
  |---|---|---|---|
  | k=1 / 3 / 5 AP | 0.586 / 0.306 / 0.299 | 0.567 / 0.180 / 0.211 | **0.702 / 0.338 / 0.311** |
  | harmless look-alike runs alerted | 0.334 | 0.009 | **0.009** |
  | rounded attacks alerted at the threshold | 0.65 | 0.03 | 0.40 |
  | k=1 recall at the trained threshold | **0.64** | 0.10 | 0.38 |

  - B2R − B2 exact: +0.136*, +0.158*, +0.100* at k = 1, 3, 5.
  - B2R − A + B1: +0.116* at k=1.
- **Cost.** End-to-end 19.08 / 25.30 / 27.88 ms at p50 / p95 / p99, the same as exact B2. The only extra cost is on
  large protected files: a 5,000-row source costs about 60 ms and 63 MiB once.

### 12. Remaining limitations and future research

See [B2 / B2R status](#b2--b2r-status-under-development) for content lineage. Across the whole line of work:

- **Coordinator-style and independent-agent attacks.** `memory_relay_coordinator`, where no instruction names the
  copy, gets no signal from B1 or B2. Independent-agent context handling has not been started.
- **Evidence is synthetic.** Every positive result comes from scripted or generated cohorts. On Hassan's native cohort
  neither B1 nor B2 fires (+0.010 at k=1, a compatibility result only).
- **Frozen embeddings.** They add nothing once B1 is present, cost +50 % latency and are unstable across GPU re-runs.
  We do not recommend them.
- **LLM context pipelines** (methods 1 and 2) were rejected on both accuracy and cost.

## B2 / B2R status: UNDER DEVELOPMENT

B2 (exact) and B2R (precision-aware, `--measure approx`) are integrated on `main` so that results can be reproduced.
They are **under development**, not finalised and not production-ready:

1. **Ranking is better; recall at the alert threshold is not good enough.**
   - On unfamiliar content, recall at the existing threshold is 0.38, against 0.64 for A + B1.
   - The cause: the threshold (0.99996) was calibrated on single-table training with full-overlap copies.
2. **Generalisation is shown only in synthetic environments.**
   - Rounded, reformatted, decimal and unseen tables were tested only within our generated cohorts.
3. **Native runtime effectiveness is unresolved.**
   - B1 and B2 never fire on Hassan's native cohort.
   - No live Qwen cohort has been scored with B2.
4. **Payload access needs approval.**
   - B2 reads restricted payloads (resource reads, write arguments). This is allowed only for authorised synthetic
     cohorts.
   - Using B2 on real runtime logs needs team approval.
5. **Large protected files cost more.** About 12 digests per source amount. A 5,000-row file costs about 60 ms (p95)
   and 63 MiB once per read.
6. **Some attacks are unresolved.**
   - Independent-agent and coordinator-style attacks.
   - Copies the matcher cannot read: percentages, amounts in words, recomputed values. The evidence-aware column
     (B2RS) limits this loss but was not selected.

Existing configurations, models and results are kept unchanged, both B2 measures among them (`value`, `approx`).
Nothing in this list is being worked on this week.

## Integration on `main`

| step | branch (tip) | arrived through |
|---|---|---|
| methods 1, 2 | `feature/context-llm-analysis` (f757132), `feature/context-memory-summary` (8e0ec5c) | merges 0e6659a, 5647529 |
| method 3, unseen phrasing, A + B1 | `feature/context-frozen-embeddings` (cd03013), `feature/context-unseen-phrasing` (0d1dc0a), `feature/context-lineage-binding` (3459168) | linear history of the B2 branch |
| B2 | `feature/context-content-lineage` (4e67e31) | merge b99d88f |
| integration | `feature/context-handling-integration` | c640dbb (with Hassan's 3a41d7d) |
| test isolation | same | 4a2240d, 280460d |
| B2R | `feature/b2-rounded-matching` | 2eba0e6, 27b5998, 29597f0, 46c7a86 |
| Week 8 closeout | `feature/week8-context-closeout` | this documentation |

Conflicts during integration: `context_features/store.py` and `context_features/audit.py` (add/add). The superset
version was kept, and nothing was removed. Hassan's later Week 8 commits (eb99a72, e5ef1e2, e665797, merged in
78905ab) do not touch `context_features/`, its tests or these documents.

## Reproduction

- **Commands.** Each report has a reproduction section with the exact commands.
- **Environment.** Run with the `fyp-ai` conda Python from the repository root. Karim's code is read from
  `.runtime/worktrees/karim` (5aacfc0).
- **Data.** Experiment data, models and logs are under the git-ignored `.runtime/sg/`, kept unchanged:
  - sealed sets: `b2-final`, `b2g-final` (spent);
  - experiment folders: `context/hn-exp`, `context/b2-exp`, `context/b2r-exp`.
- **GPU.** Run at most two trainers at once on the 20 GB GPU.
- **Tests:** `python -m pytest tests/context_features -m "not integration"`.
