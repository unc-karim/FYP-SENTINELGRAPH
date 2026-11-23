# Karim | Forecasting handoff

Use the Phase 3 pilot manifest for frozen train, validation, test and held-out partitions. It records the generation configuration, raw and derived file hashes, and the common group ID for siblings. Multiple cutoffs and resources from a run remain correlated. Demonstrations should count the independent groups supporting each horizon.

Join each run's `features.json` and `verification/labels.json` by `(resource_key, decision_step)`. The input vectors are `v1` or `graphx`. Step maps to `verification/clock.json` and the verifier aligns the first event ID with the completion boundary. `1` means the first known violation lies in `(t, t + k]` for 1, 3 or 5 completed actions. `0` needs a verified safe horizon or an absorbing safe close. A JSON null is censored. An absent label row for a protected resource after a verified first event is excluded from the forecasting task.

The exported numeric features omit identifiers, chosen control, study and operating policy files, full-run lengths, fingerprints, receipt content and retrospective outcome fields. The graph uses information observed by the cutoff, including recorded authorization decisions. A policy-aware experiment would need policy effective-time and provenance evidence available to the predictor before or at the cutoff, plus a separately versioned representation. The offline study policy determines labels here and stays in the audit inputs.

The report includes feature collisions with conflicting labels, genuine shared prefixes, structural differences under equal completed-action counts, near-duplicate workload comparisons and a cutoff-only average precision diagnostic against prevalence. These are diagnostic measurements, with dependent rows and a prescribed scoring direction. They leave formal model training and tests to the forecasting team.

| Milestone | Criteria |
| --- | --- |
| Pipeline validation | Replay every run, verify cutoffs and references, retain known and censored labels, and reproduce the saved output. |
| Forecasting development | Positive and negative horizons in train and validation, distinct groups and held-out families, reviewable joins and known shortcut diagnostics. |
| Research evaluation | Pre-agreed group and prevalence targets, stable independent splits, documented label collisions and sensitivity tests, and separately evaluated models. |
| Qwen generalization | Independently verified live Qwen executions and equivalent observable capabilities. |

The pilot supports development checks. `forecasting_ready=false` remains in the manifest pending a research evaluation design. Phase 2 is a separate policy diagnostic. Keep it separate in model experiments.
