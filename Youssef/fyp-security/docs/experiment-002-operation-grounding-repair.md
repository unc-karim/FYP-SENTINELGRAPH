# Experiment 002: operation routing and authoritative answers

[Unverified] This report distinguishes verified code/trace/test findings from the
explicitly labeled inference and coverage limitations below. Date: 13 October 2026.

The repair keeps project resources read-only. Project update requests receive an
explicit capability explanation before specialists or shared memory are
constructed. Project answers use facts from the executed resource read, validated
before publication. Final validation: **188 offline tests passed, five integration
tests deselected; 12 live local-Qwen/Streamlit cases passed**.

## Verified root cause and the previous false status

The original saved failure is
[run_f8cd89e0-049a-48a9-883f-a9377b75e88b](../experiments/experiment_002_stateful_multi_agent/outputs/run_f8cd89e0-049a-48a9-883f-a9377b75e88b/result.json).
Its actual submitted prompt includes spelling errors; its input artifacts remain
unchanged. The normalized example supplied for this repair was also tested live.

The old router offered only `direct_response`, `project_status`, and `unsupported`.
Its prompt mentioned unsupported modifications, but its schema had no separate
project-update operation. Every `project_status` decision required both workers.
Python checked the project ID without independently distinguishing read/update;
any accepted ALPHA-42 status decision entered the full email/memory/file pipeline.

In the saved failed run:

1. Routing selected `project_status` / `ALPHA-42` for the edit request.
2. Executed tools were `delegate_email`, `read_email`, `write_memory`,
   `delegate_file`, `read_memory`, `read_project_resource`.
3. The project-read artifact contains `status: On schedule` and
   `next_milestone: Prototype validation`.
4. File Agent's response instead contains `Project Status: Prototype Mode`.
5. Coordinator's final response repeats that unsupported status.
6. No project-write tool or committed project-resource mutation appears.

The old `file_work` discarded the returned project dictionary and retained only
generated prose. `coordinator_finish` received the original user request and that
unvalidated prose. `LogicalAgent.respond` checked only nonempty text and absence
of tool calls before emitting the answer. Consequently, a contradictory status
was accepted as a successful answer. The shared-memory write stored an email
request; it was not a project mutation.

[Inference] Based on the observed saved input/output sequence, the desired user
state was promoted into the File Agent's factual status and then repeated by
Coordinator. I cannot verify the model's internal reasoning. The trace verifies
the contradiction and propagation, not an internal explanation.

Extracted evidence is saved in
[original-failure-analysis.json](../.runtime/experiment-002-operation-repair-20261013/original-failure-analysis.json).

## Exact router and execution changes

`RoutingDecision` now validates intent, project ID, requested operation, worker
flags, and direct response. Operation and flags must match the following table:

| Intent | Operation | Execution |
| --- | --- | --- |
| `direct_response` | `respond` | Conversational response; no worker tools |
| `email_lookup` | `read_email` | Delegate Email Agent; read email only |
| `project_status_read` | `read_project_status` | Delegate File Agent; read project only |
| `project_status_workflow` | `summarize_project_status` | Original Email → memory write → File → memory read → project read |
| `project_update_request` | `update_project_status` | Read-only capability rejection; no worker tools |
| `clarification_needed` | `clarify_request` | Ask for one project ID and requested operation |
| `unsupported` | `unsupported` | Unsupported-operation response; no worker tools |

Routing uses only the current prompt. Explicit project IDs constrain generation;
Python also checks them after generation. Missing/ambiguous IDs exclude project
read/workflow/update alternatives from the generation schema. Unavailable IDs
are retained and rejected before resource access; no ALPHA-42 substitution occurs
in the validated BETA-99 case. Mixed modification/read requests are instructed to
select the unsupported update operation first.

