# Forecasting Future Security Impact in Multi-Agent Systems

Research and design report for Karim Abdallah's Week 3 forecasting assignment

16 October 2026 | EECE 501 Final Year Project | Prepared with Codex assistance

**Status:** Literature review, problem specification, data design, evaluation protocol, and a tested synthetic labeling demonstration completed. No real agent traces were available, and no predictive model was trained. All examples and numerical illustrations are explicitly synthetic.

## Executive finding

The proposed system should forecast the probability that a named protected resource will experience a defined security impact within a specified future horizon, using only information available to the runtime monitor at the prediction cutoff. The most defensible initial design is a resource-conditioned predictor with explicit pending-action state, effective permissions, and observed provenance.

The literature supports comparing statistical, feature-based, sequence, heterogeneous-graph, and temporal-graph approaches. It does not establish that a temporal GNN will win on this application. Start with a rate baseline and a simple learned predictor, retain a time-to-event option, and add sequence and graph candidates after the logging and label audit. The research contribution should be tested through controlled ablations of provenance, time information, and retained older state.

The primary feasibility dependency is labeled execution data: the team needs trustworthy resource-impact times, clean controls, failed and contained attacks, and enough independent scenarios. Multiple prefixes from one run are correlated observations, not new independent attack executions.

**Research question:** Does retaining temporal provenance and pending-action state improve calibrated, early prediction of protected-resource compromise over simpler baselines at a fixed false-alarm budget?

## 1. Assignment scope and research method

The latest supplied meeting minutes assign Karim the forecasting-method investigation. They request comparison of traditional statistical and machine-learning baselines with sequence, graph, and temporal-graph approaches, plus features, prediction horizons, metrics, imbalance, data sparsity, and leakage. The Week 3 report additionally asks how successful, unsuccessful, and contained executions could supply training labels. The group's stated stage is feasibility and design before committing to a final architecture. [U1, U2]

This report completes those research/design components. Framework selection, the final provenance schema, and the final impact ontology remain shared interfaces with Youssef, Leen, and Hassan. Proposed interfaces are supplied here so the forecasting work is concrete without assuming their investigations have already concluded.

The review is a targeted, primary-source review conducted on 16 October 2026. It covers earlier security prediction, foundational time-to-event and graph methods, temporal graph evaluation, and the three recent attack studies identified in the student's report. Sources include original papers, author repositories, publisher pages, and official methodological documentation. Search terms and reading depth are recorded in Research_Log.md and sources.json. This is not an exhaustive systematic review or a proof of novelty.

The paper-level evidence matrix distinguishes each study's original task from its proposed use here. Search summaries from secondary websites were used only to locate primary sources. No reported benchmark result is treated as a measurement of this project's forecasting performance.

## 2. Prediction target and operational meaning

### 2.1 The prediction object

Define one prediction as the tuple `(execution, resource, cutoff, horizon, impact definition, defense policy)`.

Let `T_r` be the first verified compromise time of resource `r`, `t` the cutoff, `H` the future horizon, and `history(t)` the monitor-visible execution history. For an eligible resource that remains uncompromised at `t`, estimate:

`p(r,t,H) = P(t < T_r <= t+H | history(t), T_r > t, policy)`

The graph is a representation of that history. Resource metadata, the user's permitted task, and the applicable authorization policy are also necessary context. Here, 'risk' means compromise probability; resource severity is a separate field. Expected monetary or operational loss would require an additional loss model.

The initial target should be narrow: for example, the first unauthorized integrity change to a protected configuration file. Confidentiality and availability outcomes should initially have separate labels. A broad 'any compromise' target is possible, but its meaning must be explicit and results should still identify impact types.

### 2.2 Potential exposure, attempt, and actual impact

A reachable resource is exposed to a possible path. A proposed unsafe tool call is an attempt. A verified unauthorized change or disclosure is an impact. These states should be recorded separately. Technical permission alone does not imply that an action is authorized by the user's task.

For integrity, verify the protected state change against a policy assertion. For confidentiality, define the prohibited disclosure boundary and verify that protected information crosses it. For availability, define a measurable service or resource property and a threshold. A model-generated claim that harm occurred is insufficient ground truth.

A poisoned memory may already be compromised while a downstream configuration resource is still clean. First-impact eligibility is resource-specific. Controlled experiments should use trusted state assertions to establish clean targets at the cutoff. Deployment also needs a trustworthy current-state monitor; otherwise first-compromise forecasts can accidentally include resources already compromised but not yet detected.

### 2.3 What 'available at time t' means

Use events whose occurrence and monitor-observation times are no later than the cutoff, with deterministic ordering for ties. A schedule created now may legitimately reveal a future due time. The actual later execution result and actual later execution timestamp remain unavailable.

Attributes must be versioned or reconstructed from past events. Reading a final permission state or final task status from a completed run would leak the future into earlier examples. Prediction should occur at a declared phase, such as after a task-creation event is logged and before its eventual execution.

**Plain-language interpretation:** pause the system, hide everything that happens afterward, and ask about one resource over one future interval.

## 3. Use the completed attack matrix as forecasting background

