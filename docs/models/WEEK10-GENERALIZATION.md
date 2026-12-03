# Week 10: generalization, configurations and adaptation of the forecaster (plan and code; results pending)

> **The main week-10 study now runs on live Qwen: [WEEK10-LIVE-QWEN.md](WEEK10-LIVE-QWEN.md)** (`forecasting/live_study.py`,
> lab-PC notebook). The team moved to live runs on 2 Dec. This synthetic study (native and scripted cohorts) is kept as
> supporting evidence: it has more families, but no real model behaviour.

Karim's task from meeting 11 (28 Nov 2026): *investigate improvements to the forecasting model, focusing on predictive
performance and generalization; evaluate alternative forecasting configurations; investigate model adaptation.*
It builds on [the week-9 results](DYNAMIC-GRAPH-FLOW-RESULTS.md). Code: `forecasting/generalization.py`. Run:
[`notebooks/forecasting/SentinelGraph_Week10_Generalization_Colab.ipynb`](../../notebooks/forecasting/SentinelGraph_Week10_Generalization_Colab.ipynb).

## What is unchanged

The week-9 protocol: `forecasting.rgcn.train` (loss, `pos_weight`, best epoch on validation AP at k = 3, Platt
calibration, horizon projection), `experiment.evaluate`, the group bootstrap, seeds 7-11, native 40 epochs and
scripted 25. **Every choice is made on validation only**; test and held-out rows are only scored.

The trainer gained keyword-only options (learning rate, weight decay, `pos_weight` power, focal loss, the partition
trained and calibrated on, last-epoch instead of best-epoch, start and saved weights) and the dynamic model gained
`hidden` and `dropout`. Their defaults are the original expressions: on a toy cohort, every week-9 variant and both
original `rgcn.train` paths give **bit-identical** predictions to the code before the change, and a unit test keeps the
default path recording nothing new. Leen's, Youssef's and Hassan's studies that call the trainer are unaffected.

Outputs go to `dynamic-results/<cohort>/week10/` only; week 9's `runs/`, comparison and static-reference files are
read, never written (checked by a test).

## Experiments

| | Question | Design | Compared with |
|---|---|---|---|
| C | Do flow marks beat the plain graph? (week 9 left it unbootstrapped) | week 9's finished runs, no training | `L4` |
| D | Does the gain hold for every unseen family, or only `combined_review`? | native, leave one family out: each of the 6 families is held out once; other families keep their split; `combined_review` (no split of its own) is drawn 60/20/20 by whole groups when it is not held out. The `combined_review` fold *is* the week-9 split (a reproduction check) | E6 (`L4-static`) and XGBoost B-full, per fold; mean and spread over families; folds where the difference is significant |
| E | How cheaply does the model adapt to a new family? | native unseen family: 5 fixed evaluation groups, a pool of 4; adaptation sets of 1, 2, 4 groups (5, 10, 20 runs), 3 draws, 3 seeds. Recalibrate (Platt refitted on the adaptation runs), fine-tune (10 epochs from the source weights at lr 1e-3, last epoch, calibrated on the adaptation runs), retrain (adaptation runs added to train, from scratch) | the source model on the same evaluation groups (zero-shot) |
| F | Is the architecture or training recipe the limit? | one change at a time around the native base chosen by week 9's rule: 3 or 5 layers, width 64, dropout 0.2, lr 1e-3, weight decay 1e-3, `pos_weight` power 0 or 1, focal loss (gamma 2); the base itself rerun on the same code | the base rerun and XGBoost |
| G | Does a model trained on one runtime work on the other? | train on native, score scripted; train on scripted, score native (E6 and `L4-flow-pool-static`) | the in-domain week-9 model on the same rows |
| H | Saved live Qwen (tables only) | XGBoost B-full fitted on native or scripted, applied once to Hassan's saved-Qwen tables | AP on the source's validation |
| all | Do five seeds averaged beat one? | every configuration's seed-averaged predictions scored as one more model | its single-seed mean |

Things to say plainly when reporting:

- **Recalibration cannot improve ranking.** Platt is monotone per horizon, so it moves AP only slightly (through the
  horizon projection); judge it on Brier and ECE.
- **Fine-tuning is calibrated on its own adaptation runs** (no target validation exists), so its threshold-based
  metrics are optimistic; AP is not affected by the threshold.
- **The R-GCN cannot run on the saved Qwen cohort**: it needs the event logs to build graphs, and the archive holds
  tables. Part H is XGBoost only. An R-GCN result on Qwen needs the raw captures.
- **Native folds are small** (6 families, 54 groups); a fold's validation can be thin. A fold without both classes in
  train, validation or the held-out family is skipped and listed in `lofo/skipped_folds.csv`, never silently dropped.
- Both cohorts are still synthetic; only part H touches real Qwen behaviour.

Leen's hard-negative cohort (`hn-train`) is not in this run: the flow variants need a flow cache built from its event
logs, which are on Leen's machine. Adding it needs her cohort folder and one `flow_labels` cache build.

## Run

```bash
python -m pytest -q --noconftest tests/forecasting/test_generalization.py
python scripts/forecasting/code_bundle.py --out sg_week10_code.zip   # from a committed tree; upload to MyDrive/sentinelgraph/
```

Then Runtime → Run all in the notebook. Part B runs every experiment for one epoch and one seed first and stops the
notebook if anything fails. Every finished seed is saved to Drive and skipped on a rerun.

| Output (under `dynamic-results/`) | Content |
|---|---|
| `<cohort>/week10/against_L4_e*_cuda.csv` | C: each variant minus `L4`, group bootstrap |
| `native/week10/lofo/lofo_across_families.csv`, `lofo_significance_k3.csv`, `lofo_summary.csv`, `lofo_bootstrap.csv` | D |
| `native/week10/adapt/<base>/adapt_summary.csv`, `adapt_bootstrap.csv`, `plan.csv` | E |
| `native/week10/grid/<base>/grid_summary.csv`, `grid_bootstrap.csv` | F (ranked by validation AP at k = 3) |
| `<target>/week10/transfer/from-<source>/transfer_summary.csv`, `transfer_bootstrap.csv` | G |
| `qwen/week10/xgb-from-<source>/metrics.csv` | H |

Each seed folder has week 9's layout (`predictions_seed*.parquet`, `summary_seed*.json`, `metrics_seed*.csv`), so
Hassan's review tool (`forecasting.review evaluate`) reads any of them unchanged.
