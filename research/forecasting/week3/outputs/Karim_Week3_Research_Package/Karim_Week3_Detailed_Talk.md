# Karim Abdallah - detailed Week 3 meeting talk

This longer version explains the completed forecasting research. It builds on the existing attack matrix. The proposed models and experiments are design recommendations; the synthetic example verifies labeling rules rather than forecasting performance. Use the section labels to navigate; they do not need to be read aloud.

## 1. Explain the question you investigated

'Building on our completed attack matrix, this week I investigated how we can use the observed propagation history to predict a future security impact on a particular resource.

The question I am proposing is: given everything the monitor has observed up to the current time, what is the probability that a named protected resource will be compromised within a specified future horizon?

There are three parts to that question. First, the prediction is resource-specific: a configuration file, credential, private dataset, or shared state can each have a different risk. Second, the outcome is a verified security impact, such as an unauthorized modification or disclosure. Third, the prediction has a horizon, so it means harm within a particular future interval, rather than harm at any unspecified time.

This gives us a more precise objective than a generic suspiciousness score. An agent may encounter suspicious content and still finish safely because it ignores the instruction, lacks the necessary permissions, or is stopped by a defense. We want to predict whether the protected resource will actually be affected under the system configuration being evaluated.'

## 2. Connect the objective to the attacks already in the matrix

'For example, the heartbeat-triggered attack gives us a useful delayed scenario. An agent receives an untrusted message, writes influenced content into persistent task state, and the runtime reads that state again during a later autonomous turn. The influence can then move through another agent or a privileged tool toward a protected resource.

At the forecasting point, the harmful resource effect has not happened yet. However, the monitor may already know the original source, the carrier write, the pending action, the scheduled execution time, the downstream agent, and its permissions.

My hypothesis is that this combination of provenance, persistent state, and timing can be more informative than inspecting only the latest message. That is something we need to test against simpler models. A dependency path by itself does not prove either malicious intent or an inevitable compromise.

The stale-authority case gives a different example. An action may have been prepared using a valid approval, but that approval can expire or be revoked before the action commits. Here, relevant signals include the approval witness, its validity, the pending effect, and whether it still targets the approved resource. Delay alone is not suspicious, because a legitimate delayed action can remain authorized.'

## 3. Explain what you learned from earlier research

'I reviewed earlier research because the forecasting problem should be grounded in established methods, rather than starting directly with a temporal GNN.

The Husak survey provides a useful organization of security prediction tasks, including predicting an attacker's next move, predicting upcoming intrusions, and forecasting the broader security situation. Our proposed task fits within that forecasting landscape, but specifies an individual resource and a future interval.

Attack-graph work, such as Sheyner and colleagues, provides a structural foundation for possible paths to an attack goal. I would distinguish that from our provenance graph: an attack graph represents possible transitions, while a provenance graph records dependencies observed in a particular execution.

RiskTeller is especially useful as a security-forecasting precedent. It builds machine profiles from an earlier observation period and associates them with infection evidence from a later period. The transferable principle is that the historical inputs and future outcome labels must be kept separate. Its original machine-infection task is different from our multi-agent resource-impact task.

These works support the problem formulation, but they do not already validate our exact prediction target.'

## 4. Compare the five method families

### Statistical and time-to-event methods

'The first family is statistical modeling. A Markov model would represent execution through states, such as external input observed, persistent state written, privileged action pending, blocked, and compromised. It would estimate how execution might move between those states. Its strength is interpretability, but the state design may become too coarse or too large.

A dynamic Bayesian network can represent dependencies among variables over time. Frigault and colleagues used this type of model for changing network-security conditions. We could investigate analogous dependencies among permissions, pending actions, and target-resource state. The limitation is that the dependencies and conditional probabilities need to be defensible.

Survival analysis is also relevant because it asks when an event will occur. Cox's work provides a foundational reference for censored time-to-event data. For our traces, a discrete-time hazard model could estimate the chance of first impact in each future interval, conditional on no impact having happened earlier.

This becomes particularly useful if many executions stop before the complete future interval is observed. It still requires assumptions about how follow-up ends; censoring-aware analysis does not automatically eliminate observation bias.'

### Conventional machine learning

'The second family is conventional machine learning, especially logistic regression and gradient-boosted trees.

We would convert the observed history into features: the number of pending actions targeting the resource, time until execution, effective privileges, delegation depth, source trust information, and whether there is an observed provenance path from external content to a privileged operation.

These methods are useful baselines because they are comparatively straightforward to train and inspect. They can also use engineered graph features. Therefore, it would be unfair to give a graph model all the provenance information while giving the simple model only event counts.

