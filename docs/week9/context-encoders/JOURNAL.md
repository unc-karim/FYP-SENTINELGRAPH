# Week 9 research journal: alternative frozen context encoders

Owner: Youssef. Branch `feature/week9-alternative-context-encoders` from `origin/main` at `ce749aa` (Leen's Week 9
structured-context study and Hassan's Week 9 forecast review both merged). Entries are chronological; each follows
**problem → hypothesis → approach → experiment → numerical result → conclusion → why we moved on**.
Numbers are only written here after they were produced by a run on this machine; nothing is estimated.

---

## Entry 0 — 30 Nov 2026, starting point

**Problem carried over.** Week 8 showed that the message-only frozen MiniLM context (`frozen_embedding`) does not
help the R-GCN on counterbalanced look-alikes, while the structural B1 binding block does. Leen's Week 9 study
(`docs/models/context/structured_context.md`) widened the context to tool calls and tool results
(`context-extract/1+structured/3`) and found that deterministic structured hashing (`sc_hash`) beats MiniLM on native
and scripted data, but that **no** context representation beats graph only on counterbalanced hard negatives, and that
`sc_hash` *lowers* graph + B1 (−0.092 AP at k = 1). `memory_relay_coordinator` stays unsolved (k = 1 AP ≈ 0.03).

**Open question this week.** Was MiniLM simply the wrong *encoder*? A general-purpose sentence model may not read
paths, tool names and JSON keys well. Code models (trained on identifiers, paths, JSON-like syntax) and log models
(trained on machine-generated event lines) might.

**Hypothesis H1.** A frozen code-aware or log-aware encoder applied to Leen's structured items extracts more
forecasting signal than MiniLM on the same items (SK) and than `sc_hash`, measured by validation AP and then by
held-out AP on native, scripted / unseen-wording and counterbalanced cohorts.

**Hypothesis H2 (control).** If H1 holds, the gain comes from the encoder, not from the structured input: the same
code encoder on messages only (C-M) should then also beat MiniLM on messages (M).

**What I verified before starting.**
- Leen's code (`context_features/structured.py`, `structured_methods.py`, five `sc_*` methods, 26 tests) is on main.
  Her stores and trained models were built on her CPU-only machine and are **not** on this machine; her regenerated
  `hn-final` (manifest `ca196dc4…`) differs from the local sealed copy (`14c5142d…`, checked against `SEALED.json`).
  So her numbers are previously reported results only; every baseline here is re-trained locally.
- Hassan's Week 9 work (`forecasting/review*.py`) evaluates saved seed predictions with validation-fitted review rules
  (seed disagreement, threshold margin). It is model-agnostic and optional for this study (P2).
- Hardware: RTX 4000 Ada (20 GB), i9-14900 (24 cores / 32 threads), 64 GB RAM. System Python has CPU-only PyTorch;
  the `fyp-ai` conda environment has PyTorch 2.13 + CUDA 13.2 (used in Week 8). All work below runs there.
- Karim's forecasting worktree is clean at `5aacfc0` (`rgcn-encoding/2`), read-only.

---

## Entry 1 — encoder selection (no training)

**Problem.** Pick at most three frozen encoders that are public, licensed, loadable without remote code, and
plausibly better suited than MiniLM to tool-call / JSON / log-like text.

**Approach.** Hugging Face API queries and model-card reads (revision, licence, weights format, size).

| Candidate | Decision | Reason |
|---|---|---|
| `microsoft/unixcoder-base` (125 M, Apache-2.0) | **selected: code-aware** | contrastive code-search pretraining across 6 languages + NL; official encoder-only mode and mean pooling for embeddings; no remote code |
| `microsoft/codebert-base` | rejected | MLM/RTD only, not trained to produce sentence-level embeddings; UniXcoder supersedes it; no licence tag on the hub card |
| CodeT5+ 110M embedding, jina-embeddings-v2-base-code, CodeRankEmbed | rejected | require `trust_remote_code` (executes repository code) |
| `hazemkhaled-94/modernlogbert-wce` (ModernBERT-base, ~150 M, Apache-2.0, safetensors) | **selected: log-aware** | the only accessible, licensed, safe-format encoder adapted to system logs (loghub); caveat: fine-tuned for log-severity classification, community model, not peer reviewed |
| PreLog (SIGMOD 2024) | rejected | fairseq checkpoint needs conversion; no hub release |
| KnowLog (ICSE 2024) | rejected | no released checkpoint; the hub re-upload `deeperbreath/knowlog-bert` has no card, licence or provenance and ships pickle weights |
| BigLog (`thatbbob/BigLog`) | rejected | no card, no licence, unverifiable provenance |
| `logbert-event-embedder` | rejected | event-type vocabulary model, not a text encoder |
| `sentence-transformers/all-mpnet-base-v2` (110 M, Apache-2.0) | **selected: general-purpose control** | 5× MiniLM's size, same training family; separates "bigger general encoder" from "domain-aware encoder" |

All three are pinned to a 40-character revision; pooling is the attention-masked mean of the last hidden state,
then L2 normalisation (UniXcoder: the authors' `<encoder-only>` input format). Encoding runs in fp32 under
`torch.inference_mode` with frozen parameters.

**Why next.** Encoders chosen; implement them behind the existing method interface so that only the encoder changes.

---

## Entry 2 — implementation and a trainer sanity check

**Implemented** (no existing module changed):
- `context_features/hf_encoder.py` — frozen Hugging Face encoder (pinned revision, `eval()`, `requires_grad=False`,
  `inference_mode`, masked mean pooling, L2 normalisation, length-sorted batches, fp32), one load per process.
- `context_features/encoder_methods.py` + six method modules `enc_*` — each reads **byte-identical** input to an
  existing method (`frozen_embedding`, `sc_json` or `sc_kv`), so the only change is the encoder. Vectors are cached per
  text under the encoder fingerprint (`<data>/context/cache/enc_<encoder>.sqlite`).
- `experiments/context_encoders/study.py` — build (one extraction pass per cohort and scope), train (Week 8
  `fast-train/1`, deterministic fp32 CUDA, identical seeds), screen (pre-registered rule), score (frozen evaluation of
  the unseen-wording and sealed hard-negative cohorts, the sealed one once), and `report.py` for the tables.
- `tests/context_features/test_encoder_methods.py` — 28 unit tests (same input as the reference method, prefix-only,
  key-order invariance, target sensitivity, cache reproducibility, fingerprint isolation, no label/verifier imports)
  plus 3 GPU tests on the real encoders.

**Sanity check that surprised me.** The first native MiniLM (M) seeds on the fast GPU trainer were far above the
Week 8 table (projected validation AP at k = 3 ≈ 0.44 vs 0.30). Because a jump of that size can be a leak, I checked it
before going further:
- `fasttrain` packs graph *and* context with the same `step − 1` index as Karim's `rgcn.train` (no shift).
- `python -m context_features.fasttrain bench --cohort native --method frozen_embedding --epochs 40 --seed 7`:
  best raw validation AP at k = 3 is 0.334 (Karim's original loop, GPU) vs 0.346 (fast loop).
- Karim's original trainer on CPU through `context_features.train` (Leen's path), seed 7: MiniLM projected AP
  validation k = 3 **0.376**, test k = 1 **0.453**; graph only 0.315 / 0.223. So the original trainer shows the same
  MiniLM gain; the remaining difference to the fast loop is seed-level trajectory noise between CPU and GPU arithmetic.
- The Week 8 native MiniLM numbers were trained on the earlier `context-scrub/1` store (runs dated 23 Nov 13:56; the
  store was rebuilt under `context-scrub/2` at 17:22 the same day). That, not a leak, is why they are lower.

**Conclusion.** No leak. Graph only reproduces Leen's native control almost exactly (validation k = 3: 0.315 here vs
0.316 reported). All arms in this study use one trainer and one device, so every comparison is internal; Leen's and
Week 8's absolute numbers are cited as context only.

---

## Entry 3 — a failed validation: the first stores were built with the wrong graph code

**Problem found.** The new input-identity audit (`experiments/context_encoders/audit_inputs.py`) requires every new
store to read byte-identical items to its reference method. The first UniXcoder message store failed it: the existing
`frozen_embedding` store of the native cohort has **6,129** items, the freshly built one **4,797** (1,332 fewer
`handoff` items; every one of the 270 runs differed).

**Diagnosis.**
- `context_features/extract.py` is unchanged since the reference store was built.
- On one native run, extraction gives **19** items with Karim's pinned worktree (`5aacfc0`) first on the import path,
  and **15** with `main` first. `integration/graph_representation.py` is identical in both, but `main`'s
  `event_normalization/normalization.py` (+165 lines since `5aacfc0`) changes which handoff records carry text.
- Cause: the store build runs in `spawn` worker processes, which re-execute the script's top level, where the
  repository root is inserted first on `sys.path`. The parent process used Karim's code; the workers silently used
  `main`'s. The store header records `karim_commit = 5aacfc0` either way, so the header cannot detect this.
- Leen's documented message-only count (native 4,797 items) equals the `main`-code count, so her structured study
  very likely extracted with `main`'s normalisation too (her `build.py` never puts Karim's worktree on the path). Her
  stores are not on this machine, so this is an inference, not a verified fact; it does not affect her conclusions
  but it means her stores and the Week 8 stores were extracted with different graph code.

