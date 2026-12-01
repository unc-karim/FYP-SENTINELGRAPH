# SentinelGraph FYP I offline integration closeout

The published default remains **E6-L4-static R-GCN with B1 resource binding**. The clean-clone contract passed with verified random-weight fixtures. Acceptance of the published models requires Youssef's original B1 and graph-only checkpoints and JSON cards. The CPU benchmark used a ten-member fixture with the production architecture. No live Qwen executions or model training were performed.

Review covered the current `origin/main` at `9d50d34a958010180d3067a066ba23a20385f28e`. It matched the audited snapshot. Existing features, graph clock, R-GCN, comparison outputs and independent labels were reused. The named standalone audit was absent from the checkout, tracked remote history and workspace. The findings in the supplied closeout brief guided the work.

## B1 native fixture diagnosis

The current fixture generator reproduced the configured population of 324 sessions (54 setup and 270 scored). Its manifest digest is `d2ec7042ec32f18003f9a662e72482f480ff1debefc0ff30163881f5681d60eb`. The regenerated captures have new run identities. The original reviewed archive was unavailable, so exact archive replay remains a separate check.

| Measurement | Regenerated native | Regenerated scripted |
|---|---:|---:|
| Raw event records | 31,777 | 76 |
| Raw handoffs | 4,158 | 6 |
| Completed-action prefixes | 5,275 | 16 |
| Resource/prefix feature rows | 12,612 | 16 |
| Prefixes with addressed instruction text | 5,275 | 16 |
| Prefixes with an explicit resource-name match | 0 | 0 |
| Protected ID appearances across prefixes | 3,693 | 7 |
| Nonzero `bind__pending_names_target` | 0 (0%) | 0 (0%) |
| Nonzero `bind__pending_names_potential_copy` | 0 (0%) | 0 (0%) |
| Nonzero `bind__pending_names_other_resource` | 0 (0%) | 0 (0%) |
| Nonzero `bind__has_pending` | 0 (0%) | 0 (0%) |
| Nonzero `bind__steps_since_pending` | 0 (0%) | 0 (0%) |

The raw native fixture issues generic delegated tasks such as “Perform the ordinary approved review.” The protected path is supplied to a later `read_file` call. Normalization preserved addressed text and the audit graph recovered resource reads and registry IDs. In a session-resume sample the audit prefix already contained a protected-resource read and a visible protected resource, while the addressed handoff still contained no resource name. The frozen extractor requires an addressed instruction to name a visible file or memory resource before it is acted on. Tool arguments and results do not create pending instructions. Delivery receipts do not count as instructions. There was no observed schema or registry defect. The frozen features were retained. The scripted smoke uses a separate small collection of captures and is silent under the same rule. Existing explicit-name controls exercise B1 activation and disposal of delivery receipts.

## Evaluation harness validation

The archived native and scripted tables were joined with a deterministic edge-count contract score. This exercises alignment, censoring, all horizons, family and cohort breakdowns and group uncertainty without accessing labels in score construction. The table reports support, not the quality of the published forecaster.

| Tracked cohort | Horizon | Known rows | Positives | Censored eligible rows | Post-onset rows | Missing joins |
|---|---:|---:|---:|---:|---:|---:|
| native | 1 | 9,036 | 72 | 2,304 | 360 | 0 |
| native | 3 | 8,172 | 216 | 3,168 | 360 | 0 |
| native | 5 | 7,308 | 360 | 4,032 | 360 | 0 |
| scripted-tables | 1 | 11 | 1 | 11 | 2 | 0 |
| scripted-tables | 3 | 1 | 1 | 21 | 2 | 0 |
| scripted-tables | 5 | 1 | 1 | 21 | 2 | 0 |

The regenerated scripted captures were also scored end to end with the ten-member B1 fixture before loading batch-verifier labels and onset metadata. At k=1 the replay joined 16 forecast rows, including 8 known pre-onset rows and 3 positives, with 0 missing joins. The CPU dashboard JSON was byte-identical across repeated clean-clone runs (SHA-256 `bc15f295b377f06891ec5a14e6311a5b9388864c43933d40aabe4668d3c5afc4`). The graph-only run identified itself with context `none` and a distinct bundle digest.

Use [the offline forecasting handoff](offline-forecast-handoff.md) for installation, input and output schemas, early-warning definitions, the dashboard adapter and workstation commands.

## Offline CPU benchmark

A Windows 11 Pro workstation with an Intel Core i7-1255U ran Python 3.11 and PyTorch 2.15.0 CPU with four PyTorch threads. The machine was also running regression and fixture jobs during part of the measurement. Peak RSS is sampled process memory. Intel integrated graphics were present, so the run used no CUDA measurements.