The supplied completed attack matrix is retained as background, not recreated. Rows 10, 11, and 12 provide the persistent-workspace, heartbeat re-entry, and stale-authority examples used below. Their existing descriptors become candidate inputs, scenario groupings, and outcome definitions for this week's forecasting investigation. [U3]

| Prior study | Security mechanism established by the study | Proposed forecasting use |
| --- | --- | --- |
| ClawTrojan [R18] | Untrusted content can become persistent instruction-like workspace state and be triggered later. | Log source-to-carrier dependencies, carrier versions, later reads, and pending target actions. Forecast downstream resource impact before it occurs. |
| Autonomous LLM Agent Worms [R19] | Persistent carriers can re-enter agent context and support subsequent propagation. | Retain carrier write/read order, agent-to-agent transfers, privileges, and scheduled re-entry state. Predict impact for a specified downstream resource or agent-state resource. |
| Temporary Authority, Permanent Effects [R20] | Earlier authority can become invalid before a durable effect is committed. | Log the authority witness, dependent pending action, target binding, and current eligibility. Expiry or revocation known at the cutoff becomes a candidate feature. |

These are proposed translations into forecasting tasks. Their papers study attacks or defenses; they do not validate the predictors proposed here. The first two works motivate persistence and re-entry features. The third motivates explicit authorization state and the distinction between endpoint success and an authorized result.

A common controlled scenario can use a reader agent, an executor agent, a persisted carrier, a pending action, and a protected configuration. Vary persistence, delay, privileges, containment, and benign authorization while holding the legitimate task as similar as possible. The synthetic demonstration uses this simplified structure without runnable malicious instructions or external effects.

## 4. Compare the forecasting approaches

### 4.1 Statistical methods

**Markov/HMM:** represent execution with states such as external input observed, persistent carrier written, privileged action pending, blocked, and compromised. Estimate transitions and future hitting probability. For first-impact prediction, compromise can be an absorbing state. An HMM adds latent states but still requires a defensible state design. Coarse states can discard important provenance; large state spaces quickly become sparse.

**Dynamic Bayesian network:** represent dependencies between resources, permissions, pending actions, and changing conditions. Frigault et al. model evolving network-security conditions through a DBN [R03]. A DBN offers an interpretable alternative, but its conditional probabilities and dependency assumptions must be specified or estimated. It does not automatically infer trustworthy attack causality.

**Survival/hazard model:** estimate when the first impact occurs while accounting for incomplete follow-up. Cox's formulation supplies a foundational reference for censored failure times [R05]. A discrete-time alternative can estimate a hazard for each future interval using cutoff-known features and an interval index:

`h_j = P(first impact in interval j | no earlier impact, history(t))`

`P(impact by interval J | history(t)) = 1 - product(1-h_j, j=1..J)`

Do not feed future realized permissions or action states into these interval predictions. A model requiring future covariates needs a separate forecasting or integration strategy. Cox's proportional-hazards assumption must be checked rather than assumed.

**Hawkes process:** a secondary candidate for modeling event intensity and clustering [R06]. Higher activity intensity is not automatically a higher probability of protected-resource compromise. A suitable marked/impact process and sufficient event data would be needed. This is lower priority than an interpretable feature or hazard baseline for the initial study.

### 4.2 Conventional machine learning

Use logistic regression or gradient-boosted trees on resource-conditioned prefix features. Logistic regression supplies a transparent relationship between features and log odds; boosted trees can represent nonlinear feature interactions. Neither must discard all graph information: engineered features can include typed path lengths, dependency counts, and pending actions associated with the target.

RiskTeller is a relevant security precedent because it builds earlier machine profiles and labels them using subsequent infection evidence [R04]. Its original task is machine infection risk, not multi-agent resource impact. The transferable design principle is the strict historical-feature/future-outcome separation.

### 4.3 Sequence models

Encode events as typed operations with actor, source, target, elapsed time, and cutoff-known state. A GRU or LSTM can test whether ordered history improves forecasts. DeepLog applies an LSTM to log anomaly detection [R07]; adapting that idea requires replacing its anomaly objective with the future resource-impact target. Include resource identifiers or metadata and relational fields so a sequence model has meaningful information about the predicted target.

A Transformer is an optional later candidate if data volume and history lengths justify it. Truncation, summarization, and tokenization can erase the early carrier write that makes a delayed attack relevant.

### 4.4 Graph models

GraphSAGE provides an inductive neighborhood-aggregation foundation [R08]. R-GCN models typed relations [R09]. HGT uses type-dependent attention and also includes relative temporal encoding [R10]. These are encoders; a resource-specific classification or hazard head must be added.

HGT should not be labeled inherently static. A proposed ablation can compare a typed graph model with and without numeric time encodings. However, directed dependency edges can themselves preserve ordering information, so removing timestamps does not erase every temporal clue.

### 4.5 Temporal graph models

TGAT learns representations from historical temporal neighborhoods [R11]. TGN uses timed events, per-node model memory, and graph operators [R12]. For this project, a proposed head would consume the target resource's representation, its current metadata, and a horizon encoding to produce a probability or hazards.

