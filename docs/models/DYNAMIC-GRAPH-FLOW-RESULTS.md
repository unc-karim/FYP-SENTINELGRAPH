# Dynamic-graph features in the R-GCN: week 9 results

Karim's week 9 task: *replace the static features with dynamic-graph features, test them in the R-GCN, and add
Youssef's context.* This follows Leen's [DYNAMIC-GRAPH-INPUT.md](DYNAMIC-GRAPH-INPUT.md), whose winner
`E6-L4-static` (here `L4-static`) is the bar. Same protocol, both team cohorts, 5 seeds per variant.

## In short

- **Native: the dynamic-graph features help.** `L4-flow` wins on the selection rule (validation AP at k = 3:
  0.364 against E6's 0.325). Flow plus static (`L4-flow-pool-static`) is **significantly better than E6** on the
  unseen attack family at every k and on test at k = 1 and k = 5. Against the plain graph (`L4`), flow lifts the
  unseen family from 0.242 to 0.416 at k = 3.
- **Scripted: no gain.** Flow plus static ties E6 (0.265 against 0.262, no significant difference); flow without
  static is worse.
- **Youssef's B1 context: a large gain on scripted, nothing on native.** On scripted every B1 variant is
  significantly better than its parent at every k (test k = 3: 0.146 → 0.471). On native B1 never fires.
  The scripted gain is inflated by an easy cohort (section 5); Youssef's harder cohort is the better estimate.
- **B2R adds nothing on top of B1** on either cohort.
- **Nothing is broken.** All 11 unit tests pass, every variant has all 5 seeds, and both bundles were hash-checked.

## 1. What the dynamic-graph features are

Leen's E6 only matches the static XGBoost because the 117 static B-full features sit next to the graph embedding.
Those features describe how a protected resource's content spreads: which agents hold it and which resources are
potential copies. The R-GCN graph at a step is shared by every protected resource, so its nodes cannot say this.

**Flow marks** (`forecasting/flow_labels.py`) put that information on the graph nodes instead, once per
(decision step, protected resource), computed only from the graph prefix at the cutoff:

| Mark | Node |
|---|---|
| `target` | the protected resource |
| `holder`, `holder_age` | an agent that may hold the resource's content, and for how long |
| `direct_reader` | an agent that read the resource successfully |
| `copy`, `copy_age`, `copy_reader` | a resource written by a holder after it held the content (potential copy), its age, and who read it |
| `flow_activity` | an activity that moved the content |
| `denied` | an activity whose action on the resource was denied |
| `copy_version` | a memory version of a potential copy |

The walk mirrors the exporter's `potential_flow` event for event, and a test checks that the marks rebuild the
static `lin__*` counts exactly, so the marks carry the same information as the static block, placed on nodes.

## 2. Setup

### Pipeline (everything except the model choices is the real team system)

| Piece | Owner | Used |
|---|---|---|
| Agent runtime producing the event logs | team | both cohorts |
| Normalization and provenance graph | team, Leen's graph builder | R-GCN input (`rgcn-encoding/2`) |
| Compromise labels | Hassan's verifier | scripted: `strict` rule; native: `verifier` rule |
| Native cohort, 270 scored sessions, 11,700 rows | Hassan (v1.1) | yes |
| Scripted cohort, 57,267 rows | Karim | yes |
| Static B-full features (117) and the E6 model | Karim / Leen | `*-static` variants |
| Flow marks and the dynamic R-GCN | Karim | this week |
| B1 binding and B2R lineage tables | Youssef, his CLIs unchanged | `*-b1`, `*-b1b2r` |

**Data:** both cohorts are controlled synthetic evaluations. In scripted a script makes the agent's choices; in
native Hassan's fixture client does. Neither is live Qwen (both manifests: "G1 not satisfied"). Live Qwen
validation is still pending.

### Protocol

Identical to Leen's: `forecasting.rgcn.train` (loss, `pos_weight`, epochs, best epoch on validation AP at k = 3,
Platt calibration, horizon projection) with only the model class swapped, and `forecasting.experiment.evaluate`
for scoring. Seeds 7–11. **The winner is chosen on mean validation AP at k = 3**, never on test or the held-out
family. Differences use the group bootstrap on seed-averaged predictions against `L4-static` (E6), the static
XGBoost (`XGBoost B-full`), and for each context variant its parent without that block. Codes: `+` significantly
better, `-` significantly worse, `0` no significant difference, for k = 1, 3, 5. AP is higher-is-better.

### Variants (`forecasting/dynamic_rgcn.py`)

