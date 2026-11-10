# Karim's meeting explanation in plain language

Updated 16 October 2026 after inspecting Youssef's current implementation and saved experiment evidence. This is the most concrete spoken version of the forecasting contribution. The existing research report remains the literature/design reference.

## What to say

This week, I looked at how we can use the history of a multi-agent system to predict whether something harmful is going to happen to a particular resource. By a resource, I mean something we want to protect, such as a project file, private information, or shared system state.

Youssef's work gives us a starting point because he has already built a controlled environment where agents have different jobs, use shared memory, and access files through permission checks. He also records their actions. My part is to work out how those recorded actions could become inputs to a forecast, and how we would tell whether the forecast was correct.

A useful example is his shopping-list workflow. If the user asks to add two bananas, the coordinator passes the request to the shopping intake agent. That agent stores the task in shared memory. The file agent then reads that same task, changes the shopping-list file, and reads the file back to confirm the result. The saved evidence follows that chain from the original request through the memory write and read to the final file change.

That example is a normal, authorized task. Its value for us is that it shows how one agent's stored information can become another agent's later action. In a controlled security experiment, we could study a similar chain where untrusted information tries to make the system perform an unauthorized change. We should not label the normal shopping update as an attack just because it changes a file.

The forecasting question would be: if we pause before the file change, what can we infer from the history available so far? Does that history suggest that the target resource will be affected in a way the user did not authorize? The important point is that we have to make that estimate before seeing the later outcome.

This connects to the delayed and persistent attacks we already studied. Their harmful influence may have entered much earlier and remained in memory. The final action can look ordinary if we inspect it alone. I want to test whether keeping the earlier source and memory history gives us a better warning. The current shared-memory example establishes the handoff; long scheduled waits and heartbeat attacks would require additional controlled scenarios.

I also looked at earlier security forecasting research. Work such as RiskTeller already shows the idea of using earlier system activity to predict later infection. The lesson I would transfer is to separate the observation period from the future outcome period. Our task applies that principle to individual resources inside an agent workflow.

For methods, I compared five broad options. A statistical model describes how the system moves between states, for example from receiving information to storing a task and then executing it. This is relatively easy to explain, but choosing the right states can be difficult. A time-to-event model is also useful if we care about how soon an impact occurs and if some traces end before we know the result.

A conventional machine-learning model, such as logistic regression or boosted trees, would learn from a summary of what has happened so far. That summary could include how many agents were involved, whether shared memory was used, which agent can change the target file, and which permission checks have already occurred. I recommend this as an early baseline because it lets us test whether the recorded information predicts anything before adding a more complicated model.

A sequence model, such as a GRU or LSTM, would look more directly at the order of actions. Writing to memory and then reading it can have a different meaning from the same actions in a different order. This comparison would help us test whether order adds information beyond simple counts or summaries.

A graph model would look at the connections: which input reached which agent, which memory record was created, which agent read it, and which resource it could affect. That is useful when the relevant history is spread across several agents. A temporal graph model also uses how those connections develop over time. HGT and TGN are candidates, but we still need to test whether their extra complexity gives us a useful improvement. HGT already includes time encoding, so the comparison must say exactly which information each model receives.

Looking at Youssef's logs, several useful inputs already exist: agent identities, timestamps, memory IDs, handoffs, tool operations, resource IDs, and authorization results. These can help us reconstruct what happened before a prediction. But the logs do not yet supply a complete security forecasting dataset. We still need an agreed definition of an unauthorized impact and annotations identifying the affected resource and when the impact actually occurred.

For example, a successful write event tells us that the file changed. It does not automatically tell us that the change was a security compromise. An allowed permission check tells us that the actor had the runtime capability, but we also need to check that the effect matched the user's authorized task. The impact rule should use the actual resource state and the intended policy, rather than trusting the agent's final answer alone.

To construct training examples, we would collect complete executions and pause them at selected points. Each example would contain only the history visible at that point. We would then use the later portion of the run to assign the outcome. A verified impact within the chosen future interval is positive. A fully observed interval without impact is negative. An unsuccessful or blocked attack can be negative if the resource stays safe throughout that interval. If the recording stops too early, the outcome is unknown rather than automatically safe.

