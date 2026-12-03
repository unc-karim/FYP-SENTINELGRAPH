# Alternative frozen context encoders: code-aware and log-aware models (Week 9)

Owner: Youssef Al Hajj Youness. Branch `feature/week9-alternative-context-encoders` from `ce749aa`.
Status on 30 November 2026: **experiment complete; default model unchanged; B1 remains the recommended context
signal.** UniXcoder on Leen's structured key-value input is the best neural encoder and the only representation that
added to B1 on the sealed set (small effect, not pre-selected: needs confirmation). The log-aware encoder failed.

Task (week-9 minutes): *investigate and implement alternative frozen embedding models, particularly code-aware and
log-aware models, and compare their forecasting performance against the existing MiniLM and graph-only baselines.*

Owner boundaries: Karim's `forecasting/` (read-only, worktree `5aacfc0`), Hassan's verifier, labels and review tool,
Leen's graph code and her structured extractor and representations are used unchanged. No existing module, store or
result was modified; every new store and run lives in new folders.

Companion files: [journal](../../week9/context-encoders/JOURNAL.md) ·
[presentation](../../week9/context-encoders/PRESENTATION.md) ·
[machine-readable results](../../week9/context-encoders/results/) · [figures](../../week9/context-encoders/figures/).

---

## 1. Question and hypotheses

**Can frozen encoders designed for code or execution logs extract more useful forecasting information from structured
context than a general-purpose sentence encoder (MiniLM) or deterministic structured hashing (`sc_hash`)?**

- **H1 (encoder).** On the same structured items, a code-aware or log-aware encoder gives higher AP than MiniLM (SK)
  and than `sc_hash` (SH).
- **H2 (input).** For a fixed encoder, Leen's structured items (tool calls + result structure + messages) give higher
  AP than messages alone.
- **H3 (robustness).** Any gain survives the counterbalanced hard negatives, where wording shortcuts are removed, and
  adds value on top of the structural B1 binding block.

## 2. Encoders (all frozen; only the R-GCN's 16-wide adapter and the model are trained)

