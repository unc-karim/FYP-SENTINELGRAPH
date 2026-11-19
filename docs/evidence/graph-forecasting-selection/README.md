# Phase 3: a compact, generic representation (`sg-features/v4-core`, 23 features)

Produced by `integration/forecasting_selection.py`, run locally on `fyp-ai`. **Labels are synthetic**: they are
Karim's PoC simulator ground truth.

## Protocol

- **Selection data:** only the development train + validation partitions (45,094 rows, 154 scenario groups),
  using grouped 5-fold cross-validation by scenario group.
- **Selection models:** Karim's Random Forest, and his `graph_lr` estimator (StandardScaler + LR, same
  hyperparameters) without the monotone sigmoid calibrator, which leaves AUPRC unchanged.
- **Candidate pool:** 132 features: v1 (86), v2 (18), v3 (23), and 5 security candidates investigated for
  missing context (below).
- **Registration:** every row uses observed registration (phase 2 `BR`), so C and D here differ slightly from
  phase 2.
- **Freezing:** the compact set was frozen in `v4_core.json` (names + SHA-256 `5ce7ffe4…`) before any reserved
  row was scored. The selection rule was declared in code beforehand: the smallest interpretable set within
  0.01 of the best mean CV AUPRC.
- **Reserved evaluation:** two populations generated after selection and never used for design:
  - `reserved`: same simulator configuration, seed 20261119, 79,134 rows.
  - `shifted`: 4 agents instead of 3, context-reset rate 0.5 instead of 0.3, seed 20261120, 79,785 rows.

  Each has an unseen relay-attack `*_transfer` partition. Karim's training protocol and models are unchanged
  (train / calibration / validation of the development population).
- **Previous holdouts:** phase 1 test and phase 2 fresh are now development history and are not reused here.

## Redundancy (train + validation)

| Step | Result |
|---|---|
| Constant on this data | 68 of 132. Kept in v1–v3 as dormant (unexercised by the simulator, see phase 2); not deleted |
| Exact duplicates | 14 (e.g. `graph__node_Activity_count` = `event__global_count`, `graphx__prefix_actor_count` = `graph__node_Agent_count`, `graphv3__resource_first_event_age_steps` = observed registration age) |
| Spearman clusters (\|ρ\| ≥ 0.9) | the remaining 50 unique features form 31 clusters. The largest is a 9-member "activity volume" cluster (record, edge, node, READ_FROM, TARGETED, USED counts); 4 taint co-mingling features form another |
| Cluster permutation importance (CV) | 23 cluster representatives drop AUPRC by more than 2 standard errors when permuted, for at least one model and horizon |

## Candidate sets (grouped-CV AUPRC on train + validation, mean of k=3 and k=5)

| Set | features | Random Forest | graph_lr | mean |
|---|---|---|---|---|
| D | 127 | .347 | .297 | .322 |
| deduplicated | 50 | .346 | .297 | .322 |
| cluster representatives | 31 | .334 | .282 | .308 |
| **selected by permutation importance (v4-core)** | **23** | **.345** | **.286** | **.315** |
| top-30 mutual information | 30 | .337 | .289 | .313 |
| top-20 mutual information | 20 | .289 | .268 | .279 |
| PCA-40 (100% variance) | 40 | .300 | .297 | .299 |
| PCA-20 (94% variance) | 20 | .292 | .275 | .283 |
| PCA-10 (81% variance) | 10 | .285 | .242 | .264 |

- **PCA loses to selection** at every size and makes each input an uninterpretable mix, so it was excluded
  by the declared rule.
- **Mutual-information ranking** ignores interactions and redundancy, and needs 30 features to approach
  23 selected ones.

## The 23 features

| Concept | Features |
|---|---|
| Activity volume and mix | `event__global_count`, `event__global_channel_tool`, `event__global_channel_memory`, `graph__node_Agent_count`, `graph__node_Resource_count`, `graph__relation_WROTE_TO_count` |
| Recent activity | `graphv3__recent_channel_{tool,memory,message,resource}`, `graphv3__recent_unsuccessful_count`, `graphx__resource_recent_event_count`, `graphx__resource_last_event_age_steps` |
| Lineage into the resource | `graphx__resource_activity_input_count`, `graphx__resource_reachable_memory_version_count`, `graphx__lineage_unrecorded` (unknown, not zero) |
| Trust-aware flow | `graphv3__untrusted_action_count`, `graphv3__untrusted_recency`, `graphv3__tainted_action_count`, `graphv3__armed_agents`, `graphv3__mix_recency` |
| Security context (new) | `graphv4__protected_read_actions`, `graphv4__egress_action_count` |