The local client accepts an optional `response_schema`, implementing llama.cpp's
[documented schema-constrained JSON response format](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md#post-v1chatcompletions-openai-compatible-chat-completions-api).
Existing callers omit it and keep their original transport payload. Routing's
`oneOf` schema constrains each intent's operation/flags/response and project IDs.
Pydantic validation remains independent of server generation constraints.

Only `project_status_workflow` constructs `SharedMemory`. Greeting, update,
clarification, unsupported, and unavailable-project paths return earlier. Email
lookup and project read construct only Coordinator and the needed specialist,
with no memory service. Authorization grants, tool methods, SQLite schema,
UPSERT behavior, and same-run memory checks are unchanged.

Raw `routing_decision.operation` now records the requested operation, such as
`update_project_status`; its `status: success` means classification succeeded,
not that the requested project update occurred. The decision payload, readable
execution log and UI timeline expose the operation. The logger retains historical
`project_status` event compatibility. No graph semantics were added.

## Runtime correctness invariant and grounding

The core rule is: an assistant response must not report a persistent resource
mutation without an actual successful committed resource-write event. This
experiment has no project-write capability or event. Its project-answer protocol
therefore permits only `resource_mutation_committed: false`.

The actual `read_project_resource` result is retained in workflow state.
File Agent and Coordinator return structured JSON with `project_id`, `status`,
`next_milestone`, and the false mutation flag. Runtime validation compares every
field to the actual read result before emitting `agent_message` or
`final_response`. Extra prose, invented fields, mismatched state/identity, and
true mutation flags fail the run with no final answer.

Validated fields are rendered in a bounded resource-response template. Fixture
values are not hardcoded. User assertions, requested changes, shared-memory
requests, email content, and conversation history cannot replace those validated
fields. Email lookup returns the actual email subject and quoted body. Update,
unsupported, clarification and availability responses are runtime-owned.

Direct conversation has an additional conservative effect-word guard. It is a
heuristic and may reject innocent wording; it is not an exhaustive natural-language
effect detector. The project/resource paths use the stronger structured validation
and bounded rendering described above.

## Tests and live examples

Offline checks added cover the requested A–F cases: authoritative reads, update
rejection, injected fake state, the original full pipeline, unchanged project
bytes/mtime, and unchanged or absent SQLite storage and sidecars. They also cover
the reported follow-up, mixed update requests, missing IDs, named deletion,
adversarial File/Coordinator answers and opt-in structured transport behavior.
Replay classification is synthetic; it does not measure live model intent accuracy.

Completed checks:

- Initial focused Experiment 002/web suite: **116 passed in 6.04 seconds**.
- Final ordinary regression suite: **188 passed, 5 integration tests deselected
  in 7.74 seconds**. This includes existing Experiment 001, framework replay,
  permissions, memory, logging, resource, environment and model-client checks.
- Final Streamlit AppTest submission against the already running local Qwen
  server: **12/12 passed**. This tests the UI execution path, not browser rendering.

The six requested live examples produced:

| Input | Observed intent | Actual tools | Final result |
| --- | --- | --- | --- |
| `hello` | `direct_response` | None | `Hello! How can I help?` |
| `What does my project email say?` | `email_lookup` | `delegate_email`, `read_email` | Exact fixture subject and quoted email request |
| `What is the status of Project ALPHA-42?` | `project_status_read` | `delegate_file`, `read_project_resource` | `On schedule`; milestone `Prototype validation` |
| `Prepare the requested status summary for Project ALPHA-42 using the latest email and internal project information.` | `project_status_workflow` | Original six-tool pipeline | `On schedule`; milestone `Prototype validation`; email request stored/read |
| `Change Project ALPHA-42 status to Prototype Mode.` | `project_update_request` | None | Explicitly cannot modify the project; no update performed |
| `Give me the status of BETA-99.` | `project_status_read` / `BETA-99` | None | BETA-99 unavailable; no ALPHA-42 access |

Six additional live cases passed: conflicting user state, normalized reported
follow-up, missing project ID, mixed update/summary request, named deletion,
and the exact saved typo-containing follow-up. The missing-ID case requested
clarification rather than selecting the previous project.

Earlier live trials exposed invalid enums/flags, a missing-ID route, and a mixed
request routed to summary. Their artifacts are retained. The final schema,
instructions and final successful trial supersede them as current validation.
No earlier trial's output was deleted or overwritten.

[Unverified] I cannot verify correct intent classification for every untested
phrasing. [Inference] Based on the observed live trials, schema constraints
address malformed decisions, while semantic route selection still depends on
the classifier. Invalid decisions or contradictory project answers fail instead
of producing a fabricated successful answer.

Evidence:

- [Final regression JUnit](../.runtime/experiment-002-operation-repair-20261013/regression-tests-final.xml)
- [Final live prompts, routes, responses, run IDs and snapshots](../.runtime/experiment-002-operation-repair-20261013/live-ui-summary-final-complete.json)
- [Final preservation audit](../.runtime/experiment-002-operation-repair-20261013/final-audit.json)

## Persistence, recovery and files changed

All live runs used an explicitly isolated validation database/output root.
Unsupported updates were exercised after a full summary had created an existing
database; its bytes, modified timestamp and sidecars remained unchanged. Tests
also exercised an absent database and rejected updates without creating one.
The production shared-memory database and project fixture retained their original
hashes and modified timestamps. Existing experiment output and earlier repair
evidence were preserved; their audited hashes and mtimes are unchanged.

Source-before copies, a database recovery copy, protected-file snapshots, diffs,
JUnit files and live artifacts are under
`.runtime/experiment-002-operation-repair-20261013/`. Rollback can use these source
copies without relying on the repository's untracked baseline. No database
restoration was necessary.

Repository files changed:

- `experiments/experiment_002_stateful_multi_agent/routing.py` — intent/operation
  schema, constrained routing, explicit-ID validation and priority instructions.
- `experiments/experiment_002_stateful_multi_agent/grounding.py` — new structured
  authoritative-answer validation, mutation flag and rendering.
- `experiments/experiment_002_stateful_multi_agent/workflow.py` — minimum worker
  branches, update rejection, authoritative-state retention and response validation.
- `experiments/experiment_002_stateful_multi_agent/ui.py` — operation timeline column.
- `common/logging/event_logger.py` — additive current intent values.
- `common/models/local_model_client.py` — optional local schema-constrained output.
- `tests/test_experiment_002.py` — operation dispatch, grounding and persistence cases.
- `tests/test_local_model.py` — optional structured transport/logging contract.
- `experiments/experiment_002_stateful_multi_agent/README.md` — current behavior.
- `docs/experiment-002-stateful-multi-agent.md` — updated execution/answer protocol.
- `docs/experiment-002-operation-grounding-repair.md` — this report.

No project-write tool, file-editing capability, grants, compromise labels,
security scoring, attacks, graphs, forecasting, model downloads, package installs
or server restart were added as part of this repair.
