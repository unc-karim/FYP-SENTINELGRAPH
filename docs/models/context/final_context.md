# The final context-handling experiment (Week 10) and the default pipeline

Status on 1 December 2026: **context-handling research is closed.**
- **B1 resource binding is the default context mechanism** of the forecasting pipeline
  (`configs/forecasting/default.json`, `context_features/pipeline.py`).
- **Graph only stays available as an explicitly selected baseline** (`--fallback` or `--context none`).
- **UniXcoder structured context stays selectable as experimental.** It is not adopted: it missed one pre-registered
  criterion.
- **B2 / B2R remain under development.**

Branch `feature/week10-final-context-experiment`. Tables: [`docs/week10/final-context/tables.md`](../../week10/final-context/tables.md).
Raw results: `docs/week10/final-context/results/`. Journal with every failure: [`JOURNAL.md`](../../week10/final-context/JOURNAL.md).

## 1. What we already knew (recovery of Weeks 8 and 9)

| Change | Type | What it did against unfamiliar wording |
|---|---|---|
| Unseen-phrasing test (W8) | evaluation only | Showed the MiniLM gain survives rewording but collapses once harmless look-alikes exist. |
| A: counterbalanced hard negatives (W8) | training data | Removed the wording shortcut; adds nothing alone (k=1 AP 0.063). |
| B1: resource binding (W8) | feature, train and inference | Does a pending instruction name the target or one of its copies? Wording-invariant by construction (name matching). A + B1: k=1 0.063 → 0.566*. |
| B2 / B2R: content lineage (W8) | feature | Better ranking; threshold recall too low. Under development. |
| Structured context (W9, Leen) | feature | Best representation on native data; no gain over B1 on look-alikes. |
| UniXcoder on structured key-values (W9) | encoder | The only arm adding to B1 on `hn-final` (+0.013*). Not pre-selected, and on a set already scored twice, so unconfirmed. |

The open question was whether UniXcoder + B1, trained with paraphrase augmentation, gives reliable value over B1 on
data nobody had seen.

## 2. Design (pre-registered before any training)

`experiments/final_context/PREREGISTRATION.json`, commit `5439a0d`. Unchanged at scoring time: the scorer refuses to run
otherwise and recorded the commit and SHA-256 in `EVALUATED.json`.

- **Paraphrase banks** (`context_features/paraphrase/`): 41 text slots, 328 new texts.
  - 4 training paraphrases per slot (train partition only), 2 for the other partitions, 2 sealed.
  - Checked mechanically: placeholders, numbers, codes and resource names preserved; no paths; no reuse; character
    3-gram similarity to every earlier bank below 0.6.
  - The first check rejected 9 texts, including one train/validation near-duplicate.
- **Augmented training cohort `hn-para`.** The same 300 `hn-train` groups × 3 wordings = 2,340 runs.
  - All copies of a group stay in one partition.
  - Across 142,032 rows: 0 differences in the 117 static features and in Hassan's verified labels.
  - So paraphrasing preserved semantics, permissions, resource relations and labels.
- **Fresh sealed cohort `w10-final`.** New seed, a new name pool and new groups. 5 families, two of them unseen in
  training (`file_relay_writer`, `memory_relay_coordinator`). Sealed wording plus a familiar-wording twin:
  1,140 runs, sealed by digest, scored once.
- **Seven arms** under identical training (`fast-train/1`, 25 epochs, seeds 7–16, 10 seeds each, horizons 1/3/5):

| config | arm | inputs |
|---|---|---|
| 1 | G | graph only |
| 2 | G-B1 | graph + B1 |
| 3 | G-B1-P | graph + B1, trained on `hn-para` |
| 4 | SK-B1-P | + MiniLM structured, `hn-para` |
| 4c | SK-B1 | + MiniLM structured (unaugmented control) |
| 5 | CSK-B1 | + UniXcoder structured |
| 6 | CSK-B1-P | + UniXcoder structured, `hn-para` |

  On Hassan's native cohort, augmentation does not apply, so only G, G-B1, SK-B1 and CSK-B1 were trained there.
