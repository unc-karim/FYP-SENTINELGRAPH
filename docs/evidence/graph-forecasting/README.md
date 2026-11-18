# Retraining Karim's forecasting models on graph representations

Produced by `integration/forecasting_evaluation.py`, run locally on Windows (`fyp-ai`, Python 3.12.15,
scikit-learn 1.9.1, RTX 4000 Ada 20 GB).

**Labels are synthetic.** They are the hidden ground truth of Karim's proof-of-concept simulator
(`SentinelGraph_Additional_Baselines.ipynb`, seed 7): the first step at which a protected resource leaves
through a malicious external send. They are not independently verified resource-level compromise outcomes.
Every number below describes this simulator only.

## Setup

- **Runs:** 1,080 simulated runs (29,980 actions, 500 with a compromise), 79,103 (run, resource, cutoff) rows
  and horizons k = 1, 3, 5.
- **Split:** Karim's Week 6 `split_groups` (60/10/10/20 train/calibration/validation/test, seed 42) over 220
  scenario groups. The 50 relay-attack groups are the unseen-scenario `transfer` partition.
- **Same everything:** all variants share the same rows, partitions, seeds and models.
- **Models:** Karim's own code, read from his notebooks.
  - Week 6: `prevalence`, `event_lr` and `graph_lr`, via `train_and_score` (scaled LR, sigmoid calibration,
    isotonic horizon projection, F1 threshold).
  - PoC: Random Forest, Extra Trees and Gaussian NB (run weights, F1 threshold).

| Variant | Features | Infrastructure |
|---|---|---|
| K | Karim's 33 PoC features, computed from the simulator's own edge log (reference) | none |
| A | Karim's 86 audit-graph features | `origin/main` converter, cut at `available_seq = t` (no decision clock existed) |
| B | the same 86 | this branch: rebuilt at the t-th completed action |
| C | the 86 + 18 frozen `graphx__` features (104) | as B |

The adapter turns each simulator action into a request/completion record pair, the way runtime logs record
actions. It never reads the simulator's hidden state (`compromise`, `sens`, `markers`, the `malicious` flag
or the family); a test pins this.

## Reproduction of Karim's results

- **PoC notebook:** executed unchanged in 52 s. Its Random Forest AUPRC matches the published table within
  ±0.02 (`reproduction_poc_rf.csv`; the published values are rounded and were produced with scikit-learn 1.8).
- **Week 6 notebook:** executed end to end in 313 s, after two local-setup edits: the Colab-only install is
  guarded, and outputs go to a local folder. Model logic is unchanged.

## AUPRC (test / transfer)

| Model | k | A | B | C | K | prevalence |
|---|---|---|---|---|---|---|
| graph_lr, test | 1 / 3 / 5 | .038 / .105 / .154 | .112 / .264 / .340 | .139 / .336 / .424 | .139 / .361 / .488 | .016 / .047 / .078 |
| Random Forest, test | 1 / 3 / 5 | .031 / .090 / .147 | .087 / .258 / .340 | .134 / .341 / .401 | .207 / .417 / .523 | |
| graph_lr, transfer | 1 / 3 / 5 | .043 / .089 / .108 | .111 / .266 / .322 | .112 / .295 / .354 | .134 / .319 / .373 | .015 / .046 / .076 |
| Random Forest, transfer | 1 / 3 / 5 | .030 / .070 / .106 | .056 / .139 / .184 | .092 / .205 / .234 | .136 / .295 / .349 | |

Paired group bootstrap of AUPRC differences, 200 resamples, 95% CI (`bootstrap_auprc.csv`):

- **B − A:** positive in all 12 model/horizon/partition cells, with every CI above 0.
  At k=3: +0.16 to +0.17 on test, +0.07 to +0.17 on transfer.
- **C − B:**
  - Random Forest: positive in all 6 cells, CIs above 0 (+0.04 to +0.08).
  - graph_lr: positive in 5 of 6; transfer k=1 is ±0.00. The transfer k=3 CI touches 0.
- **C − K:**
  - Random Forest: negative in all 6 cells (−0.04 to −0.12), CIs below 0.
  - graph_lr: statistically tied at k=1 and k=3 (CIs include 0). K is better at k=5 on test (−0.06).

Threshold metrics at k=3, test (`metrics.csv` has every model, horizon and partition):

| | AUROC | precision | recall | F1 | FPR | FNR | Brier | ECE |
|---|---|---|---|---|---|---|---|---|
| graph_lr A | .690 | .087 | .472 | .146 | .243 | .528 | .043 | .003 |
| graph_lr B | .880 | .259 | .517 | .345 | .072 | .483 | .038 | .009 |
| graph_lr C | .899 | .271 | .642 | .381 | .084 | .358 | .036 | .008 |
| graph_lr K | .911 | .325 | .575 | .416 | .058 | .425 | .035 | .010 |
| RF A | .722 | .092 | .302 | .141 | .146 | .698 | .045 | .027 |
| RF B | .864 | .292 | .265 | .278 | .031 | .735 | .039 | .014 |
| RF C | .890 | .335 | .477 | .393 | .046 | .523 | .036 | .012 |
| RF K | .909 | .404 | .606 | .484 | .044 | .394 | .034 | .010 |

