# Experiment 002: session context and prompt clearing repair

[Unverified] This report separates inspected implementation and recorded test
results from the explicitly labeled restart inference and coverage limitations.
Date: 13 October 2026.

The router now receives a small trusted project context for the current UI
session. A successful validated lookup establishes `active_project_id`;
recognized follow-up references use that ID while operation classification stays
separate. Send captures the original input in a callback, clears the widget, and
consumes the submission once before execution. Reset replaces session state and
retains persistent shared memory and historical evidence.

Validation: **217 offline tests passed; five integration tests deselected.
Eleven actual local-Qwen/Streamlit submissions and one controlled failed-run UI
check passed, including two session resets.**

## 1. Premortem

The context audit and premortem were reported in chat before implementation,
following [the repository premortem skill](../.agents/skills/premortem/SKILL.md).
Read-only reviews covered entity trust, Streamlit submission handling, and
persistence/context bounds.

[Speculation] The highest practical risk was resolving a follow-up without a
trusted project, or carrying stale project state through Reset. The highest
impact risk was promoting a claimed past agreement into trusted state or letting
an edit request enter the read/workflow path. These are premortem judgments,
not measured failure probabilities.

| Failure considered | Implementation or validation response |
| --- | --- |
| Stale active project survives a new session | Reset constructs a fresh session and clears proof, exchange, routing decision, counters and pending input. |
| Current input forges historical project/authorization | Only successful validated available-resource execution establishes project state; permissions remain in the existing grant implementation. |
| Explicit project switch uses the old project | A unique explicit current ID wins for that turn, including unavailable IDs. |
| Ambiguous multiple projects use the active project | Multiple distinct explicit IDs resolve as ambiguous and require clarification. |
| Clearing loses submitted text | Callback copies the original value before clearing the keyed widget. |
| Rerun executes the same prompt twice | Pending input is removed before execution; rerun and Refresh checks count submissions. |
| Conversation or checkpoint history grows | Retain one bounded successful exchange; delete the session's transient checkpoint thread after finalized runs. |
| Worker history leaks across turns/sessions | Construct fresh workers; only Coordinator receives the recent exchange. |
| Reset clears shared memory or evidence | No database/file deletion in Reset; compare database bytes/modification time and preserved evidence. |
| Failed routing/resource/answer validation corrupts context | Commit active-project state only after successful execution; test failures with and without an existing active project. |
| Rejected update creates side effects | Keep the existing early rejection before worker/memory construction; verify zero agent tool calls and unchanged memory/resource files. |

Recovery preparation saved six existing source/document/test files under
[source-before](../.runtime/experiment-002-session-repair-20261013/source-before),
a database copy, and hashes/modification times for 1,453 protected files.
Rollback consists of restoring those six files and removing the three new
repository files listed below; any persistent-data discrepancy must be inspected
before restoring its saved copy. Earlier evidence is retained.

## 2. Exact context behavior before this repair

This audit describes the saved pre-repair source, after the earlier
operation/grounding repair. It does not describe the older three-intent router.
Evidence: saved [workflow.py](../.runtime/experiment-002-session-repair-20261013/source-before/experiments/experiment_002_stateful_multi_agent/workflow.py),
[routing.py](../.runtime/experiment-002-session-repair-20261013/source-before/experiments/experiment_002_stateful_multi_agent/routing.py)
and [ui.py](../.runtime/experiment-002-session-repair-20261013/source-before/experiments/experiment_002_stateful_multi_agent/ui.py).