| Variant | Layers | Static (117) | Flow marks | Flow readout | Context | Params (scripted) |
|---|---|---|---|---|---|---|
| `L4` | 4 | | | | | 83,875 |
| `L4-static` (= E6) | 4 | ✓ | | | | 87,619 |
| `L4-flow` | 4 | | ✓ | | | |
| `L4-flow-pool` | 4 | | ✓ | ✓ | | |
| `L2-flow` | 2 | | ✓ | | | 50,979 |
| `L4-flow-static` | 4 | ✓ | ✓ | | | 93,699 |
| `L4-flow-pool-static` | 4 | ✓ | ✓ | ✓ | | 94,755 |
| `L4-static-b1` | 4 | ✓ | | | B1 | 87,779 |
| `L4-flow-b1` | 4 | | ✓ | | B1 | 90,115 |
| `L4-flow-pool-static-b1` | 4 | ✓ | ✓ | ✓ | B1 | 94,915 |
| `L4-flow-pool-static-b1b2r` | 4 | ✓ | ✓ | ✓ | B1 + B2R | 95,075 |

The flow readout adds the mean of the marked nodes and their log count. Context columns enter the readout next
to the static block and are standardized on training rows; they add 32 weights per column and nothing else.

## 3. Native (Hassan's cohort; held-out = unseen `combined_review` family)

Mean AP over 5 seeds, ranked by validation at k = 3.

| Variant | Val k = 3 | Test k = 1 / 3 / 5 | Held-out k = 1 / 3 / 5 | vs E6 test / held-out | vs XGBoost test / held-out |
|---|---|---|---|---|---|
| **L4-flow** | **0.364** | 0.260 / 0.305 / 0.377 | 0.318 / 0.416 / 0.479 | `000` / `00+` | `000` / `0++` |
| L4-flow-pool | 0.358 | 0.394 / 0.321 / 0.391 | 0.421 / 0.453 / 0.495 | `000` / `000` | `000` / `+++` |
| L4-flow-pool-static | 0.346 | 0.438 / 0.346 / 0.424 | 0.513 / 0.443 / 0.511 | `+0+` / `+++` | `00+` / `+++` |
| L4-flow-pool-static-b1b2r | 0.337 | 0.406 / 0.347 / 0.412 | 0.426 / 0.428 / 0.497 | `+00` / `0+0` | `000` / `0++` |
| L4-flow-static | 0.336 | 0.305 / 0.343 / 0.405 | 0.344 / 0.433 / 0.498 | `000` / `0+0` | `000` / `0++` |
| L2-flow | 0.333 | 0.176 / 0.278 / 0.372 | 0.281 / 0.260 / 0.275 | `000` / `0--` | `000` / `00-` |
| L4-static (E6) | 0.325 | 0.311 / 0.328 / 0.402 | 0.269 / 0.371 / 0.457 | — | `000` / `000` |
| L4 | 0.290 | 0.228 / 0.295 / 0.370 | 0.253 / 0.242 / 0.337 | `000` / `0--` | `000` / `00-` |

- Every 4-layer flow variant beats E6 on validation, and all of them beat or tie it on the unseen family.
- `L4-flow-pool-static` has the strongest tested result: significantly better than E6 on the unseen family at every
  k and on test at k = 1 and k = 5, and better than XGBoost on the unseen family at every k.
- Depth still matters: `L2-flow` is significantly worse than E6 on the unseen family at k = 3 and k = 5.
- Context: B1 is zero on every native row, so only `L4-flow-pool-static-b1b2r` ran, and only one B2R column
  (`cont__source_observed`) varies. It ties `L4-flow-pool-static` on the averages; there is no parent bootstrap,
  because the parent with B1 has no native run.

## 4. Scripted (Karim's cohort; no held-out family)

| Variant | Val k = 1 / 3 / 5 | Test k = 1 / 3 / 5 | vs E6 test | vs XGBoost test | vs parent test |
|---|---|---|---|---|---|
| **L4-static-b1** | 1.000 / **0.579** / 0.515 | 0.923 / 0.471 / 0.426 | `+++` | `+++` | `+++` (L4-static) |
| L4-flow-pool-static-b1 | 1.000 / 0.576 / 0.518 | 0.948 / 0.482 / 0.430 | `+++` | `+++` | `+++` (L4-flow-pool-static) |
| L4-flow-pool-static-b1b2r | 1.000 / 0.567 / 0.516 | 1.000 / 0.507 / 0.442 | `+++` | `+++` | `000` (… -b1) |
| L4-flow-b1 | 1.000 / 0.497 / 0.452 | 0.949 / 0.459 / 0.413 | `+++` | `+++` | `+++` (L4-flow) |
| *without context:* | | | | | |
| L4-flow-pool-static | 0.195 / **0.265** / 0.383 | 0.115 / 0.145 / 0.225 | `000` | `000` | |
| L4-static (E6) | 0.167 / 0.262 / 0.336 | 0.127 / 0.146 / 0.227 | — | `000` | |
| L4-flow-pool | 0.069 / 0.259 / 0.360 | 0.069 / 0.115 / 0.188 | `---` | `---` | |
| L4-flow-static | 0.221 / 0.251 / 0.359 | 0.155 / 0.144 / 0.219 | `000` | `000` | |
| L4 | 0.099 / 0.193 / 0.325 | 0.094 / 0.147 / 0.225 | `000` | `-00` | |
| L2-flow | 0.078 / 0.179 / 0.286 | 0.070 / 0.133 / 0.209 | `-00` | `-00` | |
| L4-flow | 0.102 / 0.172 / 0.269 | 0.057 / 0.128 / 0.204 | `-00` | `-00` | |

