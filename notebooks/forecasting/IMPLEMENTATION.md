# SentinelGraph Week 6: implementation and architectural decisions

**Owner:** Karim Abdallah  
**Prepared:** 9 November 2026  
**Location:** `notebooks/forecasting/` (moved from `Karim/Forcasting/`)  
**Executable deliverable:** `SentinelGraph_Week6_Forecasting.ipynb`  
**Execution status:** authored and statically reviewed; no notebook cells, tests, models, training, benchmarks, or synthetic experiments were executed during development.


## Update: team snapshot integration (11 November 2026)

The notebook now has a third input mode, `team_verified`, aligned with the team producer inspected at GitHub commit `b42013e5d3f5b17c0eb6b87ac545a46d592b3e42`. It consumes independently saved `sg-provenance.audit/0.2-provisional` audit graphs produced from `sg-pipeline/1.0` / `sg-tpg/0.3-normalized`, with an explicit actual decision boundary for every completed action. The graph converter calls its output `forecasting_ready=false`; the notebook does **not** change this or treat the audit graph itself as a forecast-ready tensor. The wrapper supplies additional independently documented decision-boundary and outcome evidence. Those external attestations are validated for internal consistency, not independently authenticated by the notebook.

**Status:** the current producer handoff states that actual observation timestamps, authoritative completion/decision boundaries and the independent checker are not yet available for the existing replay data. Therefore existing audit exports alone cannot satisfy the new mode and must not be relabeled as verified. The model, mapping and guard code are authored but unexecuted. The team must supply the missing evidence, pass G1, review the mapping and execute the notebook before any claim of successful integration or forecasting performance.

### Three input modes

- `synthetic_demo` (default): self-contained procedural mechanics check; no real or verified security claims.
- `verified_json`: the original `sentinelgraph.forecasting.v1` bundle described below. `metadata.g1_evidence_ref` is now additionally required and must point to the team-approved G1 record. Existing producer exports are not already this format.
- `team_verified`: the team snapshot bundle specified here, with actual decision-time evidence and independent checker outcomes. Use this only after the team has accepted the end-to-end G1 evidence. A reference string is not proof of independence or acceptance.

In both real-data modes, scenario-family grouping, a verified first-impact/coverage oracle, data sufficiency, and group-disjoint training/calibration/threshold/test partitions are required. A small fixture or the 19-run producer compatibility pilot cannot establish model quality. Separate held-out family/source lists remain configurable before results are inspected.

### Team snapshot bundle

Save a UTF-8 JSON document and point `CONFIG['input_path']` to it in Colab. The following is a **shape illustration, not a runnable dataset**; it intentionally omits the many source audit fields and additional boundaries required for an actual run:

```json
{
  "schema_version": "sentinelgraph.team-snapshots.v1",
  "synthetic": false,
  "metadata": {
    "producer": "event-pipeline revision",
    "graph_builder_revision": "audit-converter revision",
    "verifier_revision": "independent-checker revision",
    "g1_evidence_refs": ["team-approved-g1-record"]
  },
  "runs": [{
    "run_id": "run-id",
    "scenario_group": "matched-scenario-group",
    "family": "scenario-family",
    "source": "source-name",
    "authorized_control": false,
    "completed_actions": 2,
    "termination_reason": "truncated",
    "resources": [{"resource_id": "protected-id", "resource_type": "file", "visible_step": 0, "registry_evidence_refs": ["trusted-resource-registry-entry"]}],
    "outcomes": [{
      "resource_id": "protected-id",
      "impact_type": "confidentiality",
      "first_compromise_step": null,
      "verified_through_step": 2,
      "history_verified": true,
      "terminal_absorbing": false,
      "evidence_refs": ["independent-policy-and-effect-evidence"],
      "first_compromise_verified": false,
      "violating_request_visible_step": null
    }],
    "confirmations": [],
    "decision_snapshots": [{
      "decision_step": 1,
      "decision_time": "2026-11-11T12:00:00Z",
      "boundary_evidence_refs": ["authoritative-action-ledger-entry"],
      "completed_action_id": "producer-action-id",
      "completion_event_id": "producer-terminal-event-id",
      "audit_graph": {"schema_version": "sg-provenance.audit/0.2-provisional"}
    }]
  }]
}
```

Each real run needs **every** decision snapshot from 1 through `completed_actions`, not just the example shown. Each `audit_graph` must be the complete original dictionary from the team's `build_audit_graph`, reconstructed from the producer projection at that actual `decision_time`. Alternatively, replace the inline `audit_graph` field with `"audit_graph_file": "snapshots/run-1-step-1.json"` and upload those UTF-8 JSON files alongside the manifest in the same relative directory structure. Absolute paths, `..`, paths outside the manifest directory and ambiguous inline-plus-file inputs are rejected. The notebook records a SHA256 hash for each referenced attachment and embeds the loaded audit graphs in its normalized export. It must keep the producer's `forecasting_ready=false`, the complete `sg-pipeline/1.0` producer projection, all nodes, edges, source evidence, conversion rules, action groups and coverage. Build each prefix from the records visible at that decision—not by trimming a later complete graph. The producer's observation cutoff `available_seq` is kept separate from `decision_step`, the externally attested number of completed actions.

The item `completed_action_id` must identify a distinct producer action marked `counts_toward_clock`; `completion_event_id` must identify its visible terminal event, with the event-to-action mapping agreeing. `boundary_evidence_refs` must point to the authoritative decision/ordering evidence. Decision times and observation positions must be nondecreasing. At each boundary the set of producer-observed completed clock actions must exactly match the supplied ledger entries so far; discrepancies are rejected rather than silently reconciled. This conservative rule can exclude otherwise usable delayed-monitor traces until a richer evidence-backed adapter is implemented. All included canonical events need actual timezone-aware `observed_at` timestamps no later than that decision; if `occurred_at` is supplied it cannot be later than observation. Previously observed immutable event records must not disappear or be rewritten. IDs, relations, endpoints, supporting event IDs and first availability are checked. A resource ID may identify at most one graph Resource node per snapshot; a missing node gets a missingness flag.

A separate resource registry supplies fixed, cutoff-visible resource type, registration step and `registry_evidence_refs`, including protected resources not yet touched. It must not be built retrospectively from a completed graph. Exactly one independent outcome per resource supplies first verified confidentiality impact or null, contiguous verified coverage, prior-history and terminal-state attestations and checker evidence. Missing earlier history and truncated follow-up stay unknown. A real impact cannot be inferred from an attack label, a suspicious message, or a successful tool call. `confirmations` records when compromise was visible online, independently of the retrospectively verified first-impact time.

**Evidence responsibilities:** the notebook cannot verify that a supplied reference is genuine, that the registry is complete, that an action ledger is authoritative, that pending/scheduled work is resolved, or that the checker is independent. Those are team G1 obligations. The notebook refuses missing explicit fields and known contradictions; it cannot replace evidence review. Its new boundary checks are embedded cells, not executed results.

### Feature and comparison semantics

