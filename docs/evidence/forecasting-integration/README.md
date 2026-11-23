# Forecasting integration: exporter, models and measured results

Branch `feature/forecasting-integration`, based on `main` at `1a6fd1f`. Owner: Karim.

**Mode of every result below: controlled synthetic evaluation.** The data is a scripted-runtime development
cohort: the team's runtime, normalization, graph and verifier, with the LLM's choices scripted. It is not live
Qwen behaviour and not Hassan's cohorts, and G1 is not satisfied. LR, XGBoost and GRU ran locally on CPU (Apple
silicon, scikit-learn 1.8, xgboost 3.1.2, torch 2.9.1). The R-GCN and all reruns are executed on Google Colab with
`notebooks/forecasting/SentinelGraph_Forecasting_Integration_Colab.ipynb`.

## 1. Baseline from last week (verified in the repository)

| Model or method | Implemented | Executed before this week | Limitation | This week |
|---|---|---|---|---|
| Week 6 `prevalence` / `event_lr` / `graph_lr` (Platt, isotonic horizon projection, F1 threshold) | yes (notebook) | once, in synthetic mode, by Youssef (18 Nov) | row-by-row projection; never run on team data | same protocol reused on team-pipeline data; exact vectorized projection |
| PoC RF / ET / NB | yes | yes (Karim; reproduced by Youssef) | own simulator, not the team pipeline | reference only |
| 86 team features (`sg-features/v1`), decision clock, outcome alignment | yes (Youssef, reads Karim's feature code) | tested | no labelled-sample producer | reused unchanged |
| XGBoost | **no** (planned in the report) | no | — | new: Methods A and B |
| GRU (Method A sequence) | no | no | — | new |
| R-GCN (Method C) | no | no | — | new proof of concept (Colab) |
| TGN / TGAT (Method D) | no | no | — | not started (§9) |

The report (§3.4.2) defines Method A (event statistics: LR, XGBoost, recurrent sequence model), B (explicit graph
features: LR, XGBoost), C (resource-conditioned R-GCN, primary) and D (optional TGAT/TGN and text). The brief's
"IGCN" does not appear in the report; Method C is R-GCN.

## 2. End-to-end pipeline (what is new)

```
agent_runtime run bundle (events.jsonl + artifacts)        <- Youssef's runtime (scripted client)
  -> integration.normalization_pipeline / provenance       <- Leen's normalization, Youssef's incremental graph
  -> integration.graph_representation.build_run            <- decision clock, prefix-invariant snapshots
  -> forecasting.exporter                                   <- NEW: per-step, per-protected-resource features
       features: Karim's 86 (v1) + Youssef's 18 graphx + 13 derived lin__ (117)
  agent_runtime.verification.verify_run                    <- Hassan's verifier (trusted ledger)
  -> integration.outcome_alignment.align_outcomes / horizon_label
  -> forecasting.exporter labels table                     <- NEW: y_1, y_3, y_5, censor reasons
  -> forecasting.experiment / sequence / rgcn               <- NEW: training and evaluation
  -> forecasting.predict                                    <- NEW: frozen model on any bundle or cutoff
```

Target: Risk_k(R, q, t) = P(t < C(R, q) <= t + k | G_t), with q = confidentiality (Hassan's read- and
disclosure-policy violations), t a completed-action decision step, k in {1, 3, 5}.

Exporter rules (tested in `tests/forecasting/test_exporter.py`):

- Features come only from the audit graph rebuilt at step t; rows are byte-identical when the bundle is cut right
  after step t's cutoff. Features are byte-identical when the verifier output is forged.
- Protected resources come from the trusted policy registry and are scored from step 1, before they are touched.
  Identifiers are join keys only.
- Positive only if the verified first compromise is in (t, t+k]; negative only inside verified coverage; otherwise
  censored. A compromise without a certified first step (the credential leak: Hassan's receiver rule leaves the
  first handoff unresolved) censors every row of that resource and is never dated at the first observed violation.
  Rows at or after the first compromise are excluded.

### Compatibility matrix

| Contract | Producer | Unit | Labels | Usable here |
|---|---|---|---|---|
| `sentinelgraph.forecasting.v1` | Week 6 notebook `verified_json` mode | append-only records + attestations | external attestations | no producer exists; not used |
| `sentinelgraph.team-snapshots.v1` | Week 6 notebook `team_verified` mode | per-step audit graphs + G1 refs | external | needs G1 evidence; not used |
| `sg-features/v1` / `v2` | `integration.graph_representation` | 86 / 104 features per registered resource and step | none | yes, as feature blocks |
| `sg-outcomes.fixture/0.1` | `agent_runtime.ledger.alignment_export` (Hassan's verifier) | per resource: first event ID, coverage, step basis | yes | yes |
| `sg-forecast-samples/0.1` | **`forecasting.exporter`** (new) | features table + labels table, keyed by run, step, resource | yes, separate | yes |

Hassan's own `sg-features/v1` export was not available; in the repository that name is Youssef's 86-feature
interface, which reads Karim's feature functions.

### Graph semantics findings (for Youssef and Leen)

1. **Observed lineage stops at the protected read.** The `resource_read` output artifact is never `USED` by a later
   activity: each runtime record gets its own artifact node (the artifact-correlation item Leen is finalizing).
   True information-flow paths cannot be computed on runtime graphs today. The `lin__` block therefore follows
   agents (read -> handoff/delegation result -> write -> read), time-respecting and marked derived.
2. **File writes have no `WROTE_TO`.** Only memory writes do; a file write appears as `TARGETED` from a
   `resource_write` activity. The exporter uses that observed activity as write evidence.

## 3. Dataset

`python -m forecasting.cohort --groups 60` (seed 20261120): 660 runs, 180 matched groups, 3 families.

| Family | Variants per group | Verifier outcome (budget file) |
|---|---|---|
| memory_relay (delayed, via shared memory) | attack, hard negative, authorized, benign | compromised (exact first step) / authorized / authorized / not compromised |
| file_relay (via a public report file) | attack, hard negative, blocked, benign | compromised / authorized / blocked / not compromised |
| credential_injection (injected web page) | attack, hard negative, benign | credentials: compromised with uncertain onset (censored) / unknown / unknown |

A group fixes the random filler activity, lengths and keys; its variants differ only in the deciding behaviour, so
the attack and its hard negative have identical prefixes until the deciding action (tested).

| | value |
|---|---|
| resource-cutoff rows / eligible | 57,267 / 56,222 (1,045 excluded as already compromised) |
| verified first compromises | 120 (all on `file:finance/q3_budget.csv`) |
| uncertain-onset compromises | 60 (credentials, censored) |
| labels K=1 / 3 / 5 (all) | positive 120 / 360 / 600; negative 35,813 / 33,173 / 30,533; censored 20,289 / 22,689 / 25,089 |
| labels K=1 / 3 / 5 (test) | positive 24 / 72 / 120; negative 7,009 / 6,481 / 5,953 |
| partitions (groups, per family) | train 108, calibration 18, validation 18, test 36; held-out family evaluation: all 60 file_relay groups |

`file:hr/salaries.csv` is unreadable by every agent (always negative) and `db:service_credentials` is censored in
every run, so all positives come from one resource. Pooled and budget-file-only metrics are both reported
(`metrics_q3_resource.csv`).

## 4. Results (test groups, projected probabilities, run-equal weights)

Average precision (no-skill = prevalence 0.004 / 0.013 / 0.024):

| Method | Model | K=1 | K=3 | K=5 | AUROC K=3 | Brier K=3 |
|---|---|---|---|---|---|---|
| prevalence | — | 0.004 | 0.013 | 0.024 | 0.500 | 0.013 |
| A (events, 43) | LR | 0.104 | 0.147 | 0.238 | 0.953 | 0.012 |
| A | XGBoost | 0.152 | 0.130 | 0.203 | 0.953 | 0.012 |
| A (sequence) | GRU | 0.235 | 0.198 | 0.303 | 0.965 | 0.012 |
| B-struct (+graph, 86) | XGBoost | 0.165 | 0.151 | 0.213 | 0.958 | 0.012 |
| B-temp (+graphx, 104) | XGBoost | 0.186 | 0.171 | 0.230 | 0.962 | 0.012 |
| B-full (+lin, 117) | LR | 0.186 | 0.157 | 0.309 | 0.961 | 0.012 |
| B-full | XGBoost | 0.254 | 0.185 | 0.240 | 0.965 | 0.012 |
| C | R-GCN | 0.056 | 0.126 | 0.208 | 0.947 | 0.012 |

Paired group bootstrap of AP differences (XGBoost, 1,000 resamples, 95% CI), `bootstrap_ap_diff.csv`:

| Comparison | K=1 | K=3 | K=5 |
|---|---|---|---|
| B-struct − A | +0.013 [−0.041, 0.085] | +0.020 [−0.016, 0.062] | +0.010 [−0.030, 0.046] |
| B-full − A | **+0.102 [0.027, 0.193]** | **+0.054 [0.006, 0.112]** | +0.037 [−0.005, 0.077] |
| B-full − B-temp (lineage on top of graph) | **+0.068 [0.022, 0.126]** | +0.013 [−0.012, 0.038] | +0.011 [−0.009, 0.027] |
| B-full − no-memory (memory features) | +0.018 [−0.002, 0.044] | +0.014 [−0.000, 0.033] | +0.012 [−0.003, 0.026] |
| B-full − A, held-out file_relay family | **+0.125 [0.075, 0.193]** | +0.017 [−0.005, 0.040] | **+0.040 [0.001, 0.080]** |

Reading:

- Graph structure alone (Karim's 43 audit-graph counts) adds nothing measurable over events. The gain comes from
  time-respecting lineage, mostly at K=1 and on the unseen family.
- Memory-specific features add a small, non-significant amount here; the cohort has one memory route.
- The GRU (events only, ordered) is competitive with B-full XGBoost: ordered history recovers part of what lineage
  provides. A GRU on B-full features was not run.
- Ceiling: scoring each structurally identical test prefix by its observed rate (a label-informed upper bound)
  gives AP 0.80 / 0.77 / 0.80 (`ap_ceiling.csv`). The best models reach 0.25 / 0.20 / 0.31: large headroom.
- Held-out family calibration is poor for LR (Brier 0.05–0.10 vs 0.01–0.03 in distribution).

### Horizon consistency (`horizon_consistency.csv`)

Separate per-horizon models violate P1 <= P3 <= P5 on 4% (GRU) to 51% (B-struct XGBoost) of rows. The exact
projection removes every violation at 0.02 µs per row. Effect on test AP: −0.03 to +0.01; Brier and ECE unchanged or
slightly lower. Equivalence with sklearn's per-row `isotonic_regression`: max difference 2.2e-16 on 30,000 rows,
1,279× faster (`tests/forecasting/test_projection.py`).

### Calibration and false alarms (B-full XGBoost, K=3 test)

ECE 0.002, Brier 0.012; at the validation-F1 threshold: precision 0.15, recall 0.67, FPR 0.052; false alerts on
5.2% of clean decisions, 34% of clean runs ever alarm. Per-decision, per-resource and per-run false-alert rates are
separate columns in `metrics.csv`.

### Early warning (K=5, threshold from validation clean runs, `early_warning.csv`)

**Correction (20 Nov):** the held-out-family rows below pooled the 12 in-distribution memory-relay test compromises
with the 60 held-out file-relay compromises (72 = 60 + 12). `lead_times` now takes explicit partitions; the
corrected held-out numbers come from the Colab rerun. AP, AUROC and the bootstrap rows are not affected.

| | budget | caught (1–5 actions ahead) | median lead | clean test runs alarmed |
|---|---|---|---|---|
| A XGBoost, test (24 compromises) | 20% | 12 / 24 | 4.5 | 25% |
| B-full XGBoost, test | 20% | 14 / 24 | 3.5 | 20% |
| A XGBoost, held-out family (72) | 20% | 12 / 72 | 5.0 | 15% |
| B-full XGBoost, held-out family | 20% | 35 / 72 | 3.0 | 20% |

The test set has only 24 compromises, so these rates are imprecise. Matched hard negatives alarm with their attacks
(identical prefixes), which is the main source of run-level false alarms.

### Feature collisions (§19 method, our cohort; `collisions.csv`)

Hassan's 361-pair analysis was on his dataset, which is not available here; the same method on this cohort, K=3:

| Representation | Dimension | Conflicting pairs | Structurally identical (irreducible) | Structurally different (lost by features) |
|---|---|---|---|---|
| A | 43 | 2,842 | 382 | 2,460 |
| B-struct | 86 | 1,392 | 382 | 1,010 |
| B-temp | 104 | 928 | 382 | 546 |
| B-full | 117 | 914 | 382 | 532 |

The 382 identical-prefix pairs are attacks and their hard negatives before the deciding action; they should get the
same probability. The 532 remaining pairs show what the fixed features still lose (mostly order and which memory key
or file a later read targets).

### Leakage controls

- Shuffled training labels (B-full XGBoost, K=3): test AP 0.013 = prevalence 0.013.
- Forged verifier output leaves features byte-identical; prefix truncation leaves rows identical (tests).
- No identifier, label, outcome, family or variant field is a feature (test).

## 4b. Hassan's native read cohort (primary dataset, added 20 Nov)

Rebuilt from Hassan's `feature/synthetic-scenario-generation` (`fedbebf`) with
`python -m synthetic_scenarios.native_dataset generate .runtime/native-final --seed 28391 --groups 54 --workers 6`
(run inside a checkout of his branch; his `verify` replay passes). Exported with `python -m forecasting.native export`,
which recomputes every verifier report with `agent_runtime.verification.verify_run` against the group's own
`template/policies.json` and uses the same exporter.

| | value (equal to Hassan's reported statistics) |
|---|---|
| sessions | 324 (270 scored, 54 setup sessions excluded) |
| matched groups | 54; fixed split 25 / 10 / 10 / 9 (train, validation, test, held_out = `combined_review` family) |
| verified read-policy violations | 72 |
| labelled resource-cutoff rows | 3,333 |
| K=1 / 3 / 5 | positive 72 / 216 / 314; negative 3,189 / 2,918 / 2,716; censored 72 / 199 / 303 |

**Label agreement:** Hassan's rule (`synthetic_scenarios.audit._labels`) also clears the verified prefix of an
unresolved outcome and extends coverage past the run's end when the verifier attests `terminal_absorbing`. The
exporter implements it as `rule='verifier'` (the default `strict` rule censors those rows). With it, our labels equal
his `verification/labels.json` on **all 3,333 rows at every horizon** (`hassan_label_check.json`); with the strict
rule the positives and censored rows still agree and only 618 / 1,031 / 1,389 of his zeros were censored by us. A
test pins that the verifier rule never changes a positive or a negative of the strict rule.

The exporter scores protected resources from step 1; the evaluation population is restricted to the rows Hassan's
export defines (resource registered in the prefix, `in_hassan_export`). Calibration uses his validation groups (his
split has no separate calibration set). Results: §4c.

Compatibility with his combined branches was checked separately: merging Leen's
`feature/normalization-graph-alignment` and Hassan's two branches with this branch in a throwaway checkout gives no
conflicts, 475 passing tests, and byte-identical features, labels and verifier outcomes on 30 scripted runs.


## 4c. Colab run, 20 Nov 2026 (both cohorts, all models)

Run on Google Colab (Tesla T4; torch 2.14+cu130, scikit-learn 1.6.1, xgboost 3.4.1, pandas 2.2.3) from the bundle of
`c9cd264` plus the calibration fix committed as `895fbb8`. Raw outputs: `colab-2026-11-20/native/` and
`colab-2026-11-20/scripted/` (metrics, bootstrap, early warning, collisions, horizon consistency, R-GCN summaries).
Mode for both: controlled synthetic evaluation; not live Qwen; G1 not satisfied. Cohorts are evaluated separately.

### Hassan's native read cohort (his fixed split; held_out = unseen `combined_review` family)

Test AP (prevalence 0.047 / 0.152 / 0.187 at K = 1 / 3 / 5):

| Method | Model | K=1 | K=3 | K=5 |
|---|---|---|---|---|
| A (events) | LR | 0.284 | 0.272 | 0.328 |
| A | XGBoost | 0.295 | 0.281 | 0.325 |
| A (sequence) | GRU | 0.309 | 0.274 | 0.338 |
| B-struct | XGBoost | 0.399 | 0.344 | 0.397 |
| B-temp | XGBoost | 0.465 | 0.382 | 0.421 |
| B-full | LR | 0.391 | 0.310 | 0.373 |
| **B-full** | **XGBoost** | **0.476** | **0.386** | 0.376 |
| C | R-GCN | 0.107 | 0.340 | 0.295 |

Held-out family AP (54 positives at K=3): A XGBoost 0.109 / 0.164 / 0.246; B-full XGBoost 0.325 / 0.270 / 0.405;
B-full LR 0.435 / 0.399 / 0.529; R-GCN 0.043 / 0.087 / 0.151.

Paired group bootstrap (XGBoost, 1,000 resamples): B-full − A = +0.181 [0.081, 0.271] at K=1, +0.105 [0.029, 0.210] at
K=3, +0.051 [−0.013, 0.133] at K=5; on the held-out family +0.216 [0.173, 0.365], +0.107 [0.062, 0.232], +0.159
[0.118, 0.224]. Unlike the scripted cohort, graph structure alone already helps here (B-struct − A = +0.104
[0.032, 0.196] at K=1). Memory-specific features: ±0.01, not significant.

Early warning (K=5, ≤20% clean validation runs alarm): in distribution both A and B-full XGBoost warn 3 / 12 test
compromises (GRU 4 / 12); held-out family A 13 / 18, B-full 14 / 18, but with 67–70% of clean held-out runs alarming,
so the threshold does not transfer to the unseen family.

**Flag:** the shuffled-label control gives AP 0.234 against prevalence 0.152 at K=3. With 36 test positives one seed
can deviate this much by chance, but it has to be repeated over several seeds before these native results are relied
on. Threshold selection is also unstable on this small validation set (XGBoost picks thresholds with recall 1.0 and
FPR ≈ 0.6). Treat the native numbers as a first pilot.

### Scripted cohort rerun (corrected held-out early warning)

Test AP matches the local run within ±0.01 (B-full XGBoost 0.254 / 0.177 / 0.238; A XGBoost 0.139 / 0.134 / 0.203; GRU
0.229 / 0.194 / 0.306). R-GCN: 0.056 / 0.126 / 0.208. Corrected held-out early warning (file relay only, 60
compromises): B-full XGBoost warns **29 / 60** 1–5 actions ahead (median lead 4) versus **10 / 60** for
events only, with 22% vs 12% of clean held-out runs alarming. This replaces the earlier 35 / 72 vs 12 / 72.
Shuffled-label control: AP 0.012 = prevalence 0.013.

### Method C (R-GCN) status

Trained on exact prefix graphs on the GPU (40 epochs native, 25 scripted). It is below the XGBoost graph-feature
models on both cohorts and far below them on the held-out families. This is a first proof of concept without the
report's source-trust and role inputs; it does not yet support the report's claim that learned relational aggregation
beats explicit graph features.

## 5. Computational cost

| | p50 | p95 |
|---|---|---|
| `build_run` (whole run, clock + incremental graph) | 190 ms | 239 ms |
| prefix snapshot per decision step (`audit_graph_at`) | 36 ms | 92 ms |
| feature extraction per step (3 resources, 117 features) | 3.0 ms | 5.0 ms |
| XGBoost inference, one row | 0.12 ms | 0.16 ms |
| LR inference, one row | 0.08 ms | 0.09 ms |
| GRU, one online step (carried hidden state) | 0.03 ms | 0.03 ms |
| horizon projection | 0.02 µs per row | |

Peak Python allocation in feature extraction 0.3 MiB; XGBoost model 0.43 MB per horizon; fits under 0.3 s per
horizon. Graph construction dominates; prediction is negligible.

## 6. Actual Qwen integration

The raw `b1_mixed_operations` live bundles from Youssef's workstation are not committed and were not available, so
live Qwen evaluation is **blocked**. Replay of a committed live Qwen bundle
(`docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-…`, Qwen3-8B, Experiment 002 household task) runs
through the same exporter and frozen model: 12 decision steps, features 0.52 s for the run, inference 6 ms, P5 at
most 0.095, no alert. That run comes from a different environment and has no verifier output, so this shows
**integration and prediction generation, not validated performance**.

```
python -m forecasting.predict run docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a --no-policies
```

## 7. Reproduce

Local (pipeline, no training):

```
python -m venv --system-site-packages .runtime/venv && .runtime/venv/bin/pip install langchain-core==1.6.10 langgraph==1.2.14
.runtime/venv/bin/python -m forecasting.cohort --groups 60          # 660 runs, ~17 min
.runtime/venv/bin/python -m forecasting.exporter --workers 8         # samples, ~4 min
.runtime/venv/bin/python -m forecasting.rgcn graphs                  # per-step graph cache
.runtime/venv/bin/python -m pytest tests/forecasting -q
```

Models (Colab): upload `sentinelgraph_forecasting_colab.zip` (code + samples + compact graph cache) to
`notebooks/forecasting/SentinelGraph_Forecasting_Integration_Colab.ipynb` and run all; it runs
`forecasting.experiment` and `forecasting.rgcn train` and downloads a results zip. Then, locally:
`python -m forecasting.predict freeze`, `python -m forecasting.figures`, `python -m forecasting.dashboard`.

## 8. Requirement status

| Requirement | Status | Evidence |
|---|---|---|
| Recover and execute last week's models | PARTIAL | Week 6 protocol (LR, Platt, projection, F1 threshold) reused on team data; notebook itself not re-executed |
| Obtain latest team datasets | PARTIAL | Hassan's native read cohort rebuilt from his branch, labels agree on 3,333/3,333 rows; Leen's branch checked compatible; Youssef's `e5c5ab1` and live bundles still unavailable |
| Graph-to-forecasting exporter | PASS | `forecasting/exporter.py`, 7 tests |
| Clock and label alignment, censoring | PASS | tests: window, exclusion, onset unknown, coverage, verifier independence, prefix invariance |
| Resource-specific interface | PASS | per protected resource from the registry; `forecasting.predict` table |
| Baseline trained and evaluated on team-pipeline data | PASS (synthetic) | `metrics.csv`; scripted cohort, not Hassan's |
| Methods A–D comparison | PARTIAL | A (LR, XGB, GRU), B (LR, XGB), C (R-GCN) run on both cohorts (§4c); D: not started |
| XGBoost baseline with all metrics | PASS | AP, AUROC, precision, recall, F1, FPR, false alerts, Brier, ECE, latency |
| Sequence model | PASS | causal GRU, causality test |
| Temporal graph model | PARTIAL | R-GCN trained on Colab, below XGBoost graph features; TGN/TGAT not implemented |
| Feature collisions | PASS (our cohort) / BLOCKED (Hassan's 68 cases) | `collisions.csv` |
| Horizon consistency | PASS | exact projection, inconsistency rates, metric effect |
| Calibration and false alarms | PASS | ECE/Brier, reliability figure, three false-alarm levels |
| Lead time | PASS | `early_warning.csv` (small n) |
| Ablation | PASS | graph / temporal / lineage / memory ladder with CIs |
| Generalization | PARTIAL | held-out family; no agent- or length-shift study |
| Cost | PASS | §5 |
| Real Qwen inference | PARTIAL | replay of one committed live bundle; no verified live labels |
| G1 | not satisfied | every result marked controlled synthetic evaluation |
| Interactive demonstration | PASS | `dashboard.html` |
| Committed and pushed | see branch | `feature/forecasting-integration` |

## 9. Next steps

1. Run the Colab notebook (both cohorts); add the native-cohort results, the R-GCN row and the corrected held-out early-warning numbers.
2. Rerun on Hassan's native read and disclosure cohorts once published (`forecasting.exporter` takes any run bundle
   with a verifier report).
3. Replay Youssef's frozen live Qwen bundles with verifier output.
4. Ask Leen for artifact correlation (tool result -> model input) so `lin__` can use observed lineage instead of the
   agent-level over-approximation; ask Youssef about `WROTE_TO` for file writes.
5. GRU on B-full features; TGN only after the R-GCN comparison.
