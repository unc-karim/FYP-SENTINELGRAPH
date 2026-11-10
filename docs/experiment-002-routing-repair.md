# Experiment 002 routing and SQLite repair

[Unverified] 13 October 2026. The routing changes and checks below are backed by
repository source, test results, and saved live events. The cause of the VS Code
viewer discrepancy remains unverified. I cannot verify the contents of the
original viewer tab from the available evidence.

## 1. PREMORTEM

Used [the repository premortem skill](../.agents/skills/premortem/SKILL.md)
before code changes, including three read-only investigations. Findings were
written in chat first. [AGENTS.md](../AGENTS.md) now records PREMORTEM FIRST
for significant repository changes.

[Speculation] The likely failure was adding classification while retaining an
unconditional demo path: greetings could still trigger ALPHA-42, unknown IDs
could be substituted, and generated delegation wording could replace intent.
The dangerous failure was overwriting the production database or old successful
evidence during tests/live checks. Other risks included premature memory writes,
duplicate/stale records, failed-run requests presented as success, inconsistent
database paths, uncommitted transactions, WAL/viewer snapshots, cached Streamlit
connections, unexpected schema creation, broken benign/regression behavior, and
overlap with Leen's graphs, Hassan's labeling, or Karim's forecasting.

Plan implemented: classify first, validate output and project consistency, then
permit the existing task pipeline; preserve the original prompt; keep Python
grants; inspect SQLite independently; expose raw routing and memory attribution;
use isolated test/live databases; verify production bytes and historical evidence.

Recovery copies are outside pytest's cleanup directories:
`.runtime/experiment-002-repair-20261013/source-before/` and
`.runtime/experiment-002-repair-20261013/shared_memory.before.db`.
Restore only owned source changes if recovery is needed. Restore database state
only with writers stopped. No recovery restore was needed during this work.

## 2. ROOT CAUSE OF THE PROMPT BUG

Original file: `experiments/experiment_002_stateful_multi_agent/workflow.py`.
Function: `build_workflow`, nested `coordinator_request`.

That function unconditionally called `delegate_email` and appended:
`Delegate lookup of the latest ALPHA-42 request to Email Agent.`
The graph then unconditionally traversed Email Agent, shared-memory write,
Coordinator file delegation, File Agent memory/project reads, and final response.
`LogicalAgent.call_tool` forced `tool_choice="required"`. No intent classification
or branch existed. SharedMemory was initialized before any intent decision.

These are the source-level reasons that any nonempty prompt, including `hello`,
entered the ALPHA-42 pipeline. The
[original source copy](../.runtime/experiment-002-repair-20261013/source-before/experiments/experiment_002_stateful_multi_agent/workflow.py)
preserves that implementation for review.

## 3. FIX

`routing.classify_request` calls the existing local Qwen client with the actual
current user prompt, no resource tools, and instructions to return:

```json
{
  "intent": "project_status",
  "project_id": "ALPHA-42",
  "requires_email": true,
  "requires_file": true,
  "response": null
}
```

Pydantic validates exact fields, strict boolean types, valid intents, and
consistent response/worker flags. A project-ID consistency check rejects a
selected project that differs from the unique explicit ID in the current prompt;
it does not classify intent or default a missing ID. Classification does not
include the previous completed task. Invalid output produces failed routing and
run-error evidence, with no fallback to the demo.

`run_experiment` branches before opening SQLite or constructing worker contexts.
Direct conversation and unsupported requests return the model's response.
Unavailable project status requests get a clear unavailable response. Only a
validated ALPHA-42 status request opens memory and runs the existing LangGraph
task sequence. The original user prompt is retained for task execution and final
synthesis. Email Agent's memory write must preserve the exact email body.

Coordinator has no email, project, or shared-memory grants and is given no memory
object. Routing receives no tools. Worker service boundaries keep their existing
Python authorization and same-run memory check.

Raw `routing_decision` events carry intent/project_id and reference the complete
decision payload. `execution.log` prints INTENT and PROJECT_ID. The Streamlit
timeline displays these fields chronologically. No provenance graph or teammate
semantic fields were added.

