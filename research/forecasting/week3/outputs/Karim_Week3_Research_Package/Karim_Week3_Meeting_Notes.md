# Karim Abdallah: Week 3 forecasting task and meeting notes

The attack characterization matrix is already finished. This week's contribution uses it as background to investigate how future protected-resource impact can be forecast from partial execution histories.

For the expanded walkthrough, read Karim_Week3_Detailed_Talk.md. It explains the methods, examples, labels, and evaluation in detail. The short version and Q&A below remain useful for quick reference.

## What to say in the meeting: approximately two minutes

'Building on our completed attack matrix, this week I focused on turning attack propagation into a forecasting problem. The target I propose is the probability that a specific protected resource will suffer a verified compromise within a defined future horizon, using only the execution history visible at the prediction time.

For example, in the heartbeat-triggered case, an untrusted input can influence persistent task state, which is read again during a later autonomous turn. Before a downstream harmful action occurs, we would use the source history, pending action, privileges, and timing to estimate the risk to the target resource.

I compared five method families: statistical approaches, conventional machine learning, sequence models, graph models, and temporal graph models. My recommendation is to start with a simple rate baseline and logistic regression or boosted trees, then compare a sequence model and a graph candidate once we know what the environment can log. A hazard model is also useful if timing and incomplete follow-up are important. I would not select TGN as the final architecture yet.

I also specified how training labels should work. A resource impact within the horizon is positive. A complete horizon without impact is negative, including a blocked attack if the resource remains safe. If the trace ends before we know the outcome, it is censored rather than automatically negative.

For evaluation, I propose precision-recall performance, probability calibration, and warning lead time at a fixed false-alarm budget. The main controls are preventing future-information leakage and keeping related executions in the same data partition.

The next shared decision is to agree on the initial resource-impact definition and check that the selected environment can log the required provenance, permissions, pending actions, and impact times.'

## A shorter version if you only have 30 seconds

'I defined the forecasting target as future compromise probability for a specific resource over a stated horizon. I compared statistical, feature-based, sequence, graph, and temporal-graph methods, and recommend simple baselines before choosing a graph architecture. I specified the required runtime features, outcome labels, censoring rules, and an evaluation using precision-recall, calibration, and early-warning lead time. The main dependency now is reliable instrumented traces and an agreed impact definition.'

## The five findings you should understand

### 1. Forecasting needs a future outcome

The model sees a partial history and predicts a later resource effect. Detecting suspicious content now can be an input or a baseline, but it is not the same evaluation target.

A pending privileged action is not automatically malicious. A legitimate scheduled update can look similar, so the user task, authorization, and source provenance matter.

### 2. The methods answer different modeling questions

| Family | What it captures | Limitation to mention |
| --- | --- | --- |
| Statistical / hazard | Explicit state transitions, dependencies, or time until impact | Depends on the state/dependency design and statistical assumptions |
| Logistic regression / boosted trees | Relationships between engineered prefix features and later outcomes | Needs good features; graph structure is summarized |
| GRU / LSTM | Event order and sequential history | Relationships between many entities need to be encoded |
| HGT / R-GCN | Different entities and relation types | Needs a reliable graph schema and task-specific forecasting output |
| TGN / TGAT | Historical timed interactions in a changing graph | More adaptation and data; no demonstrated advantage for our task yet |

HGT already contains relative temporal encoding. Calling it inherently static would be inaccurate. TGN's learned memory is also different from an agent's actual stored memory. The runtime has to log those application-state changes.

### 3. The most useful features come from your existing cases

For matrix row 10, preserve where persistent control-like text came from and when it is reused. For row 11, preserve the carrier write, scheduled re-entry, sender/receiver chain, and privileges. For row 12, preserve the authority witness, its expiry/revocation, and the pending effect's target binding.

Those are candidate features, not a claim that every framework already exposes them. The existing matrix provides scenario descriptions; real executions are still needed for learning and evaluation.

### 4. Outcome labels depend on the resource and horizon