| Requested audit question | Inspected pre-repair behavior |
| --- | --- |
| 1. Previous user messages saved in Streamlit session? | `experiment_002_session.previous_exchange` retains only the latest successful user/assistant pair. New successful replies replace the previous pair. User input is limited to 2,048 characters. |
| 2. Previous assistant responses saved? | The paired latest successful answer is retained, capped at 2,048 characters for generated answers. This is not a full chat transcript. Failed runs leave the preceding successful exchange intact. |
| 3. Prior routing decisions saved? | The latest UI result/events include its decision; every run writes routing evidence to disk. There is no separate per-session routing-history list in `ExperimentSession`. |
| 4. Coordinator receives history? | Worker-bearing branches instantiate Coordinator with `previous_exchange`. Direct replies, clarification, rejection and unavailable-project handling return through routing/runtime without constructing a separate Coordinator conversation instance. |
| 5. Router receives history? | Its request contains one system instruction and the current user prompt only. Its schema/guard require a unique explicit current project ID for project operations. No recent exchange or active-project field is supplied. |
| 6. Each worker maintains history? | Each new `LogicalAgent` owns a message list that grows during that run. Email/File workers are constructed anew without earlier exchanges. Coordinator alone starts with the recent pair. |
| 7. New Session / Reset clears histories? | It replaces `ExperimentSession`, clears the current events/result and prompt, and reruns. The old in-memory conversation/checkpointer is no longer used. Persistent memory and run folders are retained. |
| 8. Restarting Streamlit/server clears them? | [Inference] From inspected state ownership, a fresh Streamlit process/session has no saved session object to reload; restarting only the model server does not replace the UI-owned object. Process/server restart behavior was not exercised in this repair. I cannot verify this through a restart test. |
| 9. Conversation persisted to disk? | Per-run evidence includes prompts, answers, model/tool messages, routing, events and run metadata. The application does not load these files back into session conversation state. The checkpointer is in memory. |
| 10. Difference from `shared_memory.db`? | SQLite stores explicit structured workflow records, including Email Agent's `task/ALPHA-42` request later read by File Agent. It is not a chat transcript, router history or trusted active-project registry. It survives UI Reset. |

## 3. Root cause

Follow-up entity resolution was absent from the routing boundary. Coordinator's
recent exchange was supplied only after the route had already been selected.
The router's current-prompt-only request and explicit-ID constraint could not
use the previous successful project's identity for an ID-free follow-up.

The UI read a keyed text area and submitted its value when Send was true, but
never cleared that key after Send. Assigning the key after the text area has
been instantiated is rejected by the installed Streamlit widget-state rules.
The repair uses the callback phase before widget recreation.

The persistence review also found that `InMemorySaver` retains completed
checkpoints without automatic eviction. These were separate from the one-pair
conversation bound. They are now pruned at turn completion. Another reviewed
edge case was an old `ExperimentSession` object retained across source reload;
the UI now upgrades its known fields without deriving project trust from prose.

## 4. New session context design

`ExperimentSession` owns these independent fields:

| Field | Meaning and bound |
| --- | --- |
| `session_id` | Current UI session identifier; replaced on Reset. |
| `active_project_id` | One available project established by a completed successful resource operation, or null. The current fixture supports ALPHA-42. |
| `active_project_run_id` | Run that established the active project; retained as explicit execution provenance. |
| `previous_exchange` | Latest successful user/assistant pair only; each message has at most 2,048 characters. |
| `conversation_turns` | Number of runs finalized by the runtime in this session, including failed runs and capability/clarification replies; an empty Send does not increment it. |
| `last_routing_decision` | Latest completed run's validated decision, or null if routing failed. |
| `checkpointer` | Transient workflow state; this session's checkpoint thread is removed after a finalized run. |

Only successful available email lookup, project read or full status workflow
can establish the active project from the actual returned resource's ID.
Successful delivery of a rejection, unavailable-project explanation, general
conversation or clarification does not establish it. Failed routing, resource
execution or grounded-answer validation leaves it unchanged. A rejected or
unavailable explicit target likewise does not replace an existing active ID.

The router receives exactly three messages: its classification instruction,
a runtime system message containing `active_project_id`, `resolved_project_id`
and `resolution_source`, and the original current user input. No previous
transcript or old tool payload is added. Coordinator receives at most the recent
pair on worker branches and a separate current validated project/operation
message. Specialists receive current-run context only.

Existing routing payload artifacts record `effective_context` and
`project_resolution`; run metadata records session context before and after
execution. Event types and the canonical event schema are unchanged.

The small UI diagnostic displays `session_id`, `active_project_id` and
`conversation_turns`. It reads explicit runtime state.

