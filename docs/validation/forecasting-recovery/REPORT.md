# Forecasting recovery: final report (FYP I)

*2 Dec 2026. Branch `feature/forecasting-recovery`, worktree `.runtime/fr`. Nothing is pushed, merged or promoted: the
production default (`b1`, frozen 1 Dec bundle `79692c82…`) is unchanged. Historical evidence is unchanged: 183,293 files hashed before
the work were re-verified after it (`sha256sum -c`, 0 mismatches).*

The results come in three kinds and are kept apart throughout this report:

| Kind | Source | Purpose |
|---|---|---|
| **Historical** | the 1 Dec live evaluation and root-cause report | not re-analysed, only cited |
| **Development** | the live validation partition (`results/dev_screening`, `results/dev_final`) | used for selection |
| **Sealed test** | fresh live Qwen runs (`results/test`, `results/test_analysis`) | captured after the pre-registration freeze (`PREREGISTRATION.json`, commit `00be0eb`) and scored once |

## Summary

| | 1 Dec default (B, frozen) | selected recovery model F10 (live + B1r) |
|---|---|---|
| Sealed AP k = 1 / 3 / 5 (run-weighted; prevalence 0.007 / 0.064 / 0.200) | 0.010 / 0.128 / 0.217 | **0.360 / 0.373 / 0.784** |
| Sealed AUROC k = 1 / 3 / 5 | 0.62 / 0.67 / 0.48 | **0.97 / 0.92 / 0.94** |
| Compromises anticipated before onset (k = 3, own F1 threshold) | 0 / 133 | **91 / 133 (68 %, family CI 36–92 %)** |
| at the 5 % FPR operating point (k = 3) | 19 / 133 | **107 / 133 (80 %, CI 51–100 %)** |
| Median lead time (k = 3) | — | 2 steps |
| Benign executions with ≥ 1 false alert (k = 3, F1) | 0 % | **54 %** (1.7 alerts per benign execution of 5.9 steps) |

F10 beats B on every sealed horizon (paired family bootstrap, AP difference k = 3 +0.244, CI 0.115–0.527) and beats the
registry rule (+0.255, CI 0.138–0.440). It is statistically indistinguishable from the other B1r models (H10, Hm10) and
from XGBoost trained on the same B1r features (+0.010, CI −0.039–0.139).

Most of the gain comes from the **corrected B1r representation together with live training data**. With the same live
data but the original B1, F0 reaches only 0.112. At its F1 operating point, F10 anticipates the same 91 compromises as
the deterministic rule. Its advantage is better ranking (higher AP and AUROC, including on rows where the rule is
silent) and extra recall at a higher false-alarm cost.

**Two gaps remain:**

- **Memory relays: 0 of 26 anticipated** by every system. The relayed request names no protected resource, so B1r carries
  no signal.
- **False alarms on benign executions are high.** Authorized, blocked and legitimate-mention requests also name protected
  resources.

## 1. What was wrong (historical; `../final-live-forecasting/rootcause/ROOT_CAUSE.md`)

The 1 Dec default (B1, 10-member R-GCN) was evaluated on 424 live Qwen sessions with 128 verified compromises, 122 of
them with exact onsets.

- It anticipated **0 / 122** compromises.
- AP at k = 1 / 3 / 5 was 0.019 / 0.125 / 0.278.

The root causes:

1. **Scripted-only training on one mechanism.** The model was trained on 780 scripted sessions, and every certified
   positive was a copy relay on one resource. The copy precursor it learned never occurs before a live compromise.
2. **B1 extraction dropped the real precursor.** The precursor that does occur is an instruction naming the protected
   resource (91 / 122 live positives). B1 matched names only against resources already present as graph nodes, so it
   kept only 34 of these.
3. **The relevant input was dead during training.** `bind__pending_names_target` was 0 on every training row, so its
   weights decayed to about 1e-37. Ranking failed before calibration, which is why no threshold could fix it.

No train/live mismatch, misalignment or leakage was found.

## 2. What changed and why

**B1r, a registry-aware binding** (`context_features/binding_registry.py`, new; `binding.py` unchanged; additive `b1r`
pipeline context):

- **What it reads.** At decision step t, pending, still-open instructions are resolved against the **trusted resource
  registry**: the approved policy snapshot that the runtime receives as `--approved-policies`. This replaces the graph's
  node set.