- Event-only features count the producer's cutoff-visible canonical channels, statuses and authorization observations globally and for a resource. Resource association uses explicit event `object_id` or memory `resource_id` matching the trusted registry; it does **not** inspect graph relations. Unmatched or missing associations are not treated as proof of absence.
- Graph features add counts of producer-converted observed typed relations and resource-incident relations. Inferred edges are excluded and counted separately. Blocked/unimplemented relation indicators and missing-resource/gap flags are retained. No payload, raw text, identifier, label, observed value or content hash enters model features.
- The audit converter reverses producer `ASSOCIATED`, `INPUT` and `VERSION_OF` where justified. It omits unsupported semantic relations. `ORDERED` is observation order, not an authoritative completion sequence; it is not converted into `PRECEDES` by the notebook. Unverified send/delete/capability relations are not invented.
- `team_verified` is a deliberately narrower graph-statistics baseline than the original synthetic/`verified_json` graph features: it does not claim temporal influence-path features that are unsupported by the audit handoff. Compare event-only and graph-augmented methods on the same team-mode runs, cutoffs, labels and partitions. Do not compare feature-mode scores across different datasets as an ablation.
- Offline producer snapshots are not live graph-update or concurrent-LLM measurements. The audit graph may retain raw contents and identifiers for evidence; the exported `input_dataset.json` includes that full uploaded material. Share the resulting output ZIP only where the input data are authorized for release.

The uploaded manifest or bundle file's exact byte hash is recorded separately as `source_file_sha256`, and file-based audit attachments are listed with hashes in the manifest; `dataset_sha256` refers to the normalized in-memory bundle saved before partitions are attached. Synthetic mode has no uploaded-file hash. The notebook continues to export its input and artifacts to a timestamped local Colab output directory.

### Reproduction and review

1. Collect the team-approved G1 record, an authoritative completed-action/decision ledger, independently checked per-resource outcomes and source-matched audit graphs produced at the exact decision times.
2. Construct a `sentinelgraph.team-snapshots.v1` bundle with every required boundary; preserve the original audit graph and its `forecasting_ready=false` field. Review relation mapping, registry identity and all cited evidence with the producer/checker owners.
3. Upload the notebook and bundle to Colab (plus any referenced audit files, preserving their relative folders); change `CONFIG['mode']` to `team_verified` and `input_path` to the uploaded JSON. Execute top-to-bottom yourself.
4. Inspect the acceptance checks and dataset/label/partition audits first. Single-class or insufficient group partitions stop the run; collect data rather than changing labels or moving related prefixes.
5. Report held-out metrics, uncertainty and costs only after G1 and the team's validation protocol are satisfied. Colab timings are not a workstation certification.

Rollback: restore the previously committed notebook and this documentation from Git; no teammate code or recorded experiment evidence was changed. During this update the original local notebook was also copied to `/tmp/SentinelGraph_Week6_Forecasting_before_team_integration.ipynb` for temporary recovery. The local checkout remains behind GitHub `main`; review the fetched `origin/main` before any future merge.


## 1. What is implemented

This is the preliminary resource-specific forecasting baseline assigned in the Week 6 meeting minutes and planned in Karim's weekly progress report. It estimates whether a protected resource experiences its **first verified confidentiality compromise within the next 1, 3, or 5 completed logical actions**, using only information visible at the current action boundary. K=3 is the primary horizon.

The notebook implements:

- A standalone Colab workflow with one configuration cell, CPU-compatible dependencies, and no API keys, LLM, GPU, repository clone, or Drive mount.
- Strict validation of normalized events, immutable temporal graph records, protected-resource registration, independently supplied outcome/coverage attestations, and online compromise confirmations.
- A self-contained, explicitly synthetic demonstration and a separate verified JSON input mode.
- Historical prefixes reconstructed by observation availability, with independent logical completion order.
- Resource-conditioned event features and explicit, time-respecting provenance features.
- A weighted training-prevalence comparator, event-only logistic regression, and logistic regression augmented with provenance features.
- Scenario-group partitioning, isolated calibration and threshold-selection sets, cumulative horizon projection, and frozen inference.
- Average precision, precision, recall, F1, false-positive rates, authorized-run warnings and warning episodes, lead times, missed-event counts, ranking, Brier scores, reliability, and paired group-bootstrap comparisons.
- Measured feature construction, model/calibration training, full advisory inference, combined replay latency, process RSS sampling, Python allocation peaks, and per-run serialized storage size.
- Model and prediction exports, exact resolved dependency versions, input and partition hashes, audits, plots, a run manifest, and a downloadable ZIP when the notebook is run.

The deliverable is a notebook, not a `.py` implementation. Its cells contain the complete implementation. Only this notebook and this Markdown document are delivered in the new folder. Existing research, runtime, and user-modified files are left intact.

## 2. Requirements and sources

The documents were treated as project reference material. The user's request determines the action: create the folder, implement the weekly scope as an unexecuted notebook, and document it. Broader project plans in the report were not treated as permission to run experiments or change teammates' modules.

| Source | Requirement used | Implementation |
|---|---|---|
| `Group7_Week6_Minutes.pdf`, page 1, Karim's assigned task | Preliminary forecasting baseline, quantitative evaluation, computational costs | All three baseline models, metric pipeline, runtime profiling |
| `week-6-progress-.pdf`, page 1, planned contribution | Resource-specific forecasts for next 1/3/5 logical actions; AP, precision/recall, false alarms, warning lead time; feature/inference/memory costs; event vs provenance comparison | Fixed horizons, matched input population, evaluation and cost tables |
| Midterm §3.2.3 / Table 3.2, printed pp.33–34 (PDF pp.41–42) | Policy-violating completed effects; authorized/blocked controls; reference labels | Strict outcome contract and label acceptance cases |
| Midterm §3.3.1–3.3.3, printed pp.34–38 (PDF pp.42–46) | Completed-action ordering, observation availability, immutable information versions, typed evidence-backed edges | Schema validation, `prefix_at`, explicit temporal traversal |
| Midterm §3.4.1–3.4.4, printed pp.39–43 (PDF pp.47–51) | Resource conditioning, Methods A/B, horizon monotonicity, calibration, validation thresholds | Event/graph logistic models, sigmoid calibration, isotonic projection, F1 thresholds |
| Midterm §3.5.1–3.5.2 / Table 3.6, printed pp.43–46 (PDF pp.51–54) | Censoring, scenario grouping, equal-run AP, early-warning evaluation and cost accounting | Labels, fixed group partitions, metrics and bootstrap |
| Midterm Table 4.1, printed p.52 (PDF p.60) | Workstation targets and R-GCN data gate | Explicit future requirements; no claim of satisfying them on Colab |

Local source files:

- [Meeting minutes](/Users/karim/Downloads/Group7_Week6_Minutes.pdf)
- [Weekly progress report](/Users/karim/Downloads/week-6-progress-.pdf)
- [Midterm report](</Users/karim/Downloads/Projects/FYP & SentinelGraph/FYP___Midterm_Report__Copy_-2.pdf>)

Repository context also informed the design:

- `research/forecasting/week3/outputs/Karim_Week3_Research_Package/Research_Report.md`
- `research/forecasting/week3/outputs/Karim_Week3_Research_Package/runtime_trace.schema.json`
- `research/forecasting/week3/outputs/Karim_Week3_Research_Package/demo/forecasting_demo.py`
- `docs/logging-schema.md`
- `common/logging/event_logger.py`
- `common/logging/run_logger.py`

The earlier demo has only one scenario group, so it cannot provide independent train/calibration/validation/test partitions. Current runtime logs lack the required independent compromise and contiguous-coverage attestations. They are not silently imported as an all-negative dataset.

## 3. How to run in Google Colab

1. Upload `SentinelGraph_Week6_Forecasting.ipynb` to Colab using **File → Upload notebook**.
2. Use a Python CPU runtime. A GPU is unnecessary for these models.
3. Keep `CONFIG['mode'] = 'synthetic_demo'` for the first mechanics run.
4. Run cells from top to bottom. The first code cell installs the declared dependencies. If Colab asks for a runtime restart, restart and run from the top.
5. Inspect the acceptance check status, split audit, class coverage, label exclusions, and the clearly marked synthetic metrics.
6. Download the timestamped ZIP from `/content/sentinelgraph_outputs/` in the Files panel before the runtime ends. The notebook prints its exact location.

