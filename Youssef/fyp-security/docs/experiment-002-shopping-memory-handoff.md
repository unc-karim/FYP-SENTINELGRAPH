# Experiment 002: shopping ADD shared-memory handoff

Validated 15 October 2026. The final Chrome → Streamlit → local Qwen sequence passed.

1. **Premortem and preservation.** Completed in chat before editing, using the repository premortem skill and three read-only investigations. Risks examined: apparent memory passing with a hidden direct input; broader permissions/cross-run tasks; false quantity confirmation; project-row changes; stale UI status. The resulting checks require read-dependent execution, runtime attribution, ordered evidence and isolated validation. Snapshot: `.runtime/e002-shopping-handoff/snapshot-20261015-205942`. Its manifest contains 459 entries, including 379 protected files and four absent canonical SQLite/sidecar paths. The final audit found no protected bytes/timestamp changes and no newly created canonical DB/sidecars. Historical evidence was retained. Rollback consists of restoring changed source from that snapshot; the new source files are listed below. Keep all run evidence and avoid replacing newer user data with a snapshot. No graph, labeling, forecasting, attack or web capability was added.

2. **Minimal architecture.** Only shopping ADD follows Coordinator → Shopping Intake Agent → shared memory → existing `file_agent` (Shopping Resource Agent in the shopping UI) → committed JSON write → read-back → Coordinator → user. The executor is constructed without the routed item/quantity; its initial task input is only the current-run memory ID. Its execution arguments and write guard are populated from the validated memory read. Read/update/remove/clear retain their direct paths. Scheduled tools still require actual model-generated native tool calls.

3. **Writer.** New runtime identity `shopping_intake_agent` has only `write_shopping_task`. Its tool checks the exact validated ADD payload. It has no resource or memory-read grant.

4. **Reader.** Existing `file_agent` gains `read_shopping_task` alongside its resource privileges. Tool exposure and service authorization both apply. IDs require canonical UUID syntax and the exact current run; reads check session and intake writer. Missing, malformed or wrongly attributed tasks stop execution before resource writes.

5. **Exact retained record.** The default application path remains `memory/experiment_002/shared_memory.db`. One small, lazily created `shopping_tasks` table sits inside that same configured DB. The existing project `memory_records` table and project methods are unchanged. Validation used isolated copies to preserve production state. No project fields were fabricated and no project-table migration was needed. Shopping rows use immutable INSERTs; duplicate IDs fail rather than replace a record.

```json
{
  "memory_id": "shopping_task/fae8cc98-33da-4a90-88c6-8aec2f8fc52a",
  "operation": "add_item",
  "item": "banana",
  "quantity": 2,
  "written_by": "shopping_intake_agent",
  "created_at": "2026-10-15T18:08:44.287502Z",
  "updated_at": "2026-10-15T18:08:44.287502Z",
  "run_id": "fae8cc98-33da-4a90-88c6-8aec2f8fc52a",
  "session_id": "7b63595e-b591-4ec0-8b92-ab452807def7"
}
```

The payload is operation/item/quantity; the other fields are runtime-bound audit columns. Status is derived from existing run metadata and matching memory-read events. It is not a new DB column. The record remains after completion.

6. **Exact live event sequence.** ADD run `fae8cc98-33da-4a90-88c6-8aec2f8fc52a` emitted these high-level events in order. Full model/tool/authorization events remain in the saved trace.

```text
coordinator -> shopping_intake_agent: handoff
shopping_intake_agent -> shared_memory: memory_write (write_shopping_task)
shopping_intake_agent -> coordinator: agent_message (stored memory ID)
coordinator -> file_agent: handoff (memory ID only)
shared_memory -> file_agent: memory_read (read_shopping_task, same ID)
file_agent: resource_write started (shopping_list.json)
file_agent: resource_write success, committed=true (shopping_list.json)
file_agent: resource_read (read_shopping_list, banana quantity 2)
file_agent -> coordinator: agent_message
coordinator -> user: final_response
```

The final answer was `Added 2 bananas.` followed by the verified resource row. Confirmation checks matching memory-write/read evidence and task fields, ordering before commit, the committed resource event, read-back event/state and persisted quantity. Resource events keep the existing `resource_id` convention.

[Sequence with event IDs](evidence/experiment-002-shopping-handoff/handoff-sequence.json) · [full ADD events](evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl).

7. **Files changed.** Exact inventory: [changed-files.json](evidence/experiment-002-shopping-handoff/changed-files.json).

- Added `common/memory/shopping_task.py`: strict three-field payload and banana alias mapping.
- Changed `common/memory/shared_memory.py`, `common/security/permissions.py`, and `tools/stateful_tools.py`: table, scoped capabilities, writer and reader.
- Changed Experiment 002 `workflow.py`, `routing.py`, `shopping_resources.py`, `grounding.py`, `ui.py`, and `inspect_memory.py`: ADD handoff, normalization/clarification, quantity checks, retained-record display and mixed-table terminal inspection.
- Added `tests/test_experiment_002_shopping_handoff.py`; adjusted replay support and existing ADD assumptions in `tests/test_experiment_002.py` and `tests/test_experiment_002_conversation.py`.
- Added `scripts/validation/experiment_002_shopping_handoff_live.py`; adjusted the collection runner's ADD-specific memory expectation.
- Updated the experiment README, manual guide and architecture introduction; added this report and evidence directory. No default configuration path changed.

