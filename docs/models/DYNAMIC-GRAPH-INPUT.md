# How the RGCN should handle dynamic graphs

Leen's task for the week of 23 November: *diagnose why the RGCN underperforms on dynamic graphs and test graph-input
changes to fix it.* Everything here ran on Karim's exact rows, labels, split, training code and evaluation code, on
both team cohorts. Each variant was run with 5 seeds.

## In short

- **The model never saw far enough.** The evidence for a leak sits 3–5 steps (hops) away from the protected resource in
  the graph. Karim's R-GCN has 2 layers, so it sees 2 hops. Within those 2 hops the graph carries little of the
  signal (scripted probe AP at k = 1: 0.055); with unlimited reach the same graph information reaches 0.346 and
  matches or beats the static features (0.242).
- **The encoding also had bugs.** Five were fixed in Karim's R-GCN (`leen/forecasting-fixes`, `5aacfc0`). The worst
  one: no activity ever got its type, so the model could not tell a read from a message.
- **The fix that works:** a fresh graph at every decision step (any size), **4 layers with residual connections**,
  the usual average over the whole graph, **plus Karim's static features next to the graph embedding**
  (variant `E6-L4-static`). It wins on validation on both cohorts and roughly doubles the R-GCN at k = 1.
- **Still honest about the gap.** On native it is now statistically level with Karim's static XGBoost (ahead on the
  unseen attack family and at k = 5). On scripted, XGBoost still wins clearly at k = 1; at k = 3 and k = 5 the
  difference is not significant (k = 5 is a tie).
- **What does not help:** extra residual connections alone, attention pooling, time-gated messages, and reading the
  target node alone.

## 1. Setup and checks

| Check | Result |
|---|---|
| Karim's scripted cohort rebuilt twice (his branch; current main) | all counts match his report; 0 differing rows, labels or features between the two builds |
| Hassan's native cohort rebuilt | labels match his `labels.json` on 3,333 / 3,333 rows |
| Karim's R-GCN harness | with residuals off and his weights, my variant code gives exactly his logits (difference 0.0) |
| Karim's static XGBoost re-run here | reproduces his published test AP exactly on both cohorts |
| Shared graph input (`sg-graph-model-input/0.2`) vs Karim's fixed encoding | identical edge counts for all 9 edge types on both cohorts |

Protocol: Karim's `rgcn.train` (loss, class weighting, epochs, best epoch on validation, calibration, horizon
projection) and `experiment.evaluate`. Five seeds per variant. **The winner is chosen on validation AP at k = 3**
(fixed before any result); test and the held-out family are reported, never used to choose. Differences are tested
with Karim's group bootstrap (1,000 resamples of scenario groups) on seed-averaged predictions.

| Cohort | Rows | Test positives k = 1 / 3 / 5 | Notes |
|---|---|---|---|
| Native (Hassan) | 3,333 | 12 / 36 / 49 | small pilot; has an unseen attack family (`heldout_family`) |
| Scripted (Karim) | 56,222 | 24 / 72 / 120 | 36 test scenario groups, so test intervals are wide |

## 2. Why the R-GCN lost (diagnosis)