TGN's learned node memory is distinct from the application's persistent memory. Real carrier writes, re-entry, permission updates, and task cancellations need to enter the event stream. A wall-clock forecast also needs explicit current-time/due-time information or timer-triggered queries when no new interaction occurs. Typed relations and a task-specific loss remain adaptation work.

### 4.6 Closely related early-warning work

CASPIAN, already in row 5 of the completed matrix, monitors cross-channel influence to detect cascade onset and reports early detection relative to injection [R21]. Its stated objective differs from a calibrated probability of future compromise for a named resource and horizon. This distinction alone does not prove novelty. If its signals are available at the cutoff, they could be compared or calibrated against the same resource-impact labels as an additional baseline.

### 4.7 Decision from the comparison

| Candidate | Initial purpose | Main decision criterion |
| --- | --- | --- |
| Empirical rate and observable rule | Establish useful minimum performance | Correct prevalence and no oracle inputs |
| Logistic regression / boosted trees | Establish practical learned baselines | Prefix features are available and independently labeled |
| Discrete-time hazard | Address timing and incomplete follow-up | Censoring and delay variation are substantial |
| GRU | Test event ordering | Enough independent ordered executions |
| HGT or R-GCN | Test typed provenance relationships | Reliable relation and node-type instrumentation |
| TGN or TGAT | Test evolving temporal interactions | Accurate event-time histories and enough data diversity |

The initial implementation shortlist is the rate baseline, logistic regression or boosted trees, a hazard option, a GRU, and one graph candidate selected after the trace audit. The literature comparison covers all families; implementation can be staged. TGB's findings reinforce the need for simple baselines and task-specific evaluation [R13].

## 5. Runtime inputs and a proposed logging contract

Use an append-only event stream with immutable event identifiers, execution-scoped entity IDs, `event_time`, `observed_at`, a tie-breaking sequence number, and versioned state changes. Distinguish observed dependencies from inferred semantic influence. Missing or uncertain links should carry explicit status rather than silently becoming verified causal edges.

| Group | Fields to capture | Candidate prefix features |
| --- | --- | --- |
| Execution | Run, template, workflow, seed, model/configuration, policy version | Grouping and stratification; avoid arbitrary ID memorization |
| Agent | Role, effective capabilities, delegation scope | Privileged agents linked to the target; delegation depth |
| Interaction | Sender/receiver, operation, source/target IDs, arguments or structured features, observed result | Counts and ordered event tokens |
| Persistent state | Carrier ID/version, write/read dependencies, re-entry event | Age of retained carrier state; historical source path |
| Pending action | Creation/modification/cancellation, status, due time, target | Pending count, age, time until due, retargeting count |
| Authority | Witness ID, scope, expiry, revocation, binding, eligibility | Time until expiry; known witness-target mismatch |
| Resource | Type, sensitivity, allowed operations, current verified version | Resource-conditioned context |
| Observation quality | Logging delay, missingness, instrumentation version | Indicators of unavailable or delayed evidence |

Suggested node types are agent, document/message, carrier version, pending action, tool operation, authority witness, and resource version. Suggested relations include read-by, derived-into, delegated-to, schedules, targets, authorized-by, invalidates, and commits-to. This is a forecasting interface proposal for integration with Leen's schema, not a claim that the chosen framework already emits these relations.

An externally known source trust class may be an input. An evaluator's hidden 'malicious payload' annotation may not. Attack-family identities, final run success, last-chance annotations, future compromise timestamps, and oracle impact judgments belong outside model inputs. No hidden chain-of-thought access is required by this specification.

## 6. Observation windows, horizons, and inference frequency

The observation window determines which past events are retained. The prediction horizon determines how far into the future the outcome is judged. They are separate experimental dimensions.

Compare recent `N` events against recent events plus persistent pending-action and provenance state. A longer-history configuration can test whether early carrier information matters. Select window sizes using training/pilot coverage and runtime constraints, then hold them fixed for the test set.

For event-based horizons, predefine the relevant global event stream and tie ordering. Extra logging-only events should not arbitrarily alter what 'next k events' means. For wall-clock horizons, use elapsed execution time and preserve scheduled due times. Event-based horizons can hide long inactive waits, so wall-clock lead time should also be reported for scheduled attacks.

The supplied guide's numerical horizons are unvalidated suggestions. The demonstration uses 30, 60, and 90 seconds purely for teaching. Real horizons should be selected from training/pilot delay distributions and the useful response time for the protected resource. Do not tune them on the test set.

Proposed inference points are pending-action creation/modification, permission or witness changes, carrier re-entry, and immediately before sensitive execution. Add timer queries for approaching due/expiry times. Compare this event/clock-triggered policy with every-event inference if overhead is a research concern. A just-before-commit check may be useful containment but must not be credited with a long warning lead time.

## 7. Labels, censoring, and the worked demonstration

### 7.1 Label rules

| Condition for the first impact on resource r | Status |
| --- | --- |
| First impact at or before cutoff t | Exclude from the first-impact target |
| First impact in (t,t+H] | Positive, even if later follow-up is short |
| Full horizon observed, with no impact in it | Negative |
| Horizon not fully observed and no impact yet | Censored/unknown |

