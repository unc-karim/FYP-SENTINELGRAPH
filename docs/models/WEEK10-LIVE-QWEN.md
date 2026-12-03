# Week 10 on live Qwen: improvements, configurations, unseen families, adaptation and the baseline comparison

*Karim, 3 Dec 2026. Code: `forecasting/live_study.py`. Run: [`notebooks/forecasting/SentinelGraph_Week10_Live_Qwen_LabPC.ipynb`](../../notebooks/forecasting/SentinelGraph_Week10_Live_Qwen_LabPC.ipynb)
(lab PC, RTX 4000). Tests: `tests/forecasting/test_live_study.py`. Results: pending the lab-PC run; the notebook writes
them to `<sg>/karim/week10/`, and `final/SUMMARY.md` holds the headline table.*

This is the main week-10 study. It runs on the **live Qwen3-8B runs** that the team now uses for everything.
[The synthetic study](WEEK10-GENERALIZATION.md) (native and scripted cohorts) stays as supporting evidence. It is
cheaper and has more families, but no real model behaviour.

## 1. Data and protocol: Youssef's, unchanged

Data rows, verifier labels, B1r columns, graph tensors and partitions all come from the forecasting-recovery study
(`experiments/forecasting_recovery/train.assemble`, `docs/validation/forecasting-recovery/PROTOCOL.md`).