We also need normal workflows that resemble the attack scenarios. Youssef's authorized memory handoff is useful as a benign control. Otherwise, a model might learn that every use of shared memory or every privileged file update is dangerous. If all controlled attacks are blocked, that is useful defense evidence, but it does not give us examples of successful impact for training a compromise predictor.

There are two separate timing choices. The observation window determines how much past history we keep. The prediction horizon determines how far ahead we judge the outcome. I would compare recent history with recent history plus retained memory and source information. For the horizon, we could use a number of future actions or a wall-clock interval. The actual values should come from the scenarios and the warning time that would be useful. The current workflow does not by itself establish a clock-based scheduler or expiring permissions; those would be extensions for the delayed-action studies.

For evaluation, I would ask four practical questions. How many actual impacts did we warn about? How many warnings were false alarms? How early did the warning arrive? And when we give a probability, can that probability be trusted? The technical measures are precision-recall performance, Brier score and reliability plots, warning lead time, and false alarms per run or hour. Accuracy alone can hide a model that predicts safe almost all the time and misses rare harmful events.

The main experimental mistake to avoid is letting future information slip into the prediction. For example, the model cannot see that a later write succeeded when we are pretending to predict before that write. Related examples also need to stay together when we separate training and testing. Different prefixes from one execution are not independent runs, and putting them on both sides can make the results misleading.

My recommendation is to start by connecting a small feature extractor to Youssef's saved event logs, agree with Hassan on the resource-impact checks, and establish a simple forecasting baseline once we have suitable outcomes. Then we can add sequence and graph models and test whether preserving order, connections, and older state actually improves warning quality. Leen's graph representation would provide the structure for that comparison.

What I have completed so far is the forecasting definition, the method comparison, the data and labeling rules, the evaluation proposal, and a small synthetic prototype that checks the cutoff and labeling logic. I have not trained a forecasting model on Youssef's runs. The next coding step is to turn the available logs and controlled outcome checks into a real experimental dataset, then evaluate the baseline and more complex candidates on the same cases.

## If the advisor asks for a concrete first implementation

I would build a reader for the existing event logs. At a selected cutoff, it would collect only the events that have happened so far, summarize the relevant agent, memory, tool, and resource history, and attach a separately verified future-impact label. Once there are enough independent safe and harmful executions, I would train a rate baseline and logistic regression, then compare more complex methods. The first goal is a correct, reproducible pipeline.

## Facts checked in Youssef's folder

- The current implementation uses LangGraph for the controlled stateful workflow. His framework comparison recommends it as an engineering choice; both compared frameworks passed the recorded feasibility checks.
- The shopping ADD path goes through a distinct intake agent and shared memory. The executor receives the memory ID and obtains the item and quantity from the memory read.
- The inspected saved ADD trace contains 46 events, including the memory write/read, resource-write start/success, and read-back. The recorded final resource has banana quantity 2.
- The permission map contains fixed operation/resource grants. The inspected code does not implement expiring authorization witnesses for the forecasting scenario.
- The handoff report explicitly says no graph, attack, labeling, or forecasting capability was added. The retained shopping task is not a retry queue.
- I inspected code and saved evidence. I did not rerun Youssef's local model, browser, or experiments during this review.

## Local evidence

- `Youssef/fyp-security/docs/framework-comparison.md`, recommendation and limits.
- `Youssef/fyp-security/docs/experiment-002-shopping-memory-handoff.md`, architecture, saved sequence, and limitations.
- `Youssef/fyp-security/experiments/experiment_002_stateful_multi_agent/workflow.py`, shopping ADD branch at lines 370-392.
- `Youssef/fyp-security/common/memory/shared_memory.py`, shopping-task write/read validation.
- `Youssef/fyp-security/common/security/permissions.py`, fixed grants and authorization checks.
- `Youssef/fyp-security/common/logging/event_logger.py`, current event fields.
- `Youssef/fyp-security/docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.pretty.json`, inspected saved trace.

The literature references remain in Research_Report.md and sources.json. This supplemental explanation uses the local implementation to make the research concrete; it does not change the historical report's experimental claims.