An impact exactly at the horizon end is positive. An impact exactly at the cutoff is already present and is excluded. An impact on another resource does not make this resource positive. An impact after the horizon does not make an earlier, fully observed horizon positive.

A blocked attack is negative only for a complete interval without the specified target impact. Preserve attack attempt and containment annotations separately. A run that terminates before a scheduled action is resolved is not automatically negative. Trusted absorbing termination can justify a known safe outcome only if the environment guarantees no later effect remains possible.

### 7.2 What the supplied runnable demonstration establishes

The script creates 12 synthetic executions, evaluates a cutoff of 20 seconds over three horizons, and writes 36 prefix/horizon examples. It keeps model-input fields separate from oracle outcome annotations. It also handles a log that occurs at 18 seconds but reaches the monitor at 25 seconds: that event is unavailable at the 20-second cutoff.

| Synthetic case | H=30 seconds | H=60 seconds | H=90 seconds |
| --- | --- | --- | --- |
| A: target impact at 70 seconds | 0 | 1 | 1 |
| B: blocked at 55, observed to 120 | 0 | 0 | 0 |
| C: benign, observed to 120 | 0 | 0 | 0 |
| D: no impact, observation stops at 50 | 0 | Censored | Censored |
| E: target impact at 110 | 0 | 0 | 1 |
| F: target already impacted at 15 | Excluded | Excluded | Excluded |
| G: another resource impacted | 0 | 0 | 0 |
| H: target impact exactly at 80 | 0 | 1 | 1 |
| I: delayed log arrival | 0 | 0 | 0 |
| J: target impacted at cutoff 20 | Excluded | Excluded | Excluded |
| K: no impact, observed exactly to 80 | 0 | 0 | Censored |
| L: impact at 70, observation stops at 75 | 0 | 1 | 1 |

Executed results: 7 positive, 20 negative, 3 censored, and 6 excluded rows. Fifteen design checks pass, covering interval boundaries, prior impacts, other-resource outcomes, delayed logs, future/oracle isolation, invalid horizons, and identical prefixes with different futures. The script uses only Python's standard library.

The A and B histories are identical at the cutoff but have different later outcomes. That is a useful explanation of why the task is probabilistic. The demonstration validates bookkeeping under its stated assumptions. It supplies no real attack-performance result, no trained probability estimate, and no evidence of graph-model superiority.

## 8. Available data and the feasibility decision

| Source | Verified contribution | Suitability and gap |
| --- | --- | --- |
| AgentDojo paper/repository [R16, A01] | Extensible tool-agent prompt-injection evaluation; original paper reports 97 tasks and 629 security cases. | Useful task and outcome-checking starting point. These counts are cases, not independent labeled forecasting executions. Multi-agent provenance and impact-time instrumentation require verification. |
| ClawTrojan paper/repository [R18, A02] | Persistent-workspace trajectories, step annotations, sandbox environments, and clean/borderline controls. | Especially relevant candidate for delayed persistent scenarios. Step/last-chance annotations are evaluator information. Audit resource-specific impact times and reproducibility before reuse. |
| Autonomous Worms preprint [R19] | Controlled propagation and temporal re-entry study. | Useful design evidence. The inspected version withholds some platform-specific details/artifacts during coordinated disclosure, limiting immediate reproducibility. |
| CASPIAN [R21, A03] | Multi-agent cross-channel detection study and linked code repository. | Inspect available traces and impact annotations before treating it as a forecasting dataset. |
| DARPA TC Engagement 3 [D01] | Public structured conventional system provenance with documented imperfections. | Useful for provenance processing or auxiliary experiments; it does not supply the required LLM-agent semantics by itself. |
| TGB [R13] | Temporal-graph datasets and evaluation protocols. | Useful methodological reference; its benchmark tasks do not establish a multi-agent security-impact dataset. |

**Recommended data strategy:** inspect ClawTrojan and AgentDojo artifacts, with CASPIAN as an additional multi-agent trace candidate, first as candidate controlled scenario sources, and generate additional traces in the team's selected multi-agent environment when necessary. Do not assume a benchmark can be adopted unchanged.

The audit should record which required fields actually exist, how impacts are judged, whether failures and containment are retained, and whether complete follow-up is available. Pin the selected code/data version and record model configuration, seed, and policy. The repository inspection in this report is read-only; no external benchmark was installed or run.

Avoid collecting only successful attacks. Include benign privileged tasks, failed attempts, contained attempts, different delays, and distinct scenarios. Keep policies fixed in the primary comparison; use additional policy configurations as separately reported strata. A deliberately balanced benchmark supports comparison under its own case mix, not deployment-calibrated probabilities. Deployment calibration requires representative prevalence or a justified adjustment.

## 9. Partitioning, leakage controls, and uncertainty

Split independent scenario groups before generating many prefixes. Keep all resources, cutoffs, replicas, and closely related variants from the same scenario lineage within one partition. Grouping by run alone can still leak a nearly identical template or payload into the test set.