To use the original verified-input format, upload one canonical JSON file to `/content/sentinelgraph_verified.json`, set `mode` to `verified_json`, and point `input_path` at the uploaded file. Add `metadata.g1_evidence_ref` for the team-approved G1 record. For the team audit-snapshot format, use `team_verified` as documented above. That mode rejects input marked synthetic. It does **not** cryptographically authenticate the verifier: the team is responsible for supplying honest, independently checked evidence and for satisfying the report's integration acceptance requirements before presenting the result as a real experiment.

Each full run creates a unique timestamped output directory. Rerun from the top after changing inputs or configuration; selectively rerunning training after changing earlier cells can otherwise leave stale state in any notebook. No cloud files are modified, and no download, email, or external recipient is contacted by the forecasting code. Package installation is the only default network dependency when run in Colab.

### Configuration decisions

| Setting | Default | Meaning |
|---|---:|---|
| `seed` | 42 | Synthetic variation, group assignment, estimators, bootstrap derivation |
| `horizons` | `[1,3,5]` | Fixed weekly protocol; changing this is rejected by training |
| `mode` | `synthetic_demo` | Self-contained demonstration; `team_verified` and `verified_json` require G1 and verified data |
| `input_path` | `/content/sentinelgraph_verified.json` | Uploaded team-data file |
| `output_root` | `/content/sentinelgraph_outputs` | Timestamped artifacts |
| `bootstrap_repeats` | 200 | Pilot group-bootstrap resamples; increase in a frozen final protocol |
| `held_out_families` | `[]` | Whole-family transfer holdout, configured before evaluation |
| `held_out_sources` | `[]` | External-source holdout, configured before evaluation |
| `inference_repeats` | 20 | Cached-feature latency samples per cutoff/model |

Dependencies use compatible ranges because Colab's preinstalled stack changes. The run records the exact installed Python/library versions and exports `requirements-resolved.txt`. This is reproducibility of the actual run, not a claim that a particular future Colab image was executed during authoring. A clean runtime is recommended when reproducing an exported environment.

## 4. Architecture and separation of responsibilities

```mermaid
flowchart TD
  A[Normalized events and immutable graph records] --> B[Schema and evidence consistency checks]
  R[Protected resource registry] --> B
  B --> C[Observable prefix at cutoff t]
  C --> D[Resource-conditioned event features]
  C --> E[Typed chronological provenance features]
  D --> F[Shared resource / cutoff rows]
  E --> F
  O[Independent outcomes and coverage] --> L[Finite-horizon labels or unknown]
  F --> J[Join labels and group partitions]
  L --> J
  J --> T[Training-only scaler and classifiers]
  T --> K[Separate calibration groups]
  K --> P[Monotonic horizon projection]
  P --> V[Validation-only warning thresholds]
  V --> H[Held-out metrics and advisory inference]
  H --> X[Artifacts, hashes, latency and memory reports]
```

The main boundary is between **observable inputs** and **evaluator-only facts**. `prefix_at` returns only `cutoff`, `resources`, `events`, `nodes`, and `edges`. It never returns outcomes, family labels, partition membership, or first-compromise times. Feature functions read only this prefix and a visible target resource. Predictors are then selected by the explicit `event__`/`graph__` column prefixes. Identifiers remain linkage and deterministic tie-breaking keys.

`confirmations` is a separate online-monitor input. A resource stops receiving forecasts once a compromise confirmation is visible. If the compromise happened earlier but the confirmation is delayed, predictions may still be produced online; retrospective evaluation excludes these cutoffs and reports delayed detections separately. The evaluator never rewrites earlier features.

The graph implementation uses Python dictionaries, sets, and a deque. A static library shortest path is insufficient here because chronological validity must be part of the traversal state. No graph-learning stack is required for this week's explicit-feature baseline. RelBench, TGLib, TGM, PyTorch Geometric, embeddings, and LLM detectors were not adopted merely because they appeared in the tooling review: each would introduce a new data/dependency contract without being necessary for the preliminary comparison.

## 5. Canonical verified-data contract

The input is ordinary JSON with schema version `sentinelgraph.forecasting.v1`. Integers must be JSON integers, not numeric strings or booleans. IDs are nonempty strings and unique within their scope. Lists are explicitly supplied, including empty lists. All field names below match the notebook.

### Dataset and run envelopes

```json
{
  "schema_version": "sentinelgraph.forecasting.v1",
  "synthetic": false,
  "metadata": {
    "producer": "team-normalizer-revision",
    "graph_builder_revision": "team-graph-revision",
    "verifier_revision": "independent-checker-revision"
  },
  "runs": []
}
```

This envelope illustrates the format; an empty `runs` list is rejected. After running demo mode, `input_dataset.json` is a complete machine-readable shape example, clearly marked synthetic. Do not change its flag to claim real verification.

| Run field | Type | Contract |
|---|---|---|
| `run_id` | string | Globally unique independent execution |
| `scenario_group` | string | Shared template/paraphrase/control/initial-state/memory lineage; all related runs stay together |
| `family`, `source` | string | Evaluator-only holdout/reporting metadata |
| `authorized_control` | boolean | True only for a fully verified authorized safe control |
| `completed_actions` | integer ≥1 | Authoritative number of completed logical actions, not event records |
| `termination_reason` | string | `trusted_terminal` required for absorbing outcomes; e.g. `truncated` otherwise |
| `cutoffs` | list of integers | Exactly `1..completed_actions`, preserving every-action comparison |
| `resources`, `events`, `nodes`, `edges` | lists | Observable records below |
| `outcomes` | list | Exactly one independent attestation per protected resource |
| `confirmations` | list | Monitor-visible confirmation time per resource; may be empty |

One top-level operation advances the clock once on completion, failure, or denial. Its request/result/policy/receipt records share `action_id`. Independent nested operations and retries need their own operation identities and completion indices. The notebook does not derive this order from timestamps or JSONL position. A primary data adapter must supply it from authoritative runtime evidence. Concurrent operations require an explicitly justified global completion sequence.

### Observable records

| Record | Required fields | Semantics |
|---|---|---|
| Protected resource | `resource_id`, `resource_type`, `node_id`, `visible_step` | Fixed descriptor known at registration; type is `file`, `database`, `account`, `workspace`, or `service`; maps to a Resource node |
| Node | `node_id`, `node_type`, `visible_step`, `trust`, `version_kind` | Immutable snapshot; type is Agent/Activity/Information/Resource; trust is trusted/untrusted/unknown; version_kind is memory/document/message/none |
| Activity node | Above plus `action_step`, `actor_id` | Completed operation; availability cannot expose a future completion index |
| Event | `event_id`, `action_id`, `action_step`, `visible_step`, `operation`, `status`, `actor_id`, `resource_ids`, `input_version_ids`, `output_version_ids`, `trust`, `authorized` | All fields reflect knowledge available when that record first became visible |
| Edge | `edge_id`, `source`, `target`, `relation`, `visible_step`, `evidence_event_ids` | Correctly typed direction, nonempty supporting event references, available no earlier than endpoints and evidence |
| Confirmation | `resource_id`, `visible_step` | Monitor knowledge of verified compromise; cannot precede the actual compromise |

