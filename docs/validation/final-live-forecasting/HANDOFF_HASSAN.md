# Technical handoff for Hassan: clean-clone loading, offline harness and shared contracts

Your harness was not on the remote when this was written (`origin/main` = `9d50d34`, no other branch). The artifacts
below therefore use the repository's existing contracts (`sg-forecast-bundle/1.0`, `sg-forecast-review-input/0.1`,
`sg-batch-verification/0.1` labels). Where no contract existed, a new one is defined in a form that an adapter can
map 1:1. **Nothing here needs the live Qwen workstation.** Every file is offline and was produced from preserved
captures.

## 1. Model artifacts (clean clone)

- Package: `sg-forecast-bundles-final.zip` (8,485,642 B, SHA-256
  `addc8ff735d93929c6732a3cdfd2bf8280583cd92d4a56d484189f9e7592d9b8`). It holds the two bundles, their cards,
  `MANIFEST.json` and `VERIFY.md`. It is held locally at `.runtime/sg/flv/model-package/` and in the evidence backup.
  It is not uploaded: ask Youssef for a copy, or approve a private release asset.
- Manifest (no weights) in the repository: [`model-manifest.json`](model-manifest.json), schema
  `sg-forecast-bundle-manifest/1.0`.
- Install: copy the four files to `<clone>/.runtime/forecasting/models/` (the paths come from
  `configs/forecasting/default.json`). `context_features.pipeline.load_bundle` refuses a bundle whose SHA-256 differs
  from its card.

| Bundle | SHA-256 | Arm / cohort | Members | Static columns | Thresholds k=1/3/5 |
|---|---|---|---|---|---|
| `sg-default-b1.pt` | `79692c8274d1b6cd2c4ab9a5afafbbbf034cd60ff047624ad5a66f0b6c5b4978` | G-B1 / hn-train, 25 epochs | seeds 7–16 | 122 = 117 + 5 B1 | 0.344071 / 0.219553 / 0.108483 |
| `sg-fallback-graph-only.pt` | `de5b0b37f899cf47ce8fcf06afca6d872f8a457167e3c235cc818ae8122c05cb` | G / hn-train, 25 epochs | seeds 7–16 | 117 | 0.038066 / 0.069352 / 0.108829 |

