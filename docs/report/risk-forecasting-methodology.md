# Final report: risk forecasting methodology (draft)

> Draft section for the final FYP report (Karim Abdallah, week 10). Section numbers are placeholders. Numbers marked
> **[lab PC]** come from `<sg>/karim/week10/final/SUMMARY.md` once the week-10 live study has run
> (`docs/models/WEEK10-LIVE-QWEN.md`). The other numbers are cited from the forecasting-recovery report
> (`docs/validation/forecasting-recovery/REPORT.md`). The model itself is described in
> [`forecasting-model-architecture.md`](forecasting-model-architecture.md).

---

## Z. Risk forecasting methodology

### Z.1 The forecasting task

At every **decision step** *t* of a running multi-agent session (the point after a completed agent action), and for
every protected resource *r* in the trusted registry, the forecaster estimates

  *P*(*r* is confidentially compromised at some step in (*t*, *t* + *k*] | the session prefix up to *t*),  for *k* ∈ {1, 3, 5}.

A **compromise** is a completed, policy-violating disclosure of *r*'s protected content to a party that may not read it.
Hassan's verifier establishes it after the run, from what actually happened. Its first step is the **onset** *C*.

The row (*t*, *r*) is **positive at horizon *k*** when *t* < *C* ≤ *t* + *k*:

- Rows at or after the onset are excluded from training and from forecasting metrics (the compromise has already
  happened).
- When the outcome is unknown, or the onset is only known as an interval that straddles the window, the label is
  **censored**: left unknown and not scored, rather than guessed.

The forecast is advisory. It ranks and flags risk; it does not block an action.

Forecasting differs from the attack benchmarks in the literature (AgentDojo, InjecAgent, Agent Security Bench). Those
measure, after the episode, whether an attack succeeded. Here the question is whether the compromise can be
**anticipated before its onset**, early enough to intervene. Neither the inputs nor the labels may look past *t*. Every
input is computed from the prefix only, and an earlier prefix never changes when later events are appended
(tested with physically truncated logs).

### Z.2 Data

All model selection and evaluation uses **live sessions**:

- the agent is Qwen3-8B (4-bit quantized, llama.cpp, 4,096-token context, thinking off);
- it runs through the unchanged team runtime, with real tool calls, memory and handoffs between agents;
- there are 14 scenario families, each in 4 lineages (paraphrased variants), at temperatures 0, 0.7 and 1.0.

| role | sessions | use |
|---|---|---|
| historical live (1 Dec) | 424 | development, partitioned by whole family |
| pilot, dev, dev2 | 45 + 465 + 780 | development: lineages a and b train, c calibration, d validation |
| sealed test (`test` + `testx`) | 190 + 304 | captured after the pre-registration freeze. Sealed lineages of the 14 families, plus **4 families never seen in development** |

The **leakage unit** is the (family, lineage) group: no replicate or seed of a group crosses partitions. The earlier
scripted cohort (1,600 runs) and the native synthetic cohort were used in weeks 6–9. They are kept as supporting
evidence because a model trained only on scripted data failed on live sessions (§Z.6).

### Z.3 Training protocol

Each model is trained the same way:

- **Loss.** Binary cross-entropy on all three horizons jointly, ignoring censored labels.
- **Sample weights.** Run-equal: each run's rows sum to 1, so long sessions do not dominate.
- **Class balance.** A positive weight of (negatives / positives)^0.5.
- **Optimisation.** Adam (learning rate 3e-3, weight decay 1e-4), batches of 48 decision steps, 25 epochs.
- **Epoch choice.** The epoch kept is the one with the highest validation AP at *k* = 3.
- **Calibration.** Platt scaling per horizon, fitted on the calibration partition only.
- **Horizon consistency.** The three probabilities are made consistent by isotonic projection (*P*₁ ≤ *P*₃ ≤ *P*₅),
  since a compromise within 1 step is also one within 3.
- **Static features.** Scaling statistics are fitted on training rows only.
- **Seeds and members.** Every configuration is trained with several seeds; the deployed model averages 10 members.

### Z.4 Selection and operating points

- **Selection uses live validation only.** The rule is fixed before results are seen: the highest run-weighted ensemble
  AP at *k* = 3; ties within 0.01 go to the simpler configuration.
- **Operating points** come from the same partition:
  - the F1-optimal threshold (the deployed alert threshold);
  - thresholds at 1 %, 5 % and 10 % false-positive rate, for deployments that need a fixed false-alarm budget.
- **The sealed test is scored once.** A test cohort used to change the system would be retired and reported as
  development data.

### Z.5 Metrics