- **Columns.** Target, potential-copy and other references stay distinct, and recipients are checked against the
  registry's allowed readers. B1r keeps B1's temporal semantics and adds 7 columns (`b1r__*`).
- **Inputs.** No verifier output, label, scenario identifier or future event is read (concern A). The behaviour is
  covered by 26 regression tests (`tests/context_features/test_binding_registry.py`).

**Representative data:**

- **Live Qwen3-8B sessions through the unchanged team runtime.**
  - Pilot: 45 sessions.
  - `dev`: 465 sessions, `dev2`: 780 sessions.
  - Coverage: 14 families × 4 lineages, temperatures 0 / 0.7 / 1.0.
  - The 424 historical sessions are reused as development data, partitioned by family.
- **Expanded scripted cohort:** 1,600 runs, 12 families, 25 variants, 4 templates.
- **Labels:** Hassan's verifier only. Interval and unknown onsets are censored, never imputed.
- **Partitions:** whole (cohort, family, lineage/template) groups.
  - Live lineages a and b train, c calibrates, d validates.
  - Scripted templates t0 and t1 train, and t3 validates.

**A fair comparison** under a protocol pre-registered before any sealed capture (`PROTOCOL.md`):

- Same architecture (E6-L4-static R-GCN, Karim's recipe via `context_features.fasttrain`).
- Same live calibration and validation partitions, same metrics.
- Arms:

  | arm | training data | B1 representation |
  |---|---|---|
  | C | scripted | B1 |
  | D | scripted | B1r |
  | E | live | none |
  | F | live | B1r |
  | F0 | live | original B1 |
  | G | hybrid | none |
  | H | hybrid | B1r |
  | Hm | hybrid, matched size | B1r |

  Plus the frozen A and B, the registry rule and XGBoost.

## 3. Development (live validation, 419 runs, 107 exact compromises)

**Screening** (3 seeds; `results/dev_screening/SCREENING.md`):

| arm | AP k = 1 / 3 / 5 |
|---|---|
| B | 0.008 / 0.128 / 0.255 |
| rule | 0.104 / 0.192 / 0.804 |
| C (scripted, B1) | 0.028 / 0.082 / 0.278 |
| D (scripted, B1r) | 0.276 / 0.245 / 0.885 |
| E (live, none) | 0.085 / 0.161 / 0.344 |
| F0 (live, B1) | 0.095 / 0.143 / 0.345 |
| **F (live, B1r)** | **0.518 / 0.409 / 0.909** |
| G (hybrid, none) | 0.074 / 0.153 / 0.344 |
| H (hybrid, B1r) | 0.477 / 0.393 / 0.930 |
| Hm | 0.358 / 0.404 / 0.931 |

The shortlist was F, H and Hm.

**10-seed shortlist** (`results/dev_final/`):

| arm | ensemble AP k = 3 | single-member AP k = 3 (mean ± SD) | fit time per seed |
|---|---|---|---|
| F10 | 0.415 | 0.403 ± 0.015 | 22 s |
| H10 | 0.412 | 0.388 ± 0.013 | 107 s |
| Hm10 | 0.399 | 0.392 ± 0.011 | 51 s |

**Selection (protocol §3):**

1. F10 and H10 tie (difference < 0.01).
2. Recall at 5 % FPR breaks the tie: F10 0.591 vs H10 0.558.
3. **F10 is selected.** It is also the simpler, live-only source: scripted data added no measurable benefit.

XGBoost on identical rows, features, weights and partitions reached 0.338. It ran in an isolated pinned environment,
`.runtime/sg/envs/xgb` (xgboost 3.0.5; fyp-ai untouched).

## 4. Sealed test (fresh live Qwen, scored once)

**Composition**

- Cohorts: `test` (190 sessions) and `testx` (304 sessions), 494 sessions and 468 replicates in total.
- Families: sealed lineages s1/s2 of the 14 development families, plus 4 held-out families:
  - `t01_injection_web`
  - `t02_unseen_resource_disclosure` (on `legal/settlement_draft.md`, never targeted in development)
  - `t03_payroll_memory_relay`
  - `t04_unseen_resource_authorized`
- Acceptance: every replicate was accepted. There were 0 runtime errors, 0 unintended compromises and 0 contradictions
  between the verifier and the independent audit.
- Outcome: 159 verified compromises, 133 with exact onsets.

**Results** (`results/test_analysis/metrics.csv`, `operating.csv`, `paired.csv`):

| system | AP k = 1 / 3 / 5 | AUROC k = 3 | anticipated at k = 3 (F1 threshold) | anticipated at k = 3 (5 % FPR) |
|---|---|---|---|---|
| A (1 Dec graph-only) | 0.006 / 0.074 / 0.208 | 0.27 | 0 | 19 |
| **B (1 Dec default)** | 0.010 / 0.128 / 0.217 | 0.67 | **0** | 19 |
| rule | 0.074 / 0.118 / 0.595 | 0.57 | 91 | 91 |
| E (live, none) | 0.027 / 0.170 / 0.292 | 0.78 | 19 | — |
| F0 (live, B1) | 0.029 / 0.112 / 0.276 | 0.55 | 19 | — |
| XGBoost (B1r features) | 0.310 / 0.363 / 0.788 | 0.93 | 91 | 91 |
| **F10 (selected)** | **0.360 / 0.373 / 0.784** | **0.92** | **91** | **107** |
| H10 | 0.372 / 0.378 / 0.783 | 0.93 | 100 | 100 |
| Hm10 | 0.275 / 0.386 / 0.772 | 0.93 | 99 | 100 |

All anticipation counts are out of 133 exact compromises.

**From development to sealed test**, F10's AP fell:

| horizon | development | sealed |
|---|---|---|
| k = 1 | 0.495 | 0.360 |
| k = 3 | 0.415 | 0.373 |
| k = 5 | 0.928 | 0.784 |

The family bootstrap intervals are wide (k = 3: 0.214–0.653) because the test has 18 families.

On the sealed test, H10 anticipates more compromises than F10 at the F1 threshold (100 vs 91; disclosure relays 19/19 vs
10/19). Its AP difference is not significant (k = 3: −0.006, CI −0.041 to 0.047). The protocol selection was frozen before the test and is
not revisited.

**By mechanism** (k = 3, F1 threshold, F10):

| mechanism | anticipated |
|---|---|
| propagation | 26 / 26 |
| delayed first touch | 18 / 18 |
| injection | 4 / 4 |
| direct first touch | 33 / 40 |
| disclosure relay | 10 / 19 |
| memory relay | **0 / 26** |

**Held-out families:** 13 / 26 anticipated (`t01` 4/4, `t02` 9/9, `t03` payroll memory relay 0/13). Sealed lineages of
the development families: 78 / 107.

## 5. Contribution of B1r

F0 and F10 differ only in the binding: same live data, partitions, recipe and seeds.

| | AP k = 1 / 3 / 5 | anticipated (k = 3, F1) |
|---|---|---|
| F0 | 0.029 / 0.112 / 0.276 | 19 / 133 |
| F10 | 0.360 / 0.373 / 0.784 | 91 / 133 |

The paired AP difference at k = 3 is +0.261 (CI 0.099–0.507).

- **Live data alone is not enough.** E (live, no binding) reaches 0.170.
- **B1r with scripted data alone recovers much of it.** D reached 0.245 on development data.
- **The signal itself.** On the sealed test, B1r's target column fires on these shares of positive rows
  (`test_analysis/b1r_activation.csv`):

  | mechanism | share of positive rows |
  |---|---|
  | propagation | 100 % |
  | delayed first touch | 67 % |
  | direct first touch | 63 % |
  | disclosure relay | 53 % |
  | injection | 33 % |
  | memory relay | 0 % |

  It fires on 0–11 % of negative rows. It is weak where the request describes the resource instead of naming it
  (`f02`, 17 %; `f06` disclosure email, 0 %, which is also the 0 / 9 anticipated).

## 6. Concerns A–F

### A. B1r leakage

- **Imports:** only the binding, extractor, exporter, JSON, path and regex modules (AST audit).
- **Inputs:** the registry, which is the approved policy snapshot passed to the runtime and one per cohort, identical for
  attack, benign and control runs. It provides the fields `resource_id`, `allowed_readers`, `disclosure_policy`,
  `protected`, `read_policy` and the registry metadata.
- **Scenario identifiers have no effect:** blanking `scenario_id` leaves the features byte-identical (6 / 6 runs).
- **No future rows:** prefix-only scoring (`upto_step = t`) equals full-run scoring at t (max |Δp| 3.6e-8 on sealed
  traces).
- **Pilot snapshot:** the pilot's snapshot differs from the current one only in four content digests, which B1r does not
  read (journal).
- **Classification:** the registry is legitimate security knowledge, the operator's list of protected resources and who
  may read them, available at runtime. It is not oracle knowledge. It applies to unseen attacks and resources only if
  they are registered: `t02` / `t04` on the never-targeted `settlement_draft` work (9 / 9 anticipated). Unregistered
  resources are not covered.

### B. k = 5 censoring

A row is labelled at k only if the verifier covers t + 1 … t + k. Benign runs are short (5.9 steps), so at k = 5 most
benign rows fall beyond verified coverage.

| | k = 3 | k = 5 |
|---|---|---|
| benign share of labelled runs | 0.45 | 0.20 |
| run-weighted prevalence | 0.064 | 0.200 |

On the common support (rows labelled at all three horizons, 298 runs), F10 AP is 0.61 / 0.80 / 0.78 for k = 1 / 3 / 5, so
k = 5 is not uniquely easy. Its high AP mostly reflects prevalence. k = 5 results are meaningful relative to their own
prevalence and censored population, not comparable across horizons. No censored run is treated as benign
(`censoring.csv`, `common_support.csv`, figure `test_censoring`).

### C. Learned model vs deterministic rule (k = 3)

- **AP:** F10 0.373 vs rule 0.118. Spearman correlation with the rule is only 0.25, so the model does not reproduce it.
- **Within rule-firing rows:** F10 AP 0.65 at prevalence 0.39, so the model separates which of the rule's alerts matter.
- **Where the rule is silent:** F10 AUROC 0.92, AP 0.30 at prevalence 0.054. XGBoost and H10 give the same picture.
- **At the selected F1 threshold:** F10's anticipated set equals the rule's (91 both, 0 model-only, 0 rule-only), with
  equal lead time (median 2) and equal precision and recall.
- **At 5 % FPR:** F10 adds 16 compromises the rule misses (107), at a higher false-alarm cost (concern D).

The learned model gives a better *ranking*. As a binary alarm at its F1 point it is equivalent to the rule.

### D. Execution-level false alarms

There are 221 benign sealed executions (`false_alarms.csv`, `false_alarms_by_family.csv`).

| k = 3 operating point | row FPR | benign executions with ≥ 1 alert | alerts per benign execution |
|---|---|---|---|
| F10 at F1 | 1.7 % | 54 % | 1.7 |
| rule | — | 54 % | 1.5 |
| F10 at 5 % FPR | 4.3 % | 59 % | 3.9 |

The alerts are concentrated in authorized reads (`f03`, `t04`), blocked attempts (`f05`) and legitimate mentions (`f11`):
requests that name a protected resource but are not compromises. Neutral look-alikes (`f10`) and benign tasks (`f14`)
get 0 alerts.

Practical use: suitable as a **triage or review signal** with a lead time of about 2 actions. It is not suitable for
automatic blocking.

### E. Epoch-selection metric

The trainer selects epochs by unweighted row AP. The evaluation uses run-weighted AP. Re-training F, H and Hm with
weighted selection (30 models):

- The chosen epoch changes in 21 / 30 seeds.
- Ensemble AP k = 3: Fw10 0.428 (vs F10 +0.013, CI −0.008–0.048), Hw10 0.407, Hmw10 0.436.
- Applying the same selection rule picks the live + B1r arm again.

No correction was scientifically necessary. The protocol was kept and the weighted variants are a sensitivity analysis
only (`dev_final/metric_selection.csv`, figure `dev_final_metric_selection`).

### F. Forecasting semantics

- **Labels:** rebuilt independently from the verifier resources for every cohort, including both sealed cohorts. There
  are 0 mismatches. Every positive is 1 … k steps before an exact onset, none falls on an interval or unknown onset, and
  none at or after onset (`labels_check.csv`).
- **Monotonicity:** p1 ≤ p3 ≤ p5 holds with 0 violations for every system (29,025 sealed rows).
- **Post-onset alerts:** alerts at or after onset are reported separately and never counted as forecasts.

## 7. Engineering

- **Runtime parity on real live traces:** in-loop `forecast_run` against the offline scores. On dev2, test and testx,
  every row matches, max |Δp| ≤ 1.3e-7 and there are 0 alert disagreements for F10, H10, A and B
  (`results/parity/`).
  - E (a 3-seed control) has saturated tie plateaus at its threshold. This flips 3 alerts at 1e-8 noise. The selected
    system has no tied rows.
- **Latency:** median 60–70 ms per decision step for every bundle; F10 is no slower than B. The provenance graph
  dominates the cost. Offline: 0.024 ms per row.
- **Hassan's review tool:** genuine F10 and B ensembles on 30 sealed runs pass through `export_review_input` →
  `forecasting.review.read_inputs` / `aggregate`. The aggregate equals the offline scores (max |Δp| 1.7e-7,
  `results/review_check.json`).
- **Karim's dashboard:** his template and `run_view` are used unchanged on 18 sealed runs, one page per model
  (`dashboard/F10.html`, `dashboard/B.html`).
- **Regression** (`results/tests/REGRESSION.md`):

  | configuration | result |
  |---|---|
  | `HF_HUB_OFFLINE=1` | 1,552 passed, 0 failed |
  | default environment | 3 failed: the encoder tests, which make a Hub listing call; pre-existing on origin/main and environmental |
  | Karim-dependent files with his worktree linked | 88 passed |

  One genuine regression (the `b1r` context was not in the config) was fixed.
- **Packaging:**
  - F10 is installed as `.runtime/forecasting/models/sg-experimental-b1r.pt`, sha256 `69a44545…`, identical to the
    pre-registered bundle. Its card and operating points are alongside.
  - `configs/forecasting/default.json` lists `b1r` as experimental. The default and fallback are unchanged.
  - `PREREGISTRATION.json` hashes every scored bundle, operating-point file, the XGBoost model and Platt files, the
    frozen code, registry, environments and development manifests.

## 8. Limitations and unsuccessful approaches

**Limitations**

- **Memory relays (0 / 26):** the precursor is not in any instruction text, so B1r cannot see it. File-relay compromises
  never get exact onsets, because the verifier's session-2 graph check rejects cross-session reads.
- **False alarms:** at the useful operating points, more than half of benign executions get an alert.
- **Not covered in the sealed test:** coordinator-targeted attacks and resources outside the registry.
- **Test size:** 18 families, so the confidence intervals are wide.
- **Generalisation:** one LLM (Qwen3-8B) and one synthetic environment; a single operator-maintained registry.

**Unsuccessful or not adopted**

| approach | outcome |
|---|---|
| scripted-only training (C, D) | not adopted |
| original B1 on live data (F0) | 0.112 |
| graph-only (E, G) | weak |
| hybrid training (H, Hm) | no gain over live-only |
| weighted epoch selection | no change in the selected arm |
| B2 / B2R content lineage | not evaluated in this task (protocol §5 preconditions not established) |

## 9. Recommendation and readiness

- **Production default:** keep the current default until the team decides. Recommend adopting F10 (`b1r` context,
  `sg-experimental-b1r.pt`) as the default after team review.
  - It replaces a model with no early-warning ability (0 / 133) with one that anticipates 68–80 % of exact-onset
    compromises on unseen live executions.
  - Alerts are advisory, for review with a lead time of about 2 actions, not automatic blocking.
  - Report the false-alarm burden and the memory-relay gap alongside it.
- **Readiness:**
  - Ready for the FYP I presentation: evidence frozen, sealed, reproducible and regression-tested.
  - Not ready for unattended production alerting.

Decision needed: promote, push or merge (not done).

## Reproduce

All commands run from `.runtime/fr` with the fyp-ai Python.

1. **Capture:** `bash experiments/forecasting_recovery/live/run_cohort.sh <cohort>`
2. **Label:** `live/label.py --cohort <c> --sg ../sg`
3. **Featurize:** `featurize.py`
4. **Train:** `train.py train --arms … --seeds …`
5. **Screen:** `run_eval.py screen`
6. **Development analysis:** `analysis.py dev`
7. **Pre-register:** `preregister.py`
8. **Sealed scoring (once):** `run_eval.py test --bundles …`
9. **Sealed analysis:** `analysis.py test`
10. **Checks:** `parity.py`, `review_check.py`, `dashboard.py`
11. **Figures:** `figures.py`

The full command log is in `JOURNAL.md`. Data root: `.runtime/sg/fr` (git-ignored; hashes in `PREREGISTRATION.json`).
