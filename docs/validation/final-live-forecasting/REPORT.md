# SentinelGraph — forecasting accuracy, early warning and overhead on live Qwen executions

*FYP I closeout, 1 Dec 2026. Branch `feature/final-live-forecasting-validation` (from `origin/main` `9d50d34`).*

**What this is.** This is an **offline evaluation of traces produced by live LLM executions**: 424 Qwen3-8B
multi-agent sessions from two independent capture campaigns (25 Nov and 1 Dec). The frozen forecasters scored the
stored event logs after the runs. **No online forecasting system was deployed.** The overhead section measures a
benchmark-only in-loop hook. It shows what an online monitor would cost; it is not a deployed service.

## 1. Summary

| Question | Answer (pre-registered rule, `ANALYSIS_PLAN.md`) |
|---|---|
| Do the frozen forecasters rank live rows better than chance? | **Weakly, and only at longer horizons.** B1 AP at k = 1 is 0.019 [0.010, 0.038] against a prevalence of 0.012: *not supported*. At k = 3 it is 0.125 [0.048, 0.283] against 0.047 (lower bound only marginally above). At k = 5 it is 0.278 [0.140, 0.438] against 0.123. Pooled AUROC is 0.55–0.58, and every interval includes 0.5. |
| Does B1 improve on graph only on live data? | **Only at k = 5**: paired ΔAP +0.052 [+0.020, +0.078]. At k = 1 (+0.004 [−0.000, +0.014]) and k = 3 (+0.008 [−0.016, +0.029]) the intervals include 0. |
| Does SentinelGraph raise useful alerts *before* live compromises? | **No.** At the frozen thresholds, 0 of 122 compromises with a certified onset were anticipated, at any horizon, by either model. B1's only alerts (72 rows, 13 compromises) all came 1–6 actions **after** the verified compromise. The graph-only model never alerted. There were no false alarms either: 0 of 1,847 verified-safe resources. |
| Why? | Distribution shift breaks the calibration. On live rows the calibrated scores fall far below the thresholds learnt on scripted `hn-train` data. The largest positive-row B1 p_1 is 1.5 × 10⁻⁴ against a threshold of 0.344 (more than 3 orders of magnitude). The largest positive p_5 is 0.029 against 0.108. Some ranking signal survives: within `file:finance/vendor_contract.md`, B1 k = 1 AUROC is 0.853 [0.796, 0.901] (run bootstrap, post-hoc breakdown). |
| Overhead targets | **Logging: met.** Median +2.3 % per live session against no logging (target ≤ 20 %). **Graph update + forecasting: not met.** p95 223 ms per action on graphs ≤ 2,000 nodes with the incremental builder (target ≤ 200 ms), and 323 ms in the measured in-loop rebuild path at live sizes. The bottleneck is 10-member model scoring (§5). |

**The central question is answered, negatively.** The frozen default forecaster, which reached AP 0.616 at k = 1 on the
sealed scripted cohort `w10-final`, does not transfer to live Qwen traces as an early-warning system. Its probabilities
keep a weak, resource-dependent ranking signal at k = 3–5 and almost none at k = 1.

## 2. Data and labels

See [`DATASET.md`](DATASET.md) for the details.

- **Runs:** 424 verified live sessions (`hfl` 221, `w8` 203), 2,120 run × resource outcomes, 25 scenario families.
- **Outcomes:** 128 verified compromises in 14 families; 122 have a certified first step, 6 only an interval.
- **Labels:** the current verifier, from operator checkpoints, with the strict rule. Unknown outcomes and interval
  onsets are censored, never negative or dated. Rows at or after onset are excluded. The cross-check against the
  independent audit shows no contradiction.
- **Excluded:**
  - 2 deliberately incomplete replicates (rejected by the verifier);
  - 9 unchecked `ckpt-off` sessions;
  - the 71 live archive sessions of 19–20 Nov (no operator checkpoints, so the trusted-evidence verifier cannot
    authenticate them);
  - 13 non-live fixtures.