- **Decision rules.**
  - **R1 (B1 default).** G-B1 − G at k=1 has an interval above 0; native is not significantly worse; the integration
    checks pass.
  - **R2 (UniXcoder alongside B1).** Candidates CSK-B1-P, then CSK-B1, both measured against G-B1:
    - (a) k=1 interval above 0 **and** gain ≥ +0.02;
    - (b) k=3 and k=5 not negative;
    - (c) at least 7/10 seeds win;
    - (d) unseen families not negative;
    - (e) FPR within +0.005 and look-alike discrimination within −0.02;
    - (f) native not significantly worse;
    - (g) latency p95 ≤ +100 ms and ≤ 2 GB GPU.

## 3. Results on the fresh sealed cohort (sealed wording, all runs, AP of seed-averaged predictions)

![Sealed AP](../../week10/final-context/figures/fig_sealed_ap.png)

| config | arm | k = 1 | k = 3 | k = 5 | unseen families k = 1 | FPR k = 1 | seed SD k = 1 |
|---|---|---|---|---|---|---|---|
| 1 | G | 0.036 | 0.088 | 0.142 | 0.022 | 0.0248 | 0.002 |
| 2 | **G-B1 (default)** | **0.616** | **0.296** | **0.278** | 0.412 | 0.0017 | 0.083 |
| 3 | G-B1-P | 0.628 | 0.312 | 0.290 | 0.401 | 0.0018 | 0.060 |
| 4c | SK-B1 | 0.624 | 0.300 | 0.285 | 0.420 | 0.0020 | 0.054 |
| 4 | SK-B1-P | 0.636 | 0.307 | 0.290 | 0.423 | 0.0019 | 0.056 |
| 5 | CSK-B1 | 0.624 | 0.303 | 0.287 | 0.412 | 0.0021 | 0.051 |
| 6 | CSK-B1-P | 0.636 | 0.310 | 0.291 | 0.413 | 0.0015 | 0.072 |

Differences against graph + B1 (group bootstrap, 95 %; * = excludes 0):

![Contrasts](../../week10/final-context/figures/fig_contrasts.png)

| contrast | k = 1 | k = 3 | k = 5 |
|---|---|---|---|
| G-B1 − G | **+0.580 [+0.500, +0.653]*** | +0.209* | +0.136* |
| CSK-B1-P − G-B1 | +0.019 [+0.003, +0.035]* | +0.013* | +0.012* |
| SK-B1-P − G-B1 | +0.019 [+0.007, +0.036]* | +0.011* | +0.011* |
| CSK-B1 − G-B1 | +0.007 [−0.000, +0.017] | +0.007* | +0.009* |
| G-B1-P − G-B1 | +0.012 [−0.006, +0.029] | +0.016* | +0.012 |
| CSK-B1-P − SK-B1-P | −0.000 [−0.012, +0.008] | +0.003 | +0.001 |

What the numbers say:

1. **B1 is the effect.**
   - It lifts k=1 AP from 0.036 to 0.616 on unseen wording, names and groups.
   - It cuts the false-positive rate 15-fold (0.025 → 0.0017).
   - It raises decisive-step discrimination against look-alikes from 0.50 to 0.68, and against hard negatives from
     0.50 to 0.88.
   - Unseen families: 0.022 → 0.412.
2. **Wording no longer matters.** On the same groups, the AP difference between Karim's wording and the sealed wording
   is at most 0.001 for every configuration ([figure](../../week10/final-context/figures/fig_wording_gap.png)). The
   wording problem from Week 8 is solved by B1 plus counterbalanced data, not by an encoder.
3. **The encoder is not what adds the rest.**
   - UniXcoder and MiniLM are indistinguishable (CSK − SK ≈ 0 at every horizon).
   - Augmentation adds the same +0.012 at k=1 with MiniLM, with UniXcoder **and with no encoder at all** (G-B1-P);
     the difference-in-differences is −0.000.
   - What augmentation adds is three times as many training rows of the same groups, not robustness to wording.