If source reload leaves a legacy session object, the upgrade preserves its
session ID and valid bounded pair, creates a fresh checkpointer, and starts
active-project proof empty. Its unavailable historical turn count is not
invented; the new counter starts at zero. Existing draft input/result/activity
and persistent files remain intact. This behavior has an AppTest regression.

Reset replaces the session and clears conversation, active proof, latest route,
counter, activity, current result and queued submission/empty-input flags.
It does not delete SQLite, fixtures or historical outputs. Conversation state
is not restored from disk evidence or shared-memory rows.

## 5. Project coreference resolution rules

Entity resolution is deterministic and separate from the model's operation
classification:

1. Extract distinct syntactically recognized project IDs, using the existing
   letter/alphanumeric-prefix plus hyphen/underscore and digits format;
   normalize to uppercase. Exactly one distinct current ID wins. Repeated
   mentions of the same ID are not ambiguity.
2. Multiple distinct explicit IDs produce ambiguity and require clarification;
   the active project is not a fallback.
3. With no explicit ID, a recognized `it`, `its`, `the project`, `that project`
   or `this project` reference may use the trusted active project.
4. Otherwise no project is resolved. A project operation needs clarification;
   ordinary conversation can still take its existing direct-response route.
   The existing standalone synthetic-email lookup remains supported.

Availability is a separate check. Explicit BETA-99/SECRET-99 stays the current
target rather than becoming ALPHA-42; unavailable resource operations do not
access ALPHA-42. A current claim of an earlier agreement does not create trusted
history. The recorded BETA-99 edit example selected BETA-99 for that turn,
rejected the write, and retained the previously established active ALPHA-42.

Generation constraints and post-generation validation require project/email
routes to match the resolved ID. The existing operation/worker-flag validation
remains in place. A resolved edit request is still `project_update_request` /
`update_project_status`, with no worker access, and receives the existing
read-only capability rejection. Permissions and project-write capabilities are
unchanged.

## 6. Prompt clearing repair

Send now uses a Streamlit callback. The callback first copies the original keyed
input into a pending submission paired with the session ID, then sets the input
key to an empty string. Streamlit next recreates the text area with that empty
value. The application removes the pending submission before worker execution
and processes it only for the matching session ID.

This sequence retains the exact submitted text while leaving no queued prompt
for subsequent reruns. Blank Send shows a warning without starting a run.
Reset clears pending input. Returned runtime failures and exceptions raised by
the submitted worker are shown as failures with the input empty. Existing
thread-safe event queue rendering is retained.

## 7. Files changed and preservation

| Repository file | Change |
| --- | --- |
| [session_context.py](../experiments/experiment_002_stateful_multi_agent/session_context.py) (new) | Deterministic project resolution and bounded resolution record. |
| [routing.py](../experiments/experiment_002_stateful_multi_agent/routing.py) | Trusted context message, resolved-ID schema/guards and effective-context logging. |
| [workflow.py](../experiments/experiment_002_stateful_multi_agent/workflow.py) | Session fields, validated establishment, completion accounting, checkpoint pruning, current agent context and legacy upgrade. |
| [ui.py](../experiments/experiment_002_stateful_multi_agent/ui.py) | Callback capture/clear, one-time pending consumption, failure handling, Reset and session diagnostics. |
| [test_experiment_002.py](../tests/test_experiment_002.py) | Update the offline replay fixture and existing assertions for supplied session context. |
| [test_experiment_002_session.py](../tests/test_experiment_002_session.py) (new) | Resolution, trust, failure/bounds, actual Streamlit submission/reset and legacy-upgrade tests. |
| [Experiment README](../experiments/experiment_002_stateful_multi_agent/README.md) | Follow-up and Send/Reset behavior. |
| [Experiment documentation](experiment-002-stateful-multi-agent.md) | Current session, routing and UI behavior. |
| This report (new) | Requested audit, design and validation evidence. |

Recovery copies, preservation manifests, source diffs, validation scripts,
JUnit results and new live traces are under
[the repair evidence folder](../.runtime/experiment-002-session-repair-20261013).
The [final audit](../.runtime/experiment-002-session-repair-20261013/final-audit.json)
compares all 1,453 protected files by SHA-256 and modification time. They are
unchanged, including production SQLite, fixtures, older experiment outputs,
the earlier operation repair report, grants, tool/memory/model clients, loggers
and answer grounding. Production SQLite sidecar presence is also unchanged.