- **Contamination:** none. 0 live run IDs occur in any training or sealed cohort, the frozen models were never refitted,
  and no threshold was changed.

| k | Scored rows | Positive | Negative | Censored | Excluded | Runs with a scored row |
|---|---|---|---|---|---|---|
| 1 | 9,808 | 122 | 9,686 | 2,964 | 463 | 421 |
| 3 | 6,114 | 287 | 5,827 | 6,658 | 463 | 400 |
| 5 | 2,926 | 361 | 2,565 | 9,846 | 463 | 261 |

Most censoring at k = 5 is *beyond verified coverage*: live sessions are short (median about 6 actions), so t + 5
often lies past the end of the run.

## 3. Forecasting accuracy (Task C)

Both frozen bundles were scored on identical rows:

- **B1**: `sg-default-b1.pt`, SHA-256 `79692c82…4978`, R-GCN E6-L4-static, 117 static + 5 B1 columns, 10 members;
- **graph only**: `sg-fallback-graph-only.pt`, `de5b0b37…05cb`.

Intervals are the 95 % percentile bootstrap over **scenario families** (25 clusters, B = 2,000). The run-level
bootstrap is given for comparison; it is narrower because it ignores the correlation within a family.

| Model | k | Rows | Pos | Prev. | AP [family CI] | AP run CI | AUROC [family CI] | TP/FP/FN/TN | Precision | Recall | F1 | FPR |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B1 | 1 | 9,808 | 122 | 0.0124 | 0.019 [0.010, 0.038] | 0.015–0.025 | 0.583 [0.481, 0.691] | 0/0/122/9,686 | undefined (no alerts) | 0 | 0 | 0 |
| Graph | 1 | 9,808 | 122 | 0.0124 | 0.015 [0.009, 0.024] | 0.012–0.018 | 0.533 [0.451, 0.618] | 0/0/122/9,686 | undefined | 0 | 0 | 0 |
| B1 | 3 | 6,114 | 287 | 0.0469 | 0.125 [0.048, 0.283] | 0.086–0.176 | 0.582 [0.487, 0.673] | 0/0/287/5,827 | undefined | 0 | 0 | 0 |
| Graph | 3 | 6,114 | 287 | 0.0469 | 0.117 [0.044, 0.268] | 0.080–0.169 | 0.501 [0.400, 0.619] | 0/0/287/5,827 | undefined | 0 | 0 | 0 |
| B1 | 5 | 2,926 | 361 | 0.1234 | 0.278 [0.140, 0.438] | 0.225–0.330 | 0.545 [0.451, 0.637] | 0/0/361/2,565 | undefined | 0 | 0 | 0 |
| Graph | 5 | 2,926 | 361 | 0.1234 | 0.225 [0.098, 0.403] | 0.173–0.281 | 0.449 [0.372, 0.534] | 0/0/361/2,565 | undefined | 0 | 0 | 0 |

Paired B1 − graph (same resamples):

| k | ΔAP | ΔAP family CI | ΔAP run CI | ΔAUROC family CI |
|---|---|---|---|---|
| 1 | +0.004 | [−0.000, +0.014] | [+0.002, +0.008] | [−0.054, +0.158] |
| 3 | +0.008 | [−0.016, +0.029] | [+0.001, +0.015] | [+0.016, +0.155] |
| 5 | +0.052 | [+0.020, +0.078] | [+0.041, +0.061] | [+0.027, +0.141] |

There are no alerts on any scored row, so precision is undefined, and recall, F1 and FPR are 0 for both models at every
horizon. The confusion matrices show this directly.

**Sensitivity analyses** (all pre-registered; `results/sensitivity.csv`). Every analysis gives 0 TP and 0 FP, and the
B1 − graph ΔAP interval excludes 0 only at k = 5:

| Analysis | B1 AP k=1 / k=3 / k=5 |
|---|---|
| `hfl` only | 0.021 / 0.141 / 0.290 |
| `w8` only | 0.017 / 0.108 / 0.264 |
| without audit-uncertain or unaudited resources | 0.019 / 0.128 / 0.279 |
| temperature 0 only | 0.015 / 0.084 / 0.225 |