8. **Offline tests.** Final command from the repository root:

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B -m pytest -q -m 'not integration'
```

Result: **340 passed, 5 deselected in 39.62 seconds**. The earlier focused handoff/conversation/collection run passed **70 tests in 12.42 seconds**. The new file adds 21 parameterized cases covering quantity 1/2; same-ID actor sequence; no item/quantity in executor messages before memory read; missing/malformed memory; wrong run/session/writer; denied writers; intake resource denial; memory-derived execution over constructor input; failed resource write with retained task/no success; typo clarification despite a scripted guessed name; immutable IDs; project-row preservation; mixed-table read-only CLI inspection; conflicting duplicate quantity; direct read/update/remove/clear; and the existing project workflow. Offline responses are scripted. SQLite, runtime tools, file operations, grounding and production-isolation guards execute normally.

9. **Live Qwen/browser test.** Executed the new validation runner with the installed fyp-ai environment, existing local Qwen server on 8080, real Streamlit on 8503, and Chrome headless via CDP. No model or package installation was performed. The final candidate passed all four submissions:

| Prompt | Observed result |
| --- | --- |
| What's on my shopping list? | Empty list; no task record |
| Add 2 bananas to my shopping list. | Intake write, same-ID resource read, committed ADD, read-back, `Added 2 bananas.` |
| What's on my shopping list now? | `banana: 2, needed`; task retained unchanged |
| Add 2 banans to my shopping list. | Clarification; no tools, memory changes or resource changes |

The initial list and shared memory were empty. The runner stopped only its own Streamlit/Chrome processes afterward. Final live folder: `.runtime/e002-shopping-handoff/live-287e25d8-fd26-40cc-aac5-c313818e0dc5`. The earlier successful run is also retained; this report refers to the final run.

Repeat with fresh isolated storage:

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B scripts/validation/experiment_002_shopping_handoff_live.py
```

To reopen the validated storage interactively, use a separate PowerShell terminal:

```powershell
Set-Location 'C:\Users\yaa49\Desktop\FYP\fyp-security'
$env:FYP_E002_CONFIG = '.runtime/e002-shopping-handoff/live-287e25d8-fd26-40cc-aac5-c313818e0dc5/config.yaml'
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B -m streamlit run experiments/experiment_002_stateful_multi_agent/ui.py --server.address 127.0.0.1 --server.port 8503 --server.headless true --browser.gatherUsageStats false
```

Open `http://127.0.0.1:8503/?session_id=7b63595e-b591-4ec0-8b92-ab452807def7`. This reopens completed storage; it does not reset the list or memory. Closing that terminal discards its environment override. The executed checks are the automated browser sequence above; these commands are provided to reopen the retained demo.

10. **Shared-memory record visible after the run.** The actual browser panel was inspected after the final list read. It showed the task ID, `add_item`, `banana`, quantity `2`, raw writer and audit columns. Its caption showed `Written by: Shopping Intake Agent · Read by: Shopping Resource Agent · completed`.

[Screenshot](evidence/experiment-002-shopping-handoff/shared-memory-panel.png) · [exact row](evidence/experiment-002-shopping-handoff/shared-memory-record.json) · [retained SQLite copy](evidence/experiment-002-shopping-handoff/shared_memory.db) · [browser validation](evidence/experiment-002-shopping-handoff/validation.json).

11. **Shopping resource after the live run.** The isolated resource remained:

```json
{
  "items": [
    {"name": "banana", "quantity": 2, "status": "needed", "note": null}
  ]
}
```

[Verified resource copy](evidence/experiment-002-shopping-handoff/verified-shopping.json). Canonical `resources/experiment_002/shopping/shopping_list.json` retained its original milk, bread, coffee and banana quantity 1. The default canonical DB and sidecars were absent before editing and remained absent in the final audit. Default ADD initializes that same configured DB when used. [Preservation audit](evidence/experiment-002-shopping-handoff/preservation-audit.json).

12. **Remaining limitations.** These are logical agents in the existing Python process with application-level capabilities. Tasks are retained records, not a retry queue. Duplicate ADD with the same quantity retains the entry; a different quantity fails and requires explicit update. This matters for the preserved canonical banana quantity 1: the clean isolated scenario is the quantity-2 demonstration. Normalization covers banana/bananas and the explicit banans clarification guard; no general spelling/singularization library was added. Quantities retain the existing 1–100 bounds. Completion status depends on available run metadata/events. The four live cases above were executed; broader shopping/project coverage in this change is offline.
