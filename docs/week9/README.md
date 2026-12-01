# Hassan's Week 9 verification and forecast review

The Week 9 work was developed on `feature/week9-forecast-review` from `c77e372`,
the Week 8 closeout. The [report and presentation material](report-and-presentation.md)
contains the measured findings and the wording for the FYP handoff. The
[evaluation protocol](evaluation-protocol.md) records the primary comparison,
denominators and limits.

| Work | Verified result |
|---|---|
| Native evidence and labels | Replayed 324 sessions and regenerated 11,700 feature and label rows. An independent direct-read audit covered the 270 scored runs and 630 resource records. All 72 observed direct violations matched the archived action steps. |
| Forecast review | Built an evaluator for existing seed predictions and ran it on five locally trained XGBoost seeds. At equal review counts, the confidence method caught more errors on familiar cases, while disagreement caught more on the held-out family. |
| Evidence protection | Verified an independently approved policy, authenticated the capture with a detached signature and encrypted the history and policy samples. The two authentication paths returned the same bytes. Thirteen positive and negative checks behaved as expected. |
| Team model evaluation | Evaluated 15 original seed exports across native L4-flow, scripted L4-flow-pool-static and scripted L4-static-b1. Independent readback reproduced all 105 supplied projected metric rows. See [the team model results](team-model-results.md). |
| Final live validation | The 1 December lab capture contains 215 attempted sessions and 1,070 resource outcomes from 214 completed sessions. It detects all 65 audit compromises, with 63 exact steps and two correct intervals. See [the final live report](../validation/hassan-final/REPORT.md). |

## Evaluate one saved model configuration

Use matching `predictions_seed*.parquet` and `summary_seed*.json` files from a
single run directory, such as the prediction folder documented by Karim in
`MyDrive/sentinelgraph/dynamic-results/`. Each prediction row has `run_id`,
`decision_step`, `resource_id` and the projected `p_1`, `p_3`, `p_5` probabilities.
The tool requires a unique row identity and the same eligible row set across
seeds. It checks the training configuration, epochs, device, encoding, model
name, code identifier and context metadata wherever those fields are present.

```powershell
python -m pip install -r requirements-week9.txt
python -m forecasting.review evaluate --prediction-dir path/to/one-variant --cohort-id native-v1.1 --model-config-id chosen-variant --features path/to/features.parquet --labels path/to/labels.parquet --samples-manifest path/to/original/manifest.json --out .runtime/week9-variant
```

You can pass [a member manifest](predictions-manifest.example.json) instead of
`--prediction-dir` when the files are stored separately. The manifest can
include expected SHA-256 fingerprints for the input files. The tool fingerprints
the exact bytes it parses. Pass the original samples manifest when available
to check the context-table fingerprints recorded by the training run.

Native sample tables carry the original split and `in_hassan_export` membership.
Raw scripted tables use the splitting rules from the original training loader.
In its Python environment, prepare those tables with:

```powershell
python -m scripts.validation.week9_review_metadata --samples path/to/original-samples --out .runtime/week9-metadata
```

Use the exported `row-metadata.parquet` and `labels.parquet`. Use `--transfer`
only if the original training invocation used it. The preparation records the
loader and source fingerprints. Use the original `manifest.json` from that
samples directory for context provenance.

### Read the evaluation outputs

- `metrics.csv` gives fixed-rule results by partition, scenario family and
  current action-step range, for horizons 1, 3 and 5 and budgets 10%, 20% and 40%.
- `comparison.json` gives the primary three-action comparison at a 20% budget,
  matched review counts, paired scenario-group intervals and incident-level
  opportunities. Its equal-count comparison is an offline diagnostic.
- `review-workload.csv` includes all eligible forecasts and shows where the
  actual run-weighted workload exceeds the validation budget.
- `review-flags.parquet` contains aligned scores, alerts and review flags.
  `rules.json` records the original fit provenance, cutoffs and implementation
  fingerprints. `performance.json` records processing time and Python allocation
  peak for the evaluation.

Class accuracy uses known horizon labels. Workload includes every eligible
prediction. A run contributes equal total weight within each measured
population. Disagreement is the population standard deviation across seeds.
Confidence prioritizes probabilities closest to the same frozen alert threshold.
The measured workload can change when the distribution changes.

To apply frozen rules to another export from the same training configuration,
provide the identical training summaries and a row metadata table with keys,
`eligible`, `group_id` and `partition` (or `split`). Labels can be omitted
when the metadata already carries eligibility.

```powershell
python -m forecasting.review flag --manifest path/to/new-members.json --features path/to/row-metadata.parquet --rules .runtime/week9-variant/rules.json --out .runtime/week9-new-flags
```

An applied rule file retains the original fit fingerprints and records the
application inputs and previous rule file fingerprint. Evaluation, flagging and
metadata preparation write to a temporary directory and publish the result
once all files have been written. Every run uses a new output directory.

## Reproduce the local measurements

### Trained control

