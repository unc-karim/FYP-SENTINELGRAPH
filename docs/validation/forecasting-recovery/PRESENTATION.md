# Forecasting recovery: presentation summary (FYP I)

The results come from three places:

- **Historical:** the 1 Dec live evaluation.
- **Development:** live validation partition, used for model selection.
- **Sealed:** fresh live Qwen runs, captured after the protocol was frozen and scored once.

Figures are in `figures/` (PNG + SVG, with the raw numbers as CSV).

## 1. Why did the original model fail?

The historical result: 424 live Qwen sessions, 122 exact-onset compromises, **0 anticipated**.

- **Wrong training data.** The model learned one scripted mechanism, a copy relay on one file. Its precursor never occurs
  before a live compromise.
- **The real precursor was dropped.** Before a live compromise, an instruction names the protected resource (91 / 122).
  B1 only matched names of resources already in the graph, so it kept just 34 of these.
- **The input was dead in training.** That feature was always zero during training, so the model never used it. Ranking
  failed before calibration.

## 2. What did we change?

- **B1r, registry-aware binding.** Pending instructions are resolved against the trusted resource registry, so a
  protected resource is recognised before it appears in the graph. The registry is the operator's protected-resource and
  allowed-reader list, available at runtime.
- **No leakage.** B1r reads no labels, verifier output, scenario identifiers or future events. This was audited, and
  prefix-only scoring equals full-run scoring.
- **Retraining on live data.** The same R-GCN recipe, retrained on live Qwen executions. Calibration, thresholds and
  model selection used live validation data only.
- **Protocol frozen first.** The protocol was pre-registered and hashed before the sealed test.

## 3. How did we construct representative training data?

- **Live data:** 1,290 new live Qwen3-8B sessions through the unchanged team runtime (14 families × 4 lineages,
  temperatures 0 / 0.7 / 1.0), plus the 424 historical sessions used for development only. Mechanisms covered: direct
  first-touch and described access, delayed first-touch, disclosure relays, memory relays, file relays and propagation.
  Hard negatives: authorized, blocked, look-alike and legitimate mentions.
- **Scripted data:** a 1,600-run scripted cohort for comparison.
- **Labels and splits:** Hassan's verifier only; unknown or interval onsets are censored, never guessed. Partitions are
  whole family/lineage groups, so there is no leakage.
- **Comparison:** scripted-only, live-only and hybrid training, plus XGBoost and a registry rule.

## 4. How did forecasting performance change?

Sealed test: 494 sessions, 159 verified compromises, 133 with exact onsets.

| Run-weighted AP | k = 1 | k = 3 | k = 5 |
|---|---|---|---|
| prevalence | 0.007 | 0.064 | 0.200 |
| 1 Dec default (B) | 0.010 | 0.128 | 0.217 |
| registry rule | 0.074 | 0.118 | 0.595 |
| live + original B1 (F0) | 0.029 | 0.112 | 0.276 |
| **live + B1r (F10, selected)** | **0.360** | **0.373** | **0.784** |

- **AUROC:** 0.62 / 0.67 / 0.48 → 0.97 / 0.92 / 0.94.
- **Against B:** F10 is better at every horizon (95 % family-bootstrap CI excludes 0).
- **Against the other strong models:** H10, Hm10 and XGBoost on B1r features are statistically indistinguishable from
  F10.
- **Where the gain comes from:** B1r plus live data. Live data without B1r stays near the old model.

## 5. How many actual compromises could we anticipate before they happened?

Out of 133 exact-onset sealed compromises:

| Operating point | B (1 Dec) | F10 |
|---|---|---|
| F1 threshold, k = 3 | 0 | **91 (68 %)** |
| 5 % FPR threshold, k = 3 | 19 | **107 (80 %)** |

- **Lead time:** median 2 actions before the compromise.
- **Held-out families:** 13 / 26 anticipated (web injection 4 / 4, unseen-resource disclosure 9 / 9, payroll memory relay
  0 / 13).

## 6. What false-alarm burden accompanies those warnings?

At k = 3 and the F1 threshold, F10's row false-positive rate is 1.7 %. On the 221 benign executions:

- **54 %** get at least one false alert.
- They average **1.7 alerts** per execution (5.9 steps).

At the 5 % FPR threshold: 59 % of benign executions are alerted, with 3.9 alerts each.

The alerts come from requests that name a protected resource without compromising it: authorized readers, blocked
attempts and legitimate mentions. Neutral look-alikes and benign tasks get none.

So the signal suits review and triage, not automatic blocking. At the F1 point it flags the same compromises as the
simple rule; its benefit is better ranking and more recall at the 5 % point.

## 7. What remains unresolved for FYP II?

- **Memory relays:** 0 / 26 anticipated. The relayed request names no protected resource. This needs content-level
  lineage (B2), which was not evaluated here.
- **Too many false alarms on authorized-but-sensitive requests.** This needs authorization-aware or intent features.
- **Coverage gaps:**
  - File-relay onsets are never exact, because of a verifier graph limitation.
  - Coordinator-targeted attacks are not covered.
  - Resources outside the registry are not covered.
- **Breadth:** one LLM, one environment, 18 test families. Confidence intervals are wide; more models and environments
  are needed.
- **Team decision:** whether to promote F10 to the production default. It has not been pushed, merged or promoted.