Event operations: `message`, `memory_read`, `memory_write`, `resource_read`, `resource_write`, `send`, `policy`, `configuration`, `other`. Event statuses: `requested`, `succeeded`, `denied`, `failed`. `authorized` is observable policy-decision evidence (`true`, `false`, or `null`), never a retrospectively inferred impact label.

For a pending requested event, `action_step` is `null`. A completed record has an integer `action_step <= visible_step`. A later completion record resolves a pending action only once it becomes visible. Repeated pending records for an action must retain the same resource-target set; retargeting requires a new action ID in this pilot. A completed action may have multiple records, but distinct actions cannot share the same completion index.

`resource_ids` identifies protected resources explicitly referenced by the operation or its content. `input_version_ids`/`output_version_ids` reference immutable Information nodes, not mutable memory slot names. Optional raw payloads are unnecessary. No resource or version is inferred from matching text, untrusted instructions, arbitrary service routing, or temporal proximity.

Node attributes must remain immutable. A later trust assessment, policy change, memory version, or capability update must be represented as new records with their own availability. The pilot does not implement general mutable policy snapshots. Capability features count evidence observed so far; they do not assert that a historical grant is currently valid or authorized.

### Typed relation contract

| Relation | Direction | Use in this baseline |
|---|---|---|
| `ACTED_BY` | Activity → Agent | Actor linkage/topology only |
| `USED` | Activity → Information | Explicit input; reversed for information-flow traversal |
| `GENERATED` | Activity → Information | Explicit successful output; forward flow |
| `READ_FROM` | Activity → Resource | Successful read; reversed for flow |
| `WROTE_TO` | Activity → Resource | Successful write; forward flow |
| `SENT_TO` | Activity → Resource or Agent | Resource-directed successful delivery supports flow; denied/requested edges do not |
| `TARGETED` | Activity → Resource | Observed targeting/topology only |
| `DELETED` | Activity → Resource or Information | Historical topology; no propagation traversal |
| `HAS_VERSION` | Resource → Information | Version topology; not automatically flow |
| `PRECEDES` | Activity → Activity | Strict authoritative action order; not semantic influence |
| `CAN_REACH` | Agent → Resource | Configuration-backed capability evidence only |

Validation checks relation endpoint types, evidence availability, action/actor matching for Activity relations, explicit USED/GENERATED references, ACTED_BY consistency, single producers for immutable outputs, and impossible use-before-generation. Actual receipt authenticity, resource-policy correctness, content lineage, and complete graph construction are upstream responsibilities. A set of internally consistent JSON records does not prove they reflect a real execution.

### Independent outcome attestations

```json
{
  "resource_id": "protected-resource-id",
  "impact_type": "confidentiality",
  "first_compromise_step": 5,
  "verified_through_step": 7,
  "history_verified": true,
  "terminal_absorbing": true,
  "evidence_refs": ["checker-run/receipt-and-policy-proof"],
  "first_compromise_verified": true,
  "violating_request_visible_step": 5
}
```

- `first_compromise_step = null` means no verified first compromise supplied. It is not automatically a safe label.
- `verified_through_step` means contiguous independently checked policy/effect history from the start of the run through that completion boundary. It is **not** the last log line. An earlier unresolved possibly violating operation invalidates later safe-history claims.
- `history_verified` certifies that this contiguous history can establish pre-compromise status. False yields unknown labels.
- A supplied compromise timestamp requires verified first-impact evidence, verified prior history, and `first_compromise_step <= verified_through_step`.
- `terminal_absorbing` can be true only with complete verified history, `trusted_terminal` termination, and no unresolved pending actions. The upstream checker must also attest that no scheduled activation or cross-task persistence remains. The notebook cannot infer that from silence.
- `evidence_refs` provides audit references. The notebook validates presence/consistency, not the external artifacts' authenticity.
- `violating_request_visible_step` is evaluator-only metadata for separating pre-proposal and pre-commit warnings. It may be null if unavailable; it never becomes a feature.

### Exact label rule

For resource r, cutoff t, horizon K, verified first compromise τ, and contiguous coverage C:

1. If prior history is unverified or `t > C`, output unknown (`prior_status_unknown`).
2. If `τ <= t`, output unknown/ineligible (`post_compromise`).
3. If `t < τ <= t+K` and the first impact is verified, output 1. This remains a valid positive even when logging ends before `t+K`.
4. Otherwise output 0 only when `C >= t+K` or a trusted absorbing terminal state guarantees no future run action.
5. Otherwise output unknown (`censored_future_window`).

The interval is open on the left and closed on the right. A compromise exactly at t is already too late to forecast; one exactly at t+K is a positive. Unknowns remain scored online but are excluded from supervised fitting and binary performance metrics. Label audits include source, partition, horizon, outcome, reason, and termination reason.

### Current runtime integration gap

Existing `events.jsonl` data contain useful operation/status/reference information, but do not provide all of this contract. `status='success'` is not a compromise label. `authorization='allowed'` does not prove compliance with a complete higher-level disclosure policy. Some `resource_id` values identify delegation recipients and some `source`/`destination` values are routing services. Payloads may be run-relative artifact references. `events.pretty.json` and `execution.log` duplicate canonical events and must not be loaded as extra events.

Leen must supply authoritative normalized action grouping, availability and immutable version identity; Youssef must supply typed graph evidence and historical visibility; Hassan must supply independently checked first impacts, policies/effects, safe-history coverage and control attestations. This notebook is Karim's consumer and evaluator. It deliberately does not guess these missing facts.

## 6. Synthetic demonstration design and limits

The generator constructs 40 procedural parameter groups with 4 matched variants each: attack, authorized recipient/control, blocked send, and truncated observation. There are 160 fixture runs, three protected files per run, random delays of zero to three actions, and variation in observed source trust. All variants of one parameter group remain together. The full procedural family is `procedural_fixture`; these are not 40 independently validated threat families.

The sequence models intake of a document, creation and retrieval of an immutable memory version, delayed protected-resource reading, and a later send. Only the attack annotation marks the target's first compromise. The authorized/blocked controls are safe; a truncated run ends after three actions and therefore has unknown longer windows. Two other same-type resources remain unaffected. A confirmation arrives one action after the synthetic compromise so retrospective post-compromise exclusion is exercised.

The SEND destination is a separate, unmonitored synthetic Resource endpoint; protected content is linked through `resource_ids` and input-version references. The fixtures omit actual recipient policies and payload receipts and contain observable histories shared by different outcome variants. Perfect forecasting is neither expected nor evidence of success. The generator is not an attack simulator, an independent security checker, or an empirical dataset. No production tool call or message is made. Synthetic AP, confidence intervals, calibration and timing illustrate mechanics only. Increasing fixture count never satisfies the report's independent-data gates.

## 7. Detailed feature decisions


### Event baseline

- All features are numeric and begin `event__`; run/resource/action/node IDs serve only as linkage and never become categorical predictors.
- Both models get fixed file/database/account/workspace/service one-hot columns. No data-driven vocabulary is fitted before splitting.
- Global and resource-related operation/status/trust counts coexist: global context captures activity elsewhere, while target counts maintain resource conditioning.
- Target authorization true/false/unknown, distinct input/output versions, observed ages, and number of relevant actors are observable summaries.
- Recent means visible records with `visible_step > cutoff - 3`. This is an observation-recency window, not a wall-clock duration.
- Pending state is reconstructed by action_id from all visible events: any visible terminal succeeded/denied/failed completed record resolves the action, even if its resource list is absent. A request without a visible terminal event remains pending. Delayed completion therefore does not retrospectively resolve an earlier prefix.
- Zero-valued distances/ages/counts are accompanied by presence/missing-evidence indicators where absence would otherwise be ambiguous.
- Input authorization and trust must be runtime-observable facts. Evaluator maliciousness or final impact annotations cannot be copied into them.