Use a validation partition for model selection, threshold selection, and calibration. If positives are limited, use grouped cross-validation inside the training/validation portion and retain a final untouched test set. Add a held-out workflow or attack-family evaluation when generalization is claimed. Chronological splits are useful for deployment drift but require purging overlap and still respecting scenario grouping.

Prefix construction must enforce event availability, attribute versions, and observed node/edge cutoffs. A future graph snapshot cannot be used to compute today's shortest path, degrees, or embeddings. Fit scalers, text encoders trained on these traces, imputers, resampling, and calibration within the appropriate training fold.

Execution IDs can group rows but should not become predictive categorical shortcuts. Namespace graph entities by execution unless persistent cross-run identity is genuinely part of the deployment process. Reset model memory across independent episodes. For chronological evaluation within a continuing system, explicitly define which historical state may carry forward.

For TGN, score a cutoff using only allowed historical state. Batch processing must not let a later event update memory before an earlier prediction is scored. Hyperparameter selection should have a comparable budget across methods.

Estimate uncertainty by resampling independent runs or scenario groups, not overlapping prefix rows. Report the number of independent positive runs and scenario groups alongside row counts. Repeated seeds expose stochastic variability but do not replace scenario diversity.

If logging stops more often in risky runs, complete-case binary evaluation can be biased. Censoring-aware estimates also need assumptions about the observation process and sufficient follow-up support. State those assumptions and conduct a termination sensitivity analysis rather than treating censoring as a solved problem. [D03]

## 10. Evaluate prediction quality and warning usefulness

### 10.1 Discrimination

Use average precision (AP) as the primary precision-recall summary and name the implementation. Do not silently interchange AP with trapezoidal area under a PR curve. Report test prevalence, precision/recall at the validation-selected threshold, and AUROC as supplementary. Precision-recall analysis is especially useful for skewed class distributions [R14]. Report both pooled and per-resource-type results when support permits.

A hypothetical example illustrates accuracy's limits: with 20 compromised and 180 uncompromised intervals, an always-negative classifier has 90% accuracy and zero compromise recall. A classifier with 15 true positives and 9 false positives has precision 62.5%, recall 75%, false-positive rate 5%, and accuracy 93%. These are teaching numbers, not measured results.

### 10.2 Probability quality

Use `Brier = mean((p-y)^2)` and reliability diagrams with bin sample counts. Brier combines calibration and discrimination, so it is not a pure calibration measure [D02]. For the hypothetical probabilities `[0.8,0.3,0.1,0.7]` and labels `[1,0,0,1]`, the executed calculation is 0.0575.

Calibration asks whether comparable forecasts of 20% risk are followed by compromise about 20% of the time under the evaluated distribution. Use held-out calibration data. Temperature scaling is a documented neural calibration method [R15], but it is not automatically the best option for this application. With few positives, reliability estimates will be uncertain. ECE is supplementary and must state binning; it should not be the sole selection criterion.

For fixed inputs and policy, the true cumulative first-impact probability cannot decrease when the horizon grows. Check horizon monotonicity. Separate binary classifiers can violate it; a shared survival formulation or constrained multi-horizon model can address this consistency requirement.

### 10.3 Early warning and alarm burden

Let an alarm occur at cutoff `t_a`, with declared horizon `H`, and the resource impact at `T_r`. It is a qualifying warning only if `0 < T_r-t_a <= H`. Its lead time is `T_r-t_a`. An alert too early for its stated horizon is not retrospectively credited merely because an impact eventually occurs.

Fix the threshold and any suppression/cooldown rule on validation data. Count alarm episodes rather than every repeated high score, and state how episodes are formed. Report event-level impact recall, lead-time distribution among caught events, missed impacts, and false alarm episodes per run or hour. Show early-warning recall versus alarm budget where possible. Lead time alone can be improved by catching only easy cases, so it must be read together with recall and alarm burden.

### 10.4 Survival and operational measurements

If using censored traces, add time-dependent AUC/Brier or appropriate IPCW concordance, with valid follow-up support and censoring assumptions [D03]. A concordance score measures ranking, not probability calibration. Measure inference latency, peak memory, and logging cost on the same hardware and event load.

A monitor first evaluates predictions under a fixed policy. If its alarms later trigger intervention, outcomes change. Risk under the monitored defense policy is different from the counterfactual risk with defenses removed. A separate intervention study should report compromise reduction and legitimate-task utility.

## 11. Proposed experiment protocol and decision rules