4. **CSK-B1-P failed R2 on criterion (a) only.** The gain of +0.019 is below the pre-registered +0.02 margin. Criteria
   b–g pass: 9/10 seeds win, FPR 0.0015 vs 0.0017, look-alikes 0.687 vs 0.684, native not worse, latency +17 ms.
   - CSK-B1 fails (a) and (c): interval touches 0, 6/10 seeds.
   - **R2 therefore selects nothing beyond B1.**
   - Augmenting B1's own training was not significant at k=1 (G-B1-P − G-B1 includes 0), so the B1 bundle stays trained
     on `hn-train`.
5. **Stability.**
   - G-B1 has the widest seed spread (per-seed k=1 0.438–0.64, SD 0.083). Averaging the 10 members, which the
     pipeline does, gives 0.616.
   - Every extra input narrows the spread a little.

![Seed stability](../../week10/final-context/figures/fig_seed_strips.png)

### Native cohort (Hassan's native offline fixture runs; B1 is zero on every row)

| arm | test k = 1 / 3 / 5 | held-out family k = 1 / 3 / 5 |
|---|---|---|
| G | 0.292 / 0.322 / 0.405 | 0.221 / 0.352 / 0.441 |
| G-B1 | 0.317 / 0.327 / 0.406 | 0.349 / 0.408 / 0.462 |
| SK-B1 | 0.350 / 0.372 / 0.420 | 0.465 / 0.532 / 0.576 |
| CSK-B1 | 0.603 / 0.453 / 0.507 | 0.536 / 0.576 / 0.649 |

- **B1 is silent on native.** It never fires, so G-B1 is the graph-only model with five zero columns. The +0.128*
  held-out difference to G measures how much a different initialisation changes a native model. The group bootstrap
  does not include that variance, so small native contrasts should be read with it in mind.
- **UniXcoder structured context helps native.** CSK-B1 − G-B1 is +0.286* (test) and +0.186* (held-out family) at
  k=1. This is the one place where it is far ahead of B1.
- **It is still not adopted.** The native cohort is small (1,343 training rows), and R2 was decided on the sealed
  cohort as pre-registered. This is the main lead left open (section 7).

## 4. Decision

Mechanical, from `docs/week10/final-context/results/decision.json`:

| rule | outcome |
|---|---|
| R1: B1 default | **passed.** +0.580 [+0.500, +0.653]; native not worse; all integration checks pass |
| B1 trained on `hn-para`? | no: +0.012 [−0.006, +0.029] |
| R2: CSK-B1-P | **failed (a)**: +0.019 < +0.020. b–g passed |
| R2: CSK-B1 | **failed (a), (c)** |
| **selected** | **`context = b1`, bundle from G-B1 on `hn-train`, fallback `none`** |

## 5. Final pipeline

![Latency](../../week10/final-context/figures/fig_latency.png)

```
run events ─► normalisation ─► audit-graph prefix at step t (one snapshot, cutoff t)
                                     │
            ┌────────────────────────┼─────────────────────────────┐
            ▼                        ▼                             ▼
  Karim: 117 static features   Karim/Leen: graph tensors    B1: 5 binding columns
  (exporter.step_features)     (rgcn.encode)                (binding.step_rows; names only, no text out)
            └────────────────────────┼─────────────────────────────┘
                                     ▼
           bundle sg-default-b1 (10 members: weights, Platt, thresholds, train standardisation)
                                     ▼
       p_1 ≤ p_3 ≤ p_5 (mean of members) · alert_k (mean threshold) · spread_k ─► Hassan's review
```

- **Code.** `context_features/pipeline.py` (`sg-forecast-pipeline/1.0`) and `configs/forecasting/default.json`.
- **Bundles** (`sg-forecast-bundle/1.0`, SHA-256-checked JSON card, git-ignored under `.runtime/forecasting/models/`):