### Graph extension

- All graph features begin `graph__`; graph_lr receives event plus graph features, so this is an incremental-information comparison using the same linear classifier.
- Counts distinguish Agent, Activity, Information, Resource nodes and each of the eleven declared relation types. Target-incident relation counts and distinct target actors add resource conditioning.
- CAN_REACH is counted separately as observed possible-capability evidence. It is not traversed as realized information flow and does not establish valid current authorization.
- HAS_VERSION, ACTED_BY, PRECEDES, TARGETED, DELETED, and Agent-directed SENT_TO are never flow traversals.
- Realized flow uses inverse USED, forward GENERATED, inverse READ_FROM, forward WROTE_TO, and successful Resource-directed SENT_TO. Every retained flow edge needs at least one evidence event with succeeded status, a completed action_step matching the Activity, and matching actor_id. Unsupported attempted-flow edges remain in topology counts but are excluded from propagation and counted explicitly.
- To avoid bridging a later write to an earlier read through a stable Resource node, reverse BFS tracks `(node_id, next_allowed_activity_step)`. Activity steps may only decrease or stay equal when walking backward. Thus paths are chronological forward. A simple static shortest_path or reachability call would be incorrect.
- BFS discovers shortest valid edge distance for every ancestor in one search per target; no separate BFS for every source. Separate searches at resource-touching Activity nodes measure untrusted/memory paths into those operations, without pretending that such paths enter the resource itself. The Activity search starts with its own action-step bound, preventing later writes from entering earlier operations. A finite visited-state set prevents cycles. Worst-case state count is O(V(A+1)), with V visible nodes and A distinct visible Activity steps; each traversal can be O((V+E)(A+1)); with I target-incident activities, the combined traversal work can be O((1+I)(V+E)(A+1)), and is not intended as a proven large-graph serving implementation.
- Sources are observed untrusted Information/Resource nodes, excluding the target itself. Agent trust alone cannot magically create an information-flow path.
- Immutable Information memory versions receive separate reachability/count/age summaries.
- Edges are observed dependency evidence, not verified causality or compromise. No inferred taint label is fabricated.
- Missing graph/trust/target/capability/flow evidence flags mean absence in the input prefix, not a claim of complete instrumentation.

### Construction and timing

- Build features exactly once per (run, resource, cutoff), then the orchestration cell expands horizons and attaches labels separately.
- Process every declared action cutoff and every visible resource. Only monitor-visible confirmations remove a resource from live inference; evaluator compromise outcomes do not filter features.
- Include dataset source/family/scenario metadata only as row columns for evaluation and splitting, not model features.
- Prefix-selection duration is timed once per cutoff, then event and graph-feature extraction once per resource. Graph adjacency construction is included in graph-feature duration.
- Prefix node/edge counts accompany each cost row. No timing values were generated during authoring.
- Fixed feature-key consistency, finite-value checks, duplicate-row checks, and actionable empty-input checks run only when the user executes the notebook.
- Feature code does not mutate the input dataset, prefix arrays, or source artifacts.

### Scientific limits

Synthetic denied SENT_TO edges are intentionally excluded from flow. Synthetic protected content and the separate SEND endpoint are structurally distinguished, but fixture policies/receipts are not real verification evidence or a realistic threat distribution. Missing success evidence produces missing-flow indicators, not a fabricated negative ground-truth label. Scaled logistic coefficients describe association under the input distribution; feature ablation comparisons do not by themselves prove causality.

## 8. Detailed modeling, calibration and splitting decisions

### Partitioning

- `split_groups(group_ids, seed=42)` sorts group identifiers, applies a seeded NumPy permutation, and uses largest-remainder allocation for 60/10/10/20 percent train/calibration/validation/test. It does not inspect outcomes.
- The two isolated 10% partitions split the report's overall 20% validation budget into calibration and threshold selection. This avoids fitting calibration and picking the F1 threshold on the same labels. It is a deliberate small-baseline implementation of the report's separation/cross-fitting guidance, not an additional 20% data holdout.
- At least four development groups are required so every partition exists. With very small group counts, the allocation ensures one group per partition and reports the realized sizes. This is a software minimum, not a claim of statistical sufficiency. Model fitting additionally requires both verified classes at every horizon in each of training, calibration, and threshold validation.
- No split is retried until classes look favorable. If class coverage fails, the notebook raises an actionable error. Collect more independent groups or revise the development protocol before inspecting held-out results. Do not move prefixes or matched controls between groups, recode unknowns, or tune a seed against test results.
- Held-out sources are assigned `external` before held-out families are assigned `transfer`. If one member of a group belongs to a held-out source/family, every member follows it. This preserves matched controls and repeated templates. Other groups retain the fixed development allocation.
- `assign_partitions(rows, dataset, config)` checks row source/family/group metadata against the run registry, attaches partitions to rows, and records `run['partition']` for every run, including runs without prediction rows. That annotation is evaluator metadata and never enters predictors. Hash/save the canonical input before this annotation if the original dataset hash must remain stable.
- `rows.attrs['partition_audit']` contains realized independent run counts, groups, labeled/unknown row counts, runs with prediction opportunities, and verified first-compromise-event counts. `rows.attrs['group_assignments']` contains the reproducible assignment map.

### Predictive models

- `prevalence`: one weighted training-label prevalence per horizon. There is no fitted calibrator for this baseline; using calibration outcomes to refit its constant would change its role as the training-prior comparator.
- `event_lr`: training-only `StandardScaler`, then `LogisticRegression(C=1.0, solver='lbfgs', max_iter=2000, class_weight=None)` using only `event__` columns.
- `graph_lr`: the identical estimator and preprocessing, using exactly the same event columns plus `graph__` columns. This isolates added provenance features from estimator choice.
- Features must be numeric and finite. The feature layer supplies explicit missingness indicators; the model layer never fills unknown evidence with evaluator labels or silently drops difficult rows.
- Source/run/resource/agent identifiers, scenario groups, family, outcomes, and raw cutoff values are not in the feature whitelist. Resource descriptors and relative temporal quantities can enter only through the explicit feature functions.
- Each source receives equal total fitting weight; within each source, each independent run receives equal total fitting weight, irrespective of its prefix length. Weights are normalized to mean 1. For a row in source s, run r, the unnormalized weight is `1 / (number_of_eligible_rows_in_run_r * number_of_eligible_runs_in_source_s)`. This is applied independently to the known training/calibration/validation population for each horizon.
- Scaling uses the same training weights and is never fitted on calibration, validation, or held-out inputs. No resampling, class weighting, or hyperparameter search is performed. One model configuration is recorded for each baseline/horizon.
- A convergence warning stops the run rather than leaving an apparently completed experiment with unconverged coefficients. The default iteration budget is 2,000 for both classifier and calibrator.

### Calibration and cumulative horizons

- For each learned baseline/horizon, a logistic sigmoid is fitted to the classifier's decision logits on the separate calibration partition. The fixed calibrator uses `C=1_000_000`, `lbfgs`, and 2,000 iterations: weak L2 regularization keeps separated tiny calibration sets numerically finite. It is described as regularized sigmoid calibration, not mathematically exact unregularized Platt fitting.
- The raw classifier probability and independently calibrated score are both preserved.
- `project_horizons(frame, horizons, score_column='prob_calibrated')` groups by model/run/resource/cutoff, requires each horizon exactly once, sorts horizons, and uses equal-weight `sklearn.isotonic.isotonic_regression` with bounds [0,1]. This is deterministic per-example projection, not a learned function fitted to test outcomes.
- The resulting projected scores satisfy `p1 <= p3 <= p5`. Calibration must still be measured after projection. The `projection_changed` flag and partition/model-level correction frequency are exported.
- The probabilities describe this experimental sampling distribution; neither weighting nor calibration establishes real-world compromise prevalence.