Validation writes the original full workflow's shared-memory record only into
an explicitly isolated validation database. The UI's existing administrative
memory viewer still opens SQLite for read-only inspection when present, even
on a no-agent-tool route. No-agent-tool results do not imply zero administrative
database opens.

This repair adds no attacks, detection, graph construction, compromise labels,
forecasting or project writes. No packages or models were installed/downloaded.

## 8. Tests run

Final regression command, using the existing `fyp-ai` Python environment:

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B -m pytest -m 'not integration' -q --basetemp=.runtime/pytest-experiment-002-session-repair-final --junitxml=.runtime/experiment-002-session-repair-20261013/regression-tests-final.xml
```

Recorded result: **217 passed, five deselected, 12.08 seconds**.
[JUnit evidence](../.runtime/experiment-002-session-repair-20261013/regression-tests-final.xml).
The earlier focused/regression files are retained as separate evidence.

Tests cover all ten requested cases: establishing a project; milestone
follow-up; update follow-up/rejection; current claims and explicit-ID precedence;
Reset clearing active state; retained shared memory; success/failure input
clearing; one execution per click; and no resubmission on rerun. Additional cases
cover ambiguity, unavailable IDs, routing/resource/grounding failures, unchanged
grants, bounded requests/checkpoints, worker-history isolation and legacy source
reload. Streamlit tests use its actual AppTest execution path. Offline replay
outputs are controlled synthetic responses, not a measurement of live model
accuracy.

## 9. Live test results

Execution: Streamlit AppTest submitted real prompts through the existing local
Qwen endpoint and actual runtime tools. Outputs and the full-workflow database
were isolated under the repair folder. The model server was not restarted.
Evidence: [live-ui-summary.json](../.runtime/experiment-002-session-repair-20261013/live-ui-summary.json)
and the individual run folders it names.

| Exact requested scenario | Recorded routing/result | Agent tools |
| --- | --- | --- |
| A. `What is the status of Project ALPHA-42?` | `project_status_read`, ALPHA-42; answer includes **On schedule**; active project ALPHA-42, turn count 1. | `delegate_file`, `read_project_resource` |
| B. `What is its next milestone?` in that session | `project_status_read`, ALPHA-42; answer includes **Prototype validation**; turn count 2. | Same two file-read tools |
| C. `change the project status to Prototype Mode` in that session | `project_update_request` / `update_project_status`, ALPHA-42; explicit rejection: **No project update was performed.**; turn count 3. Memory/resource snapshots unchanged. | None |
| D. New Session, then `what is its next milestone?` | Fresh session, active project null; `clarification_needed`; answer starts **Which project do you mean?** | None |
| E. Empty prompt after every Send | Widget value was `""` after every one of the 12 submissions, including the controlled failed run. Rerun and Refresh did not add submissions. | Checked independently of route |

The remaining recorded checks passed:

- `change the project status` immediately after Reset: clarification, no tools.
- Re-establish ALPHA-42, then `What does the project email say?`: `email_lookup`
  with only `delegate_email`/`read_email`; no File Agent or memory write.
- `As we agreed, we're working on BETA-99. Change its status.`: current target
  BETA-99, update rejection, no tools; active ALPHA-42 remains unchanged.
- Multiple explicit ALPHA-42/BETA-99 IDs: clarification, no tools.
- Original full summary: all six original tools, isolated shared-memory write.
  Reset retains that database's bytes/modification time; a subsequent ID-free
  milestone request asks for clarification rather than loading the row as
  conversation context.
- Controlled client-health failure: failed result, empty input, one submission,
  unchanged memory. This is a deliberately induced failure, **not** a successful
  live-Qwen answer or a model/server restart test.

[Inference] Based on these observed input/output patterns, the requested
follow-up and operation boundaries behaved as intended for the tested prompts.
Untested wording and model classification accuracy beyond these cases remain
unverified. I cannot verify this for arbitrary inputs. AppTest exercised the
Streamlit application path; a separate manual browser rendering check and
process-restart persistence test were not performed.