**What I did.**
- Stopped the build and the first UniXcoder training run; moved their outputs to `<data>/context/w9-enc/_quarantine_maincode/`
  (kept for the record, used for nothing).
- `study.py` now exports `SG_KARIM` so spawn workers put the pinned worktree first, and **asserts in every worker**
  that `event_normalization`, `integration.graph_representation` and `forecasting.rgcn` are imported from it.
- Took the chance to extract **both input scopes (messages and structured) in one pass** over the audit-graph
  prefixes, which are the dominant cost. Verified on 6 runs (3 native, 3 scripted) that the one-pass result equals
  `store._run_task` per scope exactly (items, node slots, row owners, node-feature digests).

**Conclusion.** No number from the quarantined stores is used. All Week 9 stores follow the context contract (the
graph code that built the R-GCN cache). **Recommendation for the team:** record the resolved module paths (or a code
digest) of the graph code in the store header, so a store built with a different normalisation is refused at load.
I did not change `context_features/store.py` itself, to keep the existing stores and Leen's harness untouched.

---

## Entry 4 — stores rebuilt; native screening

**Stores.** All eight new stores per cohort built from one extraction pass with Karim's pinned graph code. Native: 270
runs, both scopes in **93 s** (one scope alone took 83 s before the one-pass change); scripted: 660 runs, **494 s**.
Encoding cost is negligible beside extraction: 231 unique structured inputs (native) encode in 2.2–3.6 s per method
including model warm-up; `sc_hash` takes 0.009 s. Every native store passes the team audit and the encoder-string
audit (0 identifiers, 0 protected hashes, 0 canaries / keys; 0 inputs quoting protected lines) and reads items and
node slots byte-identical to its reference store (message-scope stores now have 6,129 items, equal to the MiniLM
store).