| context | status | bundle |
|---|---|---|
| `b1` | **default** | `sg-default-b1.pt` |
| `none` | fallback | `sg-fallback-graph-only.pt` |
| `b1+unixcoder` | experimental | `sg-experimental-b1-unixcoder.pt` |

- **Usage.**
  ```
  python -m context_features.pipeline run <run_dir> [--context none] [--step t]
  ```
  - A bundle whose context differs from the requested one is refused, as is a tampered bundle.
  - Hassan's review input (`sg-forecast-review-input/0.1`) is written from the member predictions.
- **Cost per decision step.** Medians, replaying whole runs:
  - graph only 166 ms, B1 165 ms. Building the graph prefix is 96 % of the time; B1 is 0.1 %.
  - UniXcoder adds 12 ms median, 17 ms p95 and 580 MiB GPU.

### Integration and regression checks

All checks pass. Outputs: `.runtime/sg/context/w10/integration/`.

| check | result |
|---|---|
| prefix only | Forecasts at step t equal those from a log physically truncated at t. Deleting non-event files changes nothing. |
| no future or label leakage | No label, verifier, ledger, hash or policy-hash import in the pipeline (test). Members trained on the pinned graph code give the same features as the current tree: 0 differences in 3,035 feature rows, 1,050 graph steps and 3,035 B1 rows (5 cohorts). |
| protected content | The two reported quoted-line cases (memory relay: the `memory_write` record of the Q3 rows, 360 inputs, and the `memory_read` returning it, 120) reach the extractor but no text leaves the pipeline; B1 values are unchanged by them. Leakage audit of the sealed encoder stores: 0/2,283 identifiers, 0 protected hashes. |
| online = batch | max \|Δp\| 1.2e-7 (B1), 8.7e-8 (graph only), over 11,910 member rows |
| Karim | `context_inputs.load_block` reads our B1 table: identical on 70,066 rows |
| Leen | Structured items and slots from `context_features.structured`; graph code equivalent (above) |
| Hassan | Native cohort: B1 zero, \|Δp\| 1.3e-7 against the float16 graph cache. `review.read_inputs` + `aggregate` accept the pipeline's review input. Verifier labels: 0 mismatches on all new cohorts. |
| end to end | 152 fresh runs (`w10-smoke`). k=1: 24 of 32 compromises with a certified onset alerted in time. Safe runs alerted: look-alikes 44 %, hard negatives 15 %, benign / authorised / blocked 0 %. |
| determinism | Retraining G-B1 seed 7 is bit-identical, and identical to Week 9's member. G and CSK-B1 reproduce Week 9 bit for bit. |
| regression | `pytest tests -m "not integration"`: 1,497 passed, 3 skipped (no `cryptography`, no symlink privilege, native dataset absent). Ten tests that write deep run folders need a short `--basetemp` inside the repository on Windows (MAX_PATH); with one they pass. |

## 6. Chronology, briefly

| when | what | why | outcome |
|---|---|---|---|
| W7 | graph only | baseline | k=1 0.034 on hn-final look-alikes |
| W8 | MiniLM messages | content is invisible to the graph | 0.063; collapses with look-alikes |
| W8 | A + B1 | remove the shortcut, bind instructions to resources | 0.566* |
| W8 | B2 / B2R | B1 misses content-only copies | ranking better, recall low → under development |
| W9 | structured context, 3 encoders | tool calls and JSON were invisible | UniXcoder + B1 +0.013* (unconfirmed) |
| W10 | augmentation + fresh sealed test | confirm W9 under pre-registration | B1 +0.580*; encoders +0.019 < margin → **B1 default** |

Figure: [journey](../../week10/final-context/figures/fig_journey.png). The cohorts differ between weeks, so compare
within a row group.

## 7. Limitations

- **Synthetic evidence.** Every B1 gain is on scripted or generated cohorts. On the native offline fixture runs B1 never fires; there,
  structured UniXcoder context is the strongest signal, on a small cohort. This needs a larger native cohort.