Checks that passed for both bundles (`package_model.py`, with the result in the manifest's `checks`):

- the SHA-256 equals the card and the pre-registered hash;
- each of the 10 members' weights equals its training `state.pt` tensor for tensor;
- each member's `state_sha256` equals the SHA-256 of its `state.pt`;
- each member's Platt coefficients and thresholds equal its training `summary.json`;
- `static_columns` equals what the current `fasttrain.static_block` produces on a real live run (SHA-256 of the column
  list is in the manifest);
- the current pipeline (`rgcn-encoding/2`) loads the bundle and scores a live run.

Training provenance: Karim code `5aacfc0` (clean), trainer `fast-train/1`, deterministic, CUDA, frozen on 30 Nov
(18:29 for B1, 18:08 for graph only).

## 2. Contracts

**Forecast predictions** (`data/predictions.parquet`): one row per `run_id, decision_step, resource_id, model`, at
every decision step, including steps after onset.

| Column | Meaning |
|---|---|
| `model` | `b1` or `graph` |
| `p_1`, `p_3`, `p_5` | mean of the 10 calibrated members, horizon-projected (p_1 ≤ p_3 ≤ p_5) |
| `alert_k` | p_k ≥ `threshold_k`, the bundle's frozen mean member threshold |
| `spread_k` | population SD across the members (your disagreement rule) |
| `context` | pipeline context |

The member predictions (per seed) are in the git-ignored `.runtime/sg/flv/data/members.parquet`. They have the
columns of `sg-forecast-review-input/0.1`, so `context_features.pipeline.export_review_input` writes them in your
review format unchanged.

**Independent outcome labels and horizon eligibility** (`data/rows.parquet`, from `outcome_verification.batch`
`labels.jsonl` + `outcomes.jsonl`):

- keys `run_id, decision_step, resource_id`, plus `cohort, group, family, experiment_id, replicate, resource_type`;
- `status` (`verified_compromise`, `verified_safe`, `unknown`), `onset_status` (`certified`, `interval`, null),
  `first_compromise_step`, `onset_lo`, `onset_hi`;
- `eligible`: false means *excluded* (`exclusion = "already compromised"`);
- `y_k` ∈ {0, 1, null} and `censor_k` ∈ {`beyond verified coverage`, `unknown outcome`, `onset unknown`, null}. A row
  enters horizon k iff `y_k` is not null;
- `audit_outcome`, `audit_step`, `audit_agrees_k`: the independent `audit.py` cross-check, never a label.

**Timing records** (`sg-live-overhead-benchmark/1.0`, `sg-scale-benchmark/1.0`):

- **Session** (`bench/live/sessions.jsonl`): `rep, warmup, config, condition, session, run_id, status, wall_s, cpu_s,
  rss_peak_mib, peak_wset_mib, llm_s, llm_requests, logging_s, ledger_s, events, hook_s, normalise_s, graph_s,
  features_s, b1_s, model_s, serialise_s`.
- **Step** (`steps.jsonl`, `scale/steps.csv`): `step, nodes, edges` and the per-stage seconds.
- **Summaries** report `n, median, mean, p95, p99, max`, the same statistics as `sg-pipeline-benchmark/0.2`. p95 is
  reported only with n ≥ 20 and p99 only with n ≥ 100.

**Evaluation outputs** (`results/metrics.csv`): one row per `set, model, k`:

- `n, positives, negatives, prevalence, ap, auroc, precision, recall, f1, fpr, tp, fp, fn, tn, alerts, threshold, runs,
  families, censored_rows, excluded_rows`;
- `<stat>_fam_lo/hi`, `<stat>_run_lo/hi`: 95 % percentile bootstrap over scenario families and over runs (B = 2,000,
  seed 20261201);
- `diff_<stat>_*`: paired B1 − graph.

## 3. Reproduce on a clean clone (offline)

```text
# data root with the preserved captures: hfl/, w8-live/ (restore them from the evidence backup)
python experiments/final_live_forecasting/cohorts.py verify    --sg <sg> --out <flv>
python experiments/final_live_forecasting/cohorts.py inventory --sg <sg> --archive <outputs> --out <flv>
python experiments/final_live_forecasting/cohorts.py dataset   --sg <sg> --out <flv>
python experiments/final_live_forecasting/score.py    --out <flv> --device cuda        # bundles installed as in §1
python experiments/final_live_forecasting/evaluate.py --data <flv>/data --out <results>
pytest tests/final_live_forecasting
```

`score.py` refuses a bundle whose hash differs from `analysis_plan.json`. On this workstation the B1 member
predictions equal those of your final evaluator exactly (max |Δp| = 0 over 64,140 member rows).

## 4. Items for you (not changed here)

1. **Native-fixture B1 diagnosis.** On live traces B1 is non-zero on 5,715 of 13,235 rows (43 %), but the bundle's
   scores collapse to about 10⁻⁵–10⁻². No live positive reaches a frozen threshold (see `REPORT.md` §3). The same
   out-of-distribution effect probably explains the silent native cohort, so a feature-distribution comparison
   (hn-train vs native vs live) is the natural first check in your offline harness.
2. **Regression tests to adopt:**
   - `score.py`: bundle hash pinning, the label-free input frame, and prediction keys equal to the label keys;
   - `tests/final_live_forecasting` (the early-warning rules and the tiling transform).
3. **Contract gaps:**
   - `configs/forecasting/default.json` has `fallback` but no code reads it (audit §8.6);
   - bundles have no CI-fetchable location.
