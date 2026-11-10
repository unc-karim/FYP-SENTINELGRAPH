# Start here: what the research means

The attack characterization matrix is already complete and is used only as background. This package completes the research and design portion of the weekly assignment. The full report contains the evidence and technical details. This file explains the ideas you need to understand and present.

## 1. What are we trying to predict?

Pick one protected resource, such as a configuration file. Pause the multi-agent system at a particular moment. Using only what the monitor has seen by then, estimate the probability that this resource will suffer an unauthorized effect during a stated future interval.

The prediction has to say **which resource**, **what counts as harm**, and **how far into the future**. 'The system looks suspicious' does not answer those questions.

For example, the reader agent receives an external document, some content is persisted in a task instruction, and an executor is scheduled to run later. The configuration file is still clean now. We want a warning before a later unauthorized modification, while allowing legitimate scheduled changes.

## 2. Why your previous work matters

Your delayed-attack studies supply the motivation: the original harmful influence can be far back in the history, while the eventual action looks ordinary in isolation. The relevant research contribution is to test whether preserving that history helps predict later resource harm.

The report maps the three studies you previously named to concrete runtime fields. A persistent instruction motivates carrier write/read tracking. Propagation motivates delegation and agent-to-agent dependencies. Temporary authority motivates permission expiry, witness validity, and target binding.

## 3. What is a provenance graph?

It is a record of dependencies between observed things: a document was read by an agent, content was written into a carrier, a task depended on that carrier, and the task targeted a resource.

A graph preserves relationships. A timeline preserves order and delay. A temporal provenance representation tries to preserve both. A dependency path is useful evidence, but it does not automatically prove that the original document caused the eventual compromise.

An attack graph is different: it describes possible attack transitions. The provenance graph records what was observed during a particular execution.

## 4. What do the model families actually do?

- **Statistical model:** use explicitly defined states or dependencies to estimate how execution might progress. A hazard model asks when the impact might happen.
- **Logistic regression or boosted trees:** summarize the history into features, such as pending actions, privileges, due times, and provenance paths, then learn how those features relate to later outcomes.
- **Sequence model:** read the ordered event history. It can distinguish a write followed by a read from a read followed by a write.
- **Graph model:** learn from relationships among agents, tools, tasks, memory, and resources.
- **Temporal graph model:** learn from those relationships as events arrive over time.

These are candidate approaches. The assignment asks for a comparison, not a promise that the most complex approach will win. HGT already includes time encoding; TGN is not a ready-made security predictor. Both need task-specific inputs, output heads, and labels.

## 5. What is one training example?

It is a frozen past plus a separately recorded future outcome.

At cutoff 20 seconds, a 60-second horizon ends at 80 seconds. If the resource is first compromised at 70, the example is positive. If the entire interval ends without compromise, it is negative. If observation stops at 50 without an impact, the 60-second horizon is unknown.

An impact after 80 does not make that particular horizon positive. An impact already present at 20 is excluded from the first-impact problem. Harm to a different resource does not change this resource's label.

The runnable demonstration implements these rules and checks their boundaries. Its A and B cases have the same visible past and different futures. That is why a probability can be sensible even when a deterministic prediction cannot always be correct.

## 6. What are the biggest ways to fool ourselves?

**Future leakage:** accidentally use the final task status, a future permission update, or an embedding built from the completed graph. This can make an impossible predictor look excellent.

**Related examples across splits:** put early prefixes from one run in training and later prefixes from that same run in testing, or split nearly identical scenario templates across both. The model may memorize the case.

**Wrong negative labels:** call an unfinished run safe even though its scheduled action has not happened yet.

**Easy controls:** compare attacks only with ordinary low-privilege tasks. The model may learn that all privileged scheduled tasks are bad. Include legitimate workflows that resemble attack prefixes.

**Policy confusion:** a blocked attack produces a safe outcome under the defense that blocked it. It does not show what would happen if that defense were removed.

## 7. How do we judge a forecast?

**Precision:** when it raises warnings, how often are they justified?

**Recall:** how many actual resource impacts receive a qualifying warning?

**Average precision:** a summary of precision-recall performance across thresholds, useful alongside the fraction of examples that are positive.

**Calibration:** if it predicts 20% risk for many comparable cases, do impacts occur about 20% of the time? A score that ranks cases well can still exaggerate probabilities.

**Lead time:** how long before the impact the warning appears. A warning counts only if the impact falls inside that warning's declared horizon.

**Alarm burden:** how many false warning episodes operators would receive per run or hour. Alerting continuously should not win an early-warning comparison.

## 8. What did the demonstration actually prove?

It produced 12 synthetic executions and 36 cutoff/horizon examples: 7 positive, 20 negative, 3 censored, and 6 excluded. All 15 design checks passed.

It verifies the labeling and cutoff logic under the simplified example assumptions. It does not measure real attack prevalence, predictive accuracy, or graph-model performance. No real agent system or trained forecasting model was run.

## 9. What is the recommended project direction?

Agree on one impact definition and audit the available logs. Start with a simple rate baseline and logistic regression or boosted trees. Keep a hazard model if incomplete follow-up is common. Then compare a sequence model and a graph candidate when the data support them.

The key experiment removes provenance, time features, or retained older state one at a time. If performance worsens under the same evaluation protocol, that provides evidence about the information that helped.

## 10. What you can say at the meeting

'I defined the target as the probability of first verified compromise of a named resource within a future horizon, using only the history visible at a cutoff. I reviewed statistical, feature, sequence, graph, and temporal-graph approaches. I specified runtime inputs, labels, censoring, leakage controls, and an early-warning evaluation. I recommend simpler baselines first, then testing the added value of temporal provenance and pending-action state. A synthetic demonstration verifies the label rules; real performance needs instrumented traces from the selected environment.'

## Closely related work to remember

CASPIAN, already in your attack matrix, studies early cascade detection. Your proposed target is the probability of later impact on a specific resource over a declared horizon. That is a precise difference to investigate, not proof of novelty.

## Reading order

1. Read this file.
2. Read the report's executive finding and Sections 2, 7, 10, and 11.
3. Use Forecasting_Method_Comparison.md and the report references to study the method comparisons.
4. Inspect demo/forecasting_demo.py, synthetic_traces.json, labeled_examples.json, and verification_results.json.
5. Use Research_Log.md and sources.json to see what was checked and which evidence remains limited.

The report is an AI-assisted research/design draft. Reconcile its shared interfaces and proposed choices with your teammates and advisor before treating them as the team's final specification. No hours worked or personal experimental achievements have been invented.