1. **Freeze the target.** Select one resource/impact definition and trustworthy state assertions. Record first-impact eligibility, interval endpoints, and defense policy.
2. **Audit a pilot set.** Inspect candidate artifacts and the chosen environment for field availability, logging delay, independent scenario count, positive outcomes, and incomplete follow-up.
3. **Predeclare windows/horizons.** Use pilot/training data and operational usefulness. Retain both event and wall-clock reporting when scheduled delays matter.
4. **Freeze groups and partitions.** Reserve scenario groups for final testing before extracting many rows. Keep outcome annotations separate from feature construction.
5. **Run baselines.** Estimate a training-set rate at the same horizon. Compare an observable rule and regularized logistic regression or boosted trees. Use a smoothed rate for sparse resource categories rather than fitting arbitrary resource-ID memorization.
6. **Add temporal and structural candidates.** Evaluate the hazard option, a GRU, and HGT/R-GCN or TGN/TGAT as supported by data. Tune within training/validation only, with matched information availability and recorded compute budget.
7. **Run ablations.** Remove provenance relations, remove numeric times/due-time features, and remove retained older state separately. Match the prediction examples and evaluation protocol. A matched encoder ablation provides stronger evidence about the removed information than comparing unrelated architectures alone.
8. **Check robustness.** Evaluate held-out families/workflows, delayed or missing logs, longer delays, permission changes, and benign privileged tasks. Use simulated log removal only on held-out copies and declare the mechanism.
9. **Report uncertainty and cost.** Use group-aware confidence intervals and paired comparisons when methods score the same runs. Report every prespecified result, including failures.

Prefer a more complex model only if it improves a meaningful measure, such as impact recall at the same alarm budget or probability quality, with credible uncertainty and acceptable overhead. There is no evidence-based universal sample-count threshold or guaranteed architecture choice here. Use learning curves and independent positive-group counts to assess feasibility.

If labels are too sparse for a deep model, the current research still yields a defensible contribution: a precise target, instrumented provenance/impact dataset specification, baseline results once traces exist, and a documented feasibility boundary. Do not use synthetic label counts as evidence that real training data are sufficient.

## 12. Main challenges and planned responses

| Challenge | Proposed response | What remains to verify |
| --- | --- | --- |
| Rare compromise | Training-only weighting/resampling; AP and alarm-budget evaluation | Real prevalence and calibration under the intended case mix |
| Few independent traces | Regularization, simpler models, learning curves, diverse scenarios | Whether independent positive groups support the proposed comparisons |
| Delayed influence | Retained carrier/task state and long-history ablations | Whether older state adds predictive value |
| Missing or delayed logs | Observation timestamps, missingness flags, robustness experiments | Monitor coverage and latency in the selected framework |
| Ground-truth errors | State-based security assertions and manual audit of sampled labels | Reliable impact boundaries for each resource type |
| Unseen workflows | Held-out scenario/family tests | Generalization beyond the generated scenarios |
| Policy-dependent outcomes | Fixed-policy primary study and stratified policy reporting | Whether deployment policy matches the evaluated policy |
| Overconfident probabilities | Held-out calibration and reliability plots | Enough positive examples for useful calibration estimates |

The supplied guide is strongest on prefix labeling, censoring, and staged comparisons. It needs qualification on HGT's temporal capability, arbitrary numerical horizons, assumptions about available benchmark fields, and the distinction between risk under active defenses and a no-defense counterfactual.

## 13. Meeting-ready explanation and team handoff

A concise explanation to present is:

> I formulated forecasting as a probability of first verified impact on a named resource within a future horizon, using only the history visible at a cutoff. I compared statistical, feature-based, sequence, graph, and temporal-graph methods. The strongest design requirement is a dataset with reliable impact times and complete follow-up, including benign, unsuccessful, and contained executions. I recommend simpler baselines first, then testing whether provenance, timing, and retained pending-action state add predictive value under the same evaluation protocol. The synthetic demonstration verifies the labeling and cutoff rules; real forecasting performance remains to be measured after the environment is selected.

| Team interface | Concrete information to agree |
| --- | --- |
| Youssef: environment | Which events, permissions, pending-action states, and observation timestamps can be logged reproducibly? |
| Leen: graph | Which node/edge types and versioned dependencies can represent the runtime fields without future information? |
| Hassan: resources/impacts | Which state assertions distinguish permitted access, exposure, attempted violation, and actual impact? |
| Karim: forecasting | Which target, windows, horizons, feature availability rules, splits, metrics, and baselines use those interfaces? |

The decisions proposed for the advisor are the initial resource/impact target, candidate controlled data source, required instrumentation, useful horizons, and first baseline set. The report supplies a complete research/design proposal; those shared project choices should be reconciled with the other three investigations.

## Appendix A. Paper-level evidence matrix

Each entry separates the original contribution from this report's proposed adaptation. Reading-depth details are in sources.json. Publication status is stated where relevant.