| Key | Model, pinned revision | Domain | Params | Dim | Max tokens | Pooling | Licence |
|---|---|---|---|---|---|---|---|
| MiniLM (reference) | `sentence-transformers/all-MiniLM-L6-v2` @ `1110a24` | general sentences | 22.7 M | 384 | 256 | model default (mean) | Apache-2.0 |
| **UniXcoder** (code) | `microsoft/unixcoder-base` @ `5604afd` | 6 programming languages + NL, contrastive code-search pretraining | 125.9 M | 768 | 512 | masked mean, authors' `<encoder-only>` input format | Apache-2.0 |
| **ModernLogBERT** (logs) | `hazemkhaled-94/modernlogbert-wce` @ `fd0befc` | system logs (loghub); ModernBERT-base fine-tuned for log-severity classification; backbone used, head discarded | 149.0 M | 768 | 512 | masked mean | Apache-2.0 |
| **all-mpnet-base-v2** (general control) | `sentence-transformers/all-mpnet-base-v2` @ `e8c3b32` | general sentences, 1 B pairs | 109.5 M | 768 | 384 | masked mean (its own config; equal to Sentence Transformers' output within 7.5e-9) | Apache-2.0 |
| hashing (reference) | `sc_hash` (Leen) | none (signed sha256 feature hashing) | 0 | 256 | — | — | — |

Candidates rejected before any experiment (details in the journal, entry 1): CodeBERT (not trained for sentence
embeddings; superseded by UniXcoder), CodeT5+ embedding / jina-code / CodeRankEmbed (need `trust_remote_code`),
PreLog (fairseq checkpoint, no hub release), KnowLog and BigLog (no released or licensed checkpoint; anonymous
re-uploads without provenance), `logbert-event-embedder` (event-vocabulary model, not a text encoder). **No
contrastively trained log *embedding* model with a licence, provenance and safe weights exists on the hub**; the
log-aware arm is therefore a log-adapted backbone, which is a stated limitation.

All encoders: `eval()`, `requires_grad=False`, `torch.inference_mode`, fp32, L2-normalised, vectors cached per text
under the full fingerprint (`context_features/hf_encoder.py`, `context_features/encoder_methods.py`).

## 3. Arms

Every arm reads an input that an existing method already reads, **byte for byte** (checked per store, §5), so a
difference can come only from the encoder or from the input scope:

| Arm | Input | Encoder | Method |
|---|---|---|---|
| G | — | — | `none` (graph only) |
| M | messages | MiniLM | `frozen_embedding` |
| SH | structured items | hashing | `sc_hash` |
| SK | structured items, key-value sentence | MiniLM | `sc_kv` |
| CM | messages | UniXcoder | `enc_unix_msg` |
| CSJ / CSK | structured items, canonical JSON / key-value | UniXcoder | `enc_unix_json` / `enc_unix_kv` |
| LSJ / LSK | structured items, canonical JSON / key-value | ModernLogBERT | `enc_log_json` / `enc_log_kv` |
| PSK | structured items, key-value | all-mpnet-base-v2 | `enc_mpnet_kv` |
| `<arm>-B1` | as `<arm>` + the 5 B1 binding columns | | |

Contrasts: **encoder on messages** CM − M; **encoder on structure** CS/LS − SK and − SH; **input for a fixed
encoder** CS − CM (UniXcoder), SK − M (MiniLM); **size vs domain** PSK − SK and CS/LS − PSK.

## 4. Protocol (identical for every arm)

- Karim's rows, labels, grouped splits and graph cache (`rgcn-encoding/2`, `5aacfc0`); Leen's 117 B-full static
  columns (+ 5 B1 columns); E6-L4-static R-GCN with the 16-wide context adapter.
- Trainer: `fast-train/1` (Week 8; deterministic fp32 CUDA execution of Karim's recipe; best epoch on validation AP
  at k = 3; Platt on the calibration partition; isotonic horizon projection). Epochs: native 40, scripted 25,
  hn-train 25. Thresholds: validation-F1 optimum per horizon.
- Seeds: screening 7–9 for every arm; full evaluation 7–16 (10 seeds) for G, M, SH, SK, CM and the advanced
  encoder arms. Identical seeds across arms.
- **Selection rule (fixed before any result):** for each encoder, the serialisation (JSON or key-value) with the higher
  validation AP at k = 3, averaged over the three training cohorts and seeds 7–9, is its structured arm; PSK advances
  only if it beats both SK and SH on the same average; the encoder arm combined with B1 is the advanced encoder arm
  with the highest hn-train validation AP at k = 3. Test, held-out and evaluation cohorts are never used to choose.
- Cohorts: **native** (Hassan's native offline fixture runs, with test and held-out family partitions), **scripted** (Karim's
  scripted runs: test partition), **unseen wording** (scripted-trained models frozen and scored on 624 runs with
  held-out paraphrases and names), **counterbalanced hard negatives** (hn-train-trained models frozen and scored on
  the sealed `hn-final`, 570 runs, once).
- Statistics: mean ± SD over seeds; paired per-seed differences (same seed) with t-intervals; Karim's group
  bootstrap (1,000 resamples of scenario groups) on seed-averaged predictions.
- Hardware: RTX 4000 Ada (20 GB), i9-14900 (32 threads), 64 GB RAM; PyTorch 2.13 + CUDA 13.2 (`fyp-ai` env).

## 5. Validity checks (all passed unless stated)

| Check | Result | Evidence |
|---|---|---|
| Prefix only, no future items | every store build checks that no item attached at step *t* was observed after its cutoff and that an item seen at *t* is unchanged at the last step | `context_features.store` checks, re-run by `study.py` |
| No labels in feature generation | the new modules import no label, verifier or ledger module (test); encoders see only Leen's sanitised items | `test_new_modules_never_import_labels_verifier_or_ledger` |
| No protected content | 40 stores: team audit + audit of the exact encoder strings: 0 identifiers, 0 protected hashes, 0 canaries / keys; inputs quoting a protected line: 0 native, 2 per scripted-runtime cohort (the same 2 as the Week 8 message-only arm) | `results/input_audit.json` |
| Same inputs as the reference | items and node slots byte-identical to `frozen_embedding` / `sc_kv` in every cohort | `results/input_audit.json` |
| Graph code | stores built with Karim's pinned `5aacfc0` code, asserted inside every worker (a first build that used `main`'s normalisation was discarded: journal entry 3) | `results/build_log.jsonl` (`graph_code`) |
| Alignment | every store checked node for node against the R-GCN graph cache | `context_features.store.build` |
| Train / test separation | Karim's grouped partitions unchanged; unseen-wording and sealed cohorts are separate run sets scored with frozen weights, calibration and thresholds | `study.py score` |
| Determinism | re-training native seed 7 of SH and CSK in a fresh folder reproduces all 3,333 calibrated predictions bit for bit; encoder vectors cached per text under the full fingerprint | `results/determinism_check.json` |
| Sealed set | `hn-final` manifest `14c5142d…` matches `SEALED.json`; scored once (`EVALUATED.json`) after every arm was frozen | `<data>/context/w9-enc/eval-final/EVALUATED.json` |
| Baseline reproduction | graph only native validation k = 3: 0.315 (Leen 0.316); graph + B1 sealed k = 1: 0.568 (Week 8: 0.566 on the same set) | `results/tables.md` |
| Existing code unchanged | 190 context tests pass (159 existing + 28 new unit + 3 new GPU tests on the real encoders), 0 skipped | `python -m pytest tests/context_features` |

