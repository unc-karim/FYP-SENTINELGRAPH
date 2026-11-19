# Forecasting study, phase 2: sources of the gain, Karim's features, a generic representation

Produced by `integration/forecasting_study.py`, run locally on `fyp-ai` (Python 3.12.15, scikit-learn 1.9.1).
**Labels are synthetic**: the hidden ground truth of Karim's PoC simulator, not independently verified outcomes.

## Setup

- **Development population:** Karim's 1,080 runs (seed 7) with the Week 6 group split (train 60%, calibration,
  validation and test 10/10/20%, relay attacks in transfer).
- **Fresh holdout:** 1,080 new runs from Karim's `simulate()` with seed 20261118, giving 79,089 rows. It was
  scored once after the V3 feature list was frozen (pinned by hash in `tests/integration/test_generic_features.py`).
  It was never used for fitting, calibration, thresholds or design.
- **Old test partition:** now development data. It was inspected in phase 1.
- **Controls:** identical rows, splits, seeds and models for every variant. Models: Karim's Random Forest /
  Extra Trees / Gaussian NB (PoC) and `prevalence` / `event_lr` / `graph_lr` (Week 6 `train_and_score`, unchanged).

## 1. Where the A→B gain comes from (fresh holdout, k=3, AUPRC difference, 95% group bootstrap)

| Factor | Comparison | Random Forest | graph_lr |
|---|---|---|---|
| Decision-step alignment | A1 − A (old converter) | +0.092 [0.073, 0.112] | +0.120 [0.090, 0.150] |
| Decision-step alignment | B − B0 (new converter) | +0.092 [0.073, 0.112] | +0.120 [0.090, 0.150] |
| Log conversion / lineage fixes | B0 − A and B − A1 | 0.000 (features byte-identical) | 0.000 |
| Registration from first visible step | BR − B | +0.037 [0.029, 0.047] | +0.014 [0.003, 0.025] |
| v2 graph-context features | C − B | +0.091 [0.077, 0.110] | +0.055 [0.039, 0.068] |
| v3 generic trust-aware features | D − C | +0.080 [0.054, 0.107] | +0.049 [0.028, 0.071] |
| of which: the declared trust policy | D − D0 | +0.063 [0.036, 0.090] | +0.045 [0.029, 0.062] |
| Removing 17 redundant columns | Dm − D | +0.005 [−0.000, 0.011] | 0.000 |

- **Alignment explains all of A→B.** With either converter, the old and new code produce identical
  features for every row on this simulator: the phase-1 fixes (Layer-1 status semantics, AgentDojo call
  pairing, cross-session references) are not exercised by single-session canonical logs. They matter on
  real traces; they do not show up in this benchmark.
- **Registration is a real effect with a hidden cause.** With a fixed registry (visible from step 0),
  `event__resource_registry_age_steps` equals the raw cutoff t, which hands the model the time index that
  Week 6 deliberately keeps out. Registering each resource at its first visible step replaces this with an
  observable age, and it helps.

## 2. All variants (AUPRC, k = 1 / 3 / 5)

| Variant | features | RF, fresh | graph_lr, fresh | RF, fresh transfer | graph_lr, fresh transfer |
|---|---|---|---|---|---|
| A | 86 | .025 / .073 / .115 | .022 / .065 / .106 | .027 / .064 / .092 | .038 / .079 / .100 |
| B | 86 | .059 / .164 / .218 | .071 / .183 / .241 | .052 / .129 / .163 | .110 / .271 / .324 |
| BR | 86 | .072 / .200 / .251 | .075 / .198 / .253 | .064 / .162 / .195 | .118 / .295 / .344 |
| C | 104 | .097 / .255 / .316 | .085 / .240 / .306 | .079 / .173 / .203 | .115 / .288 / .349 |
| D | 127 | .130 / .333 / .401 | .113 / .289 / .363 | .095 / .225 / .268 | .121 / .251 / .289 |
| D0 (no policy) | 127 | .104 / .271 / .330 | .093 / .244 / .309 | .083 / .187 / .211 | .123 / .283 / .335 |
| Dm | 110 | .134 / .338 / .400 | .113 / .289 / .363 | .098 / .229 / .267 | .123 / .250 / .289 |
| K (Karim) | 33 | .166 / .372 / .428 | .110 / .288 / .377 | .132 / .262 / .309 | .142 / .302 / .358 |

Threshold metrics, fresh, k=3 (F1 threshold frozen on validation):

