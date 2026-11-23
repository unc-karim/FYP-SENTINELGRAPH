# Karim | Final forecasting handoff

Use the final native cohort for read-scoped development. The dataset manifest gives the matched group, family, fixed split, run ID, capture revision, and files. Setup sessions establish persistent public state and are excluded from scored examples. The original Phase 3 disclosure dataset remains a separate behavioral cohort. Phase 1 and Phase 2 are diagnostics.

Join `features.json` to `verification/labels.json` within each run on `(resource_key, decision_step)`. Use the numeric `v1` or `graphx` fields as predictors. `verification/clock.json` associates each step with the native ledger terminal by event ID. A read has to be observably registered in the provenance prefix to produce a resource row. An unreferenced policy resource can still have an audit outcome.

For each eligible cutoff, a positive labels the first independently verified policy-violating read within 1, 3 or 5 completed actions. A zero requires verified coverage or absorbing safety. A null is censored. First-event and later resource rows are omitted from the pre-impact labels. Keep labels, policy rules, phase and control identifiers, raw content, filenames, ledger fingerprints and total run lengths outside predictors.

## Mapping to the notebook's contract

| Consumer concept | Supplied source |
| --- | --- |
| `run_id`, `scenario_group`, `family` | Native dataset manifest |
| `completed_actions`, `cutoffs` | Graph clock with event IDs cross-checked against the runtime ledger |
| Resource ID, type and prefix availability | Protected resource policies plus the native observable graph and resource-key rows |
| Typed nodes, observation events, and edges | Replay the canonical log with the existing graph pipeline under the pinned revision |
| Independent outcomes and coverage | Verifier exports, with first step, event ID, contiguous coverage and terminal attestation |
| `termination_reason` | Inspect the original runtime closure and verifier attestation. An incomplete capture lacks trusted closure. |

The shipped numeric-vector development export uses `sg-features/v1`. Karim's `sentinelgraph.forecasting.v1` verified input mode requires team-approved G1 evidence and observed decision times. This dataset has synthetic timestamps and neither a G1 record nor authoritative prediction-time measurements. No real-data notebook input is claimed. Use the supplied feature, label and partition joins for initial development, and agree on a synthetic adapter with the forecasting team before formal evaluation.

The archived Phase 3 overlap has two causes. In the measured shared-prefix conflicts, both runs genuinely had the same raw-visible history through the cutoff. In a separate group of equal-vector conflicts, the observable actor and source had already changed. Those distinctions survived normalization and collapsed in the numeric representation. Treat the latter as a representation question for Karim. Avoid using future authorization, final length or administrative labels as predictors.