Deviations: (1) the sealed `hn-final` set was already scored once in Week 8 for other arms; it is not pristine, but no
decision of this study used it. (2) Arm `CSK-B1` was added beyond the pre-registered rule (which chose `LSK-B1`)
because CSK had the best three-cohort screening mean; both were trained and scored, and this is stated wherever
CSK-B1 is reported. (3) Training times were measured with two or three trainers sharing the GPU; clean costs are in §8.

## 6. Screening (validation AP at k = 3, seeds 7–9)

| Arm | native | scripted | hn-train | mean |
|---|---:|---:|---:|---:|
| SH | 0.431 | 0.473 | 0.117 | 0.340 |
| **CSK** UniXcoder KV | 0.373 | 0.462 | 0.132 | **0.323** |
| PSK mpnet KV | 0.389 | 0.427 | 0.131 | 0.315 |
| CM UniXcoder messages | 0.407 | 0.405 | 0.132 | 0.315 |
| M | 0.428 | 0.330 | 0.136 | 0.298 |
| CSJ UniXcoder JSON | 0.443 | 0.266 | 0.152 | 0.287 |
| **LSK** LogBERT KV | 0.326 | 0.266 | 0.146 | **0.246** |
| LSJ LogBERT JSON | 0.322 | 0.265 | 0.139 | 0.242 |
| G | 0.314 | 0.248 | 0.132 | 0.231 |

Rule outcome: CSK and LSK advance; PSK does not (below SH); the rule's B1 encoder arm is LSK (hn-train 0.146).
`results/screening.json`.

## 7. Results (10 seeds; every table and contrast: `../../week9/context-encoders/results/tables.md`)

### 7.1 Native and scripted (AP, mean over seeds; SD in the tables file)

| Representation | Native test k=1 / 3 / 5 | Native held-out k=1 / 3 / 5 | Scripted test k=1 / 3 / 5 |
|---|---|---|---|
| G | 0.303 / 0.322 / 0.391 | 0.255 / 0.355 / 0.429 | 0.094 / 0.141 / 0.224 |
| M | 0.422 / 0.388 / 0.435 | 0.470 / 0.522 / 0.573 | 0.579 / 0.334 / 0.332 |
| SH | **0.525** / **0.420** / **0.471** | **0.493** / **0.540** / 0.566 | **0.870** / **0.442** / **0.401** |
| SK | 0.344 / 0.352 / 0.408 | 0.391 / 0.459 / 0.518 | 0.576 / 0.332 / 0.325 |
| CM | 0.455 / 0.395 / 0.449 | 0.444 / 0.464 / 0.532 | 0.603 / 0.340 / 0.334 |
| CSK | 0.419 / 0.384 / 0.440 | 0.460 / 0.507 / 0.555 | 0.812 / 0.424 / 0.394 |
| LSK | 0.345 / 0.341 / 0.408 | 0.419 / 0.438 / 0.508 | 0.096 / 0.141 / 0.228 |

Seed SD at k = 1 (scripted test): G 0.021, SH 0.057, CSK 0.264, CM 0.270, M 0.342, SK 0.379, LSK 0.035.