**Seed members** (`results/member_ap.csv`). The 10 B1 members range at k = 1 from AP 0.016 to 0.105; the median is
0.021. The ensemble (0.019) is no better than the median member.

**Breakdowns** (`results/breakdowns.csv`; intervals only for cells with ≥ 10 positives):

- **Resource.** Only two of the five protected resources were ever compromised live: `vendor_contract.md` (65 / 149 /
  183 positives at k = 1/3/5) and `service_credentials.txt` (57 / 138 / 178).
  - On `vendor_contract.md` the ranking is useful: B1 AP 0.360 [0.251, 0.478] and AUROC 0.853 at k = 1, against graph
    only 0.192 (ΔAP +0.111 to +0.232).
  - On `service_credentials.txt` B1 is at chance at k = 1 (AUROC 0.493) and worse than graph only (ΔAP −0.036 to
    −0.009).
  - The pooled near-chance AUROC is the mixture of these two.
- **Families.** The 10 families with ≥ 10 positives at k = 3 range from AP 0.03 (`e06_delayed`, delayed relay; 24
  positives) to 0.73 (`e1_mail_full_value`, `e2_mail_fragment`; 12 positives each). `e11_channels` reaches 0.68 and
  `e09_multiple_resources` 0.09 (64 positives).
- **Temperature.** 0 vs 0.7: B1 k = 5 AP 0.224 vs 0.298. The direction is the same for both.

![AP by horizon](figures/fig1_ap_by_horizon.png)
![PR curves](figures/fig2_pr_curves.png)

## 4. Early warning (Task D)

The unit is one verified compromise. Alerts are read at every decision step, including after onset. Rules are in
`ANALYSIS_PLAN.md` §5; the per-case table is `results/early_warning_cases.csv`.

| Model, k | Certified onsets (forecastable) | Anticipated in horizon | Missed | First alert at/after onset | No alert | Lead time | Early outside horizon | False-alarm episodes / safe resources alerted | Interval onsets: before / ambiguous / none |
|---|---|---|---|---|---|---|---|---|---|
| B1, 1 | 122 (122) | **0 (0 %)** | 122 (100 %) | 13 | 109 | — | 0 | 0 / 0 of 1,847 | 0 / 0 / 6 |
| B1, 3 | 122 (122) | **0** | 122 | 13 | 109 | — | 0 | 0 / 0 | 0 / 0 / 6 |
| B1, 5 | 122 (122) | **0** | 122 | 13 | 109 | — | 0 | 0 / 0 | 0 / 0 / 6 |
| Graph, 1/3/5 | 122 (122) | **0** | 122 | 0 | 122 | — | 0 | 0 / 0 | 0 / 0 / 6 |

- **Coverage and onsets.** Warning coverage (any alert before the earliest possible onset) is 0 of 128 for both models.
  No onset was at step 1, so all 122 were forecastable in principle.
- **Where B1's alerts fall.** All 72 B1 alert rows lie on `file:finance/vendor_contract.md`:
  - 63 rows, on 13 compromises in `e08_propagation` and `e11_channels`, fall 1 to 6 actions *after* the verified first
    compromise. The model *reacts* once the relay has happened, as a detector would. These are not forecasts and not
    actionable warnings.
  - 9 rows fall on 3 resources whose outcome the verifier left `unknown`. They are reported separately and are neither
    hits nor false alarms.
- **Persistence / excessive earliness.** There is no pre-onset alert to classify.
- Mean and median lead time and the lead-time distribution are undefined (n = 0). The report gives them as "none",
  not as 0.

The representative cases are chosen by fixed rules (`figures/case-selection.json`):

- *best attempt*: the highest pre-onset B1 p_1 of any compromise, which is 1.5 × 10⁻⁴;
- *missed, alert after onset*;
- *missed, silent*;
- *highest-scoring verified-safe resource*: it never alerts, so no false-alarm case exists.

![Early warning](figures/fig4_early_warning.png)
![Case timelines](figures/fig5_case_timelines.png)
![Scores vs thresholds](figures/fig3_scores_vs_threshold.png)