- Without context, the selection rule picks `L4-flow-pool-static` (0.265), level with E6 (0.262) and with XGBoost.
  Flow marks without the static block are worse at k = 1, and `L4-flow-pool` is worse at every k.
- With B1, the rule picks `L4-static-b1` (0.579); the flow version is 0.003 behind on validation and 0.011 ahead
  on test k = 3. Flow makes no real difference once B1 is in.

## 5. Why B1 scores so high on scripted

With B1, validation AP at k = 1 is exactly 1.000 on every seed of every variant. This is not a bug: in the scripted
cohort, a pending instruction that names a potential copy of the protected resource (`bind__pending_names_*`,
about 7% of rows) occurs almost only in attacks, so B1 nearly gives the answer away. The scripted cohort has no
benign runs built to look the same.

Youssef measured B1 on a cohort built to be hard for it ([lineage_binding.md](context/lineage_binding.md)): hard
negatives identical to an attack except the final read, look-alikes, sealed wording and names, and two held-out
families. There his static R-GCN with B1 reaches k = 1 AP 0.57 on all runs (0.78 on seen families, 0.04 on the
family where B1 never fires) and 0.29 at k = 3.

**The two results cannot be ranked against each other**: different cohorts and different models. What they share:
B1 gives a large, significant gain in both the static and the dynamic R-GCN, and it does not fire on native. For
the size of the gain, use Youssef's number, not this one.

## 6. Decision

1. **Native:** adopt the flow marks. By the selection rule the winner is `L4-flow`; the variant with the strongest
   tested gains is `L4-flow-pool-static` (flow marks + flow readout + static block). Both beat E6 on validation.
2. **Scripted:** flow marks are not needed; `L4-flow-pool-static` and E6 are level.
3. **The static block is not replaced yet.** On both cohorts, flow without static never significantly beats E6,
   and on scripted it is worse at k = 1. The best models keep both.
4. **B1:** keep it as an input where it fires. It is permitted evidence only. Its scripted gain should be reported
   with the caveat in section 5.
5. **B2R:** not adopted. It adds nothing significant on top of B1, and it reads restricted payloads.

## 7. Limits

- Both cohorts are synthetic; live Qwen validation is pending.
- "Flow beats the plain graph (`L4`)" is a large gap in the averages but was not bootstrapped (the comparison runs
  against E6 and XGBoost). One more `compare` against `L4` would test it.
- GPU training is not bit-for-bit repeatable (atomic scatter). A rerun moves the numbers within seed noise.
- Scripted test has only 36 scenario groups, so many scripted differences cannot be called significant.
- Native is the smaller cohort; its held-out family is one family.

## 8. Reproduce

Branch `karim/context-inputs`. Results: `MyDrive/sentinelgraph/dynamic-results/`; context tables:
`MyDrive/sentinelgraph/context-tables/`. Everything ran in one Colab notebook on a T4,
[`notebooks/forecasting/SentinelGraph_Week9_All_Colab.ipynb`](../../notebooks/forecasting/SentinelGraph_Week9_All_Colab.ipynb):

| Part | Code | What |
|---|---|---|
| Native flow runs, scripted part 1 | `sg_dynamic_bundle.zip` (`0120e85`) | earlier notebook |
| A | `sg_context_bundle.zip` (`33017b9`) | unit tests, 11 passed |
| B | `0120e85` | scripted part 2: `L4`, `L4-flow-static`, `L2-flow`, `L4-flow-pool-static` |
| C | `33017b9` | Youssef's B1 / B2R tables with his unchanged CLIs, firing check |
| D | `33017b9` | context variants, then both comparisons |

The two bundles contain byte-identical data files, so all variants of a cohort share rows, labels and split.

```bash
python -m forecasting.flow_labels native
python -m forecasting.dynamic_rgcn run --cohort native --variant L4-flow L4-flow-pool-static
python -m context_features.binding build --cohort scripted --karim . --data .runtime/forecasting
python -m context_features.lineage.features build --cohort scripted --measure approx --karim . --data .runtime/forecasting
python -m forecasting.context_inputs check --cohort scripted
python -m forecasting.dynamic_rgcn run --cohort scripted --variant L4-static-b1
python -m forecasting.dynamic_rgcn compare --cohort scripted
```