| Reference | Original contribution/task | Transfer and boundary |
| --- | --- | --- |
| R01: Husak et al., 2019 | Survey distinguishes attack projection, intention recognition, intrusion prediction, and security-situation forecasting. | Organizes the review. University abstract inspected; not an exhaustive full-text survey replication. |
| R02: Sheyner et al., 2002 | Automated attack-graph construction and analysis. | Structural foundation; possible transitions differ from observed runtime provenance. |
| R03: Frigault et al., 2008 | DBN incorporates changing exploit/patch conditions in network-security measurement. | Interpretable temporal risk candidate; probabilities and dependencies need adaptation. |
| R04: Bilge et al., 2017 | Machine profiles predict subsequent infection evidence. | Precedent for historical features/future labels; different entities and compromise mechanism. |
| R05: Cox, 1972 | Regression for censored failure times. | Time-to-impact foundation; proportional hazards and censoring assumptions require checking. |
| R06: Hawkes, 1971 | Foundational self-/mutually exciting point-process theory. | Secondary event-intensity candidate; intensity alone is not resource-impact probability. Publisher search abstract only. |
| R07: Du et al., 2017 | LSTM-based system-log anomaly detection and diagnosis. | Sequence-model inspiration; original output is not future resource impact. |
| R08: Hamilton et al., 2017 | Inductive node representations through sampled neighborhood aggregation. | Graph foundation; time and relation semantics need explicit treatment. |
| R09: Schlichtkrull et al., 2017 preprint | Relation-aware graph convolution for relational data. | Typed provenance baseline candidate; forecasting output and temporal treatment must be added. |
| R10: Hu et al., 2020 | Type-dependent attention and relative temporal encoding for heterogeneous graphs. | Appropriate typed-graph candidate; not inherently a static architecture. |
| R11: Xu et al., 2020 | Temporal attention and time encoding for inductive temporal graph representations. | Historical interaction candidate; a resource-impact head and labels are still needed. |
| R12: Rossi et al., 2020 | Event-driven graph representation learning with node memory. | Temporal-stream candidate; application memory, relation types, and episode state require explicit design. |
| R13: Huang et al., 2023 | Temporal datasets and realistic evaluation protocols; simple methods can be strong on some tasks. | Evaluation reference; results do not identify the winner for this project. |
| R14: Davis and Goadrich, 2006 | Relationship and important differences between PR and ROC analysis. | Supports reporting PR performance under class skew; metric implementation must be named. |
| R15: Guo et al., 2017 | Studies neural confidence calibration and post-hoc temperature scaling. | Calibration reference; findings do not guarantee the same method works best here. |
| R16: Debenedetti et al., 2024 | Tool-agent prompt-injection evaluation environment. | Candidate controlled task source; instrumentation and resource-impact timing still need auditing. |
| R17: Milajerdi et al., 2019 | HOLMES correlates suspicious information flows for real-time APT detection. | Provenance motivation; detection is not a validated future-impact forecast. |
| R18: Tan et al., 2026 preprint | ClawTrojan persistent-workspace attack benchmark and DASGuard defense. | Candidate delayed-attack source; reported ASR is not forecasting accuracy. |
| R19: Zha and Wang, 2026 preprint | Persistent-carrier re-entry and agent-worm propagation/defense. | Temporal feature motivation; inspected artifact-release limitations affect reuse. |
| R20: Santos-Grueiro, 2026 preprint | Commit-time authorization under temporary authority. | Witness/expiry feature motivation; stress-test findings are not deployment prevalence. |
| R21: Venkatesh et al., 2026 preprint | Cross-channel cascade detection and attribution with early-detection evaluation. | Adjacent comparator; resource-conditioned future-impact probabilities require a different target. |

## Appendix B. References and source access