| Suspected cause | Verdict | Evidence |
|---|---|---|
| **Reach** (2 layers see 2 hops) | **confirmed** | For every leak row, the nearest message is 3 hops from the target; the nearest memory operation is 5 hops (median, 87.5–100% of leak rows beyond 2 hops). 2 hops cover 5–6% of a graph. A probe on the R-GCN's own node features gains AP with every extra hop; with unlimited reach it matches or beats the static features (scripted k = 1: 0.346 vs 0.242; native k = 1: 0.490 vs 0.427). |
| **Encoding bugs** | **confirmed, fixed** | Activity type never set (0 of 137,852 activities); sent and delivered messages merged; plus three smaller bugs (section 3). |
| Missing trust information | not a model problem | The runtime records no trust class in either cohort (all empty). |
| Graph size as a shortcut | ruled out | Graph size or step alone scores at the base rate. |
| Whole-graph average dilutes the target | partly | Dropping the graph average (target only) hurts; attention instead of the average does not help either. |
| No sense of time | ruled out | Node recency is already an input; time-gated messages add nothing. |
| Unseen resources | measured | Scripted: 87% of rows have the target not yet in the graph, and none of them are leaks. Native: 0% (Hassan's row rule). |
| Seed noise | real, handled | One seed can move AP by ±0.04; Karim's single native run (0.340 at k = 3) was a high draw. |

## 3. Bugs fixed

In Karim's `forecasting/rgcn.py` (branch `leen/forecasting-fixes`, commit `5aacfc0`, 7 new tests, his suite 23 / 23):

1. Activity type read from a field Activities do not have, so all 16 activity-type columns were always 0.
2. `SENT_TO` mixed attempted and receiver-accepted messages; now `SENT_TO_EMITTED` and `SENT_TO_ACCEPTED`.
3. Target matched on identifier only; now (namespace, identifier), ambiguity is an error.
4. `pos_weight` divided train positives by the labels of every split.
5. A dead last column; it now marks unresolved actions.

Caches now record their encoding (`rgcn-encoding/2`) and training refuses a mismatched cache.

Also fixed: the committed AgentDojo banking report (`6e00356`) had kept graph IDs from before `be03425`, so one test
had failed on main since then. Only 14 hashed IDs changed.

**The fixes alone** are not a uniform gain: scripted test changes by +0.002 / +0.005 / +0.006 (no clear
difference), native by +0.049 at k = 1 (significant), with a regression at k = 1 on the unseen family. The fixes put
the right information into the graph; it takes depth to use it.

## 4. What was changed and what happened

One change at a time against E0, Karim's R-GCN with the fixes. Mean AP over 5 seeds; ranked by validation at k = 3.
Significance against E0: `+` better, `0` no clear difference, `-` worse (k = 1, 3, 5).

**Native** (held-out = unseen `combined_review` family):

| Variant | What changes | Val k = 3 | Test k = 1 / 3 / 5 | Held-out k = 1 / 3 / 5 | vs E0 test / held-out |
|---|---|---|---|---|---|
| **E6-L4-static** | 4 layers + static features | **0.324** | 0.345 / 0.330 / 0.399 | 0.292 / 0.385 / 0.457 | `+0+` / `+++` |
| E6-L6-static | 6 layers + static features | 0.319 | 0.321 / 0.330 / 0.394 | 0.258 / 0.338 / 0.443 | `+++` / `+++` |
| E2-L6 | 6 layers | 0.302 | 0.280 / 0.297 / 0.362 | 0.281 / 0.210 / 0.311 | `+0+` / `+++` |
| E5-static | static features | 0.295 | 0.253 / 0.301 / 0.374 | 0.191 / 0.301 / 0.400 | `+00` / `+++` |
| E2-L4 | 4 layers | 0.281 | 0.213 / 0.273 / 0.344 | 0.231 / 0.217 / 0.343 | `+00` / `+++` |
| E2-L2 | residuals only (control) | 0.270 | 0.182 / 0.286 / 0.336 | 0.129 / 0.125 / 0.240 | `000` / `0-0` |
| E3-attn | attention instead of average | 0.256 | 0.171 / 0.265 / 0.314 | 0.165 / 0.172 / 0.192 | `+00` / `+00` |
| E4-decay | time-gated messages | 0.254 | 0.131 / 0.275 / 0.322 | 0.091 / 0.115 / 0.184 | `000` / `0--` |
| E0 | Karim's R-GCN, fixed | 0.254 | 0.162 / 0.289 / 0.335 | 0.097 / 0.137 / 0.255 | — |
| E3-target | target node only | 0.199 | 0.078 / 0.229 / 0.272 | 0.067 / 0.103 / 0.142 | `-00` / `0--` |
| Static XGBoost (Karim) | 117 static features | 0.258 | 0.476 / 0.386 / 0.376 | 0.325 / 0.270 / 0.405 | reference |

**Scripted** (no held-out family in this split):

| Variant | What changes | Val k = 3 | Test k = 1 / 3 / 5 | vs E0 test |
|---|---|---|---|---|
| **E6-L4-static** | 4 layers + static features | **0.260** | 0.102 / 0.143 / 0.228 | `000` (all point gains positive) |
| E6-L6-static | 6 layers + static features | 0.252 | 0.076 / 0.140 / 0.226 | `000` |
| E5-static | static features | 0.245 | 0.100 / 0.142 / 0.219 | `+00` |
| E2-L6 | 6 layers | 0.223 | 0.070 / 0.143 / 0.213 | `+00` |
| E2-L4 | 4 layers | 0.200 | 0.073 / 0.140 / 0.214 | `+00` |
| E0 | Karim's R-GCN, fixed | 0.190 | 0.055 / 0.128 / 0.205 | — |
| E2-L2 | residuals only (control) | 0.180 | 0.054 / 0.124 / 0.205 | `000` |
| E3-attn | attention instead of average | 0.180 | 0.124 / 0.131 / 0.216 | `+00` |
| E4-decay | time-gated messages | 0.164 | 0.059 / 0.123 / 0.200 | `000` |
| E3-target | target node only | 0.157 | 0.043 / 0.120 / 0.194 | `-00` |
| Static XGBoost (Karim) | 117 static features | 0.198 | 0.254 / 0.177 / 0.238 | reference |

Scripted gains are consistent across seeds (at k = 5 the E6-L4-static seeds, 0.228 ± 0.005, do not overlap the E0
seeds, 0.205 ± 0.006), but with 36 test groups the group bootstrap cannot rule out chance for every horizon.
E3-attn has the best scripted test AP at k = 1 (0.124), but it is below E0 on validation and gives no gain on native,
so the selection rule does not pick it.

## 5. Against Karim's static model

Group bootstrap, graph minus static XGBoost (`+` graph better, `-` static better, `0` no clear difference):

| | Native test | Native held-out | Scripted test |
|---|---|---|---|
| E0 (R-GCN, fixed) | `000` | `---` | `-00` (−0.192, −0.050, −0.029) |
| **E6-L4-static** | `000` (−0.124, −0.049, +0.032) | `000` (+0.026, +0.109, +0.063) | `-00` (−0.163, −0.031, −0.002) |

On native the winner closes the gap: E0 was significantly worse than XGBoost on the unseen family, the winner is
level with it everywhere. On scripted, every R-GCN is significantly behind XGBoost at k = 1; at k = 3 and k = 5 the
winner is not significantly different (k = 5: −0.002). On validation the winner is ahead of XGBoost at k = 3 and
k = 5 on both cohorts.

## 6. Decision: how the RGCN takes dynamic graphs

1. **Input:** the graph snapshot rebuilt at each decision step from what is visible at that cutoff, of any size, in
   the fixed vocabulary (`rgcn-encoding/2` / `sg-graph-model-input/0.2`). No padding, no fixed-length vector.
2. **Reach:** 4 relational layers with residual connections. With the static features alongside, 6 layers is no
   better than 4 (validation 0.319 vs 0.324 native, 0.252 vs 0.260 scripted) and slower. This covers the 3–5 hop
   distance to the evidence.
3. **Readout:** the target resource's embedding, the average over the graph, and a "not yet in the graph" flag.
   Attention and target-only readout were tested and rejected.
4. **Static features alongside:** Karim's per-resource static features (B-full, 117) next to the graph embedding.
   They track how a resource's data spreads from agent to agent over the whole run, which the graph layers do not
   yet learn on their own.
5. **Not adopted:** time-gated messages, extra residuals without depth.

Model size: 87,619 parameters; CPU training about 1 minute per seed on native and 11 minutes on scripted.

## 7. Limits and next steps

- The scripted test split is small (24 / 72 / 120 positives in 36 groups); several scripted gains are consistent
  but not significant. Native is a pilot cohort.
- XGBoost still leads clearly at k = 1 on scripted test. The probe shows the graph holds that information
  (scripted k = 1: 0.346 with unlimited reach); learning it needs propagation that follows the data from agent to
  agent over time (as Karim's static flow features do), or the TGN on the event stream.
- The runtime records no trust class; if it did, untrusted inputs could be marked directly.
- Context beyond the graph (Youssef) would enter as extra node features; the vocabulary has room for it.
- Write authorization (who may change a file or a shared-memory entry) is now checked by the verifier
  (`allowed_writers`, meeting fixes); detecting contradictory or poisoned *content* needs message and memory content
  as input, which is a team decision (see [HOW-THE-GRAPHS-ARE-BUILT.md](HOW-THE-GRAPHS-ARE-BUILT.md), section 7).
- The deployment-policy context was tested as input (section 9) and is not adopted.

## 8. Hand-offs

- **Karim:** merge or review `leen/forecasting-fixes`; rebuild the caches; your static features stay useful next to
  the graph; for comparisons use the 5-seed means (your native 0.340 at k = 3 was a high seed).
- **Youssef:** context features go in as node features; trust class is not recorded by the runtime in either cohort.
- **Hassan:** the verifier now pins the policy in the ledger, checks writes (`allowed_writers`) and is cross-checked
  against the execution graph (`outcome_verification/README.md`); your native labels are unchanged (270 / 270 runs).
- **TGN (Karim + Hassan):** the shared export `--runs targets:<table>` gives exactly these rows and labels.

## 9. Deployment-policy context (meeting review, 22 November)

Hafez asked whether the model should know the policy it is forecasting against. `integration/policy_context.py`
gives each row the policy of its resource (which read, disclosure and write rules exist and how many parties they
allow) and, at step *k*, active agents outside each allowed set, tool calls naming the resource by outsiders, reads by
allowed readers and accepted messages from a reader to an outsider (13 columns; inputs: the policy file and the event
log only, never the ledger, a verdict or a label). It was added next to the static features of the winner
(`E7-L4-static-policy`, 5 seeds) and to XGBoost, same rows, split and protocol.

| | Val k = 3 | Test k = 1 / 3 / 5 | Held-out k = 1 / 3 / 5 | With minus without policy |
|---|---|---|---|---|
| Native E6-L4-static | **0.324** | 0.345 / 0.330 / 0.399 | 0.292 / 0.385 / 0.457 | |
| Native E7-L4-static-policy | 0.317 | 0.296 / 0.319 / 0.394 | 0.197 / 0.331 / 0.398 | test `000`, held-out `---` |
| Native XGBoost + policy | 0.259 | 0.459 / 0.393 / 0.379 | 0.321 / 0.270 / 0.387 | test `000`, held-out `00-` |
| Scripted E6-L4-static | **0.260** | 0.102 / 0.143 / 0.228 | — | |
| Scripted E7-L4-static-policy | 0.252 | 0.114 / 0.142 / 0.222 | — | test `+0-` |
| Scripted XGBoost + policy | 0.207 | 0.262 / 0.190 / 0.248 | — | test `0+0` |

**Decision: not adopted.** By the selection rule (validation k = 3) the policy context loses on both cohorts, and on
native it makes the R-GCN significantly worse on the unseen attack family. On scripted, the effects are small and
mixed (R-GCN +0.049 at k = 1 and −0.012 at k = 5; XGBoost +0.013 at k = 3). In Karim's cohort every run has the same
policy file, so the static facts only repeat the resource type the model already has. In Hassan's cohort the
policies differ by group; that the unseen family's policies differ from the training ones is a likely reason for the
held-out loss, not a measured one. The context stays available (`policy_features.py`) for a cohort whose policies vary within the training families.

## 10. Reproduce

Code: `feature/dynamic-graph-input` (`experiments/dynamic_graph/`) with Karim's code from `leen/forecasting-fixes`
checked out in `.runtime/worktrees/karim` and Hassan's from `feature/synthetic-scenario-generation` in
`.runtime/worktrees/hassan`. Outputs go to `.runtime/dynamic-graph/` only.

```bash
python experiments/dynamic_graph/diagnostics.py --cohort scripted
python experiments/dynamic_graph/baseline.py --cohort scripted
python experiments/dynamic_graph/variants.py --cohort scripted --variant E2-L4 E5-static E6-L4-static
python experiments/dynamic_graph/static_reference.py --cohort scripted
python experiments/dynamic_graph/policy_features.py --cohort scripted
python experiments/dynamic_graph/variants.py --cohort scripted --variant E7-L4-static-policy
python experiments/dynamic_graph/static_reference.py --cohort scripted --policy
python experiments/dynamic_graph/compare.py --cohort scripted
```

Every result file records the Karim commit and the graph encoding that produced it.