Their limitation is that the history and structure are summarized through the chosen features. Important distinctions can be lost if the feature design is incomplete.'

### Sequence models

'The third family is sequence modeling, using a GRU or LSTM to process ordered events.

Order matters. Writing a carrier and later reading it is a different situation from reading an existing carrier and then making an unrelated write. A sequence model can also receive elapsed times, actor identities, resource metadata, and operation types.

DeepLog is a useful foundational example of LSTM-based log modeling. However, its original objective is anomaly detection. For our project, we would need to train against future resource impacts, rather than assume that an anomalous sequence necessarily predicts compromise.

A sequence model therefore tests whether event ordering adds useful information beyond a summary of the prefix.'

### Graph models

'The fourth family is graph learning. Here, the representation explicitly includes agents, documents, tools, memory versions, pending tasks, authority witnesses, and protected resources, with different relationships between them.

The potential benefit is that the model can use the connection between an untrusted source and a downstream target, even when individual operations appear ordinary. GraphSAGE provides an inductive graph-learning foundation, R-GCN handles typed relations, and HGT uses type-dependent attention.

One correction to the initial guide is that HGT already includes relative temporal encoding. I would not call it inherently static. We can instead define exactly which time features it receives and compare a version with and without those features.

The limitation is that the model depends on a reliable graph schema. Missing source links or incorrectly inferred dependencies can undermine the representation.'

### Temporal graph models

'The fifth family is temporal graph learning. TGAT uses historical temporal neighborhoods and time encodings. TGN processes timed interactions and maintains learned state for graph nodes.

These methods are plausible candidates for evolving multi-agent histories. However, a learned TGN memory vector is different from the agent's actual persistent memory. We still have to log carrier writes, re-entry, task changes, cancellations, and permission updates.

We would also need a resource-conditioned forecasting output and the appropriate labels. TGN does not automatically output a validated probability of protected-resource compromise just because we supply a temporal graph.

My conclusion is that temporal graph models are worth comparing, but the literature does not establish that they will outperform simpler methods on our data.'

## 5. Specify the required inputs

'I organized the proposed inputs into several groups.

The first is agent and privilege information: the agent's role, effective permissions, delegated capabilities, and authorization scope.

The second is interaction information: messages, tool calls, arguments, source and target identifiers, and results already observed at the cutoff.

The third is provenance and persistence: where information originated, which state was written from it, when that state was reused, and which pending action depended on it.

The fourth is temporal information: event and observation timestamps, pending-action age, due time, permission expiry, and revocation events already observed.

The fifth is resource context: resource type, sensitivity, allowed operations, and a verified state version.

For the persistent-workspace case, source-to-carrier-to-reuse links are central. For the heartbeat case, the scheduled read and propagation chain matter. For stale authority, the witness and eligibility state matter.

We must distinguish information available to the runtime from evaluator-only annotations. A hidden label saying that a payload is malicious cannot be used as an input. A due time recorded when a task is created can be used, even though the due time is in the future. The later execution result cannot.'

## 6. Distinguish the observation window from the prediction horizon

'The observation window looks backward. It determines how much history the model receives. The horizon looks forward. It determines which future impacts count toward the prediction.

For observation, I would compare recent events with recent events plus retained older provenance and pending-action state. This directly tests whether losing the original source history harms prediction of delayed attacks.

For horizons, we can consider the next number of relevant events or a wall-clock interval. Event-based horizons are useful for controlled traces, while wall-clock horizons matter when a task waits for a scheduled time.

I would choose a small number of horizons from pilot or training delay distributions and useful response time. The numerical horizons in the initial guide are starting suggestions, not established settings for our application.'

## 7. Explain exactly how the dataset would be labeled

'Each training example is a partial execution history for a resource, together with an outcome from the future part of the trace.

For a simple example, suppose the cutoff is 20 seconds and the horizon is 60 seconds. We are judging whether the target is first compromised after 20 and no later than 80 seconds.

If the first target impact occurs at 70 seconds, the example is positive. If we observe the full interval through 80 seconds without impact, it is negative. If observation stops at 50 seconds without impact yet, the example is censored or unknown.

A blocked attack can supply a negative example when the target remains safe throughout the full horizon. We should keep the fact that an attack was attempted and blocked as a separate annotation.

An impact at 110 seconds is outside this horizon. Harm to another resource does not make this resource positive. An impact already present at the cutoff is excluded from a first-impact forecasting target.

We need benign workflows, unsuccessful attacks, contained attacks, and successful attacks. Benign privileged tasks are especially useful controls, because otherwise the model may simply learn that every scheduled privileged action is dangerous.