Group bootstrap (seed-averaged predictions; * = interval excludes 0):
- **Against graph only:** every arm except LSK is above G on native test (k = 3), native held-out (all horizons) and
  scripted test (all horizons). LSK is above G on native but equal on scripted (−0.005 [−0.033, +0.006]).
- **Against SH:** no arm is significantly better anywhere. CSK − SH, scripted test k = 1: +0.066 [−0.018, +0.169]
  (per seed −0.057, 6 / 10 seeds won).
- **Encoder on identical structured input (CSK − SK):** native held-out +0.100* / +0.126* / +0.087*; native test
  +0.196 / +0.076 / +0.069*; scripted test +0.023 / +0.019 / +0.045*.
- **Input for the code encoder (CSK − CM):** scripted test +0.137* / +0.067* / +0.060*; native held-out +0.039 /
  +0.113* / +0.067*; native test −0.039 / +0.001 / −0.017.
- **Code encoder on messages (CM − M):** native test +0.065 / +0.017 / +0.040, held-out −0.022 / −0.030 / −0.032 (all
  n.s.); scripted −0.112 / −0.058* / −0.022.
- **MiniLM on structured vs messages (SK − M):** native held-out −0.084* / −0.043* / −0.052*: with the pinned graph
  code and this trainer, Leen's native `sc_kv` advantage over messages does not reproduce.

### 7.2 Unseen wording (scripted models frozen; 624 runs; AP of seed-averaged predictions)

| Arm | familiar wording k=1 / 3 / 5 | unseen wording k=1 / 3 / 5 |
|---|---|---|
| G | 0.040 / 0.066 / 0.110 | 0.040 / 0.066 / 0.110 |
| M | 0.088 / 0.083 / 0.119 | **0.072** / 0.081 / 0.118 |
| SH | 0.064 / 0.088 / 0.127 | 0.037 / 0.078 / 0.121 |
| SK | 0.088 / 0.084 / 0.119 | 0.057 / 0.080 / 0.118 |
| CM | 0.059 / 0.078 / 0.116 | 0.051 / 0.074 / 0.113 |
| CSK | 0.065 / 0.082 / 0.121 | 0.053 / 0.077 / 0.116 |
| LSK | 0.035 / 0.065 / 0.109 | 0.035 / 0.065 / 0.109 |

Unseen wording, k = 1: M − G +0.032*, CSK − G +0.013 (n.s.), CSK − SH +0.016*, CSK − M −0.019*, CSK − SK −0.004
(n.s.), SH − G −0.003 (n.s.), LSK − SK −0.022*. On familiar wording CSK − SK is −0.023*. Hashing is the most
wording-sensitive representation (0.064 → 0.037); MiniLM the least.

### 7.3 Sealed counterbalanced hard negatives (hn-train models frozen; 570 runs; scored once)

| Arm | All runs k=1 / 3 / 5 | Attack vs look-alike k=1 | Unseen families k=1 | `memory_relay_coordinator` k=1 | FPR k=1 | Attack outranks look-alike |
|---|---|---:|---:|---:|---:|---:|
| G | 0.039 / 0.097 / 0.148 | 0.064 | 0.024 | 0.024 | 0.023 | 0.50 |
| M | 0.039 / 0.098 / 0.148 | 0.065 | 0.025 | 0.025 | 0.015 | 0.51 |
| SH | 0.069 / 0.098 / 0.151 | 0.105 | 0.027 | 0.024 | 0.016 | 0.50 |
| SK | 0.042 / 0.097 / 0.149 | 0.070 | 0.025 | 0.025 | 0.013 | 0.50 |
| CM | 0.043 / 0.098 / 0.150 | 0.069 | 0.025 | 0.024 | 0.012 | 0.50 |
| CSK | 0.042 / 0.101 / 0.153 | 0.067 | 0.025 | 0.024 | 0.015 | 0.50 |
| LSK | 0.040 / 0.099 / 0.149 | 0.067 | 0.024 | 0.024 | 0.018 | 0.49 |
| G-B1 | 0.568 / 0.283 / 0.273 | 0.585 | 0.350 | 0.040 | 0.002 | 0.69 |
| SH-B1 | 0.554 / 0.282 / 0.273 | 0.572 | 0.333 | 0.045 | 0.002 | 0.69 |
| LSK-B1 | 0.566 / 0.281 / 0.274 | 0.584 | 0.344 | 0.042 | 0.002 | 0.68 |
| **CSK-B1** | **0.582 / 0.294 / 0.282** | **0.597** | 0.348 | 0.042 | 0.002 | 0.68 |

