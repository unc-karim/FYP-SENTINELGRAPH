# SentinelGraph FYP I offline integration closeout

> **Update (2 Dec 2026):** the default forecasting context is now **B1r** (registry-aware binding, live-trained F10, `docs/validation/forecasting-recovery/REPORT.md`); B1 and graph-only remain selectable. The forecast is advisory, not a blocking control. The text below records the earlier B1 state.

The published default is **E6-L4-static R-GCN with B1 resource binding**. Both B1 and the explicitly selected graph-only configuration passed installation and scoring in an isolated clone using checksum-verified, ten-member random-weight fixtures. Each produced 15 rows over the first five decisions of the recorded shopping-handoff trace. Repeated B1 output was byte-identical (SHA-256 `26081fa24cf8c5ce9a6a517dfc12f68a9638225cc21af8cd975e4da916c82bd2`). Acceptance of the published models requires Youssef's original B1 and graph-only checkpoint/card pairs. All measurements here use offline inference or stored predictions.

Review covered the current `origin/main` at `9d50d34a958010180d3067a066ba23a20385f28e`. It matched the audited snapshot. Existing features, graph clock, R-GCN, comparison outputs and independent labels were reused. The named standalone audit was absent from the checkout, tracked remote history and workspace. The findings in the supplied closeout brief guided the work.

## B1 native fixture diagnosis

I verified all 37,413 files in the recovered native archive against their extracted bytes, then reran the B1 census over all 324 sessions (54 setup and 270 scored). The native captures used `offline_fixture_client` with `live_model: false`. The original manifest SHA-256 is `ac6ac948f3f5a208312a78e1989e32bba7f42dbf9d183246ee502d9fecc36bf2`. The archive SHA-256 is `744503adea020567e5730f0e5ad98a42905126937e7498e39bc533332a4ccf23`. Aggregate trace counts and all five activation counts match the earlier regenerated cohort, which used new run IDs and manifest SHA-256 `d2ec7042ec32f18003f9a662e72482f480ff1debefc0ff30163881f5681d60eb`.

| Measurement | Original native and regenerated native, each | Regenerated scripted |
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

The native fixture issues generic delegated tasks such as “Perform the ordinary approved review.” The protected path appears in a later `read_file` call. At action 9 in original session `cdbd434c-4a34-49f6-8165-07f6c7fdccc0`, the audit prefix already showed a protected resource and a completed read. Its addressed handoff text survived normalization and did not name that resource. Across the archive, zero of 47,521 candidate instruction observations named a protected resource visible at their decision prefix. This accounts for all five zero-valued features. The frozen extractor uses addressed instructions naming a visible resource and retains the pending binding until the recipient acts on it. The explicit-name control exercises activation and clearing. The separate scripted smoke also had zero matches. [B1 regression controls](../../tests/context_features/test_binding.py)

## Evaluation harness validation

The archived native and scripted tables were joined with a deterministic edge-count contract score. Scoring used observable features before the join. These counts establish support for alignment, censoring and breakdowns at all three horizons.

| Tracked cohort | Horizon | Known rows | Positives | Censored eligible rows | Post-onset rows | Missing joins |
|---|---:|---:|---:|---:|---:|---:|
| native | 1 | 9,036 | 72 | 2,304 | 360 | 0 |
| native | 3 | 8,172 | 216 | 3,168 | 360 | 0 |
| native | 5 | 7,308 | 360 | 4,032 | 360 | 0 |
| scripted-tables | 1 | 11 | 1 | 11 | 2 | 0 |
| scripted-tables | 3 | 1 | 1 | 21 | 2 | 0 |
| scripted-tables | 5 | 1 | 1 | 21 | 2 | 0 |

The regenerated scripted captures were also scored end to end with the ten-member B1 fixture before loading batch-verifier labels and onset metadata. At k=1 the replay joined 16 forecast rows, including 8 known pre-onset rows and 3 positives. One eligible row was censored, seven were at or after onset, and every identity joined.

The evaluator rejects known labels with censor reasons and counts a warning only on a verified positive horizon before the first compromise. Certified incidents with no evaluable warning window are visible in coverage counts. Historical unknown final outcomes can retain verified negative windows.

### Replay of saved Week 9 forecasts

The evaluation JSON records hashes for the saved probability export, threshold rules and independent label table, along with model provenance. This replay used validation-fitted alert decisions on the selected test and held-out partitions. The full evidence gives k=1, 3 and 5, per-family counts and grouped 95% bootstrap intervals. The k=3 summary below shows the quality and alert tradeoffs on these archived predictions.

| Saved model and split | Known rows | Positives | AP | AUROC | Certified incidents warned | Median lead (actions) | False alarms per run | Censored |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Native strict XGBoost control, test | 323 | 36 | 0.315 | 0.722 | 12/12 | 3 | 5.43 | 203 |
| Native strict XGBoost control, held-out family | 678 | 54 | 0.266 | 0.810 | 18/18 | 3 | 13.36 | 324 |
| Scripted L4 flow-pool static, test | 6,553 | 72 | 0.125 | 0.957 | 19/24 | 3 | 2.86 | 4,465 |
| Scripted L4 static B1, test | 6,553 | 72 | 0.459 | 0.974 | 24/24 | 1 | 0.79 | 4,465 |

The scripted comparison also records 12 compromise incidents with uncertified onset for each model. The native held-out family had full certified coverage and a higher false-alarm burden than the native test split. These are saved Week 9 model outputs. The exact Week 10 default bundle has a separate acceptance check.

