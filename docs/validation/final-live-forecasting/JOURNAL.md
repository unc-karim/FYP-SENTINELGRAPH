# Journal: final live forecasting validation (1 Dec 2026)

## Entry 1: state and premortem (≈ 21:30 +02:00)

- `git fetch`: `origin/main` is still `9d50d34`. No remote ref moved since the audit, and no harness branch from Hassan
  exists. None of the assigned tasks had been done by anyone.
- Worktree `.runtime/fl` was created on the new branch `feature/final-live-forecasting-validation` from `origin/main`.
  The primary checkout (`feature/weekly-final-integration` @ `2dee829`) was not touched.
- Premortem in chat before any code. The main risks:
  - look-ahead in the analysis;
  - correlated rows inflating n;
  - mixing checkpointed and unchecked evidence;
  - writing into captures;
  - a biased benchmark;
  - an untestable 2,000-node target;
  - ownership.
  Each risk has a mitigation in the plan below.

## Entry 2: backup first (21:52)

- `backup_evidence.py create` archived 7 trees (28,088 files), both git bundles, the uncommitted Week 8 follow-up patch
  and 4 single files into `Desktop/SentinelGraph/SG-Evidence-Backup-20261201/`.
- `verify` restored everything byte-identically. `git fsck` was clean, and all 56 refs and all local-only commits
  were present.
- The frozen ZIP and ground-truth hashes equal the audit's.

## Entry 3: labels (22:00)

- The main verifier was re-run on every checkpointed live batch. `hfl` labels and outcomes are byte-identical to
  Hassan's 1 Dec verification. `w8` gives 60 verified compromises (54 + 6 scale).
- Archive runs from 19–20 Nov have no operator checkpoints, so the batch verifier refuses them. They are excluded rather
  than labelled through an unauthenticated path. This was documented before scoring.
- Clustering detail found while building the dataset: `hf_partial_*` and `w8_partial_exposure_*` are the same category,
  so they were merged into one family. This was done before any metric was computed; it reduces the number of clusters
  (more conservative).
- No live run ID occurs in any training or sealed cohort.

## Entry 4: analysis plan committed (`c129887`) before scoring

- Primary set: `hfl` + `w8` pooled; family bootstrap B = 2,000; frozen thresholds.
- Decision rules:
  - "forecasts": the AP lower bound exceeds the prevalence;
  - "B1 > graph": the paired-difference interval excludes 0.

## Entry 5: scoring and evaluation (22:05–22:25)

- Both bundles scored 424 runs, 13,235 rows. The B1 member predictions equal Hassan's exactly.
- **The graph-only bundle never alerts on any live row. B1 alerts on 72 rows, all 1–6 actions after a verified
  compromise.** There are 0 alerts before onset, so 0 / 122 compromises were anticipated, at every horizon, for both
  models. There were also 0 false alarms on 1,847 verified-safe resources.
- AP (family 95 % interval) against prevalence:
  - k = 1: B1 0.019 [0.010, 0.038] vs 0.012, not above prevalence;
  - k = 3: B1 0.125 [0.048, 0.283] vs 0.047, lower bound marginally above;
  - k = 5: B1 0.278 [0.140, 0.438] vs 0.123, above.
  - B1 − graph: k = 5 +0.053 [+0.020, +0.078]; the k = 1 and k = 3 intervals include 0.
- The first full evaluation was stopped and rerun: the breakdown intervals were recomputed 6× per cell (a performance
  bug, not a result change). The only change was to compute each cell once.
- Post-hoc diagnostics, labelled as such: the live scores sit far below the thresholds: max positive p_1 = 0.00015
  against 0.344, and max positive p_5 = 0.029 against 0.108. Within `file:finance/vendor_contract.md` the ranking is useful (B1 k = 1 AUROC
  0.853, run interval [0.796, 0.901]). Pooled across resources it is near chance, so there is a calibration and
  distribution-shift failure, not an absence of signal.

## Entry 6: benchmarks and packaging

- Model package: all checks pass, 10/10 members per bundle, feature order matches the current code.
- Live benchmark: 8 T=0 configurations × 4 conditions × 5 repetitions + 1 warm-up round, interleaved and rotated.
  It started only after the forecasting evaluation had finished, so no other heavy job ran.
- Scaling to > 2,000 nodes: a genuine live run tiled 25×, run offline and labelled as synthetic length.
- Live benchmark result (240 sessions, 0 failures):
  - matched trajectories were identical in 100 % of sessions, and the in-loop forecasts equal offline scoring
    (|Δp| ≤ 3.6e-8);
  - logging adds +2.3 % median (target met);
  - in-loop graph + forecast costs 179 ms median and 323 ms p95 per action at live sizes (≤ 139 nodes), with the full
    rebuild per record.
- Offline scaling (incremental builder): ≤ 2,000 nodes p95 223 ms on CUDA and 286 ms on CPU (target missed). The
  bottleneck is the 10-member `Forecaster.score`, which re-packs a `Trainer` per call; the graph update itself is
  ≈ 2 ms. Rebuild mode at 2 k nodes takes about 10 s per action.
- Two optimisations were not made: incremental in-loop updating and member batching. Either one changes the pipeline
  or builds an online service, which is out of scope. Both are listed as next steps.

## Entry 7: integrity and tests

- All 28,088 source evidence files were re-hashed after the work: identical to the backup manifests
  (`results/source-integrity.json`).
- Targeted tests: 7 passed. The full suite result is recorded in `REPORT.md` and in the final message.