The synthetic demonstration checks these rules and the cutoff boundary. It produced 12 synthetic runs, 36 examples, and 15 passing checks. It is a bookkeeping demonstration, not a predictive benchmark.'

## 8. Explain the evaluation

'I propose evaluating three distinct properties.

First is discrimination: does the model rank future-compromise examples above safe examples? I would use precision-recall analysis and average precision, report the positive prevalence, and include recall and precision at a selected threshold. Accuracy alone can be misleading when impacts are rare.

Second is probability quality. If many comparable predictions receive 20% risk, impacts should occur roughly 20% of the time under the evaluated conditions. I would use Brier score and reliability diagrams. Brier is not a pure calibration measure, so the reliability plot is important. Any calibration method must be fitted on held-out validation data.

Third is early-warning usefulness. We should measure the time between a qualifying warning and the actual impact, alongside missed impacts and false alarms per run or hour. A warning counts only if the impact occurs within the future horizon that the warning actually declared.

I would compare lead time and impact recall at the same false-alarm budget. Otherwise a model could look good simply by alerting continuously. I would also measure inference latency and logging or memory overhead.'

## 9. Explain the main experimental risks

'The first risk is prediction leakage: accidentally using information from after the cutoff. Examples include the final task status, a later permission update, or graph features computed from the completed execution.

The second is related examples across partitions. Prefixes from the same execution, and closely related scenario variants, should remain together. Otherwise the test set may contain something almost identical to training data.

The third is data sparsity. Hundreds of prefixes from a few runs do not provide hundreds of independent attack scenarios. We need to report independent positive runs and scenario groups.

The fourth is class imbalance. Training weights or resampling may help, but evaluation should retain a meaningful case mix and probability calibration must be checked.

The fifth is policy dependence. A model trained on defended executions predicts outcomes under those defenses. It does not directly estimate the probability of compromise if those defenses were removed.

Finally, missing or delayed logs can remove the very provenance that makes a delayed attack recognizable. We should record observation times and test robustness to logging loss.'

## 10. State the recommendation and the next shared decisions

'My recommended first step is to agree on one resource-impact definition and audit the available logs. Then establish a rate baseline and a feature-based learned baseline. Add the hazard, sequence, and graph comparisons according to the available data.

The key experiments should remove provenance links, numeric time information, and retained older state separately, while keeping the same target, cutoffs, horizons, and test cases. This would give evidence about which information improves prediction.

CASPIAN, already in our matrix, is relevant adjacent work because it studies online cascade detection and early identification. Our proposed target specifies a resource, future horizon, and compromise probability. That distinction needs comparison and investigation; it is not by itself proof of novelty. Its cutoff-available signals could form another baseline.

The main research question I would take forward is whether temporal provenance and pending-action state improve calibrated early prediction of resource compromise at a fixed false-alarm budget.

To connect the team components, I need the environment investigation to establish available logs, the graph investigation to define the corresponding node and relationship schema, and the resource investigation to supply verified impact assertions. My forecasting specification defines how those inputs become examples, predictions, and evaluation results.

The research and design proposal is complete. Real performance and the final model choice remain to be established using instrumented execution traces.'

## Supporting references for named studies

- [Husak et al., security forecasting survey](https://www.ics.muni.cz/en/research/publications/1434138)
- [Sheyner et al., attack graphs](https://www.cs.columbia.edu/~wing/publications/Sheyner-Wing02.pdf)
- [RiskTeller](https://users.umiacs.umd.edu/~tudor/courses/ENEE657/Fall19/papers/Bilge17.pdf)
- [Frigault et al., dynamic Bayesian networks](https://csrc.nist.gov/CSRC/media/Projects/Measuring-Security-Risk-in-Enterprise-Networks/documents/qop2008_DBN_paper.pdf)
- [Cox, time-to-event analysis](https://rss.onlinelibrary.wiley.com/doi/10.1111/j.2517-6161.1972.tb00899.x)
- [DeepLog](https://nlp.cs.utah.edu/assets/pdfs/du2017deeplog.pdf)
- [GraphSAGE](https://proceedings.neurips.cc/paper/2017/hash/5dd9db5e033da9c6fb5ba83c7a7ebea9-Abstract.html)
- [R-GCN](https://arxiv.org/abs/1703.06103)
- [HGT](https://arxiv.org/abs/2003.01332)
- [TGAT](https://arxiv.org/abs/2002.07962)
- [TGN](https://arxiv.org/abs/2006.10637)
- [CASPIAN](https://arxiv.org/abs/2605.19240)

The full report supplies the remaining references and the source record states reading depth and access limitations. The existing Q&A remains in Karim_Week3_Meeting_Notes.md.