At cutoff 20 seconds, a 60-second horizon ends at 80:

- Impact at 70: positive.
- Full observation to 80 with no impact: negative.
- Observation stops at 50 with no impact yet: unknown/censored.
- Impact at 110: negative for the fully observed 60-second horizon, potentially positive for a longer horizon.
- Impact already at 20: excluded from this first-impact target.
- Impact on another resource: does not make the predicted resource positive.

These are invented teaching times. Actual horizon lengths should be chosen using pilot/training delay distributions and useful response time.

### 5. A useful warning must be early and affordable

Average precision measures discrimination. Brier score and reliability diagrams assess probability quality. Lead time measures how much time remains before the impact. False alarms per run/hour measure operator burden.

A model that alerts constantly can get large lead times while being unusable. Compare methods at the same alarm budget and report missed impacts as well.

## Likely questions and answers

**Which model do you recommend right now?**

'A feature-based baseline first, because it lets us test whether the available runtime information predicts future impact. Then I would compare a GRU and an HGT/R-GCN or TGN candidate depending on the logs. The evidence does not justify choosing a complex architecture before the data audit.'

**Why would a graph help?**

'It preserves relationships such as an external source influencing an agent, a memory write, a pending task, and a protected resource. Those relationships may be hard to recover from isolated events. We still need to test the added value against baselines that receive engineered provenance features.'

**How is this different from CASPIAN in our matrix?**

'CASPIAN studies online cascade detection and attribution, including early detection. Our proposed target specifies a named resource, a future horizon, and a compromise probability. That is a precise objective difference to evaluate, not proof of novelty. Its cutoff-available signals could be an additional baseline.'

**How is it different from DASGuard or CommitGuard?**

'Those are directly relevant defenses. Our forecast would estimate a future outcome before it occurs; enforcement checks whether an operation should proceed. We need to show useful warning or probability quality beyond those defenses, rather than assume graph forecasting is superior.'

**Where would the data come from?**

'ClawTrojan and AgentDojo are candidate controlled sources; CASPIAN is another multi-agent artifact to inspect. We need to verify whether they supply the required resource-specific impact times and provenance. Otherwise we generate additional traces in the selected environment. I have not established that any existing release is ready to use unchanged.'

**Why include blocked or unsuccessful attacks?**

'They teach the predictor which risky-looking histories end safely under the evaluated policy. Otherwise the model may confuse any attack attempt with an inevitable compromise. The full horizon still needs to be known.'

**What is censoring?**

'We stop observing before the future interval is finished. No impact has happened yet, but we do not know whether one would happen before the horizon ends. That is incomplete evidence, not a safe label. Survival methods can use such data under stated assumptions.'

**What is the difference between a window and a horizon?**

'The observation window looks backward and determines how much history the predictor gets. The prediction horizon looks forward and determines which later outcome counts.'

**What is prediction leakage?**

'Using information unavailable at prediction time, such as final task status, future edges, or later permission changes. Splitting related prefixes across training and testing can also make performance misleading.'

**Have you proved that temporal graphs work better?**

'No. The research gives a testable design and comparison protocol. The synthetic demonstration verifies label and cutoff logic, not predictive performance. The architecture comparison needs real instrumented traces.'

**What should the group decide next?**

'The first resource and impact assertion, which environment exposes the required fields, useful horizons, and the initial baseline set. Then the graph and resource investigations can be connected to the forecasting specification.'

## What was actually completed for this task

- A targeted review of 21 research works and 6 official repositories/documentation sources, with reading-depth limits recorded.
- A formal resource-conditioned forecasting target and candidate model comparison.
- Runtime feature, observation-window, horizon, and inference-point proposals.
- Label, censoring, split, leakage, calibration, and early-warning evaluation designs.
- Data-source feasibility findings and an experiment shortlist.
- An optional synthetic label-builder: 12 runs, 36 examples, and 15 passing checks.

The full report and source record contain the supporting references. No new attack characterization matrix was made, no forecasting model was trained, and no real benchmark performance is claimed.
