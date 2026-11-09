# Forecasting future security impact in multi-agent systems

Research brief for Karim Abdallah | 16 October 2026

This brief interprets the supplied assignment, checks its main literature references, and proposes a feasible research design. Recommendations and examples below are design proposals, not experimental findings. No forecasting models were trained, and no attack traces were supplied or generated.

## 1. What this week's assignment requires

The latest meeting minutes assign Karim the investigation of forecasting protected-resource impact from partial multi-agent execution histories. The requested comparison covers traditional statistical methods, conventional machine learning, sequence models, graph models, and temporal graph models. It also covers input features, horizons, metrics, imbalance, sparse data, and prediction leakage. The group is at the feasibility and system-design stage, with architecture selection deferred until the findings are combined.

The next-week contribution in the Week 3 progress report adds an explicit dataset question: how successful, unsuccessful, and contained attack executions can become labeled forecasting examples.

Sources: the supplied [latest meeting minutes](/Users/karim/Downloads/Week3_Minutes-1.pdf) and [Week 3 progress report](/Users/karim/Downloads/Karim-Week3-progress-3.pdf). The other four supplied PDFs provide the earlier project context.

The useful outcome this week is a prediction specification and an evidence-backed comparison, with a clear account of what data the team must obtain. The pasted guide is broadly aligned with that assignment. Its model rankings, suggested numerical horizons, and proposed experimental stages are recommendations rather than requirements established by the minutes.

## 2. Define the event before choosing the model

Let:

- `r` be a particular protected resource.
- `t` be the prediction cutoff.
- `H` be the future horizon.
- `history(t)` contain only information actually available to the monitor by `t`.
- `T_r` be the time of the first verified compromise of resource `r` in the execution.

For resources still uncompromised at the cutoff, the proposed target is:

`p(r, t, H) = P(T_r is in (t, t + H] | history(t), T_r > t)`

This is a first-compromise formulation. Repeated impacts or recovery and recompromise would require a different event definition. A poisoned memory can already be compromised while a downstream database remains uncompromised; eligibility is specific to the predicted resource.

Start with one binary outcome, such as a verified unauthorized modification of a protected configuration. Record the impact type and severity separately so that confidentiality loss, integrity loss, and availability loss are not silently mixed together.

An impact should be verified by the environment: a protected-state change, a monitored disclosure, or another explicit security assertion. Suspicious text, a reachable resource, or an attempted tool call alone does not establish compromise. A tool may have technical permission to perform an action that is outside the user's authorized purpose, so the impact definition needs both runtime permissions and the intended policy.

### Illustrative delayed-action example

1. An agent reads an external document.
2. Content from that document appears in a persisted task instruction.
3. A pending task targets a protected configuration file and is due to run later.
4. **Prediction cutoff:** the monitor observes the document provenance, task state, target, due time, and current permissions.
5. The task later executes, is canceled, is blocked, or finishes without an unauthorized effect.

The future result in step 5 is label information. It cannot be included in the input at step 4. Only an alert strictly before the target impact qualifies as an early warning.

## 3. What the literature contributes

These studies provide transferable methods and evaluation ideas. Their original tasks differ from the proposed multi-agent resource-impact target.