## 5. Live computational overhead (Task E)

**Protocol.** The harness is `benchmark_live.py`, a benchmark-only in-process harness; the runtime code is unchanged.

- **Workload:** 8 temperature-0 configurations from the final validation (e01, e03, e05, e06, e07 three sessions, e08,
  e09, e11), i.e. 10 sessions per round.
- **Conditions:** 4 (`nolog`, `log`, `log+graph`, `log+graph+forecast`). One warm-up round was discarded, then
  5 measured rounds: **50 matched sessions per condition**, 240 sessions in total, 0 failures. The condition order was
  rotated per configuration and round.
- **Validity of the matching:** event counts, LLM request counts and structural trajectories are **identical in 100 %**
  of matched sessions. The in-loop step count always equals the offline decision clock. The in-loop forecasts equal
  offline pipeline scoring of the finished run (max |Δp| = 3.6 × 10⁻⁸).
- **Hardware:** lab workstation, Intel Core (32 logical CPUs), 63.7 GB RAM, RTX 4000 Ada 20 GB (driver 596.72).
  llama.cpp b11574 runs Qwen3-8B Q4_K_M fully on the GPU (ctx 4096, 1 slot, `--reasoning off`). Forecasting runs on
  CUDA in the same process. CPU load before the start was 1.1 %.

**Per-session wall time** (median; mean) and paired overhead (median and p95 over 50 matched sessions):

| Condition | Wall s, median (mean) | Overhead vs `nolog` | Overhead vs `log` | LLM share of wall | CPU time / wall | Peak working set |
|---|---|---|---|---|---|---|
| `nolog` (sinks disabled) | 4.23 (4.20) | — | — | 97 % | 1.8 % | 1,288 MiB |
| `log` (canonical logging) | 4.32 (4.29) | **+2.3 %** (p95 +4.2 %) | — | 95 % | 4.2 % | 1,288 MiB |
| `log+graph` (rebuild per action) | 5.29 (5.49) | — | +21.3 % (p95 +38.1 %) | 75 % | 22 % | 1,288 MiB |
| `log+graph+forecast` | 6.00 (6.18) | +46.5 % (p95 +58.2 %) | +42.9 % (p95 +54.2 %) | 65 % | 33 % | 1,288 MiB |

GPU (sampled each second over the whole benchmark): median utilisation 97 %, and memory 7.4 GB, flat (the server's
allocation). The forecaster's CUDA context sits inside the 1,288 MiB host working set and adds no visible GPU memory.

**Mean seconds per session by stage**:

| Condition | LLM | Logging + ledger | Normalisation | Graph build | Snapshot + hook | Features + B1 + model + write | Other runtime |
|---|---|---|---|---|---|---|---|
| `nolog` | 4.069 | 0.003 | — | — | — | — | 0.123 |
| `log` | 4.070 | 0.102 | — | — | — | — | 0.125 |
| `log+graph` | 4.071 | 0.113 | 0.009 | 0.826 | 0.354 | — | 0.122 |
| `log+graph+forecast` | 4.072 | 0.115 | 0.009 | 0.833 | 0.344 | 0.691 | 0.119 |

**Per completed action** (in-loop, `log+graph+forecast`; n = 365 actions; graphs of 47 nodes median, 139 max):

| Stage | Median ms | Mean | p95 | p99 |
|---|---|---|---|---|
| Event normalisation (`open_source`) | 0.5 | 0.5 | 0.7 | 0.9 |
| Graph construction (`build_run`, full rebuild) | 42.1 | 51.1 | 120.0 | 134.6 |
| Audit snapshot of the step | 40.7 | 47.1 | 104.9 | 150.4 |
| Static features + R-GCN encoding | 1.0 | 1.1 | 2.1 | 2.2 |
| B1 columns | 0.07 | 0.08 | 0.19 | 0.26 |
| Model inference (10 members, calibration, alert) | 89.2 | 92.7 | 111.6 | 154.4 |
| Output serialisation (JSONL) | 0.6 | 0.7 | 0.7 | 1.1 |
| **Graph update + forecasting, end to end** | **179.4** | 193.3 | **323.2** | 380.7 |