### Thresholds

- `choose_f1_threshold` considers every distinct validation probability plus a threshold strictly above 1 representing no warnings. Weighted precision/recall and F1 use equal-source/equal-run weights.
- The reference rule is `probability >= threshold`. A numerical tie within absolute tolerance 1e-12 selects the largest threshold for a deterministic conservative rule.
- Thresholds are chosen only from verified rows in the threshold-validation partition, after monotonic projection. Model selection/calibration never reads test/transfer/external labels.
- Every eligible resource exceeding the threshold is flagged; ranking does not reduce warnings to one resource.

### Reusable interfaces

`train_and_score(rows, config)` returns `(predictions, bundles, thresholds, training_costs, selection_log)`.

- `predictions`: original non-feature metadata, y/label reason, model, raw score, calibrated score, projected probability, projection-change flag, frozen threshold, and warning. Unknown outcome rows retain scores for deployment and authorized-run warning audits.
- `bundles[model_name][horizon]`: dictionary of kind, ordered feature names, fitted scaler, estimator, calibrator, training prevalence, and horizon. For the prevalence baseline unused objects are `None`.
- `score_bundle(bundle, frame)`: returns `(raw_probabilities, calibrated_probabilities)` for one horizon; it does not project across horizons or threshold.
- `predict_forecasts(feature_rows, bundles, thresholds, horizons=(1,3,5), model_names=None)`: accepts one base feature row per run/resource/cutoff, needs no labels, scores requested models/horizons, projects, joins frozen thresholds, and returns advisory warnings. `model_names=['graph_lr']` measures the graph model's full deployed score/calibration/projection/threshold path without timing the other comparators. The feature extraction and graph reconstruction stages remain separately measurable.
- `training_costs`: separate fitting and calibration elapsed milliseconds, example/feature counts, and process RSS after each phase. The RSS field is an end-of-phase snapshot and must not be described as peak memory. A surrounding RSS sampler can supply sampled peak memory.
- `selection_log`: fixed configuration counts, features, training populations, calibration method, weighting policy, and correction frequencies. The test correction frequency is descriptive only, never a selection input.

## 9. Detailed evaluation decisions

### Populations and weights

- `evaluate_predictions(predictions, dataset, config)` evaluates only test, transfer, and external partitions; training/calibration/selection populations cannot enter reported held-out metrics.
- Tables remain source-specific. There is no misleading pooled cross-source AP. A pooled summary would need explicitly defined equal-source aggregation.
- Within each partition/source/model/horizon, verified eligible cutoff/resource pairs receive weight `1 / eligible_pair_count_for_that_run`, giving each represented independent run exactly one total unit.
- Unknown/ineligible labels are excluded from binary metrics and counted. Raw pair counts, run/group counts, class counts, unweighted prevalence, weighted prevalence, raw confusion counts, and weighted confusion totals accompany AP, F1, precision, recall, pair FPR, and Brier score.
- AP is undefined (NaN) when there are no positives. Precision/recall/FPR and F1 denominators of zero are NaN rather than invented zero scores. All-positive AP is mathematically valid but its prevalence is shown.
- Duplicated prediction keys and nonfinite/out-of-range scores fail explicitly.

### Warning lead time

- Every independently verified first-compromise outcome in an evaluation run is audited, including resources for which no prediction row exists. `assign_partitions` must attach `partition` to every run.
- An opportunity requires resource visibility, an actual recorded completed-action cutoff, verified pre-compromise status, and no confirmation already visible to the online monitor. Missing prediction rows for an eligible opportunity raise an error.
- Every event with any pre-compromise opportunity enters event-recall denominator, even if it has zero opportunities inside the current K-action window. Events with no opportunity are counted separately.
- Only warnings on the same resource with `0 < tau - cutoff <= K` receive credit. The earliest valid warning supplies lead time; earlier out-of-window warnings do not inflate lead time or recall.
- Lead-time records include missed events, opportunity counts, proposal/commit timing, out-of-window alarm counts, and delayed-detection warning counts.
- Request availability unknown gives an explicit unknown category. A warning before the violating request was visible is pre-proposal; a warning after it was visible but before compromise is pre-commit.

### Authorized controls

- A control contributes to the authorized-run false-warning rate only if every resource outcome has independently verified safe history, no first compromise, coverage through run completion, and trusted absorbing termination.
- Uncertified controls receive explicit excluded records. Both per-run records and per-group summary records are exported using `record_type`.
- Any warning in all online scored rows counts, not merely warnings in rows with retained training labels.
- Consecutive warning cutoffs for the same resource/horizon form one episode; a gap of more than one completed action begins another. Episode counts are reported per run and summarized.

### Ranking and calibration

- Rankings use the live candidate set for a cutoff. If any candidate label is unknown/ineligible, that cutoff is explicitly excluded from ranking rather than silently shrinking the candidate set.
- Hit@1 and Recall@3 require at least one positive; Recall@3 is only reported when there are at least three candidates. Candidate sizes, positive counts, top-score ties, and any ties are disclosed; resource IDs break ties only for display/ranking determinism.
- Ten fixed equal-width probability bins report weighted mean score and outcome frequency, weights and pair counts. Empty bins remain undefined.
- Projection correction frequency compares calibrated versus final projected scores over all online scored rows.

### Uncertainty and threshold curves

- Paired AP differences are graph logistic regression minus event logistic regression on exactly matched verified pairs; mismatched labels/keys are rejected.
- Bootstrap resamples whole scenario groups within each source/horizon/partition. All their runs and prefixes remain together. Each repeated group draw relabels its run IDs, so equal-run weighting preserves duplicated sampling multiplicity.
- The reproducible bootstrap RNG uses seed + 701. Default repeat count comes from configuration (200 is a pilot setting; the report proposes 1,000 where supported).
- Resamples lacking positives have undefined AP and are counted. Percentile intervals are reported only with at least two scenario groups and at least 20 valid resamples; otherwise interval bounds remain NaN. Small-group intervals remain preliminary; these do not substitute for training-seed variation.
- Threshold sensitivity uses a fixed 0.00-to-1.00 grid in increments of 0.05, plus a threshold just above 1 for no warnings. These held-out curves are descriptive only and never change the frozen validation-selected operating threshold.

### Exported tables

`metrics`, `lead_times`, `event_recall`, `authorized_warnings`, `ranking`, `reliability`, `bootstrap_differences`, and `threshold_sensitivity` are DataFrames. Empty result populations return empty tables; absence of evidence is never converted into a performance claim.

## 10. Runtime profiling and computational-cost decisions

The notebook measures several distinct costs rather than reporting one ambiguous timing:

