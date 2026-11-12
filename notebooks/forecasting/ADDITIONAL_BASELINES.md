# Early-warning proof of concept (additional baselines)

`SentinelGraph_Additional_Baselines.ipynb` is a self-contained proof of concept for Karim's Week 6 task
(preliminary forecasting baseline, quantitative evaluation, computational cost). It asks one question:

> If attacks on a multi-agent system leave a trail in a temporal provenance graph, can simple models
> forecast the compromise of a *specific* protected resource before it happens, and does the provenance
> graph add anything beyond plain event counts?

It deliberately uses only **additional** baselines (Random Forest, Extra Trees, Gaussian Naive Bayes).
The report's models (logistic regression, XGBoost, sequence model, R-GCN; §3.4.2, Table 5.3) are left
for the full evaluation on the team's verified data.

## How to run

Open it in Google Colab (or Jupyter locally) and choose *Run all*. It needs no uploads or downloads and
runs on CPU in about 40 seconds. Outputs go to `/content/sentinelgraph_poc/<timestamp>/` in Colab or to
`./sentinelgraph_poc_outputs/<timestamp>/` locally (git-ignored). Everything is seeded, so results are
the same on every run with the same package versions.

## What it does

1. **Simulates 1,080 multi-agent runs** (3 agents, ~28 logical actions each) using the team's provenance
   vocabulary from `provenance/conversion.py`: Agent / Activity / Information / Resource nodes with
   `ACTED_BY`, `USED`, `GENERATED`, `READ_FROM`, `WROTE_TO`, `HAS_VERSION`, `SENT_TO` edges. Families:
   benign, authorized (sends protected data to an approved partner), blocked attack (exfiltration denied),
   direct attack, delayed memory-poisoning attack, and, for transfer only, an unseen multi-hop
   message-relay attack. Benign runs regularly mix untrusted and protected data too (hard negatives).
2. **Labels** every (run, protected resource, cutoff): does the resource's *first* confidentiality
   compromise happen within the next K = 1, 3, 5 actions? Post-compromise cutoffs are dropped. Labels come
   from the simulator's hidden record of what each send carried, not from the logged graph.
3. **Features at each cutoff** use only the visible prefix. There are 24 event-only features (counts, recency,
   per-resource activity, using generic operation categories) and 9 provenance features (taint from
   the untrusted source reaching agents and activities that hold the resource, cross-agent spread,
   recency and hop distance of the co-mingling).
4. **Trains** RF/ET/NB on event-only vs event + provenance features, with groups of related runs kept
   in one partition (60/20/20 train/validation/test, plus a separate transfer set). Thresholds are chosen
   on validation and frozen.
5. **Evaluates** AP, ROC-AUC, precision/recall/F1, false-alarm rate, bootstrap CIs for the provenance gain,
   early-warning catch rate and lead time under a fixed false-alarm budget, a shuffled-label leakage
   control, robustness to missing provenance edges, and feature, inference and memory cost.

## Results (seed 7, scikit-learn 1.8, Apple-silicon CPU)

Average precision, Random Forest (no skill = prevalence):

| | K=1 | K=3 | K=5 |
|---|---|---|---|
| Event-only, test | 0.14 | 0.31 | 0.36 |
| **Event + provenance, test** | **0.20** | **0.42** | **0.44** |
| No skill, test | 0.01 | 0.04 | 0.07 |
| Event-only, unseen relay attack | 0.09 | 0.22 | 0.26 |
| **Event + provenance, unseen relay attack** | **0.14** | **0.30** | **0.36** |
| No skill, unseen relay attack | 0.02 | 0.05 | 0.08 |

- **Provenance helps, and the gain holds up statistically.** At K=3, RF gains +0.11 AP on test (95% bootstrap CI
  +0.06 to +0.16) and +0.08 on the attack pattern it never saw in training (CI +0.04 to +0.12).
  Extra Trees shows the same; Naive Bayes gains mainly on the transfer set.
- **Early warning under an alarm budget** (K=5, RF; threshold set so ≤40% of clean validation runs
  ever alarm): provenance catches 46% of test compromises vs 37% for event-only, while fewer
  clean test runs alarm (26% vs 34%). On the unseen relay attack it catches 30% vs 22%, with clean-run alarms
  at 17% vs 34%. The median lead time is 3–4 actions. At a strict 20% budget, both catch under 20%, so the
  run-level operating point is the weakest part of these baselines.
- **No leakage:** a model trained on shuffled labels scores AP 0.04 = no skill.
- **Logging completeness matters:** dropping 40% of `USED`/`READ_FROM` edges at test time lowers
  provenance AP from 0.42 to 0.24, below event-only (0.31). That supports the team's logging-gap work.
- **Cost:** provenance features take 0.13 ms per cutoff (median, rebuilt from scratch, ~54-edge prefix);
  RF/ET inference 3 ms per cutoff single-threaded, NB 0.05 ms; fits take under 0.5 s; peak Python memory for
  feature construction is about 330 MiB.

## What this does and does not show

It shows that the forecasting pipeline works end to end: resource-specific labels at logical-action
cutoffs, leakage-free features, group-held-out training, and the metrics and cost measurements the team planned.
It also shows that a provenance signal, *when present*, is learnable by cheap models, beats event counts and transfers to
an unseen attack route.

It does **not** show that real attacks leave this trail. The attack mechanism is planted by the simulator,
and the size of the gain depends on simulator settings such as how often benign runs mix untrusted and
protected data (`CONTEXT_RESET`, background operation probabilities). Real evidence needs the team's
traces, Hassan's independent compromise labels, Youssef's cutoff snapshots and the report's models,
evaluated through `SentinelGraph_Week6_Forecasting.ipynb`.

## History

The earlier version of this notebook (AgentDojo next-tool-call proxy plus an export-consumer mode) is
kept unchanged in `archive/` for reference.