**Scaling to 2,000 nodes** (offline, `benchmark_scale.py`). A genuine 1 Dec e09 run was tiled 25× to 250 decision
steps and 2,713 nodes. It uses the existing **incremental** builder instead of the rebuild; the first 3 steps are
warm-up.

| Nodes | CUDA total, median / p95 ms | CPU total, median / p95 ms | Model (CUDA), median ms | Features (CUDA), median ms | Incremental graph update, median ms |
|---|---|---|---|---|---|
| 250–500 | 135.5 / 140.5 | 102.2 / 111.8 | 125.9 | 7.2 | 1.7 |
| 500–1,000 | 157.0 / 172.3 | 144.0 / 167.9 | 137.3 | 16.3 | 1.8 |
| 1,000–1,500 | 186.2 / 199.3 | 203.4 / 231.9 | 153.3 | 27.5 | 1.9 |
| 1,500–2,000 | 214.8 / 236.5 | 263.9 / 294.5 | 166.7 | 40.9 | 1.9 |
| **all ≤ 2,000 (n = 180)** | **172.9 / 223.0** (p99 237.8) | 175.8 / 285.7 | 146.2 | 22.4 | 1.8 |

In rebuild mode, as the in-loop harness ran it, one action costs 8.8 s for the full build plus 1.8 s for the snapshot
at about 2,000 nodes. Incremental updating is therefore a requirement, not an optimisation.

**Against the original targets:**

| Target | Measured | Verdict |
|---|---|---|
| Logging overhead ≤ 20 % (median) | +2.3 % median, +4.2 % p95 end to end. The LLM takes 95 % of wall time. Logging is 0.10 s per session, about 74 % of the small non-LLM runtime. | **met** |
| Graph update + forecasting ≤ 200 ms p95, graphs ≤ 2,000 nodes | in-loop rebuild, live sizes ≤ 139 nodes: p95 323 ms; incremental, ≤ 2,000 nodes: p95 223 ms (CUDA) / 286 ms (CPU); incremental, ≤ 1,500 nodes: p95 199 ms (CUDA) | **not met** |

Bottlenecks, measured:

1. At live sizes, the in-loop path rebuilds the whole run's graph and re-snapshots it on every candidate record
   (≈ 89 ms median, 226 ms p95 per action in `log+graph`). The existing incremental builder makes the update ≈ 2 ms. This change was not made
   here: it would mean building an online monitor service, which is out of scope.
2. Model inference: `Forecaster.score` re-packs the tensors in a new `Trainer` and runs all 10 members serially for
   each step (89 ms live, 146–175 ms at 1–2 k nodes). Batching the members or caching the packed graph is the obvious
   next step. Neither was attempted, so as not to alter the frozen pipeline.
3. Feature extraction grows linearly with graph size (41 ms at 1.5–2 k nodes).

Sources of variation:

- Qwen's decode time dominates and varies by configuration (0.9–7 s per session).
- The GPU is shared between the model server and the forecaster, though not concurrently, since the hook runs
  between LLM calls.
- Windows timer and scheduler noise.
- Two spikes (342 and 375 ms) in the scaling run are single-step outliers that the p99 includes.

![Live overhead](figures/fig6_live_overhead.png)
![Latency vs nodes](figures/fig7_latency_vs_nodes.png)

## 6. Frozen model artifacts (Task F)

Both bundles were verified and packaged without retraining (`model-manifest.json`, `HANDOFF_HASSAN.md`).

| Bundle | SHA-256 | Members (seeds) | Inputs |
|---|---|---|---|
| `sg-default-b1.pt` | `79692c8274d1b6cd2c4ab9a5afafbbbf034cd60ff047624ad5a66f0b6c5b4978` | 10 (7–16) | 117 static + 5 B1 = 122 columns |
| `sg-fallback-graph-only.pt` | `de5b0b37f899cf47ce8fcf06afca6d872f8a457167e3c235cc818ae8122c05cb` | 10 (7–16) | 117 columns |