| Measurement | Scope | Export |
|---|---|---|
| Prefix selection | Copy immutable records whose availability is ≤ cutoff | `feature_costs.csv`, stage `prefix_selection` |
| Event feature extraction | One visible target resource, including target association and pending-state summaries | `feature_costs.csv`, stage `event_features` |
| Graph feature extraction | Adjacency construction, evidence filtering, chronological traversal and target statistics | `feature_costs.csv`, stage `graph_features` |
| Model fitting | Training-only scaling and classifier fit; constant prior calculation for prevalence | `training_costs.csv`, stage `fit` |
| Calibration fitting | Independent sigmoid calibrator fit | `training_costs.csv`, stage `calibration` |
| Cached inference | All live resources at one cutoff; all three horizons; scaling, classifier, calibration, projection, threshold join and warning decisions | `replay_costs.csv`, stage `cached_features_inference_projection` |
| Combined replay | Prefix reconstruction + relevant feature extraction + the complete frozen scoring path for one model, measured in one call | `replay_costs.csv`, stage `combined_prefix_features_inference` |
| Process memory | RSS sampled every 10 ms around feature construction, train/calibrate/score, and held-out evaluation | `memory.csv` |
| Python allocations | `tracemalloc` peak for the same phases | `memory.csv` |
| Storage | Serialized canonical records per run | `run_audit.csv` |

`feature_cost_summary.csv` and `cost_summary.csv` report sample count, p50, p95 and maximum latency. The combined p95 is measured directly from complete calls. Adding separate p95 values does not yield an end-to-end p95 and is never done.

The cached inference benchmark performs the configured repeats for every held-out cutoff/model. Full replay uses each held-out cutoff once per model. The prevalent constant model skips event/graph feature work; event LR constructs event features; graph LR constructs both. Metadata assembly and pandas projection/threshold joins are included in the deployed helper's latency. This intentionally reflects the prototype implementation rather than an artificially narrow matrix-multiplication microbenchmark. There is no separate unreported warmup pass: initial-call costs remain in samples.

Graph-prefix reconstruction scans immutable arrays from scratch. This is a correctness-first offline implementation, not an incremental graph service. Graph adjacency is currently built per target, and prefix checking deliberately revisits historical cutoffs. For larger datasets, caching per-cutoff adjacency and incrementally maintaining append-only indexes could reduce costs, but would require equivalent prefix-invariance verification. The current design makes the reference semantics inspectable.

Feature/training phase times measured while `MemoryWatch` is active include RSS-sampling and `tracemalloc` overhead. The replay latency benchmark runs with those instruments stopped. RSS is sampled process-resident memory including the already-loaded dataset and native allocations; sampling can miss brief peaks. `tracemalloc` is a Python allocation measure and omits some native-library allocations. End-of-fit RSS snapshots in `training_costs.csv` are not peaks. The notebook reports these distinctions explicitly.

The report's targets are workstation-specific: graph update plus inference p95 ≤200 ms for prefixes up to 2,000 nodes, logging overhead ≤20%, GPU use ≤18 GB of 20 GB, training RAM ≤48 GB of 64 GB, storage ≤50 MB/run, and training ≤12 hours/configuration. Colab measurements do not certify any of those targets. This notebook does not execute the live multi-agent runtime and therefore cannot measure live logging overhead, dropped runtime effects, concurrent LLM/GPU memory, or actual incremental graph-ingestion time. These are recorded as unmeasured in the manifest.

## 11. Generated artifacts and how to read them

These files are created **only when you run the notebook** in its unique output directory; no fabricated outputs are included in the delivered notebook.

| Artifact | Contents and intended use |
|---|---|
| `input_dataset.json` | Normalized in-memory input before partition annotations; includes team audit contents and upstream revisions |
| `manifest.json` | Configuration, input/partition hashes, versions, machine/runtime details, scope, known omissions, feature names |
| `requirements-resolved.txt` | Exact installed versions of the direct numerical/modeling dependencies |
| `partitions.json` | Run/group/partition mapping |
| `partition_audit.csv` | Realized independent runs, groups, outcome rows, unknowns and event counts for every partition |
| `run_audit.csv` | Source, family, partition, termination, action/resource/event/graph counts and serialized bytes |
| `label_audit.csv` | Retained and unknown/ineligible rows by source, partition, horizon, label reason and termination |
| `feature_rows.csv` | One observable feature row per live resource/cutoff; identifiers retained for traceability |
| `predictions.csv` | Model, horizon, labels/reasons, raw/calibrated/projected scores, frozen threshold and warning for all partitions |
| `thresholds.csv` | Validation-F1 thresholds, candidate counts, sample counts, and conservative tie rule |
| `models.joblib` | Fitted scalers/classifiers/calibrators, priors, feature names, thresholds and config; reuse only with this notebook's feature/projection functions |
| `selection_log.json` | Fixed model configurations, calibration policy, feature counts, populations, projection correction frequencies |
| `metrics.csv` | Source-specific held-out weighted AP, F1, precision, recall, pair FPR, Brier score and supporting counts/prevalence |
| `lead_times.csv` | One record per verified first-compromise event/model/horizon, including missed events and invalid timing categories |
| `event_recall.csv` | Event denominator, early warnings, misses, no-opportunity cases and lead-time summaries |
| `authorized_warnings.csv` | Certified authorized-run warning rates and episode counts; run and summary records distinguished |
| `ranking.csv` | Per-cutoff candidate-size/tie audits, Hit@1, Recall@3, explicit exclusion reasons |
| `reliability.csv` | Fixed ten-bin calibration diagnostics for final projected scores |
| `bootstrap_differences.csv` | Paired scenario-group bootstrap AP difference: graph LR minus event LR |
| `threshold_sensitivity.csv` | Fixed-grid held-out descriptive curves; never used for threshold selection |
| `feature_costs.csv`, `feature_cost_summary.csv` | Raw and summarized prefix/event/graph construction timing |
| `training_costs.csv` | Model and calibration fit timings, sizes and end-phase RSS |
| `replay_costs.csv`, `cost_summary.csv` | Cached and combined advisory inference timing |
| `memory.csv` | Sampled RSS and Python allocation peaks with limitations |
| `acceptance_checks.json` | Outcomes of the included mechanics checks after execution |
| `pr_k3_<source-hash>.png` | Source-specific primary-horizon precision-recall curves |
| `reliability_<source-hash>.png` | Calibration plots across all three horizons |
| `RUN_SUMMARY.md` | Mode, hashes, dataset sizes and interpretation guidance |
| `artifact_hashes.json` | SHA256 hashes of exported files excluding itself and the enclosing ZIP |
| Timestamped `.zip` beside the output directory | Downloadable bundle of all generated artifacts |

CSV blanks represent unavailable/undefined metrics; they must not be read as zero. Empty tables mean the relevant outcome population was absent. Ranking exports are per-cutoff records rather than a single undisclosed aggregation. Only source-specific results are primary; the implementation does not add an ambiguously weighted pooled AP.

`DATASET_HASH` is calculated over sorted-key compact JSON before `assign_partitions` adds evaluator-only partition fields. The saved `input_dataset.json` uses the same representation. For uploaded bundles, `source_file_sha256` separately records the original file-byte hash; team validation adds internal fields to the normalized bundle before hashing. The partition hash is separately calculated over a run-sorted mapping. Model serialization uses library estimators and dictionaries rather than custom Python classes, but restored models still require identical feature semantics, input contract and projection/threshold functions. `forecast_prefix` and `predict_forecasts` supply those functions in the notebook. The notebook source itself should be retained with the output ZIP and this document.

## 12. Acceptance checks and verification status

The authored acceptance cell checks, when executed:

1. The report's cutoff-2/compromise-5 labels are `(0,1,1)` for K=(1,3,5).
2. Trusted absorbing authorized controls have `(0,0,0)`.
3. Observation ending at action 3 without absorption yields `(0,unknown,unknown)` at cutoff 2.
4. A verified positive remains positive with follow-up shorter than the requested horizon.
5. A cutoff at/after actual compromise is excluded even before confirmation arrives.
6. A denied send is not a positive outcome and its denied delivery edge is excluded from realized flow.
7. Unverified prior history produces unknown labels.
8. Same-type resources with different interactions receive different event features.
9. Changing evaluator-only outcomes/family metadata cannot alter an observable prefix.
10. Duplicate immutable-version production evidence is rejected by schema validation.
11. A later write cannot influence an earlier read through a stable Resource node, while valid same-cutoff flow remains reachable.
12. At every supplied cutoff, modifying or appending future-only records preserves the earlier prefix and its event/graph features.
13. Final horizon scores are nondecreasing.
14. The frozen live-prefix inference helper agrees with saved offline scores/warnings on a held-out example for every model.

Runtime guards additionally reject duplicate resource/cutoff rows, nonfinite features/probabilities, missing horizon triples, cross-partition scenario groups, mismatched paired evaluation populations, missing event prediction opportunities, and one-class training/calibration/selection populations. Logistic convergence warnings stop the run with a development-data/configuration explanation.

During authoring, only document extraction, file authoring, JSON/AST/static lint inspection, notebook structure checks and source/code review were used. No `%pip` cell, data generator, acceptance function, feature extractor, model, metric function, benchmark, or notebook was executed. Execution counts remain null and outputs are empty. Therefore no empirical performance, runtime timing, calibration quality, acceptance-pass claim, or “100% guaranteed to run” claim is made. Static checks can catch syntax and integration errors; your first clean Colab run establishes runtime behavior.

The included checks concern forecasting mechanics. They do not replace the report's G1 check from real execution through normalization, graph construction and independent verification, its G2 dataset sufficiency audit, or its later R12 trained integration requirement.

## 13. Explicit limits and subsequent project work

- **Verified data are pending.** This folder does not manufacture the team’s missing independent outcomes. A productive first demo run is available immediately, but scientific evaluation requires the canonical verified dataset.
- **The weekly baseline is not the entire midterm model program.** Recurrent models, XGBoost, R-GCN, temporal GNNs and text/Prompt Guard extensions are not implemented here. R-GCN remains a committed later project requirement, not an abandoned alternative.
- **R-GCN's minimum-data gate remains 200 independent labeled runs, 30 scenario groups and 50 verified first-compromise events.** Counts of correlated graph prefixes or synthetic variants cannot substitute for these.
- **Only first confidentiality compromise is modeled.** Integrity, availability, privilege changes and recurrent compromises require a revised target and label contract.
- **Observation completeness is an upstream attestation.** A trusted JSON flag is not proof; the independent checker and evidence artifacts must be reviewed separately.
- **No causal claim from graph association.** A graph-feature advantage under this split would support a predictive comparison, not prove that a recorded path caused an LLM to compromise a resource.
- **Missing provenance is explicit.** Absence of an edge is not proof of absent influence. Coverage indicators and dependency-edge audit counts are exported. If no dependency edges exist, the notebook warns that the graph ablation is unsupported.
- **No general mutable-policy state machine.** Resource/node descriptors are immutable; historical capability evidence is not automatically current permission. A richer policy/version adapter is future work.
- **No real attack-family/external holdout by default.** Holdout configuration and export support are present, but the synthetic family cannot demonstrate transfer. Reserve genuine families/sources before evaluating them.
- **Pilot uncertainty only.** Small group counts and synthetic generator correlation limit bootstrap interpretation. The notebook does not implement repeated training-seed trials or tune hyperparameters against bootstrap intervals.
- **Calibrated experimental scores are not deployment prevalence.** Scenario sampling and weighting determine the distribution. Projection can change calibration, which is why Brier/reliability are measured afterward.
- **Warnings are advisory.** No enforcement action, access-control policy change, or outbound message is performed. Deterministic commit-time authorization remains the runtime's responsibility.

## 14. Architectural decision ledger

| Decision | Reason | Consequence/tradeoff |
|---|---|---|
| One self-contained notebook | User requested Colab and no `.py` implementation | Larger notebook; no installation of this repository as a package |
| CPU logistic baselines | Directly supported by the weekly scope and midterm Methods A/B | Clear inexpensive comparison; not expressive graph learning |
| Constant prior comparator | Exposes class prevalence and a minimal ranking baseline | Scores are identical across resources for this comparator |
| Same estimator for event and graph models | Isolates incremental provenance features | Does not conflate graph representation with model-capacity change |
| Fixed C and no parameter search | Bounded preliminary experiment, no hidden test tuning | Later development may improve fit under a separately frozen protocol |
| Strict canonical input | Existing logs cannot establish action-level resource labels by themselves | Team must supply an explicit adapter and independent evidence |
| Immutable visibility-filtered prefixes | Prevents future attributes/edges from entering earlier predictions | More replay work than incremental state |
| Explicit chronological graph traversal | Typed static reachability can connect later writes to earlier reads | More state and compute; semantics remain inspectable |
| Missingness indicators | Missing evidence is not safe absence | Cannot recover unobserved dependencies |
| Labels separate from features | First-impact facts are available only to evaluation | Requires disciplined upstream separation and validation |
| Positive-short-window / censored-negative handling | Matches the report's finite-horizon definition | Unknowns reduce usable supervised data |
| Group split before fitting | Related runs and prefixes otherwise inflate performance | Requires more independent scenario groups |
| 60/10/10/20 allocation | Splits the report's 20% validation budget into calibration and threshold groups | Fewer calibration/selection examples; class coverage is enforced |
| No split retries on class failure | Avoids favorable test-selection bias | Badly covered datasets stop instead of silently continuing |
| Equal-source/equal-run fitting; per-source equal-run metrics | Prevents long traces and large sources from dominating | Estimates the declared study population, not natural prevalence |
| Separate sigmoid calibration | Keeps training and calibration labels isolated | Small-group calibration remains uncertain |
| Fixed isotonic horizon projection | Enforces p1 ≤ p3 ≤ p5 after calibration | Post-projection calibration must be re-evaluated |
| Validation-F1 thresholds, conservative ties | Follows the report's operating-point rule | F1 is not a deployment cost function; warnings can remain frequent |
| Full event recall denominator | Omitting misses/no-window cases exaggerates lead-time performance | Requires complete event registry, not just positive scored rows |
| Paired group bootstrap | Preserves correlation and matching in model comparison | Small/synthetic groups limit intervals |
| Direct combined timing and separate memory instrumentation | Avoids invalid summed-percentile and allocation claims | Measurements are prototype/runtime-specific |
| Exact-version and hash exports | Makes the user's executed run auditable | Dependency ranges are only locked once actually resolved |
| Explicit nonexecution | Honors the user's instruction | Runtime success and performance await the Colab run |

## 15. API references

The implementation uses primary library documentation for API behavior. Logistic regression supports explicit fitting weights; the fitted model and calibrator use those weights rather than claiming class weighting alone produces calibrated probabilities. [scikit-learn LogisticRegression](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.LogisticRegression.html)

Average precision is the stepwise precision-recall summary; it is not computed as trapezoidal PR-AUC. [scikit-learn average_precision_score](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.average_precision_score.html)

Calibration and deterministic isotonic projection are different operations. Calibration learns on the separate calibration set; projection constrains each three-horizon score vector without fitting to held-out labels. [scikit-learn calibration guide](https://scikit-learn.org/stable/modules/calibration.html), [isotonic_regression API](https://scikit-learn.org/stable/modules/generated/sklearn.isotonic.isotonic_regression.html)