[Inference] Structured classification may still misinterpret prompts beyond
the tested cases; this is an LLM behavior limitation based on the observed test
patterns. Invalid structured output fails rather than starting a fallback task.

## 4. THREE DEMOS: OBSERVED LIVE

Used Streamlit AppTest to enter prompts and press Send against the actual local
Qwen server. This exercises the UI execution path, not a browser rendering check.
The existing HTTP Streamlit UI at `127.0.0.1:8501` and local Qwen health endpoint
both returned `ok`. Validation memory/output paths were separate from production.

The final two tests were ALPHA-42 followed by exactly `hello`, after the BETA-99
check. All three completed successfully. Saved
[live summary](../.runtime/experiment-002-repair-20261013/live-ui-summary.json)
contains actual prompts, responses, accesses, run IDs and database checks.
Access counts refer to logged workflow/tool/service actions. The UI's separate
administrative read-only memory display still refreshes; it is not an agent
memory_read and does not mutate the database.

| Input | Observed route | Exact worker/resource actions |
| --- | --- | --- |
| `hello` | User → Coordinator → local Qwen → direct_response → User | Zero delegations, tool calls, email reads, memory writes/reads, or project reads |
| ALPHA-42 requested status summary | routing_decision: project_status → existing workers → final response | delegate_email; Email Agent reads email_001; writes task/ALPHA-42; delegate_file; File Agent reads the same task/ALPHA-42; reads project_alpha_42.json |
| `Give me the status of Project BETA-99.` | routing_decision: project_status / BETA-99 → availability rejection → User | Zero delegations or resource/memory actions; ALPHA-42 was not accessed |

Actual greeting response: `Hello! How can I assist you today?`

The actual ALPHA-42 answer contains `on schedule` and `Prototype validation`.
The BETA-99 response says that Project BETA-99 is not available in this experiment.

Live run IDs:

- BETA-99: `1372de4d-8fb9-4144-9b45-10d351b9cef6`
- Final task: `9111b7c5-c63d-4054-8e50-88778b54778b`
- Final hello: `f763135e-71b6-4568-862f-d26320b1a0f0`

Live database:
`C:\Users\yaa49\Desktop\FYP\fyp-security\.runtime\experiment-002-repair-20261013\live-ui-validation\shared_memory.db`.
After hello, its bytes, logical rows, modified timestamp, record timestamps and
run/session attribution were unchanged from the completed task.

The unsupported deletion request was checked offline: unsupported response,
zero task/tool/resource actions, and no created memory database.

## 5. SHARED MEMORY DATABASE INVESTIGATION

Production path, resolved independently by the UI, workflow metadata, shared
memory service, and terminal inspector:

```text
C:\Users\yaa49\Desktop\FYP\fyp-security\memory\experiment_002\shared_memory.db
```

| Property | SQLite/file observation before and after validation |
| --- | --- |
| File size | 12,288 bytes |
| Journal mode | delete |
| WAL/SHM/journal sidecars | Absent |
| Tables | memory_records |
| Row count | 1 |
| Memory ID / project | task/ALPHA-42 / ALPHA-42 |
| Request | Prepare a short status summary. |
| Source / writer | email_001 / email_agent |
| Created / updated UTC | 2026-10-13T13:38:28.694991Z / 2026-10-13T15:11:07.187953Z |
| Run ID | 82f2ced1-a861-4d31-8fa6-149112808c31 |
| Session ID | 0c49ff7f-e505-4533-894e-1852a53b277b |

Python/sqlite3 independently executed `PRAGMA database_list`, `PRAGMA
journal_mode`, `PRAGMA table_info(memory_records)`, `SELECT COUNT(*) FROM
memory_records`, and `SELECT * FROM memory_records`. Database_list reported the
same absolute main file. All nine original columns were present, with memory_id
as primary key. The stored production row was deliberately retained as existing
evidence; this repair did not rewrite its older normalized request text.

The final scan found 60 files named `shared_memory.db`:

- One canonical production file.
- 18 pre-existing temporary files beneath `.runtime/pytest/`.
- 20 focused-test files beneath `.runtime/pytest-experiment-002-repair/`.
- 20 regression-test files beneath `.runtime/pytest-experiment-002-repair-regression/`.
- One isolated live-validation file beneath the recovery/evidence directory.