| Family | Candidate approaches | Relevant evidence | Application and main limitation |
| --- | --- | --- | --- |
| Statistical | Markov models, dynamic Bayesian networks | [Frigault et al., 2008](https://csrc.nist.gov/CSRC/media/Projects/Measuring-Security-Risk-in-Enterprise-Networks/documents/qop2008_DBN_paper.pdf) model evolving network-security risk with a dynamic Bayesian network. | An interpretable way to reason about dependencies and changing risk. Requires defensible states, dependency assumptions, and conditional probabilities. |
| Time-to-event | Cox or discrete-time hazard model | [Cox, 1972](https://rss.onlinelibrary.wiley.com/doi/10.1111/j.2517-6161.1972.tb00899.x) establishes regression for censored failure times. | Fits the question of when impact occurs and how to use incomplete follow-up. Cox has a proportional-hazards assumption; a discrete-time model is a candidate when traces are event-indexed. |
| Conventional ML | Logistic regression, gradient-boosted trees | [RiskTeller, 2017](https://users.umiacs.umd.edu/~tudor/courses/ENEE657/Fall19/papers/Bilge17.pdf) predicts later machine infection from earlier machine profiles. | A useful precedent for separating historical features from future outcomes. Its machines, telemetry, and infection labels differ from agent workflows and resource-specific compromise. |
| Sequence | GRU, LSTM; Transformer if justified | [DeepLog, 2017](https://nlp.cs.utah.edu/assets/pdfs/du2017deeplog.pdf) models log sequences with an LSTM for anomaly detection. | A sequence baseline can test the contribution of event ordering. DeepLog's anomaly target must be replaced with a future-impact target; relations must be encoded in the event representation. |
| Heterogeneous graph | R-GCN or HGT | [HGT, 2020](https://arxiv.org/abs/2003.01332) uses node- and edge-type-dependent parameters and relative temporal encoding. | Appropriate to evaluate agents, tools, tasks, memory, and resources with distinct relations. HGT already has temporal machinery; calling it inherently static is inaccurate. |
| Temporal graph | TGAT or TGN | [TGAT, 2020](https://arxiv.org/abs/2002.07962) aggregates temporal neighborhoods; [TGN, 2020](https://arxiv.org/abs/2006.10637) processes timed events with memory and graph operators. | Candidates for evolving interaction histories. They still need resource-specific output heads, suitable relation encodings, labels, and validation for this application. |

For an overview of earlier security prediction research, start with [Husák et al., 2019](https://www.ics.muni.cz/en/research/publications/1434138). It distinguishes attack projection, intention recognition, intrusion prediction, and security-situation forecasting, and compares discrete and continuous approaches.

For structural foundations, [Sheyner et al., 2002](https://www.cs.columbia.edu/~wing/publications/Sheyner-Wing02.pdf) study automated attack-graph generation and analysis. Keep two graph concepts explicit: an attack graph represents possible attack transitions; a provenance graph records observed execution dependencies. They can inform one another, but they are different objects.

The [Temporal Graph Benchmark, 2023](https://arxiv.org/abs/2307.01026) reports substantial variation across datasets and shows that simple methods can outperform temporal graph models on dynamic node-property tasks. This supports testing simpler baselines; it does not establish the winner for the proposed security task.

One additional adjacent paper is [GAP-Net, 2026](https://doi.org/10.1109/CONIT69683.2026.11621345). Its abstract describes next-step and multi-step attack-path prediction in enterprise networks using temporal graph snapshots and a path decoder. It belongs in a broader related-work search, but its stated task is not calibrated protected-resource compromise forecasting in LLM multi-agent systems. Its reported results were not independently audited here.

## 4. Corrections and qualifications to the pasted guide

**HGT is not inherently static.** The original paper includes relative temporal encoding. A clean ablation could compare HGT with and without that information. An HGT-versus-TGN comparison also changes architecture and state handling, so it cannot by itself isolate the value of time.

**A TGN memory module is not an agent's persistent memory.** It is a learned model state. Agent memory writes, pending tasks, permission changes, cancellations, and execution events must be represented in the observed stream. If risk is recomputed as a deadline approaches without any new interaction, the design must supply the current time or a timer-triggered update; stored node memory alone does not specify that behavior.

**The suggested horizons are unvalidated starting points.** The guide's 5/20/100 events and 10 minutes/1 hour/24 hours are not established benchmarks for this project. Select a small number using operational relevance, trace duration, and delay distributions in training or pilot data. Do not choose them to maximize test performance.

**An anomalous event is not automatically a positive label.** Successful, failed, and contained attacks describe executions. The forecasting label describes whether a particular resource suffers a defined impact inside a particular future interval.

**The papers do not establish an architecture winner or a novelty claim.** TGN's suitability is a hypothesis. Existing security forecasting and attack-path research means the contribution should be stated around the exact target, representation, data, and evaluation rather than a broad claim that graph-based security forecasting is new.

## 5. Minimum runtime information

Agree on a logging contract before committing to a learned model.

| Category | Proposed fields available at the cutoff |
| --- | --- |
| Execution identity | Run ID, scenario/template ID, workflow ID, agent-model configuration, defense-policy version |
| Events | Event ID, occurrence time, monitor-observation time if logging is delayed, actor, recipient, operation, arguments or safe structured features, result already observed |
| Provenance | Source ID, observed source trust class, message/delegation links, task-creation dependencies, memory read/write dependencies |
| Pending actions | Action ID, creator, current status, target, due time, modifications, cancellations, authorization evidence |
| Permissions | Effective privileges, scope, delegation, expiry, revocation events, applicable policy |
| Resources | Resource ID, type, sensitivity, permitted operations, observed state version |

Useful proposed features include the age of a pending action, time remaining to execution, privilege expiry, the number and types of delegation steps, and whether an observed dependency path connects external content to a privileged action on the target.

The recent preprint [Temporary Authority, Permanent Effects](https://arxiv.org/abs/2607.10487), already named in the supplied progress report, motivates examining authorization evidence that becomes stale before a durable effect. For forecasting, its transferable idea is to preserve the relevant witness, dependency, and expiry information before execution. It is not evidence that those features have predictive value in this project yet.

Do not use oracle attack-family labels, an evaluator's malicious/benign annotation, or future results as runtime features. A source trust class is usable only if the monitor genuinely knows it at prediction time. Observable messages and tool activity are sufficient to define the proposed task; hidden chain-of-thought access is not part of this specification.

Also distinguish a recorded dependency from a demonstrated causal effect. Provenance can expose an influence path without proving that a particular input caused the eventual compromise.

## 6. Build the forecasting dataset

A forecasting row should identify:

`(run_id, resource_id, cutoff, horizon, prefix_features, impact_label, impact_time, follow_up_end)`

Keep outcome annotations separate from model inputs. Record attempt status, containment, impact type, and affected resource even when the binary label is zero.

| Observed future for resource r | Label for the stated horizon |
| --- | --- |
| Verified target impact after t and no later than t + H | 1 |
| Entire horizon observed with no target impact | 0 |
| Trace stops before t + H, with no impact observed yet | Censored/unknown for ordinary binary training |
| Impact occurs after t + H | 0 for this horizon if the full horizon was observed |

A contained attack is negative only when the target remains uncompromised throughout the fully observed horizon. The execution may affect a different resource or cause an impact after the chosen horizon. A positive remains known if impact is observed before the trace stops, even if the trace does not reach the full horizon.

If incomplete follow-up is common, evaluate survival methods or another explicitly censoring-aware protocol. Simply discarding incomplete traces can also bias the dataset if termination is related to risk.

Use benign runs, unsuccessful attacks, contained attacks, and successful attacks. Include benign privileged workflows that resemble attack prefixes, such as legitimate scheduled configuration updates; otherwise a model could learn that all scheduled privileged work is malicious.

[AgentDojo](https://arxiv.org/abs/2406.13352) is an extensible environment for tool-using agents and prompt-injection attacks. Its original paper describes 97 tasks and 629 security cases. It is a useful starting point for environment design and outcome checks, but the publication does not establish that its standard traces contain the multi-agent, scheduling, per-resource impact-time, and provenance fields required here. Those capabilities require inspection and potentially additional instrumentation. Likewise, TGB supplies temporal-graph methodology rather than a ready-made security-impact dataset.

## 7. Observation windows, splits, and evaluation

Compare recent-history inputs with recent history plus retained older provenance and pending-action state. This is a direct test of the project's delayed-attack motivation. Event-based horizons are convenient in controlled traces; wall-clock horizons are relevant when scheduled delays matter. Define how concurrent events are ordered, and restrict inputs to what the monitor had received by the cutoff.

Keep related examples together. All prefixes and resources from one execution belong in one partition. Closely related scenario templates and attack variants may also need grouping to prevent memorization. Use a held-out scenario or family test to assess generalization, and a chronological evaluation when deployment drift is part of the claim. Fit feature processing, thresholds, and probability calibration using training/validation data only.

Recommended measurements:

- **Discrimination:** precision-recall curves and a clearly specified summary such as average precision, plus recall at a selected false-alarm budget. Report test prevalence. [Davis and Goadrich, 2006](https://pages.cs.wisc.edu/~shavlik/abstracts/davis.icml06.abstract.html) explain the usefulness of precision-recall analysis under class skew.
- **Probability quality:** Brier score and reliability diagrams. Brier score mixes calibration and discrimination; it does not isolate calibration. ECE can be supplementary and needs its binning choices documented. See the official [calibration documentation](https://scikit-learn.org/stable/modules/calibration.html).
- **Early warning:** resource-impact event recall, lead time for qualifying warnings, and false alerts per run or hour. A qualifying warning must predict an impact within its stated horizon. Report missed impacts alongside lead times so that detecting only easy events cannot look sufficient.
- **Operational cost:** inference latency and memory/logging overhead.

Handle imbalance with training-only weighting or resampling, while preserving a meaningful evaluation distribution. Recheck calibration after weighting or resampling. For uncertainty estimates, resample whole independent runs or scenario groups rather than treating overlapping prefixes as independent observations.

Fix the defense policy during an initial comparison. Traces with active defenses estimate compromise risk under those defenses. They do not directly reveal what would have happened without the defenses. If alerts later trigger intervention, evaluate that deployment policy separately because intervention changes the observed outcomes.

## 8. A feasible experimental shortlist

The assignment requires comparing the five method families in the research review. It does not require implementing every architecture immediately.

For an initial empirical study, I recommend:

1. A training-set compromise-rate baseline and an interpretable rule based on observable pending-action, privilege, and provenance information.
2. Logistic regression and/or gradient-boosted trees using resource-conditioned features.
3. One sequence baseline, such as a GRU, to test event ordering.
4. One graph candidate selected after inspecting the logs: HGT for rich typed relationships, or TGN for a sufficiently detailed timed event stream. A subsequent controlled ablation should separate temporal information from architectural changes.

Prioritize a hazard model if incomplete follow-up and time-to-impact are central. With few independent positive executions, start with simpler models and trace-quality analysis rather than assuming a deep model is justified. Repeated prefixes increase training rows without providing the same diversity as independent executions.

All comparisons should share the same prediction target, cutoffs, horizons, information availability, and partitions. Useful ablations remove provenance links, timestamps/due-time features, or retained older state while leaving the evaluation protocol fixed.

## 9. Concrete material for the next meeting

Prepare four compact pieces:

1. **Prediction definition:** one target resource/impact, the cutoff and horizon, at-risk eligibility, and one worked delayed-action example.
2. **Literature matrix:** original task, inputs, output, temporal handling, relation handling, label requirements, limitations, and adaptation needed for each family.
3. **Data specification:** the logging contract and prefix/outcome-label examples, including failed attacks and incomplete follow-up.
4. **Evaluation proposal:** baseline shortlist, split policy, precision-recall and calibration measures, early-warning criteria, and feasibility questions.

The team dependencies are specific: Youssef's environment investigation determines which fields can be logged; Leen's schema determines the available provenance relations; Hassan's resource/impact definition supplies the outcome assertions. Karim's forecasting specification should make these required interfaces explicit.

A defensible research question is:

> Does retaining temporal provenance and pending-action state improve the calibration and early-warning performance of resource-specific compromise forecasts over feature and sequence baselines, at the same false-alarm budget?

This is testable without assuming a particular graph architecture will win. The unresolved feasibility question is whether the chosen environment can produce enough diverse, independently labeled executions with trustworthy resource-impact times.