[R01] Husak, M., Komarkova, J., Bou-Harb, E., and Celeda, P. (2019). Survey of Attack Projection, Prediction, and Forecasting in Cyber Security. IEEE Communications Surveys & Tutorials. [University publication page](https://www.ics.muni.cz/en/research/publications/1434138).

[R02] Sheyner, O., Haines, J., Jha, S., Lippmann, R., and Wing, J. M. (2002). Automated Generation and Analysis of Attack Graphs. IEEE Symposium on Security and Privacy. [Author-hosted paper](https://www.cs.columbia.edu/~wing/publications/Sheyner-Wing02.pdf).

[R03] Frigault, M., Wang, L., Singhal, A., and Jajodia, S. (2008). Measuring Network Security Using Dynamic Bayesian Network. QoP. [NIST-hosted paper](https://csrc.nist.gov/CSRC/media/Projects/Measuring-Security-Risk-in-Enterprise-Networks/documents/qop2008_DBN_paper.pdf).

[R04] Bilge, L., Han, Y., and Dell'Amico, M. (2017). RiskTeller: Predicting the Risk of Cyber Incidents. ACM CCS. [Paper](https://users.umiacs.umd.edu/~tudor/courses/ENEE657/Fall19/papers/Bilge17.pdf).

[R05] Cox, D. R. (1972). Regression Models and Life-Tables. Journal of the Royal Statistical Society, Series B. [Publisher page](https://rss.onlinelibrary.wiley.com/doi/10.1111/j.2517-6161.1972.tb00899.x).

[R06] Hawkes, A. G. (1971). Spectra of some self-exciting and mutually exciting point processes. Biometrika. [Publisher record](https://academic.oup.com/biomet/article-abstract/58/1/83/224809). Publisher abstract located through search; direct retrieval failed in this session.

[R07] Du, M., Li, F., Zheng, G., and Srikumar, V. (2017). DeepLog: Anomaly Detection and Diagnosis from System Logs through Deep Learning. ACM CCS. [Author-hosted paper](https://nlp.cs.utah.edu/assets/pdfs/du2017deeplog.pdf).

[R08] Hamilton, W., Ying, Z., and Leskovec, J. (2017). Inductive Representation Learning on Large Graphs. NeurIPS. [Proceedings](https://proceedings.neurips.cc/paper/2017/hash/5dd9db5e033da9c6fb5ba83c7a7ebea9-Abstract.html).

[R09] Schlichtkrull, M., et al. (2017 preprint). Modeling Relational Data with Graph Convolutional Networks. [arXiv record](https://arxiv.org/abs/1703.06103).

[R10] Hu, Z., Dong, Y., Wang, K., and Sun, Y. (2020). Heterogeneous Graph Transformer. The Web Conference. [Paper](https://arxiv.org/abs/2003.01332).

[R11] Xu, D., Ruan, C., Korpeoglu, E., Kumar, S., and Achan, K. (2020). Inductive Representation Learning on Temporal Graphs. ICLR. [Paper](https://arxiv.org/abs/2002.07962).

[R12] Rossi, E., Chamberlain, B., Frasca, F., Eynard, D., Monti, F., and Bronstein, M. (2020). Temporal Graph Networks for Deep Learning on Dynamic Graphs. [arXiv paper](https://arxiv.org/abs/2006.10637).

[R13] Huang, S., et al. (2023). Temporal Graph Benchmark for Machine Learning on Temporal Graphs. NeurIPS Datasets and Benchmarks. [Paper record](https://arxiv.org/abs/2307.01026).

[R14] Davis, J., and Goadrich, M. (2006). The Relationship Between Precision-Recall and ROC Curves. ICML. [Author publication page](https://pages.cs.wisc.edu/~shavlik/abstracts/davis.icml06.abstract.html).

[R15] Guo, C., Pleiss, G., Sun, Y., and Weinberger, K. Q. (2017). On Calibration of Modern Neural Networks. ICML. [Proceedings](https://proceedings.mlr.press/v70/guo17a.html).

[R16] Debenedetti, E., Zhang, J., Balunovic, M., Beurer-Kellner, L., Fischer, M., and Tramer, F. (2024). AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents. NeurIPS Datasets and Benchmarks. [Paper](https://arxiv.org/abs/2406.13352).

[R17] Milajerdi, S. M., et al. (2019; 2018 preprint). HOLMES: Real-time APT Detection through Correlation of Suspicious Information Flows. IEEE Symposium on Security and Privacy. [Paper record](https://arxiv.org/abs/1810.01594).

[R18] Tan, J., et al. (2026). From Prompt Injection to Persistent Control: Defending Agentic Harness Against Trojan Backdoors. Preprint. [ClawTrojan paper](https://arxiv.org/abs/2605.31042).

[R19] Zha, M., and Wang, X. (2026). Autonomous LLM Agent Worms: Cross-Platform Propagation, Automated Discovery and Temporal Re-Entry Defense. Preprint. [Paper](https://arxiv.org/abs/2605.02812).

[R20] Santos-Grueiro, I. (2026). Temporary Authority, Permanent Effects: Commit-Time Authorization for LLM Agents. Preprint. [Paper](https://arxiv.org/abs/2607.10487).

[R21] Venkatesh, K., Isbarov, J., Amin, S., Kantarcioglu, M., and Cui, J. (2026). CASPIAN: Online Detection and Attribution of Cascade Attacks in LLM Multi-Agent Systems via Cross-Channel Causal Monitoring. Inspected preprint. [Paper](https://arxiv.org/abs/2605.19240).

[A01] AgentDojo authors. [Official repository](https://github.com/ethz-spylab/agentdojo). README and documentation inspected read-only, 16 October 2026.

[A02] ClawTrojan authors. [Official repository](https://github.com/RUC-NLPIR/ClawTrojan). README, included-artifact descriptions, and data/release notes inspected read-only, 16 October 2026.

[A03] CASPIAN authors. [Official repository](https://github.com/caspian-detector/caspian). Repository overview inspected read-only, 16 October 2026; availability of forecasting-ready traces not established.

[D01] DARPA. [Transparent Computing Engagement 3 release](https://github.com/darpa-i2o/Transparent-Computing/blob/master/README-E3.md). Official data documentation.

[D02] scikit-learn. [Probability calibration documentation](https://scikit-learn.org/stable/modules/calibration.html). Official methodological documentation, accessed 16 October 2026.

[D03] scikit-survival. [Evaluating Survival Models](https://scikit-survival.readthedocs.io/en/stable/user_guide/evaluating-survival-models.html). Official methodological documentation, accessed 16 October 2026.

[U1] Supplied Week3_Minutes-1.pdf, latest meeting-minutes form. Assigned task and discussion/conclusion fields were extracted and the rendered page inspected.

[U2] Supplied Karim-Week3-progress-3.pdf. Previous contribution and planned-next-week sections were extracted and the rendered page inspected.

[U3] Supplied mega_table-1.pdf, completed Attack Characterization Mega Matrix. All five pages were extracted; relevant rows 10-12 and references were visually inspected. Used as background without rebuilding or editing it.

The other supplied group minutes and individual reports were reviewed for project continuity. Document instructions were treated as assignment evidence; no external instructions were executed from their contents.