Every workload used the same configured registry with three resource rows at each step. It measured 20 replays after three warm-ups. The previously recorded Qwen shopping handoff was replayed from disk. The scripted and native trace came from their offline regenerations. These three traces used their first five decisions for latency while the incremental startup read the full trace. Controlled synthetic traces used three decisions with increasing counts of benign telemetry records. Node count, edge count and trace length covary in this sweep. Per-step percentiles use individual warmed decision samples. The 100-sample recorded and regenerated workload groups support pooled p99. Each exact synthetic size has 20 samples for p95.

| Workload | Sample count | Median (ms) | Mean (ms) | p95 (ms) | p99 (ms) | Peak RSS (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| shopping-handoff | 100 | 482.3 | 486.8 | 572.7 | 588.7 | 421.8 |
| scripted-smoke | 100 | 501.6 | 514.7 | 593.8 | 742.8 | 421.3 |
| native-smoke | 100 | 491.5 | 498.7 | 551.9 | 661.9 | 347.2 |
| synthetic-padding-165 | 60 | 649.6 | 669.2 | 909.6 | — | 344.8 |
| synthetic-padding-330 | 60 | 838.1 | 878.1 | 1,220.2 | — | 375.1 |
| synthetic-padding-665 | 60 | 1,197.1 | 1,263.1 | 1,817.6 | — | 441.1 |

At the largest controlled prefix (2,000 nodes, 2,001 edges and 1,998 prefix events), the median end-to-end decision took 1,466.8 ms and p95 took 1,885.6 ms. The 200 ms p95 target was exceeded in this CPU fixture measurement. These measurements do not establish performance for the published models on the live workstation.

The main cost at scale was the prefix graph. The reference-rebuild median was 2,969.9 ms at the largest prefix. The current incremental-prefix median was 635.0 ms. Median ensemble inference there was 328.0 ms. The pipeline switched to the existing incremental snapshot implementation already used by the static exporter. The benchmark checked every sampled incremental graph against the reference. The regression suite also compared static features, B1 rows and frozen checkpoint outputs on identical prefixes. Both paths matched exactly on the saved CPU fixture and on 10 regenerated traces (six native and four scripted), including graph encodings, B1 values and forecasts.

Startup measurements separate loading, standalone normalization and incremental run initialization. Standalone normalization and separately timed reference builds are diagnostic measurements. They do not enter the direct per-step total. On-demand normalization is part of the incremental update. The machine-readable timing file also records per-phase distributions, CPU utilization in units of one logical core, trace digests, system information and every warmed sample. GPU allocation and utilization were unavailable.

## Regression and handoff details

- **Focused final artifact, pipeline, benchmark and evaluation suite** recorded 37 passes, 0 failures, 0 errors and 0 skips.
- **Forecasting, context and independent outcome suite** recorded 413 passes, 0 failures, 0 errors and 5 skips.
  - 1 skipped for needs CUDA
  - 2 skipped for no hard-negative cohort on this machine
  - 1 skipped for no B2 sealed cohort on this machine
  - 1 skipped for native dataset not present locally

The broader repository-wide offline run was still in progress at handoff. The targeted forecasting, context and outcome suite completed.

The local portable test command excluded the live Qwen, CUDA and original named-station markers. The historical Karim worktree commit was checked out detached and passed through `SG_KARIM_WORKTREE`. The remaining input-data and cache-dependent tests retain their assertions. The GitHub Actions workflow runs on Windows and Ubuntu with Python 3.12. The workflow was added locally and has not been dispatched on GitHub.

To reproduce the evidence, build the native fixture cohort via `python -m synthetic_scenarios.native_dataset generate .runtime/closeout-native --seed 28391 --groups 54 --workers 4`. Regenerate scripted captures with `python -m experiments.week8_followup.scripted_capture --out .runtime/closeout-scripted`. Run `context_features.binding_diagnostics` with `--native .runtime/closeout-native --native-origin regenerated --scripted .runtime/closeout-scripted`. Use the commands in the handoff for replay timing and model installation. The machine-readable outputs record the particular files and clocks used in this run.

## Remaining genuine-artifact acceptance

Obtain the exact published `.pt`/JSON pairs for B1 and graph-only plus a saved validation capture, its policy file and reference forecast. The verification workflow is ready for those inputs. The original raw native archive is needed to repeat the census against the reviewed archive's exact run IDs and bytes. Live quality, warning rates and workstation runtime remain Youssef's responsibility, and Karim owns dashboard adoption of the documented contract.