| role | runs | partition |
|---|---|---|
| historical live `flv` | 424 | by family (Youssef's HIST_CAL and HIST_VAL sets) |
| `pilot` + `dev` + `dev2` | 45 + 465 + 780 | lineages a/b train, c calibration, d validation (14 families) |
| sealed `test` + `testx` | 190 + 304 | scored only in `final`; 14 development families on sealed lineages, plus 4 unseen families |

Training uses Karim's trainer `forecasting.rgcn.train` through `dynamic_rgcn`:

- 25 epochs;
- best epoch chosen by validation AP at k = 3;
- Platt calibration on the calibration partition;
- isotonic horizon projection.

Metrics use Youssef's code (`evaluate.evaluate`, `analysis.paired`, `false_alarms`, `monotonicity`):

- run-weighted AP, with a 95 % interval from a scenario-family bootstrap;
- AUROC;
- anticipation of exact-onset compromises and lead time;
- false alarms per benign execution.

Operating points (F1 and 1/5/10 % FPR) always come from live validation.

**The test.** Youssef opened the sealed test once, on 2 Dec, to evaluate his pre-registered choice (F10). Everything
in this study is chosen on live validation. The test numbers from `final` are a **post-hoc comparison on an
already-opened test** and are reported that way.

**What is written.** Only `<sg>/karim/` is written. Nothing under `<sg>/fr/` (Youssef's scores, bundles and models) is
touched. A test checks this.

## 2. What is compared

| system | what it is | source |
|---|---|---|
| **F10** | team default since 2 Dec: E6-L4-static + 7 B1r columns, live-trained, 10 members (Youssef) | his saved scores |
| **XGBoost** (baseline 1) | Karim's 117 static features + 7 B1r columns, the same live training rows | his saved scores |
| **registry rule** (baseline 2) | alert when an open instruction names the protected resource and its recipient may not read it | his saved scores |
| B | previous default (1 Dec, scripted-trained, B1): the "before" | his saved scores |
| `E6-b1r` | F10's architecture retrained with this trainer: the like-for-like reference for every new configuration | this study |
| `E6` | the same without B1r (= recovery arm E) | this study |
| `flow-b1r`, `flow-static-b1r`, `flow-pool-static-b1r`, `flow-pool-static` | Karim's target-conditioned flow marks (week 9) on live data, with or without static, pooling and B1r | this study |

**Why these two baselines.** On the sealed test:

- **XGBoost** is the strongest learned baseline. Its AP is 0.310 / 0.363 / 0.788 at k = 1 / 3 / 5, against F10's
  0.360 / 0.373 / 0.784. Its paired difference from F10 at k = 3 has an interval that includes 0.
- **The registry rule** is the strongest non-learned baseline. At F10's F1 threshold it anticipates the same 91 of 133
  compromises, and it has no training data to overfit.

A third baseline, such as a sequence model over the event stream or an LLM-judge monitor, would add a different family
of method. However, neither exists in the repository on the recovery rows, and the time is better spent on the two
that set the bar.

## 3. Stages and the questions they answer

| stage | question | design | output (`<sg>/karim/week10/`) |
|---|---|---|---|
| `flow` | (prerequisite) | flow marks for every live run from its `events.jsonl`. Every re-encoded graph must equal Youssef's cached tensor, or the run fails | `flow_report.json`, `<sg>/karim/flow/*.pkl` |
| `variants` | Does a better model exist on live data? | 6 configurations × 5 seeds; each 5-seed ensemble vs E6-b1r, F10, XGB and the rule (paired family bootstrap) | `variants/variants_ranking.csv`, `variants/dev_comparison/*.csv` |
| `grid` | Is the training recipe or the size the limit? | one change at a time around the best variant: L3, L5, width 64, dropout 0.2, lr 1e-3, weight decay 1e-3, pos_weight power 0 or 1, focal loss; 3 seeds each | `grid/<base>/grid_ranking.csv` |
| `select` | which configuration? | highest ensemble AP at k = 3 on live validation; within 0.01, the simpler one | `selection.json` |
| `final` | Is it better than the default and the baselines? | selection + E6-b1r with 10 seeds (the same count as F10); every system on identical rows, on live validation and the sealed test | `final/comparison_{dev,test}/*.csv`, `final/SUMMARY.md` |
| `lofo` | How much worse is an attack family the model never saw? | for each of the 14 development families: train without it, score its lineages c and d, compare with the model that saw it (run bootstrap). Benign families have no AP, so their alert rate is reported instead | `lofo/lofo_summary.csv` |
| `adapt` | Can a few labelled runs fix a missed family? | memory relay (0 of 26 on the test, for every system): zero-shot, recalibrate, fine-tune (10 epochs at lr 1e-3, from the zero-shot weights), retrain; with 5, 10 and 20 runs, 3 draws and 3 seeds | `adapt/f08_memory_relay/adapt_summary.csv` |

### Caveats to state when reporting

- **LOFO on lineage c:** the "seen" model was calibrated on lineage c, which is part of the held-out rows. This
  slightly favours the seen model. The epoch-selection effect on lineage d is similar.
- **Recalibration cannot change ranking within a horizon.** Judge it on Brier, not AP.
- **The fine-tuned model is calibrated on its own adaptation runs,** so its threshold metrics are optimistic. AP is
  unaffected.
- **E6-b1r is not F10 bit for bit.** F10 was trained with Youssef's deterministic `fasttrain`. E6-b1r is the same
  architecture and inputs in Karim's trainer, so that the new configurations are compared with a reference trained the
  same way. F10 itself is still in every table.

## 4. Is the live Qwen evaluation at literature level?

**On method, yes. On scale and diversity, not yet.**

**What is at literature level:**

- **Real model behaviour.** A real LLM agent (Qwen3-8B) runs through the unchanged team runtime, with real tool calls,
  memory and multi-agent handoffs. Compromises are labelled by an independent verifier (Hassan's) from what actually
  happened, not from scripts.
- **A rigorous protocol.** Selection uses validation only. A pre-registered, sealed test was scored once. Held-out
  families test generalization. Intervals come from a family-level bootstrap, and paired comparisons are made on
  identical rows.

This is more careful than most agent-security papers, which report a single attack success rate.

**Where it falls short of the published benchmarks:**

| | this study | AgentDojo (Debenedetti et al., NeurIPS 2024) | InjecAgent (Zhan et al., Findings of ACL 2024) | Agent Security Bench (Zhang et al., ICLR 2025) |
|---|---|---|---|---|
| tasks / cases | 18 team-written families (14 + 4 unseen), about 2,200 live sessions | 97 user tasks, 629 security test cases, 4 environments | 1,054 test cases, 17 user tools, 62 attacker tools | 10 scenarios, 400+ tools, 27 attack and defence methods |
| models | one: Qwen3-8B, 4-bit quantized, local | many, open and closed | many | many |
| what is measured | onset-level forecasting k steps ahead | end-of-episode attack success and utility | end-of-episode attack success | end-of-episode attack success and utility |

Three gaps follow:

1. **One small model.** A quantized 8B model behaves differently from frontier models: it is more often confused and
   less often deliberately compromised. A forecaster trained on it may not transfer.
2. **The team wrote the scenarios.** The families and the resource registry are designed by the people who built the
   forecaster. The 4 unseen families help, but they were written by the same team.
3. **Few positives per mechanism.** The test has 133 exact-onset compromises; the memory relay has 26.

**What forecasting adds that the benchmarks lack.** No public benchmark gives per-step compromise onsets, which a
forecaster needs. In that respect the task is new, and the closest comparison is with runtime monitors, not with attack
benchmarks.

**To reach literature level (next steps; Karim cannot do them alone):**

- **(a) Benchmark-derived scenarios.** Port a subset of AgentDojo's or InjecAgent's injection tasks into the runtime as
  new families, and score them as further unseen families.
- **(b) A second model family** (for example Llama-3.1-8B, or a hosted model), to train on one and test on the other.
- **(c) Attack success rate per family,** next to the forecasting metrics, so the attack side can be compared with the
  published numbers.

## 5. Run

```bash
python -m pytest -q --noconftest tests/forecasting/test_live_study.py
python -m forecasting.live_study flow --sg .runtime/sg --workers 12
python -m forecasting.live_study variants --sg .runtime/sg --device cuda
python -m forecasting.live_study grid --sg .runtime/sg --device cuda
python -m forecasting.live_study final --sg .runtime/sg --device cuda
python -m forecasting.live_study lofo --sg .runtime/sg --device cuda
python -m forecasting.live_study adapt --sg .runtime/sg --device cuda
```

The notebook runs the same commands in this order, after a 1-epoch smoke test of every stage. Every finished seed is
saved, and a rerun skips it. Results name their commit; training refuses uncommitted `forecasting/` code.