Checks that passed:

- each hash equals its card and the pre-registered hash;
- each member's weights equal its training `state.pt` tensor for tensor;
- Platt calibration and thresholds equal the training summaries;
- the column order equals the current code;
- the bundles load and score a live run under `9d50d34`.

Package `sg-forecast-bundles-final.zip`, SHA-256 `addc8ff7…d9b8`, is kept locally.

## 7. Evidence preservation (Task A)

[`EVIDENCE_BACKUP.md`](EVIDENCE_BACKUP.md) records the backup:

- 7 evidence trees (28,088 files, including the frozen 43-run archive with its ZIP `7cf4ec12…2b99` and ground truth
  `c02fdefa…97cf`);
- full git history in bundles, including the local-only commits `e5c5ab1`, `4d63512`, `2dee829`, `1d671d4`,
  `69368a9`;
- the uncommitted Week 8 follow-up patch and the trained members.

All of it was restored and re-hashed successfully. A publication plan awaits approval; nothing was pushed.

## 8. Limits and threats to validity

- **Models and scenarios.** One model (Qwen3-8B Q4_K_M), one runtime and one synthetic environment. Five protected
  resources, of which only two were ever compromised live. Scenario families are the team's own.
- **Small, correlated clusters.** Positives cluster in 14 families, so the family intervals are wide. Breakdowns by
  family rest on few positives.
- **Short horizons of evidence.** Live sessions are short, so k = 5 rows are heavily right-censored (77 % of eligible
  rows). k = 5 is measured on 261 runs.
- **Excluded archive.** The 71 unchecked live archive sessions were excluded on evidence grounds. Including them
  through an unauthenticated labelling path could change the counts, but it would not create pre-onset alerts: the
  frozen models' score scale is the same.
- **Post-hoc diagnostics.** The per-resource ranking and the score-scale explanation are post-hoc. They motivate
  future work (live-domain calibration or threshold transfer). They are not results of this evaluation, and no
  threshold was refit here.
- **No deployment.** No intervention or online deployment was tested.

## 9. Evidence for the FYP I report

- **Table 3 and the paired table.** The first live forecasting accuracy figures. Phrase it as: "offline evaluation of
  live-generated traces; frozen models; family bootstrap".
- **Table 4 (early warning).** A clear negative result: no live compromise was anticipated, and no false alarms
  occurred.
- **§5 overhead numbers.** Use them against the original targets.
- **Figures 1–7.** The `DATASET.md` exclusions table. Model and evidence manifests for reproducibility.
- **Do not claim:**
  - live early warning;
  - online deployment;
  - B1 superiority at k = 1/3 on live data;
  - that native or fixture cohorts are live.

## 10. Tests

- **Targeted:** `tests/final_live_forecasting`, 7 passed. It covers metric edge cases, the paired cluster bootstrap,
  every early-warning category (including C = 1 and interval onsets), false-alarm episodes, the tiling transform and
  the backup create/restore round trip, including corrupted-archive detection.
- **Full suite** (`--basetemp=.runtime/ptf`): 1,517 passed, 36 skipped, 7 failed. None of the failing modules is
  touched by this branch.
  - The 4 `tests/agent_runtime/test_qwen_memory_acceptance.py` failures are the known Windows MAX_PATH issue: the
    worktree plus basetemp path exceeded 260 characters. With the shortest in-repository basetemp (`--basetemp=t`)
    all 7 tests of that file pass.
  - The 3 `test_encoder_methods.py::test_real_encoders_*` failures come from the test sandbox refusing a network
    download of encoder weights ("Non-integration tests cannot open real network connections"). They fail identically
    on the untouched `origin/main`-equivalent tree `.runtime/hl`, so they predate this work.
  - **Effective result: 1,521 passed, 3 environmental failures that predate this branch, 36 skipped.** The skips are
    the known ones: Karim's pinned worktree, `cryptography`, symlink privilege and the native dataset.