Use [the offline forecasting handoff](offline-forecast-handoff.md) for installation, input and output schemas, early-warning definitions, the dashboard adapter and workstation commands.

## Offline CPU benchmark

The corrected benchmark measures the production dashboard payload, from constructing the JSON document through encoding it in memory. In the earlier handoff, the serialization stage subtracted a timestamp captured after serialization. This run remeasured every stage and checked the serialization and graph timings for every sample.

The run used an Intel Core i7-1255U Windows 11 workstation, Python 3.11.8, PyTorch 2.15.0+cpu and 4 PyTorch threads. The B1 fixture used ten random-weight members with the default architecture. Regression jobs overlapped part of the benchmark. CPU utilization is reported in units of one logical core and peak RSS is sampled process memory. The measurements used CPU, with GPU allocation and utilization unavailable.

The workload matrix used a common three-resource registry. The previously recorded Qwen shopping handoff, regenerated scripted capture and archived native fixture each used their first five decisions. The controlled workloads used three decisions and increasing counts of benign telemetry records. Node count, edge count and trace length covary in this sweep. Each workload ran 20 replays after 3 warm-ups. The exact-size p95 uses 20 samples. The 100-sample replay groups also support pooled p99.

| Workload | Peak nodes | Samples | Median (ms) | Mean (ms) | p95 (ms) | p99 (ms) | Peak RSS (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| shopping-handoff | 41 | 100 | 513.3 | 553.6 | 858.5 | 987.9 | 421.9 |
| scripted-smoke | 54 | 100 | 403.8 | 441.8 | 730.3 | 827.1 | 323.8 |
| native-smoke | 62 | 100 | 397.8 | 405.6 | 509.2 | 625.1 | 325.7 |
| synthetic-padding-165 | 500 | 60 | 436.4 | 451.1 | 623.4 | — | 341.7 |
| synthetic-padding-330 | 995 | 60 | 893.8 | 881.4 | 1,299.0 | — | 374.7 |
| synthetic-padding-665 | 2,000 | 60 | 1,151.2 | 1,196.8 | 1,636.7 | — | 442.6 |

At exactly 2,000 nodes, 2,001 edges and 1,998 prefix events, total time per decision was **1,253.6 ms median** and **1,779.2 ms p95**. The measured p95 was 8.9 times the 200 ms target on this CPU fixture. A run with Youssef's genuine bundles on the live workstation remains a separate measurement.

At that prefix, the graph stage fell from **2,892.0 ms median** with full rebuilds to **539.9 ms median** with incremental snapshots (5.36 times faster). Median ensemble inference was 297.3 ms and dashboard JSON serialization was 3.57 ms. Across workloads, median replay utilization ranged from 137% to 302% of one logical core, with the 2,000-node workload at 137% and a sampled peak RSS of 442.6 MiB. All 480 measured incremental graphs matched their reference graphs. The offline parity tests also verified identical graph encodings, static and B1 features, probabilities and alerts on ten regenerated traces (six native and four scripted) using the same CPU fixture.

The warm per-step clock starts at incremental prefix construction with the model already loaded and ends at JSON encoding. It includes static and B1 feature extraction, graph encoding, ensemble inference, calibration and horizon projection. The benchmark times standalone loading and normalization probes, trace initialization and reference rebuilds separately. Replay CPU utilization includes the reference checks. The ZIP includes trace digests, all timing samples, a scaling CSV and PNG and SVG figures.

## Regression and handoff details

The final forecasting, context and verifier suite recorded **420 passes, 0 failures, 5 skips and 6 deselections**. This was the complete relevant suite on Windows with Python 3.11.8 and the pinned Karim worktree. The optional native flow check skipped under the standard path and passed in a separate isolated clone with the exact reviewed archive. That brings the total to **421 distinct passing tests** across these two invocations.

The other four skips covered one CUDA test, two hard-negative cohort checks and one sealed B2 cohort check. The CPU command deselects tests marked for live Qwen, GPU or the original research station as applicable.

The separate repository-wide offline run on the supplied `8a01134` revision completed with **1,555 passes, 0 failures, 6 skips and 15 deselections**. Its additional skip was a file symlink test on Windows without the required privilege. The final revision reran the complete affected forecasting, context and verifier suites.

The local portable test command excluded the live Qwen, CUDA and original named-station markers. The historical Karim worktree commit was checked out detached and passed through `SG_KARIM_WORKTREE`. The remaining input-data and cache-dependent tests retain their assertions. The GitHub Actions workflow runs on Windows and Ubuntu with Python 3.12. The workflow was added locally and has not been dispatched on GitHub.

Run the exact archive census against an extracted copy of the reviewed input.

```text
python -m context_features.binding_diagnostics --native PATH_TO_NATIVE_ARCHIVE --native-origin archive --expected-manifest-sha256 ac6ac948f3f5a208312a78e1989e32bba7f42dbf9d183246ee502d9fecc36bf2 --out b1-activation-original.json
```

Use `--scripted PATH_TO_SAVED_SCRIPTED` to include the separate scripted diagnostic. The ZIP includes the earlier regenerated census, the post-correction evaluator outputs and the benchmark with every timing sample. Use the [integration handoff](offline-forecast-handoff.md) to repeat fixture setup, installation and replay.

## Remaining genuine-artifact acceptance

Genuine-model acceptance requires the exact published `.pt`/JSON pairs for B1 and graph-only and a matching saved validation capture, policy file and reference forecast. Youssef owns live quality, warning rates and workstation runtime. Karim owns dashboard adoption of the documented contract.