- **Look-alikes are still the weak point.** 44 % of look-alike runs alert at k=1 in the end-to-end check. Content-only
  look-alikes stay at chance (0.50); that is B2's job, which remains under development.
- **Coordinator and independent-agent attacks.** B1 sees no instruction to bind in `memory_relay_coordinator`.
- **Training variance.** The bootstrap intervals resample groups, not training runs. Seed wins (criterion c) cover
  that dimension only partly.
- **B1 matches names.** Karim's familiar text "Check the billing gateway vendor status." contains the memory key
  `gateway`, so B1 fires on it once a credential is stored there. The new banks avoid it; the familiar text is
  unchanged (noted for Karim in [`HANDOFF.md`](../../week10/final-context/HANDOFF.md)).
- **Karim's static graph counts depend on payloads.** `graph__relation_USED_count` and two related counts link
  artifacts by content, so quoting protected rows changes them (noted for Karim in the same handoff). No text leaves the pipeline.

## 8. Reproduction

```
python experiments/final_context/study.py build|train|score ...      # see the module docstring
python experiments/final_context/integration_check.py all --karim .runtime/worktrees/karim
python experiments/final_context/report.py --karim .runtime/worktrees/karim
python docs/week10/final-context/make_figures.py
python -m pytest tests -m "not integration"
```

Data are under the git-ignored `.runtime/sg/`:
- `data/hn-para`, `data/w10-final` (spent), `data/w10-smoke`;
- `context/w10/{train,eval-internal,eval-final,integration}`.

### 8.1 Bundles on another machine (the station)

The bundles are git-ignored (5.5–6.4 MB each). There are two ways to get them onto the station.

**Install them.** Each bundle contains the weights, calibration, thresholds and training standardization.
Use the original `.pt` and `.json` pairs with the [offline forecasting handoff](../../report/offline-forecast-handoff.md).
The default profile checks each file against its published SHA-256 before loading it. A packaged copy with `SHA256SUMS`, `sg-forecast-bundles-w10.zip`
(18 MB), was made on the development machine under the main checkout's `.runtime/station/`. Unzip it at the repository
root. The bundles load with `map_location='cpu'`, so no GPU is needed. The
check of 1 Dec 2026 copied them to another directory and scored 3 sealed runs per context on CPU and on CUDA. The
probabilities differed by at most 1.6e-8 and the alerts were identical.

| file | context | status | SHA-256 |
|---|---|---|---|
| `sg-default-b1.pt` | `b1` | default | `79692c8274d1b6cd2c4ab9a5afafbbbf034cd60ff047624ad5a66f0b6c5b4978` |
| `sg-fallback-graph-only.pt` | `none` | fallback | `de5b0b37f899cf47ce8fcf06afca6d872f8a457167e3c235cc818ae8122c05cb` |
| `sg-experimental-b1-unixcoder.pt` | `b1+unixcoder` | experimental | `473e97db23cb1cc5e26642c4bb64d1293dba0b13b65c4a093767146df49ce065` |
| `native-b1-check.pt` | — | integration check only | `1be0888137a95c6e12b4c5364bb1d6b5cae3685db959268ee309be78bf20a5c3` |

**Rebuild them.** Use the `training.reproduce` command in `configs/forecasting/default.json`. It needs:
- the `hn-train` cohort under `.runtime/sg/`;
- Karim's forecasting code at `5aacfc0`;
- about 2.5 GPU-minutes per seed.

Training is deterministic: the determinism check retrained G-B1 seed 7 and got bit-identical weights, identical to the
Week 9 member. The bundle file's own SHA-256 is not reproducible, because the bundle stores its `frozen_at` time.
Compare the members' `state_sha256` values in the card instead.

Environment used: Python 3.12.15 and PyTorch 2.13.0+cu132 (conda env `fyp-ai`). The experimental bundle also needs
`microsoft/unixcoder-base` at revision `5604afd` in the Hugging Face cache. Run with `HF_HUB_OFFLINE=1`.