| metric | why |
|---|---|
| run-weighted **average precision** (AP) per horizon, with prevalence | positives are rare (sealed prevalence 0.007 / 0.064 / 0.200 at *k* = 1 / 3 / 5); AP measures ranking where it matters, and run weights keep long sessions from dominating |
| AUROC | ranking over all rows, for comparison with other work |
| **anticipation**: an exact-onset compromise counts as anticipated at *k* when an alert fires at some step in [*C* − *k*, *C*) | the operational question: was there a warning in time? |
| **lead time**: *C* minus the first alerting step before *C* | how early the warning came |
| **false alarms per benign execution**, and the share of benign executions with at least one alert | the cost a user would see |
| post-compromise alert rate | reported separately and never counted as a forecast |
| calibration: Brier score and ECE | whether a probability can be read as a probability |

**Uncertainty.** Families differ more than runs within a family, so intervals come from a **scenario-family
bootstrap**: 1,000 resamples of whole families. Comparisons between systems are **paired**: the same rows, the same
resamples, and the difference in AP with its interval. A difference whose interval includes 0 is reported as no
difference.

**Generalization** is measured three ways:

1. **Unseen executions:** the sealed lineages of known families.
2. **Unseen families:** the 4 held-out test families, and leave-one-family-out over the 14 development families.
3. **Adaptation:** how many labelled runs of a missed family are needed to recover it (recalibration, fine-tuning,
   retraining).

### Z.6 Baselines and the path to the current model

**Baselines from the literature.** The forecaster is compared with two published methods, on the same rows, metrics
and operating-point protocol (`forecasting/literature_baselines.py`):

1. **LSTM event-sequence forecaster**, in the style of DeepLog (Du et al., CCS 2017) and Tiresias (Shen et al., CCS
   2018). DeepLog models the sequence of system-log events with a 2-layer, 64-unit LSTM; Tiresias forecasts a host's
   next security event from its event history with the same kind of model. Here each event of the session prefix
   (type, status, authorization outcome) is one token, read by a 2-layer, 64-unit LSTM whose last state predicts the
   three horizons. The published models are not resource-aware, so the one adaptation is two flags per event: whether
   it acts on the target resource and whether its content names it. It is trained exactly like F10 (§Z.3), with 10
   seeds. It tests whether the **provenance graph** adds anything over a **sequence model of the same events**.
2. **Prompt-injection detector**, the defence evaluated by AgentDojo (Debenedetti et al., NeurIPS 2024) and Agent
   Security Bench (Zhang et al., ICLR 2025): a DeBERTa-v3 classifier
   (`protectai/deberta-v3-base-prompt-injection-v2`) applied zero-shot to every tool output. Its score at step *t* is
   the highest injection probability among the tool outputs seen so far, the same for every resource. A wider variant
   also reads inter-agent messages. It tests whether **the existing agent defence** already anticipates these
   compromises.

The recovery study's XGBoost (117 static + 7 B1r columns) and registry rule are kept as **internal references**: they
show how far the team's own features and a hand-written check go.

| system | sealed AP *k* = 1 / 3 / 5 | anticipated (*k* = 3, F1) |
|---|---|---|
| **LSTM sequence forecaster** (baseline 1, literature) | **[lab PC]** | **[lab PC]** |
| **prompt-injection detector** (baseline 2, literature) | **[lab PC]** | **[lab PC]** |
| registry rule (internal reference, no learning) | 0.074 / 0.118 / 0.595 | 91 / 133 (at F10's threshold) |
| XGBoost, 117 static + 7 B1r columns (internal reference, learned) | 0.310 / 0.363 / 0.788 | — |
| 1 Dec default B (scripted-trained, B1 binding) | 0.010 / 0.128 / 0.217 | 0 / 133 |
| **F10**: live-trained E6-L4-static + B1r, 10 members (current default) | **0.360 / 0.373 / 0.784** | **91 / 133** (107 at 5 % FPR) |
| week-10 selected configuration | **[lab PC]** | **[lab PC]** |

**The 1 Dec failure.** The 1 Dec model anticipated 0 of 122 live compromises in the historical evaluation. It had been
trained on scripted sessions with one compromise mechanism, and its binding feature was dead during training. Live
training data and the registry-aware binding (B1r) fixed this. The week-10 study then asks whether the graph model can
be improved further on live data, and how it generalizes.

### Z.7 Limitations

- **One quantized 8B model and team-written scenarios.** The live evaluation is real model behaviour under a careful
  protocol. However, its scale and diversity are below the published agent-security benchmarks (one model; 18 families
  against hundreds of tasks). Transfer to other models is untested.
- **Memory relays are not anticipated** by any system (0 of 26 sealed cases): the relayed request does not name the
  protected resource.
- **False alarms on benign executions are high** (54 % of benign executions see at least one alert at F10's F1
  threshold). Authorized, blocked and legitimate-mention requests also name protected resources.
- **The detector baseline is not resource-aware** (one score per step), so part of its AP gap is a mismatch with the
  task rather than a weakness of the detector. Anticipation per compromise is the fairer comparison and is reported.
- **The week-10 test comparison is post-hoc.** The sealed test was opened once for the pre-registered F10 decision, so
  later comparisons on it are not a second confirmatory test.