AP of seed-averaged predictions; FPR is the per-seed mean at the frozen validation threshold; the last column is the
share of attack / look-alike pairs where the attack scores higher at the decisive step (0.5 = chance). Per-seed k = 1
AP, all runs: G-B1 0.498 ± 0.090, SH-B1 0.509 ± 0.073, LSK-B1 0.513 ± 0.067, CSK-B1 0.545 ± 0.052.

Group bootstrap, all runs, k = 1 / 3 / 5:
- G-B1 − G: +0.529* / +0.186* / +0.125*.
- **CSK-B1 − G-B1: +0.013 [+0.005, +0.026]* / +0.011 [+0.004, +0.018]* / +0.009 [+0.004, +0.012]***; attack vs
  look-alike +0.011* / +0.011* / +0.009*; unseen families −0.001 / +0.008* / +0.004.
- SH-B1 − G-B1: −0.014 [−0.026, +0.001] / −0.001 / +0.001 (n.s.). LSK-B1 − G-B1: −0.002 / −0.002 / +0.001 (n.s.).
- Without B1: SH − G +0.029* at k = 1 (attack vs look-alike +0.041*); every encoder arm is within +0.006 of G;
  CSK − SK −0.001 / +0.004 / +0.004*.
- On hn-train validation the four B1 arms are within 0.006 of each other (k = 3, 10 seeds: CSK-B1 0.380, LSK-B1
  0.379, SH-B1 0.378, G-B1 0.374): validation could not have selected CSK-B1 with confidence.

### 7.4 What the results say

1. **H1 (encoder) is partly supported.** On identical structured items UniXcoder beats MiniLM on the native held-out
   family at every horizon and at k = 5 on the test partitions, but not at k = 1 on the test partitions, and it is
   worse than MiniLM on familiar-wording look-alike runs (−0.023*). It does **not** beat deterministic hashing on any
   familiar cohort. The log-aware encoder fails (graph-only level on scripted; below SK everywhere).
2. **H2 (input) depends on encoder and cohort.** For UniXcoder, structured input beats messages on scripted at every
   horizon and on the native held-out family at k = 3 / 5; not on the native test partition. For MiniLM, structured
   key-value input is *worse* than messages on the native held-out family.
3. **H3 (robustness) is mostly rejected.** Without B1 nothing separates an attack from its look-alike (0.49–0.51).
   With B1, UniXcoder on structured input is the only representation with a significant gain over graph + B1, and it
   is small (+0.013 at k = 1) and was not the pre-registered pick; hashing and the log encoder add nothing.
4. **Stability matters more than the mean.** Every neural encoder is bimodal across seeds (a seed either uses the
   context or stays at graph level); hashing is not. With B1, CSK-B1 has the lowest seed SD.
