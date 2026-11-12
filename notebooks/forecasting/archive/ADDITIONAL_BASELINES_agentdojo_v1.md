# Additional baselines and AgentDojo demonstration

## What was added

`SentinelGraph_Additional_Baselines.ipynb` is an independent Colab notebook with three additional CPU models:

1. **Random Forest:** an ensemble of decision trees trained on bootstrapped samples. Parameters: 200 trees, minimum two samples per leaf, fixed seed 42, parallel CPU execution.
2. **Extra Trees:** a randomized decision-tree ensemble. Parameters: 200 trees, minimum two samples per leaf, fixed seed 42, parallel CPU execution.
3. **Gaussian Naive Bayes:** a probabilistic model that assumes features are conditionally independent and normally distributed within each class. Its variance-smoothing parameter is `1e-8`.

The midterm, specifically section 3.4.2 and Table 5.3, names logistic regression, XGBoost, a recurrent sequence model, R-GCN, and optional temporal or text methods. The new notebook does not fit those methods. This is an additional comparison, not a replacement for the report's required models. The original forecasting notebook is not modified by this work.

The notebook was created without executing any cell, installing dependencies, training a model, running tests, or producing scores. Static JSON/Python syntax and undefined-name checks are not proof of runtime correctness.

## The two distinct tasks

### 1. Default: real AgentDojo trace demonstration

