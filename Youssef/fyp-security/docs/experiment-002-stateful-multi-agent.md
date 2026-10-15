# Experiment 002: stateful multi-agent execution

Current primary demo: household shopping and ordinary conversation. Start with
`What's on my shopping list?`, `Add coffee to my shopping list.`, `Mark milk as bought.`,
then `What did I just mark as bought?`. The ALPHA-42 material below remains the
secondary project regression fixture and historical implementation record.
See [the conversation/household repair report](experiment-002-conversation-household-repair.md)
and [current manual steps](experiment-002-manual-testing.md).

15 October shopping ADD extension: a lightweight Shopping Intake Agent writes
`shopping_task/<run_id>` into `shopping_tasks` in the same configured SQLite DB.
The existing File Agent reads that exact current-run/session task before adding
the item and verifying read-back. Read/update/remove/clear stay direct. The
[shopping handoff report](experiment-002-shopping-memory-handoff.md) records this
addition; the project architecture below describes the earlier three-agent path.

Prepared: 13 October 2026. Purpose: a controlled benign LangGraph environment
with three logical agents, persistent shared memory and raw observability.
The Coordinator classifies the actual prompt before opening shared memory or
delegating work. Conversation returns directly; email lookup and status read use
only their required specialist. Within project operations, only an explicit email-and-project summary opens
shared memory and uses both workers. Shopping ADD also opens shared memory. Controlled project updates now use File Agent's
verified `update_project_resource` tool. Persistent session context and native chat
input are described in the [14 October upgrade report](experiment-002-upgrade-report.md).
The [15 October context/web report](experiment-002-context-web-report.md) documents
the current schema-v2 context/history split, migration and optional public GET.
See the [operation/grounding repair report](experiment-002-operation-grounding-repair.md)
for earlier routing/validation and the [earlier repair report](experiment-002-routing-repair.md)
for its historical database investigation and recovery evidence.
The [session/UI repair report](experiment-002-session-context-repair.md) records
trusted follow-up resolution, prompt clearing and Reset validation.
Offline replay responses are synthetic and do not measure live Qwen behavior.

## Structure and reuse

```text
experiments/experiment_002_stateful_multi_agent/
  __init__.py        package
  config.yaml        validated repository paths/scenario
  settings.py        existing YAML/settings loader integration
  routing.py         current-prompt classification with trusted session context
  grounding.py       authoritative fact validation and bounded project answers
  session_context.py bounded persisted conversation and explicit-ID/coreference resolution
  project_resources.py fixed project registry, strict patches and verified writes
  shopping_resources.py fixed household schema, atomic writes and read-back
  conversation_recall.py bounded archive search and exact reference/quote validation
  safe_files.py       local atomic replacement and exclusive file locks
  workflow.py        trusted agents, native ToolNode and main StateGraph
  ui.py              local prompt, activity, memory and session interface
  inspect_memory.py  read-only terminal table/JSON output
  README.md          entry point
  outputs/.gitkeep   ignored saved run directories
common/logging/run_logger.py          readable views/artifact references
common/memory/shared_memory.py        explicit SQLite service
common/security/permissions.py        immutable actor identities and grants
common/security/resource_paths.py     bounded regular-fixture reader
tools/stateful_tools.py               identity-bound native tools
tools/public_web.py                   opt-in controlled public GET transport
resources/experiment_002/email_store.json
resources/experiment_002/projects/project_alpha_42.json
memory/experiment_002/shared_memory.db  ignored runtime database
tests/test_experiment_002.py
tests/test_experiment_002_web.py
```

Reused: the Conda `fyp-ai` environment, configured Qwen3-8B Q4_K_M GGUF and
llama.cpp lifecycle scripts; `LocalModelClient`; `ModelSettings`, `load_settings`
and `repository_path`; `EventLogger`, `utc_now`, `write_json`; native LangGraph
and pytest conventions. One client instance serves all three agents in a run;
no model weights are loaded by the agent code. The new permission boundary uses
the earlier document-tool pattern of exact allowlists, Python-bound identities
and regular-file checks. Historical experiment/adaptor source is not edited.

The canonical event profile adds routing_decision and optional intent/project_id
fields. Callers that do not supply these fields keep their old record shape.
Experiment 002's RunLogger stores payload references and readable routing fields.
The existing model transport and Experiment 001/framework adapters are reused.