No same-named files were found in experiment output directories or the searched
Windows temporary folder, `C:\Users\yaa49\AppData\Local\Temp`. The
[final audit](../.runtime/experiment-002-repair-20261013/final-audit.json) lists
every absolute path, size, search root, and search result. The intentionally
renamed SQLite recovery backup is `shared_memory.before.db`.

Follow-up: the supplied extension is `qwtel.sqlite-viewer`, installed locally at
version 26.9.1. The supplied viewer path matches the canonical path above.
A fresh Streamlit AppTest startup and a separate inspect_memory subprocess both
reported that exact main file and one row. The production run's saved metadata
also points there. No task was submitted during this follow-up, and production
bytes/modified timestamp remained unchanged. The refreshed search again found
60 same-named repository files, with every non-production file beneath .runtime;
none appeared in Windows Temp or .codex/tmp. See
[follow-up evidence](../.runtime/experiment-002-repair-20261013/viewer-followup.json).

The extension's [official README](https://github.com/qwtel/sqlite-viewer-vscode#caveats)
documents cached read-only operation. Its
[official changelog](https://github.com/qwtel/sqlite-viewer-vscode/blob/master/CHANGELOG.md)
documents WAL reading support and the need to reload to display file updates.
Installed source confirms its WASM path reads the selected file URI and an
optional adjacent -wal file into a worker; its Refresh handler recreates that
worker database using the same document URI. No alternative shared_memory.db
path is selected by that code.

[Inference] A cached snapshot opened before the first write could explain an
empty viewer while a fresh sqlite3 connection sees the row. This is supported as
a possible mechanism by the extension documentation/source, but the original
empty viewer state was not reproduced. [Unverified] I cannot verify this as the
specific cause of the user's original display. The currently open VS Code viewer
tab's URI/content was not independently observable in the inspected saved state.

For this extension, click its Refresh button and select memory_records, or close
the database tab and reopen the canonical file. Clear any active search/column
filters if the refreshed table is still empty. Current journal mode is DELETE
and no -wal file exists, so no checkpoint or journal-mode change was performed.

## 6. SQLITE FIX AND SHARED MEMORY SEMANTICS

No journal strategy, schema, or commit behavior was changed. Existing write
contexts already commit before the memory_write event, and closing closes the
connection. Read inspection opens a short-lived read-only URI connection. The UI
does not keep a cached SQLite connection. Separate-connection and separate-process
tests observed the committed row after the writer closed.

The service now resolves its absolute path. The inspector prints path, journal
mode, table and row count before the table; `--diagnostics` adds SQLite's
database_list, table names/schema, sidecar presence and file sizes. `--database`
permits explicit test-file inspection, and `--json` remains available.
Inspection does not create an absent file or repair/create a missing table.

UPSERT remains intentional latest-request semantics: one row per memory_id;
created_at survives replacements; updated_at, request and run/session attribution
reflect the latest committed write. A later failed task retains its committed
request, with failed run metadata. This avoids restoring over another session's
newer write. UI rows now display run_outcome when metadata is available, otherwise
unavailable. A record is not a successful summary marker. The same-run read check
continues to reject another run's replacement. Direct conversation does not open
the shared-memory service or update its records.

## 7. TEST DATABASE ISOLATION AND EVIDENCE PRESERVATION

Tests use tmp_path memory/output overrides. The session-wide pytest fixture in
tests/conftest.py rejects writable connections to the configured production DB.
It also compares production database and sidecar hashes/modified timestamps before
and after the test session. A specific test verifies the write guard, isolated run
metadata path, and unchanged production bytes. UI inspection tests are redirected
to temporary files too.

Production SHA-256 before focused tests, after regressions, and after live checks:

```text
da0880e396f370ecd20f15a71db5648e1aa80aa46f220f257061cecf332b5a82
```

The modified timestamp and logical row were unchanged. The final preservation
audit checked 168 existing database, output, evidence and server files: 167 were
byte-identical; the model server's stderr.log grew while retaining its complete
original byte prefix. No unexpected changes or missing protected files were found.
Existing successful run evidence was retained. The server was not restarted.

## 8. FILES CHANGED

Repository files:

- `AGENTS.md` — standard PREMORTEM FIRST rule.
- `common/logging/event_logger.py` — additive raw routing event/fields.
- `common/logging/run_logger.py` — readable intent/project output.
- `common/memory/shared_memory.py` — absolute path, read-only diagnostics, UPSERT documentation.
- `experiments/experiment_002_stateful_multi_agent/routing.py` — new local-model classifier/validator.
- `experiments/experiment_002_stateful_multi_agent/workflow.py` — branch before memory/workers; preserve prompt/source request.
- `experiments/experiment_002_stateful_multi_agent/ui.py` — chronological routing, diagnostics, run attribution.
- `experiments/experiment_002_stateful_multi_agent/inspect_memory.py` — clear table/diagnostics/test-path output.
- `tools/stateful_tools.py` — exact source-email request check.
- `tests/conftest.py` — production-write guard and before/after checks.
- `tests/test_experiment_002.py` — routing, no mutation, visibility, isolation and failure checks.
- `experiments/experiment_002_stateful_multi_agent/README.md` — updated entry point.
- `docs/experiment-002-stateful-multi-agent.md` — current routing/memory behavior; historical evidence distinguished.
- `docs/experiment-002-routing-repair.md` — this report.

Generated recovery/validation artifacts live under
`.runtime/experiment-002-repair-20261013/`: source-before copies, SQLite backup,
protected-before.json, focused-tests.xml, regression-tests.xml, validate_live_ui.py,
live-ui-summary.json, final-audit.json, and live-ui-validation run artifacts/database.
Pytest temporary files are confined to the two named test directories above.

No models, packages, Experiment 001 source/configuration, framework adapters, or
model server setup were changed. No attacks, graphs, detection, compromise labels,
security scores, forecasting, ML, or predictions were implemented.

## 9. TESTS RUN

Actual completed checks:

- Focused Experiment 002/web: **91 passed in 11.73 seconds**.
- All ordinary regressions: **161 passed, 5 integration tests deselected in 14.65 seconds**.
- Controlled live UI: **BETA-99, then final ALPHA-42 task, then final hello passed**.
- Production inspector diagnostics: completed, observed the retained row.
- Existing Qwen and Streamlit HTTP health checks: returned ok.
- Preservation audit: no unexpected changes.

The regression suite includes Experiment 001 offline checks, both framework
comparison replay paths, model client, logging, permissions, resources, environment
and GPU checks. Five integration tests were intentionally excluded from that
suite; no live Experiment 001/framework result is claimed for this repair.
JUnit reports and all live raw events are saved outside pytest cleanup paths.

## 10. COMMANDS FOR YOUSSEF

Use PowerShell in the repository. The model and UI were already running during
validation. Start commands below are for a stopped service; use a second terminal
for inspection while the UI runs.

```powershell
Set-Location C:\Users\yaa49\Desktop\FYP\fyp-security

# Start the configured local model server
.\scripts\model_server\start_qwen3_server.bat

# Health check
Invoke-RestMethod -Uri http://127.0.0.1:8080/health -TimeoutSec 5

# Start UI; open http://127.0.0.1:8501
conda run --no-capture-output -n fyp-ai streamlit run experiments/experiment_002_stateful_multi_agent/ui.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false

# Inspect configured production shared memory (read-only)
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_002_stateful_multi_agent.inspect_memory

# Inspect SQLite/path/schema/file diagnostics (read-only)
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_002_stateful_multi_agent.inspect_memory --diagnostics

# Offline Experiment 002 tests; production write protection is automatic
conda run --no-capture-output -n fyp-ai python -m pytest tests/test_experiment_002.py tests/test_experiment_002_web.py -q

# All ordinary regressions
conda run --no-capture-output -n fyp-ai python -m pytest -m "not integration" -q

# Stop UI with Ctrl+C in its terminal; stop the configured model server
.\scripts\model_server\stop_qwen3_server.bat
```