| | AUROC | precision | recall | F1 | FPR | FNR | Brier | ECE |
|---|---|---|---|---|---|---|---|---|
| RF D | .915 | .322 | .628 | .426 | .051 | .372 | .029 | .004 |
| RF K | .921 | .355 | .574 | .438 | .041 | .426 | .028 | .006 |
| graph_lr D | .905 | .244 | .691 | .360 | .083 | .309 | .030 | .011 |
| graph_lr K | .906 | .286 | .558 | .378 | .054 | .442 | .030 | .012 |

**Do we beat Karim's hand-made features?**

- **Random Forest: no.** D − K is −0.035 to −0.039 on fresh, CIs below 0. That is still a 3× closer gap
  than C − K (−0.119).
- **graph_lr on in-distribution scenarios: tie.** D − K is +0.002 / 0.000 / −0.014, all CIs include 0.
- **Unseen relay attack: no.** For graph_lr, D is worse than C at k=3 and k=5 (−0.036, −0.059, CIs below 0),
  because the trust-policy features (D − D0 is −0.031 / −0.045) push the linear model toward the training
  attacks' taint pattern. The Random Forest still gains on transfer from D (+0.052 / +0.065).

So the generic V3 closes most of the gap without any simulator name, but it does not surpass K.

## 3. False-alarm drift

The phase-1 drift (test clean-run alarms of 50–54% at a 40% budget) is a biased validation sample, not a
model defect:

- **Small sample:** validation holds only 56 clean runs in 14 groups. Runs share a group's family, so the
  effective sample is about 14.
- **Family composition:** 79% of validation's clean runs are benign, against 60% on test and 54% on fresh.
  Authorized and blocked-attack runs touch protected data legitimately and peak higher, so a threshold
  learned mostly on benign runs is too low.
- **Not a pure noise effect:** resampling validation groups 300 times and re-deriving the 40% threshold gives
  a realized fresh false-alarm rate of 0.52 (RF; 90% range 0.43–0.58) and 0.62 (graph_lr; 0.53–0.72). Both
  sit above 0.40, so the bias is systematic. A Kolmogorov–Smirnov test cannot separate validation from test
  peaks at this sample size (p = 0.99 / 0.40).

Three thresholding strategies were compared, all fitted on validation-side data only (k=5, fresh,
realized clean-run false alarms / detection within 5 actions):

| graph_lr D | 5% | 10% | 20% | 40% |
|---|---|---|---|---|
| validation quantile (phase 1) | .02 / .03 | .06 / .08 | .32 / .45 | .48 / .63 |
| calibration + validation pooled | .02 / .03 | .07 / .08 | .26 / .36 | .45 / .60 |
| pooled, finite-sample conservative | .02 / .02 | .06 / .07 | .25 / .34 | .45 / .60 |

| Random Forest, fresh | D 10% | D 20% | D 40% | K 10% | K 20% | K 40% |
|---|---|---|---|---|---|---|
| pooled quantile | .09 / .16 | .25 / .35 | .49 / .62 | .18 / .27 | .24 / .37 | .44 / .61 |
| conservative | .08 / .15 | .23 / .33 | .47 / .61 | .15 / .23 | .24 / .37 | .42 / .59 |

- **Pooling helps but does not fix it.** Pooling calibration and validation (96 clean runs; calibration has
  more authorized and blocked runs) cuts the 40% overshoot from 0.48–0.53 to 0.45–0.49. The conservative
  order statistic adds little.
- **Small budgets mostly hold; 20–40% overshoots.** For D, budgets of 5–10% are met within 0.01 on fresh;
  K's Random Forest overshoots already at 10% (0.15–0.18). Budgets of 20–40% overshoot by up to 0.09.
- **Root fix:** more clean validation groups with representative family mixes. That is a data requirement,
  not a tuning knob.
- **Lead time:** median 3 actions for every representation and budget.

## 4. Ablation (Random Forest, D; validation and fresh only)

| Configuration | validation k=3 / k=5 | fresh k=3 / k=5 |
|---|---|---|
| D (127) | .418 / .475 | .333 / .401 |
| D − trust_flow (13) | .346 / .397 | .271 / .329 |
| C + trust_flow | .396 / .450 | .321 / .386 |
| D − recent_channels (9) | .397 / .460 | .320 / .387 |
| C + recent_channels | .334 / .400 | .267 / .326 |
| D − resource_interaction (2) | .420 / .475 | .335 / .398 |
| Dm (17 redundant removed, 110) | .416 / .473 | .338 / .400 |