- **No simulator vocabulary:** none of the 23 uses an identifier, tool name, resource name or attack
  scenario.
- **Declared configuration:** trust and egress classes come from a declared `TrustPolicy`, and protection
  comes from the trusted registry, as for Karim's own rows.

Missing security information investigated:
- **Protected-resource reads** (Karim's `protected_reads`): rebuilt from the registry. Selected.
- **Egress to declared external destinations** (the distinction behind Karim's `send_external`): selected
  (total count; the recent count was not).
- **Their availability flags:** constant here, because the policy and registry were always declared.
  They matter on data without them.
- **Still absent upstream:** authorization decisions, delivery receipts (SENT_TO), resource sensitivity
  types and observation timestamps (see phase 2 blockers).

## Reserved results (AUPRC, k = 1 / 3 / 5)

| | C (104) | D (127) | Dm (110) | **V4 (23)** | K (33, Karim) |
|---|---|---|---|---|---|
| RF, reserved | .099 / .274 / .333 | .126 / .333 / .396 | .129 / .332 / .398 | .128 / .325 / .393 | .156 / .352 / .414 |
| graph_lr, reserved | .102 / .264 / .340 | .129 / .301 / .374 | .130 / .302 / .374 | .107 / .282 / .355 | .121 / .285 / .374 |
| RF, reserved transfer | .064 / .157 / .187 | .108 / .203 / .246 | .100 / .198 / .234 | .111 / .225 / .254 | .149 / .262 / .288 |
| graph_lr, reserved transfer | .097 / .248 / .296 | .092 / .212 / .231 | .092 / .213 / .231 | .101 / .235 / .262 | .143 / .308 / .341 |
| RF, shifted | .113 / .296 / .345 | .140 / .367 / .429 | .146 / .370 / .426 | .147 / .385 / .428 | .157 / .392 / .449 |
| graph_lr, shifted | .091 / .253 / .333 | .106 / .282 / .364 | .106 / .282 / .365 | .094 / .279 / .361 | .100 / .282 / .368 |
| RF, shifted transfer | .062 / .149 / .172 | .112 / .252 / .303 | .125 / .258 / .307 | .116 / .284 / .358 | .158 / .342 / .386 |
| graph_lr, shifted transfer | .094 / .229 / .220 | .082 / .220 / .287 | .082 / .221 / .287 | .088 / .252 / .338 | .111 / .305 / .375 |

Paired group bootstrap at k=3, AUPRC difference with 95% CI (`reserved_bootstrap.csv` has every horizon):

| | V4 − D | V4 − C | V4 − K | D − K |
|---|---|---|---|---|
| RF, reserved | −.010 [−.032, .010] | +.051 [.020, .076] | −.029 [−.059, −.003] | −.019 [−.041, .009] |
| graph_lr, reserved | −.018 [−.032, −.005] | +.019 [−.003, .042] | −.005 [−.023, .012] | +.014 [−.011, .034] |
| RF, reserved transfer | +.022 [−.008, .048] | +.067 [.034, .105] | −.035 [−.073, −.001] | −.057 [−.093, −.025] |
| graph_lr, reserved transfer | +.020 [−.004, .049] | −.015 [−.056, .032] | −.073 [−.129, −.014] | −.093 [−.156, −.043] |
| RF, shifted | +.019 [−.001, .040] | +.089 [.056, .127] | −.007 [−.037, .019] | −.026 [−.051, −.000] |
| graph_lr, shifted | −.002 [−.018, .012] | +.026 [.002, .050] | −.003 [−.021, .018] | −.000 [−.026, .025] |
| RF, shifted transfer | +.034 [.001, .076] | +.136 [.094, .191] | −.057 [−.109, −.000] | −.090 [−.122, −.060] |
| graph_lr, shifted transfer | +.030 [−.003, .059] | +.024 [−.030, .077] | −.053 [−.084, −.023] | −.083 [−.130, −.045] |

At k=5, V4 − D is significantly positive on both transfer sets for graph_lr (+.030, +.050) and on
shifted transfer for RF (+.054).

- **Compactness (23 vs 127):** in-distribution accuracy is essentially kept (RF tie; graph_lr −0.017 to
  −0.018 on reserved, tie on shifted).
- **Generalization:** better than D on unseen attacks in every transfer cell (+0.008 to +0.054), significant in
  several. Dropping the redundant and weakly informative trust-flow detail reduces the transfer
  overfitting seen in phase 2.
- **Structural shift (4 agents, more context resets):** V4 holds up and ties Karim's features on in-distribution
  shifted runs (RF −0.007, graph_lr −0.003, CIs include 0).
- **Karim's 33 features still win on the unseen relay attack** (V4 − K −0.035 to −0.078). K reads the
  simulator's complete edge log and taint directly from its own vocabulary; V4 sees only what the
  converted logs record.

Threshold metrics at k=3 (F1 threshold from validation): on reserved, V4's graph_lr has the highest precision
(.313) and lowest FPR (.043) of all five variants, at lower recall (.470). Calibration ECE is ≤ .016 for
every variant.

## False alarms at fixed budgets (k=5, thresholds from pooled calibration + validation clean runs)

| graph_lr, reserved | 5% | 10% | 20% | 40% |
|---|---|---|---|---|
| D | .02 alarm / .03 detected | .05 / .09 | .24 / .36 | .44 / .60 |
| V4 | .02 / .02 | .06 / .09 | .22 / .29 | .42 / .50 |
| K | .03 / .05 | .09 / .11 | .24 / .30 | .45 / .57 |

| Random Forest, shifted | 5% | 10% | 20% | 40% |
|---|---|---|---|---|
| D | .04 / .10 | .11 / .19 | .19 / .30 | .37 / .54 |
| V4 | .05 / .09 | .12 / .19 | .19 / .34 | .41 / .62 |
| K | .05 / .10 | .12 / .18 | .18 / .27 | .33 / .55 |

- **Budget adherence:** realized false alarms stay within +0.05 of the budget for every variant in these
  tables. The phase-2 overshoot is mostly gone on these populations, which have a more typical clean-run mix
  than the old test set.
- **Detection at small budgets** is low for every representation (≤ 0.12 at 10% for graph_lr).

## Cost

| | per row, p50 / p95 |
|---|---|
| v1 (86) | 0.132 / 0.227 ms |
| v2 extra | 0.080 / 0.163 ms |
| v3 extra | 0.091 / 0.164 ms |
| security candidates | 0.007 / 0.014 ms |

- **V4 extraction:** V4 needs parts of all four blocks; the code currently computes whole blocks, so its
  extraction cost is the sum (about 0.31 ms per row). A trimmed extractor is possible but not built.
- **Training and inference:** Random Forest fit 0.40 s for V4 vs 0.47 s for D; inference 1.2 µs vs 1.3 µs
  per row.
- **Karim's Week 6 pipeline:** dominated by its per-row isotonic projection, the same for every variant.
- **GPU:** idle; the models are CPU-only scikit-learn.

## Conclusion

- **Recommendation: `sg-features/v4-core` (23 features)** as the compact, interpretable, domain-independent
  input to Karim's unchanged models. It keeps D's in-distribution accuracy within 0.02 and generalizes better
  to unseen attacks and to the structural shift.
- **Previous versions:** v1–v3 stay available for controlled comparison and for data that exercises their
  dormant features.
- **Against Karim's features:** V4 does not beat them on this simulator's unseen relay attack.

## Reproduce

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -m integration.forecasting_selection all
```
Takes about 2 min for features, 3 min for selection and 16 min for evaluation. Models are saved in
`.runtime/graph-forecasting/selection/models/` (git-ignored).

## Review notes (not changed; reserved results unaffected)

- **Validation reuse:** validation took part in selection (grouped CV over train + validation) and is also
  where Karim's protocol sets thresholds, so validation-side operating points are mildly optimistic.
- **Clustering sample:** correlation clusters and mutual information were estimated on one 30,000-row sample;
  near the |ρ| = 0.9 cut, a different seed could swap a representative.
- **Egress semantics:** `graphv4__egress_action_count` counts attempted egress (denied or pending sends
  included). That is observable and leak-free, but it is not delivered egress.
- **No trimmed extractor yet:** V4 is extracted by computing whole blocks, about 0.31 ms per row.

## Premortem (six months on, v4-core failed)

- **Most likely:** it is adopted on real traces where trust classes, egress classes or the protected registry
  are not declared, the flagged-unavailable features carry no signal, and accuracy collapses toward B.
  *Watch for:* `graphv3__trust_unavailable` = 1 on most rows.
- **Most dangerous:** the selection was tuned to one simulator, so features that are dormant here but matter
  on runtime logs were dropped from the compact set. Authorization, statuses and channels other than tool,
  memory, message and resource are all constant here.
  *Mitigation:* v1–v3 stay versioned; re-run selection on each new labeled domain rather than reusing this
  list.
- **Hidden assumption:** *that Karim's simulator's attack mechanics resemble real compromises.* Every number
  here rests on its synthetic labels.