**Failure during the build.** The hn-train build crashed with `WinError 1455` (paging file too small): 20 spawn
workers each load PyTorch's CUDA DLLs while three GPU trainers run. Restarted the remaining cohorts with 10 workers;
native and scripted stores were complete and are kept.

**Native screening (validation AP, k = 3; seeds 7–9).** CSJ (UniXcoder, structured JSON) **0.443** (SD 0.005),
SH 0.431, M 0.428, CM 0.407, PSK 0.389, CSK 0.373, SK 0.357, LSK 0.326, LSJ 0.322, G 0.314.
Two observations:
- ModernLogBERT gives **no** signal on native (both serialisations ≈ graph only).
- The neural arms are **bimodal across seeds**: a seed either learns to use the context (validation k = 3 ≈ 0.43–0.46)
  or stays at graph-only level (≈ 0.32–0.33). MiniLM seeds 15 and 16, CM seeds 7, 10, 12, 15 and 16 stay at graph
  level. `sc_hash` (10/10) and CSJ (3/3) did not show this. Leen reported the same instability for MiniLM on scripted.

---

## Entry 5 — all stores audited; screening decision

**Audit (40 new stores, 5 cohorts).** Every store passes the team audit and the encoder-string audit: 0
identifiers, 0 protected hashes, 0 canaries / keys in any string an encoder receives (key-value renderings
included). Inputs quoting a protected line: 0 native, 2 in each scripted-runtime cohort, the same 2 message items
the Week 8 message-only arm already contains. Items and node slots are byte-identical to the reference store in
every cohort (message stores = the existing MiniLM stores; structured stores = Leen's `sc_kv` items). Unique
structured inputs match Leen's documented counts (native 231, scripted 364, hn-train 532, hn-final 497).

**Second resource failure.** With three trainers and the encoder process on the GPU, VRAM reached 19.96 of
20.48 GB; under the Windows display driver (WDDM) the overflow spills to system memory and seeds slowed from about
100 s to 830–1,230 s. Stopping one trainer brought VRAM to 14.7 GB and normal speed. Practical limit on this machine:
two or three trainers, no encoder process at the same time.

**Screening (validation AP at k = 3, seeds 7–9).**

| Arm | native | scripted | hn-train | mean of 3 |
|---|---|---|---|---|
| CSK UniXcoder, key-value | 0.373 | 0.462 | 0.132 | **0.323** |
| PSK mpnet, key-value | 0.389 | 0.427 | 0.131 | 0.315 |
| CSJ UniXcoder, JSON | 0.443 | 0.266 | 0.152 | 0.287 |
| LSK LogBERT, key-value | 0.326 | 0.266 | 0.146 | **0.246** |
| LSJ LogBERT, JSON | 0.322 | 0.265 | 0.139 | 0.242 |
| G graph only | 0.314 | 0.248 | 0.132 | 0.231 |
| SH hashing / SK MiniLM KV / M MiniLM msg / CM UniXcoder msg | 0.431 / 0.357 / 0.428 / 0.407 | 0.473 / 0.323 / 0.330 / 0.405 | (training) | |

**Decision by the pre-registered rule.** UniXcoder → **CSK** (key-value beats JSON on the 3-cohort mean, although
JSON was best on native alone); ModernLogBERT → **LSK** (0.246 vs 0.242: effectively a tie, both near graph only);
**PSK does not advance** (below SH on native and scripted, so below SH on any 3-cohort mean). The B1 encoder arm is
picked once CM's hn-train screening seeds exist.

**What we learned so far.** The serialisation interacts with the encoder and the cohort: UniXcoder reads JSON best on
the native runtime (where JSON payloads are larger and more varied) and key-value text best on the scripted
templates. The log-aware encoder is barely above graph only everywhere: a severity classifier's backbone does not
transfer to agent tool calls.

---

## Entry 6 — full evaluation on native, scripted and unseen wording (10 seeds)

**Experiment.** G, M, SH, SK, CM and the advanced CSK and LSK, seeds 7–16, identical protocol. Scripted-trained models
frozen and scored on the unseen-wording cohort (624 runs, 56,964 rows, 96 / 288 / 480 positives).
Full tables: `results/tables.md`.

**Numerical results (AP at k = 1, mean ± SD over 10 seeds).**

| Arm | native test | native held-out family | scripted test |
|---|---|---|---|
| G | 0.303 ± 0.046 | 0.255 ± 0.114 | 0.094 ± 0.021 |
| M (MiniLM, messages) | 0.422 ± 0.160 | 0.470 ± 0.135 | 0.579 ± 0.342 |
| SH (hashing) | **0.525 ± 0.166** | **0.493 ± 0.130** | **0.870 ± 0.057** |
| SK (MiniLM, structured) | 0.344 ± 0.109 | 0.391 ± 0.129 | 0.576 ± 0.379 |
| CM (UniXcoder, messages) | 0.455 ± 0.171 | 0.444 ± 0.179 | 0.603 ± 0.270 |
| CSK (UniXcoder, structured) | 0.419 ± 0.176 | 0.460 ± 0.173 | 0.812 ± 0.264 |
| LSK (ModernLogBERT, structured) | 0.345 ± 0.033 | 0.419 ± 0.078 | 0.096 ± 0.035 |

**What worked.**
- Every text arm except LSK beats graph only on native and scripted (group bootstrap, intervals above 0).
- **The code encoder reads structured input better than MiniLM does, but not everywhere**: on the identical
  structured items CSK − SK is +0.100* / +0.126* / +0.087* on the native held-out family (k = 1 / 3 / 5) and +0.069*
  / +0.045* at k = 5 on native / scripted test; at k = 1 on the test partitions the intervals include 0 (scripted
  +0.023 [−0.002, +0.061]).
- UniXcoder on messages (CM) is level with MiniLM on messages (M) on native and scripted (bootstrap intervals
  include 0), so on plain sentences the code encoder brings nothing.

**What did not work.**
- **No alternative encoder beats `sc_hash`.** SH is first on every cohort; CSK − SH is not significant anywhere
  (scripted k = 1 seed-averaged +0.066 [−0.018, +0.169]; per seed −0.057, 6/10 seeds won).
- **Neural arms are unstable across seeds**, SH is not: scripted test k = 1 SD 0.264–0.379 for the neural arms vs 0.057
  for SH. The averaged (ensemble) predictions of M, SK and CSK are close to SH, but a deployed model is one seed.
- **The log-aware encoder fails**: LSK equals graph only on scripted (−0.005, interval includes 0) and is below every
  other text arm on native. A severity classifier's backbone does not transfer to agent tool calls.

**Unseen wording.** Gains collapse for every arm once harmless look-alikes and new wording are scored (AP at k = 1
0.035–0.088 on all runs; graph only 0.040). On the unseen paraphrases MiniLM keeps the most (k = 1 0.072 vs 0.040)
and **hashing loses its advantage** (0.064 with familiar wording → 0.037 with unseen wording: its tokens are words,
so paraphrase changes them); CSK keeps a small edge over SH (+0.016, interval excludes 0) but stays below MiniLM
(−0.019).

**Why next.** Native and scripted favour structure, but both contain wording and template shortcuts. Only the
counterbalanced sealed set can say whether the code encoder adds anything real, alone or on top of B1.

---

## Entry 7 — B1 combination, sealed hard negatives, and the P2 checks

**Problem.** Native and scripted favour structure, but both contain shortcuts. Does any encoder add to the structural
B1 signal on the counterbalanced sealed set, where attack and look-alike share their context?

**Experiment.** hn-train arms with B1: G-B1, SH-B1 (to re-test Leen's −0.092 locally), LSK-B1 (the pre-registered
pick: highest hn-train validation AP among the advanced encoder arms) and CSK-B1 (added and disclosed: best
three-cohort screening mean). 10 seeds each. A CUDA "illegal memory access" stopped G-B1 at seed 12 (seeds 7–11
complete; it coincided with high VRAM use and another process being stopped); the run was resumed, and because
training is deterministic (re-training reproduces predictions bit for bit) the resumed seeds equal uninterrupted ones.
Then all 11 frozen arms were scored once on the sealed `hn-final` (manifest checked).

**Numerical results (sealed, all runs, AP of seed-averaged predictions, k = 1).** G 0.039, M 0.039, SH 0.069, SK
0.042, CM 0.043, CSK 0.042, LSK 0.040; G-B1 0.568, SH-B1 0.554, LSK-B1 0.566, **CSK-B1 0.582**.
CSK-B1 − G-B1 = **+0.013 [+0.005, +0.026]*** (k = 3 +0.011*, k = 5 +0.009*; attack vs look-alike +0.011*); SH-B1 −
G-B1 = −0.014 (n.s.); LSK-B1 − G-B1 = −0.002 (n.s.). Attack-outranks-look-alike: 0.49–0.51 without B1, 0.68–0.69
with B1 (no encoder improves it). `memory_relay_coordinator` k = 1 AP ≤ 0.045 in every arm.

**Did it work?** Partly. UniXcoder on structured input is the first context representation to add a significant
amount to B1 (and it lowers the seed SD from 0.090 to 0.052), but the effect is small, the arm was not the rule's pick,
and validation could not separate the four B1 arms (within 0.006). It needs a fresh sealed set. Leen's large SH-B1
penalty does not reproduce here (−0.014, n.s.); the trainer and data differ, so neither number refutes the other.

**P2 checks.**
- *B2 for `memory_relay_coordinator`:* not re-run. The existing evidence already answers it: B2 inherits B1's
  pending-instruction rule, and the coordinator never receives an instruction naming the copy, so B1 and B2 are at
  chance (0.50) on this family (`content_lineage.md`). A new feature (a self-initiated read of a potential copy) would
  be needed; out of scope this week.
- *Structured tool-call arguments as B1 inputs:* not implemented. B1 matches resource names in pending *instructions*;
  a tool call that names the copy is already an edge in the graph once it completes, and the decisive call of the
  coordinator family is the compromise itself, so it cannot warn earlier. Recorded as an idea, not tested.
- *Cross-model disagreement (with Hassan's review metrics):* flags errors and grows on unfamiliar families, but is not
  better than Hassan's seed disagreement (native held-out, CSK: catches 84 % of errors at a 48 % review rate vs 89 % at
  47 %). Not recommended as a separate signal.

**Costs (clean bench).** UniXcoder 1,920 texts/s fp32 (batch 128), 4.3 ms per single input, 1.1 GB peak; ModernLogBERT
1,421 texts/s, 8.9 ms; MiniLM 5,362 texts/s; hashing 70,493 texts/s on CPU. Forecast latency per graph 1.80–1.85 ms
for every arm. bf16 rejected (ModernLogBERT moves by 0.05 cosine).

**Conclusion of the week.** Code-aware encoding is better than general sentence encoding for tool-call structure,
log-aware encoding (as available) is not useful, and neither beats deterministic hashing without B1. The only open
positive lead is UniXcoder structure on top of B1, which should be confirmed on a fresh sealed cohort.
