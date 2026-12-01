# SentinelGraph offline forecasting handoff

## Clean checkout and frozen artifacts

Use Python 3.12 for the reviewed environment. From the repository root, create an isolated environment, activate it and install the CPU wheel and test dependencies.

```text
python -m venv .venv
python -m pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.6,<3"
python -m pip install -r requirements-forecasting.txt
git worktree add --detach .runtime/k 5aacfc0932abe14120ea4b5b8bb380a8b09f7edc
```

On Windows activate with `.\.venv\Scripts\Activate.ps1`. On Linux use `. .venv/bin/activate`. Use a short checkout path on Windows and `git config core.longpaths true` if needed. Set `SG_KARIM_WORKTREE` to `.runtime/k` (PowerShell `$env:SG_KARIM_WORKTREE='.runtime/k'`; POSIX `export SG_KARIM_WORKTREE=.runtime/k`). The detached worktree supplies historical forecasting and graph inputs for the context regression suite. Runtime inference uses this checkout. Use an isolated in-repo pytest temp directory to satisfy the runtime's path containment checks.

```text
python -m pytest -m "not integration and not gpu and not station" --basetemp=.runtime/p
```

Set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` for cache-only optional encoder tests. Transformer experiments require their own `transformers` or `sentence-transformers` packages and cached encoder weights. A skipped cached-encoder smoke can be run with a populated cache. `gpu` and `station` test the original CUDA/Conda installation, and `integration` requires Qwen. The CPU workflow uses fixture bundles and never downloads model artifacts.

Obtain the original pairs from Youssef through the team's approved transfer channel. Each pair contains the unchanged Week 10 .pt and the JSON card emitted by `context_features.pipeline freeze`. Both are read locally.

```text
python -m context_features.pipeline install --context b1 --source /transfer/sg-default-b1.pt
python -m context_features.pipeline install --context none --source /transfer/sg-fallback-graph-only.pt
python -m context_features.pipeline run PATH_TO_CAPTURE --device cpu --out b1-forecast.json
python -m context_features.pipeline run PATH_TO_CAPTURE --fallback --device cpu --out graph-forecast.json
```

`--manifest` selects a differently named source card. The install target and run resolver take `--artifact-root`, then `SG_FORECAST_ARTIFACT_ROOT`, then the paths in `configs/forecasting/default.json`. An artifact root uses the configured filenames. A custom pinned profile can use `--config` on both commands. Profile paths can be absolute or checkout-relative. Installation can be repeated with identical files. Keep artifact roots on a filesystem that supports local hard links, such as NTFS or ext4, for atomic publication.

The default profile pins B1 and graph-only to their published SHA-256 values. B1 remains the default and missing B1 fails with an installation command. Use `--fallback` for the configured graph-only profile or `--context none` to choose it directly. Environments should load custom .pt files only from a trusted provider because these legacy PyTorch files serialize Python/NumPy objects. The v1.0 card carries the file digest, bundle schema, context, arm, feature mechanism, ordered static columns, encoder width, architecture, frozen thresholds, member summaries, training code, cohort and freeze time. It records each member's seed, original state SHA-256, calibration and thresholds. The file digest covers the serialized weights, statistics and the complete embedded ensemble. The manifest is checked before scoring and the runtime extractor's ordered features are checked before standardization.

For a clean-clone contract test, create fixture bundles with `python -m scripts.validation.offline_forecast_fixtures models --out .runtime/fixture-models`. Run the pipeline with `--config .runtime/fixture-models/config.json --artifact-root .runtime/fixture-models/models`. These bundles contain ten deterministic random initializations each. The genuine-model acceptance check requires both published .pt/.json pairs and a representative recorded run with its protected-resource policies. In a fresh checkout, verify both installs and compare the JSON with matching previously frozen probabilities, thresholds, disagreement and exact alerts. Repeated fixture CPU runs must match exactly. For genuine cross-device comparisons, use absolute tolerance `1e-7` for probabilities and disagreement on the same representation and require exact alerts. Report any exceptions at thresholds or with historical float16 graph caches as separate comparisons.

## Karim · dashboard input

Call the default pipeline with `--out path.json` to receive the established `sg-forecast-pipeline/1.0` schema in JSON. The former Parquet row export remains available by using a Parquet filename. The document includes the run ID, selected context, horizons `[1, 3, 5]`, completed-action clock, number of scored steps, frozen model provenance and `forecasts`. Each forecast row is keyed by `run_id`, `resource_id` and positive integer `decision_step`. For each k, columns are `p_k` for ensemble mean, `alert_k` for the frozen threshold decision, `threshold_k` for the frozen ensemble threshold, and `spread_k` for member population standard deviation. Model provenance includes architecture, arm, context, model version (installed bundle SHA-256), schema, manifest digest, training cohort, training code, freeze time, seeds and graph encoding.

```javascript
const result = await (await fetch("b1-forecast.json")).json();
if (result.schema !== "sg-forecast-pipeline/1.0") throw Error("Unsupported forecast");
const modelVersion = result.model_provenance.model_version;
const rows = result.forecasts.map(row => ({
  modelVersion, context: result.context, runId: row.run_id, resourceId: row.resource_id,
  step: row.decision_step,
  horizons: result.horizons.map(k => ({
    k, probability: row[`p_${k}`], alert: row[`alert_${k}`],
    threshold: row[`threshold_${k}`], disagreement: row[`spread_${k}`]
  }))
}));
```

## Youssef · offline evaluation of captured data

Generate forecast JSON before loading the independent outcomes. Use the exact policies that identify resources for the run. The run ID, resource ID and positive, 1-based decision step must match the independent completed-action clock. Keep each model and manifest in a separate invocation.

```text
python -m forecasting.offline_evaluation --forecast b1-a.json b1-b.json --labels VERIFIED/labels.jsonl --outcomes VERIFIED/outcomes.jsonl --out b1-evaluation.json
python -m forecasting.offline_evaluation --predictions frozen.parquet --provenance model.json --labels independent.parquet --cluster group_id --out evaluation.json
```

The outputs of `outcome_verification.batch` already supply step labels and resource onset metadata. A separately constructed label Parquet uses the same three-key identity and these fields.

| Field | Requirement |
|---|---|
| `eligible` | Boolean verifier eligibility for the resource prefix |
| `outcome` | Batch verifier outcome vocabulary |
| `first_compromise_step` | Certified 1-based completed-action onset, or null |
| `y_1`, `y_3`, `y_5` | 0, 1 or null; null preserves unknown or right-censored rows |
| `censor_1`, `censor_3`, `censor_5` | Optional verifier reason for each null horizon |
| `onset_status`, `onset_interval`, `verified_through_step` | Optional resource summary from the verifier. Interval endpoints are inclusive and do not designate an exact onset |
| `family`, `cohort`, `group_id` | Optional cohort metadata. Add these to labels for breakdowns. `group_id` is required for group bootstrap |

A label at step t predicts a first compromise in `(t, t+k]`. Exclude rows at and after certified onset from classification. The first qualifying warning is the earliest frozen alert in that interval when viewed from the onset, `1 <= onset - t <= k`. Lead time is `onset - t` completed actions. Coverage uses all certified run/resource incidents, with a separate denominator for incidents with an eligible pre-onset forecast opportunity. Missed-compromise rate is one minus certified coverage. Too-early alerts are counted separately, and count as false alarms if their horizon is known negative. False alarms per run divide known-negative alerts by runs with at least one evaluable horizon row. Post-onset alerts and indeterminate alerts have their own counts. Interval-only and unknown onsets do not enter exact lead time or certified coverage. Only independently verified binary horizons contribute to classification. AP is stepwise average precision, AUROC requires both classes, and undefined rates are null. The seeded 95% percentile intervals resample complete runs or whole scenario groups with replacement and report the number of defined bootstrap draws.

## Youssef · latency on saved traces

```text
python -m context_features.offline_benchmark --device cpu --workload recorded_live_replay run-a PATH_TO_CAPTURE/events.jsonl --policies PATH_TO_POLICIES --synthetic 165 --synthetic 330 --synthetic 662 --repeats 34 --warmup 3 --scratch .runtime/bench-run --out timing.json
```

For CUDA use `--device cuda:0` in the designated environment and install `nvidia-ml-py` for GPU utilization sampling when available. Use unique output and scratch paths. A timing document has schema `sg-forecast-latency/1.0` and records the model, system, experiment settings and trace digest. The startup samples report event loading, normalization, and incremental run initialization. The decision samples identify the step, prefix and trace event counts, nodes and edges, and contain `phases_ms`. The phases include prefix construction, its incremental update and snapshot components, a separately timed reference prefix, static and B1 features, graph encoding, row assembly, model input packing, ensemble inference, calibration and projection, JSON serialization and total. Each phase reports the mean, median, p95 with 20 or more samples and p99 with 100 or more samples. CPU utilization is in units of one logical core, and sampled process RSS includes the loaded stack. GPU allocation and utilization are null when unavailable. Total per step is a direct synchronized incremental-prefix-to-JSON measurement on a loaded model. It excludes startup and the separately timed reference rebuild. Each measured prefix is checked against the reference graph. The benchmark does not instrument a live monitor.