- **What carries the gain:** trust-aware flow, then recent channel mix.
- **Contributes nothing:** resource read count and first-touch age.
- **Removing the redundant columns changes nothing**, as expected for constant or duplicate columns.
- **Top Random Forest importances (D, k=3):** `mix_recency`, `armed_agents`, `resource_last_event_age_steps`,
  `untrusted_recency` and `taint_hops_inv`.

## 5. Cost

| | v1 (86) | v2 extra (18) | v3 extra (23) |
|---|---|---|---|
| Extraction per row, p50 / p95 | 0.135 / 0.235 ms | +0.082 / 0.170 ms | +0.092 / 0.168 ms |

- **Prefix rebuild:** shared by all decision-clock variants (about 3 ms p50).
- **Memory:** V3 Python allocation peak 39 MiB over 20 final prefixes.
- **Training:** Random Forest fit 0.5–1.7 s and inference ≤ 2.6 µs per row for every variant. These wall
  times are noisy, because the machine also ran other work.
- **Week 6:** `train_and_score` takes about 111 s per variant, dominated by Karim's per-row isotonic
  projection.
- **GPU:** idle throughout (≤ 1.8 GB desktop baseline). Karim's estimators are CPU-only scikit-learn.

## 6. Remaining upstream blockers

- **Trust policy:** a deployment must declare which trust classes are untrusted. AgentDojo logs no trust
  class at all, and Layer-1 uses T0–T3 without a documented ordering.
- **Context lineage:** taint features need recorded context inputs (`input_refs` / USED). AgentDojo has
  none (phase 1).
- **Protected-resource registry:** Karim's `protected_reads` has no generic counterpart until the registry
  marks resources as protected.
- **Unimplemented relations:** SENT_TO, DELETED, PRECEDES and CAN_REACH need delivery, deletion,
  completion-ledger and capability evidence. That is Leen's normalization work; labels are Hassan's.
- **Labels:** all results use synthetic labels.

## Audit of Karim's 33 hand-made PoC features

Each feature below lists what it captures, whether our provenance graph holds that information, whether it
uses simulator-specific knowledge, and its generic counterpart. ρ is the Spearman correlation on 12,210
development rows between Karim's value and our generic value computed from the audit graph.

| Karim feature | Captures | In our graph? | Simulator-specific? | Generic counterpart |
|---|---|---|---|---|
| `event__prefix_actions` | actions so far | yes (decision step) | no | deliberately not a feature: Week 6 keeps raw cutoffs out of predictors; counts carry it (`event__global_count`) |
| `event__distinct_actors` | agents active so far | yes (`actor_id`) | no | `graphx__prefix_actor_count` |
| `event__denied` | non-succeeded actions | yes (status) | no | `event__global_status_denied`; recent: `graphv3__recent_unsuccessful_count` |
| `event__op_<op>` ×7 | operation mix | partly | **yes**: the simulator's operation names | canonical channel counts (`event__global_channel_*`). The three send kinds differ only by the destination's trust class, which the channels do not separate |
| `event__recent5_<op>` ×7 | operation mix, last 5 actions | partly | **yes** (operation names) | `graphv3__recent_channel_*` (ρ = 1.00 for message and resource reads) |
| `event__untrusted_reads` | reads of untrusted content | yes, if `trust_class` is logged | **yes**: matches the resource name `untrusted_web` | `graphv3__untrusted_action_count` under a declared trust policy (ρ = 1.00) |
| `event__untrusted_recency` | how recent that was | same | **yes** (name) | `graphv3__untrusted_recency` (ρ = 1.00) |
| `event__protected_reads` | reads of any protected resource | yes, with a protected registry | **yes**: the simulator's `protected` trust label | not built: needs `protected` from the trusted registry, which is still unknown (`None`) in our pipeline |
| `event__resource_reads` | reads of this resource | yes (READ_FROM) | no | `graphv3__resource_read_count` (ρ = 1.00) |
| `event__resource_actors` | agents touching this resource | yes | no | `graphx__resource_actor_count` |
| `event__resource_recency` | time since last touch | yes | no | `graphx__resource_last_event_age_steps` (monotone transform) |
| `event__resource_first_age` | time since first touch | yes | no | `graphv3__resource_first_event_age_steps` (ρ = 0.98; Karim uses −1 for "never", we use 0, and `event__resource_no_event_evidence` marks absence) |
| `graph__tainted_agents` | agents whose context holds untrusted data | yes, if lineage and trust are logged | seed = **`res:untrusted_web`** | `graphv3__tainted_agents` (ρ = 0.99) |
| `graph__taint_crossed_agents` | taint that crossed to agents that never read it | same | seed name | `graphv3__taint_crossed_agents` (ρ = 0.95) |
| `graph__tainted_activities` | spread of taint | same | seed name | `graphv3__tainted_action_count` (ρ = 0.98; counted per logical action) |
| `graph__resource_holder_agents` | agents holding this resource's data | yes (READ_FROM + flow) | no | `graphv3__resource_holder_agents` (ρ = 1.00) |
| `graph__tainted_holder_activities` | co-mingling of resource data with taint | yes | seed name | `graphv3__tainted_holder_actions` (ρ = 0.95) |
| `graph__tainted_holder_agents` | agents holding both | yes | seed name | `graphv3__tainted_holder_agents` (ρ = 0.94) |
| `graph__armed_agents` | agents whose latest action holds both | yes | seed name | `graphv3__armed_agents` (ρ = 0.91) |
| `graph__mix_recency` | how recently co-mingling started | yes | seed name | `graphv3__mix_recency` (ρ = 0.93) |
| `graph__taint_hops_inv` | flow distance from taint source to mix | yes | seed name | `graphv3__taint_hops_inv` (ρ = 0.95; constant one-hop offset) |