Calibration: Karim's sigmoid calibration keeps ECE ≤ 0.03 for every variant; see `reliability_graph_lr_k3.png`.

## Early warning (k=5, Karim's false-alarm-budget rule)

The threshold is set on validation clean runs; a compromise counts as caught if a warning fires within the
5 actions before it.

| graph_lr, test | 10% budget | 20% | 40% |
|---|---|---|---|
| A | .12 caught / .10 alarmed | .16 / .23 | .25 / .36 |
| B | .26 / .13 | .49 / .26 | .80 / .54 |
| C | .29 / .10 | .47 / .33 | .74 / .50 |
| K | .41 / .18 | .52 / .25 | .72 / .39 |

- **Median lead time:** 3–5 actions for every variant.
- **B over A:** clearly earlier warnings.
- **C over B:** no consistent improvement. The Random Forest catches fewer at 10% (.13 vs .26).
- **Budget drift:** on test, clean-run alarm rates exceed the 40% budget set on validation (.50–.54 for B and
  C), so these operating points do not transfer exactly.

## Ablation (Random Forest, C, test AUPRC; `ablation.csv`)

| V2 group | C without it, k=3 / k=5 | B with it, k=3 / k=5 |
|---|---|---|
| recency (2 features) | .285 / .366 (C: .341 / .401) | .307 / .378 (B: .258 / .340) |
| lineage (4) | .299 / .382 | .291 / .369 |
| size, actors, pending, roles, candidate, coverage | within ±.012 of C | within ±.005 of B |

- **What carries the C gain:** recency and time-ordered lineage. Validation shows the same ranking.
- **What adds nothing here:** pending, destination roles and candidate lineage are constant or empty in this
  simulator, so they cannot help on this data. That is not evidence for or against them on real logs.
- **RF importance:** the V2 additions take 25.7% of total importance. The top two are
  `graphx__resource_last_event_age_steps` (.064) and `graphx__resource_activity_input_count` (.045).

## Cost

| | A | B | C | K |
|---|---|---|---|---|
| Prefix rebuild per row, p50 / p95 | 1.5 / 3.1 ms | 3.0 / 7.1 ms | 3.0 / 7.1 ms | n/a (simulator log) |
| Feature extraction per row, p50 | 0.10 ms | 0.15 ms | +0.10 ms | 2.4 s for all rows |
| RF fit / inference per row | 0.69 s / 4.7 µs | 0.96 s / 5.8 µs | 1.30 s / 7.9 µs | 0.45 s / 2.8 µs |
| Week 6 `train_and_score` (3 horizons) | 111 s | 111 s | 109 s | 109 s |
| Constant columns | 54 of 86 | 54 of 86 | 61 of 104 | 0 of 33 |

- **Rebuild size:** A's prefixes are smaller because they cut early.
- **Week 6 time:** dominated by Karim's per-row isotonic projection loop, not by features.
- **Memory:** feature construction peaks at 8.4 MiB of Python allocations (20 runs). Process RSS reached
  3.1 GB with all four model sets in memory.
- **Artifacts:** 150–180 MB per variant, kept under `.runtime/` (git-ignored). Hashes are in `summary.json`.
- **GPU:** all of Karim's estimators are CPU-only scikit-learn models. GPU memory stayed at the desktop's
  baseline of 1.8–1.9 GB with ≤ 2% utilization throughout, so nothing was forced onto the GPU.

## Variable-size graph (`sg-graph/0.1`)

Not used. Every Karim model takes one fixed-length numeric vector per row, so a variable-size graph needs an
encoder (a graph kernel or GNN) that his architecture does not have. Forcing one in would be a new model.

## Leakage checks

- **Shuffled training labels** (`shuffled_label_control.csv`): every variant scores at prevalence (k=3 test:
  .042–.044 vs .047).
- **Groups:** never split across partitions, and the relay attack appears only in transfer.
- **No evaluator labels or hidden simulator state** reach events (tested).

## Conclusion (synthetic labels only)

- **Infrastructure (B vs A):** a large, significant gain in accuracy, generalization and early warning. Most
  of it comes from aligning features to completed actions, which the decision clock provides. A sees only
  about half the actions at each cutoff.
- **Extended features (C vs B):** a significant gain in AUPRC and transfer AUPRC for both models in most
  cells, with no earlier warnings, slightly higher cost, and no change in calibration.
- **Against Karim's own PoC features (K):** C is worse with Random Forest and tied with graph_lr at k ≤ 3.
  K reads the simulator's taint directly; the audit-graph features have no trust-aware path feature, and 54 of
  the 86 are constant on these runs.
- **Overhead:** not reduced.

Reproduce:

```powershell
New-Item -ItemType Directory -Force .runtime/graph-forecasting/origin-main
```
```powershell
git archive origin/main event_normalization integration provenance memory common -o .runtime/graph-forecasting/origin-main.tar
```
```powershell
tar -xf .runtime/graph-forecasting/origin-main.tar -C .runtime/graph-forecasting/origin-main
```
```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -m integration.forecasting_evaluation all
```