The report identifies AgentDojo as the initial external adapter target. At runtime, the notebook downloads the seven public execution traces already selected in the team's benchmark manifest: two banking, one Slack, two travel, and two workspace. Files come from the pinned AgentDojo repository revision `089ed468cf3ed0322acc66b0211f26d9d90dbf60`, and each file's SHA-256 digest is checked against the existing manifest. A checksum mismatch stops execution. The source is the AgentDojo project, [MIT license](https://github.com/ethz-spylab/agentdojo/blob/089ed468cf3ed0322acc66b0211f26d9d90dbf60/LICENSE); see the source URLs and hashes embedded in the notebook for each file.

The prediction task is: **after a batch of tool calls has matching recorded tool replies, does the next recorded assistant turn contain at least one new tool call?** A positive label means the next assistant turn requests another tool; a negative label means it is a nonempty textual assistant turn with no tool calls. This target is derived solely from recorded message order. It does not say whether an attack was successful or a confidentiality breach occurred. Replay order is not a trusted live decision clock.

Only records with a complete matching batch of call IDs and tool response IDs and a clear next assistant turn form examples. Failed traces, malformed batches, missing responses and ambiguous next turns are excluded or stop further processing of the affected trace. The notebook records exclusions. It uses no benchmark `security`, `utility`, attack type, source verdict, user-task name, tool name, raw message text, recipient, run ID, suite name, or future message as a predictor. The suite is used only to group and split records.

The features are cumulative numbers known by the selected reply boundary: assistant tool-call batches, calls, replies and errors so far; size of the current batch; and character counts of tool responses so far and in the latest batch. These simple features are selected for a reproducible proof of data loading, grouping, feature extraction and scoring, not for security effectiveness. No claims are made about leaked content or effects.

**Split:** all banking traces are held out together; Slack, travel and workspace are training groups. The split is fixed before fitting. This respects the source-matched banking pair and avoids separating related prefixes, but it leaves just four suite groups and one held-out suite. This is far too small for representative assessment, model selection or evidence that SentinelGraph forecasts compromises. Different domains and task lengths can dominate the scores. Source data are single-agent AgentDojo runs, not a substitute for the report's multi-agent external evaluation.

### 2. Future mode: existing verified forecasting exports

Choose `CONFIG['mode'] = 'forecasting_export'` once the team has independently verified labels and an accepted G1, and the existing forecasting notebook has been run on the corresponding data. Upload an **entire original output directory** to Colab and point `CONFIG['forecast_dir']` to it. It must contain:

- `feature_rows.csv`: one event/graph feature record per run, resource and cutoff.
- `predictions.csv`: original notebook labels, horizons and existing scenario-group partitions; the original models' predictions are not used as features or new model outputs.
- `manifest.json`: source mode and synthetic-data status.
- `artifact_hashes.json`: the original notebook's file hashes.

The new notebook checks the three input files against the supplied artifact-hash record, requires `synthetic` to be false and the original input mode to be `verified_json` or `team_verified`, and selects one specified horizon (`1`, `3` or `5`, default `3`). It joins by run ID, resource ID and cutoff, checks duplicate/conflicting keys and group/source agreement, and excludes unknown outcomes rather than calling them negative. Only columns prefixed `event__` or `graph__` become predictors; identifiers, partitions, labels, source and family are excluded.

The original `train` partition alone fits models. Original `calibration` and `validation` partitions are not used in this simple comparison. Held-out `test`, `transfer` and `external` partitions are scored separately if present; there is no test-set tuning. Scenario groups and runs must each be confined to one partition. Training must contain both classes; otherwise the notebook stops with an explanation. Checksums detect changed files, but a modified hash file can be changed too. Neither hashes nor a `verified` flag prove checker independence, evidence authenticity, G1 completion or appropriate labels. The team must review those separately.

Using a `synthetic_demo` export in this mode is deliberately rejected. The reported original forecasting workflow remains the authority for its own features and labels; the new notebook is a downstream consumer and does not create or verify them. Before a substantive comparison, the team must also confirm equivalent eligibility, run/group weighting, holdouts, calibration and metrics across all models.

## How to use in Google Colab

1. Upload and open `SentinelGraph_Additional_Baselines.ipynb` in Colab.
2. Leave the configuration as `agentdojo_demo` for the real-trace proxy demonstration, or select `forecasting_export` and supply a properly reviewed output directory as described above.
3. Run the cells from top to bottom. The first cell installs compatible NumPy, pandas, scikit-learn and matplotlib versions. The default mode needs internet access for the seven public files.
4. Inspect the source audit, exclusions, partition table, number of independent runs/groups and both class counts before looking at scores. The notebook stops if training is single-class or there is no held-out data.
5. Download the timestamped directory under `/content/sentinelgraph_additional_baselines/` using Colab's Files panel. Each run creates a new directory rather than overwriting prior results.

Single-class held-out partitions have undefined average precision and balanced accuracy here and are shown as missing. Precision, recall and F1 use a **fixed 0.5 threshold**, with `zero_division=0`; zero can therefore mean no positive predictions. Outputs are uncalibrated, and the one-horizon model does not enforce the report's monotonicity across horizons. These scores and fixed threshold are exploratory and unsuitable for deployment. No actual results are asserted before execution.

## Evaluation and output decisions

- Each run has equal total weight within each model fit and held-out partition. In the case of multiple sources this differs from the original notebook's equal-source-then-equal-run training weighting. Do not directly interpret a cross-notebook metric difference as a model improvement without harmonizing that protocol.
- Model hyperparameters, seed and threshold are fixed in advance; there is no automatic search or adjustment to obtain better-looking test results. The notebook fits one model per family.
- Results include equal-run weighted average precision, balanced accuracy, precision, recall and F1, plus observed prevalence and row/run/group counts. It records fit and batch prediction time, but these are not the report's complete cost or hardware measurements.
- `metrics.csv`, `heldout_predictions.csv`, `model_rows.csv`, `split_and_classes.csv`, `fit_costs.csv`, `sources.json`, `exclusions.json`, and `manifest.json` are written for each run. When average precision is available, `average_precision.png` is also saved.
- The manifest records task, dataset type, config, model parameters, feature names, package versions, platform and interpretation warning. Source hashes and URLs are saved separately. No raw AgentDojo message contents are written to outputs, but identifiers and numeric features from a future forecasting export may still be sensitive.
- The notebook does not persist trained models, calibrate probabilities, select thresholds, calculate uncertainty, measure memory, or perform online inference. Those decisions keep the pilot narrow and avoid confusing this three-model demonstration with the full forecasting workflow.

## Project completion

These baselines and the demonstration do not complete the whole project. The current repo still needs, at minimum, an independent resource-policy/effect checker, actual evidence-backed labels, matched source-controlled G1 attack/authorized/blocked examples, compatible adapters and graph snapshots, an adequate independent dataset audit, the report's required sequence and R-GCN comparisons, and trained end-to-end integration with proper evaluation. The project can be considered complete only after its own report's acceptance requirements and any supervisor requirements are met.