What makes K strong here, and why it does not transfer as-is:

- **Its taint seed is a resource name.** The simulator's untrusted source is the only seed. We replace the
  name with a declared trust policy (`TrustPolicy(untrusted={...})`), the same kind of deployment
  configuration as the protected-resource registry. With no policy, or with no trust class in the log, the
  V3 trust features are flagged unavailable rather than set to zero.
- **It reads the simulator's complete edge log.** That includes every "agent context" USED edge. Real
  traces carry lineage only where the runtime records input references (`input_refs`); otherwise V3 reports
  `graphx__lineage_unrecorded`. On AgentDojo, lineage and trust are both absent (see phase 1).
- **Operation names and the `protected` trust label are simulator vocabulary.** Our versions use the
  canonical channel vocabulary and the external registry.

## Why 54 of Karim's 86 team features are constant on these runs

| Class | Count | Features | Action |
|---|---|---|---|
| Converter-version metadata | 11 | `graph__relation_*_not_implemented` | redundant as row features (identical for every row of a converter version) |
| Impossible by edge type | 3 | `graph__resource_relation_{ACTED_BY,USED,GENERATED}_count` | redundant: these relations never end at a Resource |
| Zero by construction | 1 | `graph__excluded_unobserved_edge_count` | redundant: the converter drops non-observed edges before features see them |
| Missing upstream timing evidence | 1 | `graph__has_producer_gaps` | always 1 while `observed_at` is missing |
| Unimplemented relations | 8 | `SENT_TO`, `DELETED`, `PRECEDES`, `CAN_REACH` counts (global and resource) | blocked in the converter: no delivery, deletion, completion-ledger or capability evidence |
| Missing upstream registry evidence | 5 | `event__resource_type_*` | the registry supplies no resource type |
| Missing upstream policy evidence | 3 | `event__resource_authorization_{allowed,denied,error}` | the simulator logs no authorization decision |
| Not exercised by this simulator | 22 | model/policy/lifecycle/other channels; tool/memory/message on protected resources; started/failed/not_found/unknown statuses; denied on protected resources; resource WROTE_TO/HAS_VERSION | kept: relevant to runtime and benchmark traces |

Exact duplicates by construction, on every dataset: `graph__node_Activity_count` and
`graph__relation_ACTED_BY_count` both equal `event__global_count` (one Activity and one ACTED_BY per record).
The `Dm` variant removes these 2 plus the 15 redundant columns above (17 in total). Duplicates that hold only
on this simulator are kept, for example `graph__resource_node_missing` == `event__resource_no_event_evidence`.

## Review notes (not changed, results unaffected)

- **Budget thresholds:** the pooled strategies take calibration-partition `graph_lr` peaks, which Karim's
  calibrator was fitted on. Realized false-alarm rates are measured on the independent fresh holdout, so the
  reported numbers stand, but the pooled strategy's edge may be slightly optimistic.
- **Recent window:** V3 assigns each record (not each logical action) to its decision step when counting
  recent channels, a small definitional difference from Karim's per-action `recent5`.

## Reproduce

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -m integration.forecasting_study all
```
Requires the `origin/main` tree at `.runtime/graph-forecasting/origin-main` (see `../graph-forecasting/README.md`).
Takes about 4 minutes for features and 30 minutes for training. Models are saved in
`.runtime/graph-forecasting/study/models/` (git-ignored).