The control reused the repository's B-full XGBoost parameters, native group
split, run-weighted fitting, Platt calibration and horizon projection. It
varied the training seed from 7 to 11 and used the archived strict label rule.
Install `xgboost-cpu==3.4.1` in a local forecasting environment that has
scikit-learn. The package also carries the five saved outputs, so evaluation
can be repeated directly. [Official XGBoost installation guide](https://xgboost.readthedocs.io/en/stable/install.html#minimal-installation-cpu-only).

```powershell
python -m scripts.validation.week9_train_control --samples docs/week8/runtime-evidence/native --out .runtime/week9-control
python -m forecasting.review evaluate --manifest .runtime/week9-control/members.json --features docs/week8/runtime-evidence/native/features.parquet --labels docs/week8/runtime-evidence/native/labels.parquet --samples-manifest docs/week8/runtime-evidence/native/manifest.json --out .runtime/week9-control-evaluation
python -m scripts.validation.week9_review_benchmark --manifest .runtime/week9-control/members.json --features docs/week8/runtime-evidence/native/features.parquet --labels docs/week8/runtime-evidence/native/labels.parquet --samples-manifest docs/week8/runtime-evidence/native/manifest.json --out .runtime/week9-control-cost.json --repeats 15
```

The saved predictions cover 3,333 eligible rows for three horizons across five
seeds. An independent scalar readback checked 49,995 input values and confirmed
the means, deviations, provenance, validation budgets and primary counts.
Core post-processing ran in a median 0.195 seconds across 15 trials with Python
allocation tracing enabled. That timing covers key alignment, aggregation and
applying a frozen budget. Model fitting, prediction generation and file loading
have separate costs. [Primary comparison](evidence/control-comparison.json) ·
[Readback](evidence/control-readback.json) · [Timing](evidence/review-timing.json).

The separate size check measured 0.058 s for 3,333 rows, 0.146 s for 16,665 and
0.420 s for 56,661. Each timing includes key validation, aggregation, one frozen
budget and an output row-key check. The largest run used about 26.5 MB of traced
Python allocations in a separate call. The larger batches repeat saved
inputs with distinct keys and measure software scaling.
[Size check](evidence/review-scaling.json).

### Native archive

Verify the original native dataset using its retained manifest, then regenerate
the strict feature and label tables from a new read-only replay copy. The
independent audit reads the ZIP and verifies each record used against the
manifest. It derives observations from approved readers, exact returned-content
digests and the completed-action clock before comparing archived outcomes.

```powershell
python -m synthetic_scenarios.native_dataset verify path/to/native-final --workers 4 --check-current-contract
python -m scripts.validation.week8_forecasting_export native --dataset path/to/native-final --workers 4 --out .runtime/week9-native-tables
python -m scripts.validation.week9_native_spotcheck path/to/reviewed-native.zip --expected-manifest-sha256 ac6ac948f3f5a208312a78e1989e32bba7f42dbf9d183246ee502d9fecc36bf2 --scope cohort --features .runtime/week9-native-tables/features.parquet --labels .runtime/week9-native-tables/labels.parquet --out .runtime/week9-native-audit.json
```

The 11,700 feature and label rows match the earlier export, including all prefix
signatures. The 72, 216 and 360 positive labels for horizons 1, 3 and 5 match
the directly documented read steps. The audit preserves 126 resources from
incomplete captures as unresolved and censors their 1,872 forecast rows.
An absent direct violation establishes only what this channel observed. The
comparison with earlier outputs establishes reproducibility. [Audit](evidence/native-cohort-audit.json) ·
[Replay](evidence/native-replay.json) · [Reconciliation](evidence/reconciliation.json).

### Signature and encryption feasibility

Use the saved eight-session benchmark capture and its independently approved
policy. The prototype binds the exact checkpoint, manifest digest and approved
policy digest to an expected capture context. A public key chosen by the operator
authenticates the checkpoint. The existing checkpoint validator then supplies a
checked capture snapshot. AES-GCM round-trips both the captured evidence and
approved policy bytes. All study keys are ephemeral.

```powershell
python -m scripts.validation.week9_crypto_feasibility path/to/capture --checkpoint path/to/checkpoint.json --approved-policy path/to/approved.json --pairs 24 --repeats 200 --out .runtime/week9-crypto.json
```

Across 24 alternating pairs on 137 files, median complete capture validation
took 142.7 ms with the trusted checkpoint and 143.9 ms with the signature. The
median paired difference was +1.1 ms. Signature verification in memory took
0.140 ms. These timings include staging for the capture comparison and vary
with filesystem load. The run independently establishes the policy's digest
and retains byte-identical source files. The trust assumptions include the
capture producer, operator approval, public key and expected capture context.
[Experiment](evidence/crypto-feasibility.json) ·
[Ed25519 API](https://cryptography.io/en/50.0.0/hazmat/primitives/asymmetric/ed25519/) ·
[Authenticated encryption API](https://cryptography.io/en/50.0.0/hazmat/primitives/aead/).

## Review and handoff

Current measurements and regression summaries live under `evidence/`. Earlier
Week 9 JSON files at this level retain the measurements from the first
implementation pass. The source archive and earlier Week 8 results serve as
fixed inputs. The delivery ZIP contains the local source changes and a checked
patch. The team model evaluation is recorded in [the team model results](team-model-results.md). The report and speaking
points are ready to copy into the team documents. The fresh lab Qwen capture for
the newest receipts is complete. Its [final report](../validation/hassan-final/REPORT.md)
records 65 confirmed compromises, 960 verified-safe resource outcomes and 45
conservative unknowns. The raw capture archive is retained on the lab station
with the SHA-256 recorded in that report.

Across the targeted and forecasting regression runs, 109 distinct tests passed
and one existing flow-label test skipped because its expected local cache was
absent. Its parity assertion passed when run directly against six archived
scored runs in the replay copy. Two library environments produced matching forecast values, flags, rule
metadata and evaluation outputs. [Regression results](evidence/regression.json) ·
[Native flow parity](evidence/native-flow-parity.txt) ·
[Environment comparison](evidence/compatibility.json).