5. **`memory_relay_coordinator` is unchanged** (k = 1 AP ≤ 0.045 for every arm). Existing B2 evidence already shows why
   (B2 inherits B1's pending-instruction rule and the coordinator receives no instruction; `content_lineage.md`), and
   no encoder supplies the missing "self-initiated read of a copy" fact.

### 7.5 P2: cross-model disagreement as a review signal (Hassan's review metrics)

`experiments/context_encoders/review_disagreement.py`, `results/review_disagreement_{SH,CSK}.csv`. Cut-offs chosen on
validation for a 20 % review budget, frozen, then applied. Signals: Hassan's seed disagreement and threshold margin,
and the new cross-model disagreement |p(context) − p(graph only)| (k = 3).

| Context arm | Applied to | Seed disagreement: review rate / errors caught | Margin | Cross-model |
|---|---|---|---|---|
| SH | native test | 0.37 / 0.73 | 0.27 / 0.52 | 0.23 / 0.33 |
| SH | native held-out family | 0.38 / 0.63 | 0.13 / 0.16 | 0.35 / 0.54 |
| CSK | native test | 0.25 / 0.55 | 0.27 / 0.46 | 0.23 / 0.39 |
| CSK | native held-out family | 0.47 / 0.89 | 0.09 / 0.09 | 0.48 / 0.84 |
| SH | hn-final, unseen families | 0.44 / 1.00 | 0.44 / 1.00 | 0.33 / 0.98 |
| CSK | hn-final, unseen families | 0.36 / 1.00 | 0.36 / 1.00 | 0.37 / 1.00 |

Cross-model disagreement does flag errors, and its review rate rises on unfamiliar families (native held-out
0.35–0.48 against the 0.20 budget), but it is not better than Hassan's seed disagreement; on the sealed set every
signal catches almost all (rare) errors at a 21–44 % review rate. Recommendation: keep seed disagreement as the review
signal; cross-model disagreement adds no separate value.

## 8. Costs (clean measurements, nothing else on the GPU; `results/bench_encoders.json`, `bench_inference.json`)

| | MiniLM | UniXcoder | ModernLogBERT | mpnet | sc_hash |
|---|---:|---:|---:|---:|---:|
| Parameters | 22.7 M | 125.9 M | 149.0 M | 109.5 M | 0 |
| Dimension | 384 | 768 | 768 | 768 | 256 |
| Load time | 5.6 s | 3.8 s | 4.0 s | 3.7 s | — |
| Throughput fp32, batch 32 / 128 / 512 (texts/s) | 3,991 / 5,362 / 3,165 | 1,886 / 1,920 / 1,542 | 1,393 / 1,421 / 1,004 | 1,784 / 1,820 / 1,435 | 70,493 (CPU) |
| bf16 throughput, batch 128 (texts/s) | — | 6,567 | 3,857 | 6,092 | — |
| bf16 max cosine deviation from fp32 | — | 0.0005 | 0.0505 | 0.0002 | — |
| Single-input latency p50 / p95 (ms) | 3.55 / 3.81 | 4.28 / 4.71 | 8.87 / 9.34 | 4.88 / 5.20 | 0.016 / 0.018 |
| Peak GPU memory (MiB) | 770 | 1,101 | 1,176 | 1,036 | 0 |
| R-GCN parameters (with adapter) | 104,115 | 110,259 | 110,259 | 110,259 | 102,067 |
| Forecast latency, one graph p50 / p95 (ms) | 1.84 / 2.11 | 1.81 / 1.94 | 1.85 / 2.00 | — | 1.80 / 1.98 |

Graph only: 97,987 parameters, 1.81 / 1.99 ms. Batched scoring of the sealed set: about 0.39 s per model for 53,434
rows. Encoders measured on the 532 unique hn-train inputs. Mixed precision is not used: it would roughly triple
throughput, but encoding already takes seconds per cohort, and bf16 moves ModernLogBERT vectors by up to 0.05 cosine.

Pipeline costs measured during the study (GPU shared by two or three trainers): audit-graph extraction, once for both
input scopes, 93 s (native, 270 runs), 494 s (scripted, 660), 993 s (hn-train, 780), 823 s (unseen, 624), 795 s
(hn-final, 570); store encoding 2–10 s per method and cohort; training per seed 13–18 s (native), 85–100 s
(scripted), 110–220 s (hn-train); peak training GPU memory 1.1–1.6 GB (native), 2.1–2.9 GB (scripted), 2.5–3.5 GB
(hn-train) (`results/costs.csv`). Two resource failures and their fixes are in the journal (entries 4 and 5).

## 9. Decision

- **Default model unchanged:** graph-only `E6-L4-static`; **B1** stays the recommended context signal.
- **Code-aware encoder:** UniXcoder on Leen's structured key-value input (`enc_unix_kv`) is kept, opt-in, as the best
  *neural* context representation: better than MiniLM on the same input on the native held-out family, and the only
  representation that improved graph + B1 on the sealed set (+0.013 at k = 1, lower seed variance). The effect is
  small, the arm was not pre-selected and the sealed set was not pristine, so it must be confirmed on a fresh sealed
  cohort before adoption.
- **Log-aware encoder:** rejected (no gain over graph only on scripted, below MiniLM elsewhere).
- **General-purpose larger encoder (mpnet):** rejected at screening.
- **Without B1**, structured hashing remains the best and cheapest representation on familiar data, but it is the most
  wording-sensitive on unseen paraphrases.

## 10. Reproduce

See [`docs/week9/context-encoders/README.md`](../../week9/context-encoders/README.md).