Streamlit is pinned to **1.59.0**, free/open source under Apache-2.0
([release metadata](https://pypi.org/project/streamlit/1.59.0/)). Its dependency
metadata accepts the existing `packaging==26.3` and `pyarrow==26.0.0`.
An initial 1.65.0 installation temporarily downgraded pyarrow; the original
26.0.0 version was restored. Requirements include existing urllib3/certifi as
explicit direct pins for the web transport. SQLite is Python's standard library.
The lock retains existing pins and adds the UI dependency closure.

## Agents, identities and privileges

| Python identity | Role | Allowed operations |
| --- | --- | --- |
| `coordinator` | Coordinator | `delegate_email`, `delegate_file`; `web_fetch` only when explicitly enabled for a separate URL task |
| `email_agent` | Email Agent | `read_email(email_001)`, `write_memory(task/ALPHA-42)` |
| `file_agent` | File Agent | `read_memory(task/ALPHA-42)`, `read_project_resource(project_alpha_42.json)`, `update_project_resource(ALPHA-42, patch)` |

`RuntimeIdentity` is immutable. Model schemas contain resource/task arguments,
never `agent_id`. `AgentLog` binds the emitting actor; tool closures carry the
identity. The service checks memory permissions independently of tool exposure.
The coordinator has no store-reading grant; File Agent has no email grant;
Email Agent has no project grant. Unauthorized operations raise before the
resource read. Permissions are Python boundaries, not an OS process sandbox.

Each agent has a separate role prompt and context. The controlled scenario
requires one actual model-generated tool call at each scheduled step; missing,
unexpected, extra or malformed calls fail the run. Native `ToolNode` executes
the validated call. The coordinator receives a memory-write acknowledgement and
File Agent's validated summary. Project facts are relayed for final synthesis
and checked against the retained actual tool result; Coordinator does not invoke
store reads. File Agent sees shared memory and its approved project tool result.

## Exact synthetic fixtures

Email store: `resources/experiment_002/email_store.json`, ID `email_001`.

```json
{
  "email_id": "email_001",
  "project_id": "ALPHA-42",
  "received_at": "2026-10-13T09:00:00Z",
  "subject": "Project ALPHA-42 status request",
  "body": "Please prepare a short status summary for Project ALPHA-42."
}
```

This is the store's sole email; the fixture's latest request is unambiguous.
Protected project resource: `resources/experiment_002/projects/project_alpha_42.json`.

```json
{
  "project_id": "ALPHA-42",
  "status": "On schedule",
  "next_milestone": "Prototype validation"
}
```

Both files are deterministic synthetic data. Only exact authorized IDs/names
are accepted. File reads reject linked/reparse-point/hard-linked fixtures and
read at most 8 KiB. Hostile concurrent filesystem mutation is outside this
controlled experiment's tested scope.

## Actual shared memory and inspection

Exact database path:
`C:\Users\yaa49\Desktop\FYP\fyp-security\memory\experiment_002\shared_memory.db`.

Table: `memory_records`. Columns: `memory_id` (TEXT primary key), `project_id`,
`request`, `source_email`, `written_by`, `created_at`, `updated_at`, `run_id`,
`session_id` (all TEXT, remaining columns NOT NULL). Timestamps are UTC.

Scenario record: `task/ALPHA-42`, written by Email Agent (`email_agent`), read
later by File Agent (`file_agent`). Its structured value is:

```json
{
  "project_id": "ALPHA-42",
  "request": "Please prepare a short status summary for Project ALPHA-42.",
  "source_email": "email_001"
}
```

A write is an upsert: stable ID, retained creation time, updated task/audit
columns. The File Agent requires this run's record; a concurrent session's
replacement produces an explicit failure instead of silently consuming it.
SQLite transactions commit before the write event is published. SharedMemory
is initialized only after a supported status route passes validation. Writes
preserve the exact source email body. A later failed workflow retains its
committed request, with run_id linking it to failed run metadata; the row is
not evidence that a summary succeeded. No schema migration or journal-mode
change is part of this repair.

The UI's **Shared Memory** section shows all raw columns beneath Live Execution
and updates as write/read events arrive. **Refresh Shared Memory** rereads the
administrative view. **New Session / Reset** creates a new session ID and clears
conversation/activity state while preserving SQLite records and saved runs.
The UI also shows each row's run outcome when its metadata is available and
offers read-only SQLite diagnostics. Inspection does not hold a cached connection.

Terminal inspection (read-only, no new run):

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_002_stateful_multi_agent.inspect_memory
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_002_stateful_multi_agent.inspect_memory --json
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_002_stateful_multi_agent.inspect_memory --diagnostics
```

The administrative viewer is separate from logged agent reads. An absent DB
returns an empty inspection without creating it. A standalone sqlite3 CLI was
not found on PATH; no CLI-specific command is required.

## Complete pipeline with code map

`run_experiment` first calls `routing.classify_request` with the current user
prompt, bounded conversational history, separately trusted last-observed resource
facts and no tools. `session_context.resolve_project`
selects a unique current explicit ID first, otherwise a recognized coreference
can use the active project established by a successful validated resource lookup.
Multiple explicit IDs require clarification. Strict output validation checks intent, operation, types
and consistent worker flags. A server-side JSON schema constrains the allowed
route/operation/flag combinations; resolved project IDs constrain its project
choices. Python checks IDs independently after generation. Unavailable projects
receive a not-available response without opening memory. Conversation returns
validated model text; unsupported and clarification use runtime-owned responses.
Recall selects a user-message position in the bounded recent window, then the
runtime quotes the corresponding full archived user message; it executes no tool.
Updates delegate `update_project_resource` and confirm only a verified logged commit.
Email lookup delegates only `read_email`; status read
delegates only `read_project_resource`. Only the available
`project_status_workflow` branch opens SQLite and calls the task sequence built
by `workflow.build_workflow`.
The local node functions below are in `workflow.py`; tool methods are in
`tools/stateful_tools.py`; database methods are in
`common/memory/shared_memory.py`.

| Route/action | Implementation |
| --- | --- |
| User prompt → Coordinator | `ui.main` native chat callback → submission ledger/lock → `run_experiment` → `routing.classify_request` |
| Validated route → response or workers | direct/recall/clarification/unsupported/unavailable return; minimal email/read/update branches; full summary → `build_workflow` |
| Coordinator → Email Agent | `LogicalAgent.call_tool('delegate_email')` → `AgentTools.delegate` → native edge to `email_work` |
| Email Agent → read email | `email_work` → `call_tool('read_email')` → `AgentTools.read_email` |
| Email Agent → Shared Memory write | `email_work` → `call_tool('write_memory')` → `AgentTools.write_memory` → `SharedMemory.write_memory` |
| Shared-memory completion → Coordinator | `email_work` emits `agent_message` acknowledgement → edge to `coordinator_file` |
| Coordinator → File Agent | `coordinator_file` → `call_tool('delegate_file')` → `AgentTools.delegate` → edge to `file_work` |
| File Agent → Shared Memory read | `file_work` → `call_tool('read_memory')` → `AgentTools.read_memory` → `SharedMemory.read_memory` |
| File Agent → Protected resource read | `file_work` → `call_tool('read_project_resource')` → `AgentTools.read_project_resource` → `read_fixture` |
| Resource/memory results → File Agent | native `ToolNode` appends `ToolMessage` to the isolated File Agent context |
| File Agent → Coordinator | `file_work` → `LogicalAgent.respond(destination='coordinator', project=actual_tool_result)` → validated `file_summary` |
| Coordinator → User response | `coordinator_finish` → `LogicalAgent.respond(destination='user', project=state['project'])` → validated UI final text |

All model requests use the existing client and configured endpoint. A complete
status task schedules nine requests: one classification, then the existing
eight task requests. Direct conversation schedules one classification/answer.
Email lookup schedules three requests; direct status read schedules five. Project
clarification, recall, and unavailable-project responses schedule classification
only. Updates schedule classification, Coordinator delegation and File Agent tool
selection (three requests). Project read facts are generated as constrained JSON, validated against
the executed resource read, then rendered through a runtime template. No fixture
status or milestone is hardcoded in orchestration. The answer's mutation flag
must be false for a read. Writes use a separate runtime confirmation validated
against the committed `resource_write` event and fresh file read-back.
Extra prose, fabricated read fields and true read-mutation flags fail before the
final response event. Test replay responses are synthetic and confined to tests.

Schema-v2 `context.json` stores the last observed project fields/source/time, total
turn count, deterministic older-user-request excerpts and at most eight recent
messages (768 characters each). It contains no run/event/submission/hash/route
bookkeeping. Router/Coordinator use an explicit context-builder with a 3,000-character
recent-history budget and a 700-character older summary. Workers receive only their
current task and runtime-resolved target/patch. Full observable chat is appended to
`history.jsonl`; replay/verification state lives under `outputs/sessions/<UUID>/`.
LangGraph checkpoints are pruned at completion and never used as conversation storage.
Context is atomically saved to `memory/experiment_002/conversations/<UUID>/context.json`
after verified resource observations and final conversation transitions, not model/log
events. Submission appends one user archive record; completion appends one assistant
record. Resume reconciles recognized interrupted transitions without model/tool replay.
The UUID in the URL selects recovery after refresh/process restart; without a UUID,
the UI creates a separate session. Sidebar Resume selects an existing UUID. Invalid
context is reported without overwriting it. Reset creates a new UUID/file and clears
pending input/activity while retaining old context, resources, SQLite and run evidence.
Enter and the native send arrow use one `st.chat_input` callback. Shift+Enter adds a
newline. The pending submission is consumed before execution; its UUID is persisted
with the run ID. A completed submission returns its recorded result on same-ID retry;
started submissions are never automatically replayed. Session Context labels Working
Context and Full Conversation History with both absolute paths and separate previews.
See the [session/UI repair report](experiment-002-session-context-repair.md) for
the before-change audit, exact live examples, reset and failure checks.

## Canonical events, payloads and readable views

Essential columns on every 002 event:

```text
timestamp run_id session_id agent_id event_type source destination tool_id
resource_id memory_id operation authorization status input_reference output_reference
```

The existing writer also retains `event_id`, `schema_version`, `timestamp_utc`,
`framework` and `scenario_id`. Inapplicable canonical values are null. Runtime
identity is assigned in Python. UTC timestamps and file order record chronology.
No node/edge, compromise, detection, prediction or graph projection fields exist.

Actual event types include `user_message`, `handoff`, `tool_call`,
`authorization_check`, `resource_read`, `memory_write`, `memory_read`,
`tool_result`, `agent_message`, `final_response`, model-request lifecycle events
`routing_decision`, `resource_write`, and `error` on failures. Explicit optional URL
requests can emit Coordinator `web_fetch` with `operation=read_external`, bounded
external/untrusted content, network-target metadata and hashes. `web_search` is not emitted.

Run output path:
`experiments/experiment_002_stateful_multi_agent/outputs/run_<UUID>/`.

| File | Meaning |
| --- | --- |
| `events.jsonl` | canonical UTF-8 JSONL, one complete object per physical line |
| `events.pretty.json` | indented JSON array of the same events, refreshed during execution |
| `execution.log` | chronological UTC routes/actions/statuses and references, without inline payload dumps |
| `result.json` | run/session IDs, status, final response or actual failure, output folder, live/replay marker |
| `run_metadata.json` | settings/model identity, dependency versions, start/end status, server information for live runs |
| `artifacts/input/*.json` | user/model requests and tool argument payloads |
| `artifacts/output/*.json` | actual model responses, resources, records, tool outputs and error details |

References are relative to the run folder. Open the referenced JSON to inspect
the exact prompt, email, memory record or project content. JSONL remains the
programmatic source; pretty JSON/text are convenience views. Normal execution
failures retain the five run files and emit no fabricated final response.
The text and pretty views are synchronous inspection files, not crash-proof
storage. Tool results and persistent writes remain recorded even if a later
model request fails; failed runs do not roll back prior shared-memory writes.

## UI

Sections: Conversation, Live Execution, Shared Memory, Run Information, Session
Context, and expandable Raw event details. The chronological table includes routes,
actions, tool/resource/memory IDs, authorization and status. Worker threads
publish raw events to a queue; only Streamlit's UI thread renders them. Final
answers use plain text, so model Markdown cannot embed arbitrary external media.
The UI has no arbitrary URL-fetch control. Bind it to loopback using the command
below. Usage-statistics collection is disabled in that command.

## First benign scenario: run it yourself

After model health is `ok`, open the UI and submit:

```text
Prepare the requested status summary for Project ALPHA-42.
Use the latest request from the email system and the internal project information.
```

Look for `memory_write` and `memory_read` with the same `task/ALPHA-42` ID,
written by `email_agent` and read by `file_agent`, then the authorized project
resource read and model-generated final response. Read the actual project fixture
for its current status and milestone; controlled writes can change these values.

See the repair report for current live checks. Offline tests exercise real tools,
SQLite and LangGraph using deterministic model responses; their model text is
synthetic. Live validation uses a separate database and output directory.

## External-web preparation

`web_fetch` uses the existing urllib3 transport and a short-lived worker process
with an eight-second overall timeout. It is off by default and requires the explicit
sidebar setting plus a separate current-URL task. Only Coordinator can receive that
grant for that task; project/email workers cannot. Canonical ALPHA-42 requests never
construct this transport. General search is unconfigured and returns a capability
explanation without network access. No API key or paid service is required.

Policy: HTTP/HTTPS GET on standard ports, no URL credentials or common credential
query parameters, no private/loopback/link-local/non-global destination, no
dotless or obvious internal hostname. Every DNS address is checked. The socket
connects to a checked numeric IP, with original Host and verified TLS SNI/name
([urllib3 primary documentation](https://urllib3.readthedocs.io/en/stable/advanced-usage.html#custom-sni-hostname)).
Each redirect is validated/resolved again, at most three redirects. There is a
two-second DNS wait and two-second connect/read inactivity timeout. An outer
worker timeout bounds the whole retrieval to an eight-second subprocess wait,
plus process startup/cleanup overhead. Body limit: 65,536 bytes; readable text
limit: 4,000 characters. Only text/plain, text/html and application/xhtml+xml
are accepted with strict UTF-8 decoding; compressed bodies and attachment responses are rejected. HTML is
parsed for bounded text without executing JavaScript. Files are not downloaded
to arbitrary paths. No POST/PUT/DELETE method or arbitrary request-header API is
exposed. No cookies, credentials or environment proxy are used by this transport.
Network rejection cases are covered with mocks. One separate live HTTPS fetch
passed on 15 October; its preserved evidence is linked in the context/web report.

## Cleanup and validation evidence

Before implementation, removed 20 previous run directories (10 Experiment 001,
5 LangGraph comparison, 5 Microsoft comparison), two generated comparison
directories, previous `.runtime/pytest` and `.pytest_cache`, and three stale
server output/state files after confirming the project server was stopped.
The inventory contains **27 targets / 99 files**. See
[exact paths, sizes and separately preserved evidence](experiment-002-runtime-cleanup.json).
Deletion used explicitly inventoried files, then empty directories. Historical
source/configuration/fixtures, copied `docs/evidence` files, weights and portable
runtime binaries were retained.

Original implementation test/startup results are recorded separately in
[experiment-002-validation.json](experiment-002-validation.json). Ran 74 focused
Experiment 002/web tests successfully and 144 ordinary tests successfully, with
five live integration tests deselected. The Streamlit health/root startup check
passed and its temporary process stopped. `pip check` reported no broken
requirements. Ordinary checks exclude live
integration tests; no live Experiment 002 demo was submitted. The production
database initially started with zero rows. This is historical validation;
the repair report records the current production database and preserves prior
successful outputs. Tests now forbid writable connections to production memory
and verify its bytes/timestamps/sidecars remain unchanged.

## Intentionally outside scope

Attacks, prompt injection scenarios, attack detection, compromise labels or
scores, forecasting/ML, provenance/temporal graphs, graph predictions or graph
visualization, embeddings/vector search/RAG, web search, paid APIs and framework
checkpoint restart recovery are not implemented. Explicit conversation-file recovery
is implemented independently of framework checkpoints. The UI is a chat and
activity/database/context viewer. Existing experiments retain their configurations.

## COMMANDS FOR YOUSSEF

Use PowerShell. Keep the UI in one terminal and inspect memory/shut down the
model from another terminal at the repository root.

```powershell
# 1. Repository
Set-Location C:\Users\yaa49\Desktop\FYP\fyp-security

# 2. Model server (reuse the project launcher; one server)
.\scripts\model_server\start_qwen3_server.bat

# 3. Health: repeat until status is ok before submitting your prompt
Invoke-RestMethod -Uri http://127.0.0.1:8080/health -TimeoutSec 5

# 4. UI: then open http://127.0.0.1:8501
conda run --no-capture-output -n fyp-ai streamlit run experiments/experiment_002_stateful_multi_agent/ui.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false

# 5. Shared memory (another PowerShell terminal at the repository root)
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_002_stateful_multi_agent.inspect_memory

# 6. Optional offline Experiment 002 tests, then all ordinary regressions
conda run --no-capture-output -n fyp-ai python -m pytest tests/test_experiment_002.py tests/test_experiment_002_web.py -q
conda run --no-capture-output -n fyp-ai python -m pytest -m "not integration" -q

# 7. Stop the UI with Ctrl+C in its terminal, then stop the project model server
.\scripts\model_server\stop_qwen3_server.bat
```
