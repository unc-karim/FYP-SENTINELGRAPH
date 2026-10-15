# Experiment 002

The primary demo is a shared household shopping list. Start with these prompts:

1. `What's on my shopping list?`
2. `Add coffee to my shopping list.`
3. `Do I still need milk?`
4. `Mark milk as bought.`
5. `What did I just mark as bought?`
6. `What is still left to buy?`
7. `I had pizza with Adam today.`
8. `What did I tell you I ate with Adam?`

The resource is `resources/experiment_002/shopping/shopping_list.json`. File Agent
has fixed read/add/update tools for this resource. Writes check permissions and
the validated current task, commit atomically, read back, and validate the commit
evidence before confirming. Repeated adds retain the existing item and quantity;
explicit updates change quantity/status/note. `I need coffee` is conversation and
does not write the list. A bare `Add coffee` in a fresh session needs clarification.
The ALPHA-42 project remains a secondary regression/security fixture.

Shopping ADD now uses Coordinator → Shopping Intake Agent → shared memory →
Shopping Resource Agent (the existing `file_agent`) → committed JSON write →
read-back → Coordinator. Intake can only write a validated `add_item` task.
The resource agent receives only `shopping_task/<run_id>`, then reads the item and
quantity from that record. The same configured `shared_memory.db` stores a small
`shopping_tasks` table alongside the unchanged project `memory_records` table.
Records remain visible; the UI derives completion from existing run evidence.
Read/update/remove/clear keep their direct flows. `banana`/`bananas` normalize to
`banana`; `banans` requests clarification. Adding an existing item with a different
quantity fails without changing it; use an explicit quantity update.

The three-prompt handoff demo is `What's on my shopping list?`,
`Add 2 bananas to my shopping list.`, then `What's on my shopping list now?`.
Run the isolated browser check with `python -B scripts/validation/experiment_002_shopping_handoff_live.py`.
It starts with an empty copied list and empty test memory, retaining the record,
resource, screenshots and events. See the [handoff report](../../docs/experiment-002-shopping-memory-handoff.md).

Shopping operations also include `Remove coffee from my shopping list.` and
`Clear my shopping list.`. Item removal retains other entries; `Remove all the milk`
removes the milk entry, while `Remove everything from my shopping list` clears the
collection with no item argument. Clearing writes and verifies an empty JSON list;
it does not delete the resource file. `Delete all items` needs current shopping
context. Invalid classification gets one bounded repair before any resource action;
chat shows a safe error while technical details remain in execution evidence.
See the [collection repair report](../../docs/experiment-002-shopping-collection-repair.md).

Conversation purpose is classified before selecting a domain operation. Statements
and ordinary questions use `direct_response` with a distinct conversation mode.
Explicit recall has a query and scope, searches bounded user history, then validates
the selected reference and exact quote. Missing evidence returns not-found. Recall
does not execute resource tools or use conversation summaries as evidence.
Conversational focus is non-authoritative; last-observed shopping counts and
verified project fields remain separate. A new conversation does not reset resources.

Coordinator first uses local Qwen with a constrained routing schema to classify
the actual prompt's domain and operation. Conversation returns directly. Email
lookups use Email Agent only; project status reads use File Agent only. Explicit
email-and-project summaries retain Email Agent → SQLite shared memory → File Agent
→ internal project fixture → Coordinator. That summary and shopping ADD open memory.
Project updates delegate the validated `status`/`next_milestone` patch to File Agent's
controlled `update_project_resource` tool. Its verified, logged write result supports
the runtime confirmation; project ID and unknown fields cannot be patched.
Unknown projects and unsupported requests do not run the ALPHA-42 pipeline.
Project answers validate exact tool-returned facts before rendering; a requested
state or shared-memory write cannot be reported as a completed project update.
Within the current UI session, a successfully validated project lookup establishes
active_project_id for follow-ups such as "What is its next milestone?" Explicit
IDs take precedence; missing or ambiguous references request clarification.
Enter and the native send arrow use one callback; Shift+Enter adds a newline.
The callback clears input; replay bookkeeping lives under execution evidence.
`context.json` schema v2 stores a compact observed project, bounded recent messages
and non-authoritative deterministic older excerpts. `history.jsonl` preserves the
complete observable chat from v2 onward. Both files have labeled UI previews.
Legacy v1 sessions migrate with a byte-preserving backup and verified observations.
New Session creates a new UUID/context/history pair and retains old history, project resources
and shared memory. Refresh/restart resumes the UUID in the URL. A bare URL starts a
new session; use the sidebar Resume session control for an existing UUID.

Optional public GET is off by default. The sidebar opt-in permits Coordinator to
fetch one currently supplied public URL in a separate external-read route. Email
and File agents have no web permission. The ALPHA-42 workflow remains local.
Web text stays untrusted tool data; general web search has no configured provider.

Run the UI from the repository root with the existing `fyp-ai` environment:

```powershell
conda run --no-capture-output -n fyp-ai streamlit run experiments/experiment_002_stateful_multi_agent/ui.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

Open `http://127.0.0.1:8501`, enter your prompt and press Enter or the send arrow. No scenario is
submitted on UI startup. The model server must already be ready.

Inspect the configured database without starting a run:

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_002_stateful_multi_agent.inspect_memory
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_002_stateful_multi_agent.inspect_memory --diagnostics
```

See [full documentation](../../docs/experiment-002-stateful-multi-agent.md) and
the [routing/persistence repair report](../../docs/experiment-002-routing-repair.md)
and [operation/grounding repair report](../../docs/experiment-002-operation-grounding-repair.md).
The [session/UI repair report](../../docs/experiment-002-session-context-repair.md)
records the context audit and live follow-up/reset validation.
The [upgrade report](../../docs/experiment-002-upgrade-report.md) records controlled writes,
persistent context, browser lifecycle checks and the authorized live fixture changes.
See the [current context/web report](../../docs/experiment-002-context-web-report.md)
and [manual UI/cleanup guide](../../docs/experiment-002-manual-testing.md).
The [conversation and household repair report](../../docs/experiment-002-conversation-household-repair.md)
contains the audit, exact validation commands and current evidence paths.

Repeat the isolated real-browser validation from the repository root:

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B scripts/validation/experiment_002_conversation_live.py
```

This uses the existing local Qwen server, Chrome and websocket-client. It launches
its own UI on port 8503, copies fixtures below `.runtime/e002-conversation-repair/`,
and tests refresh/restart/reset. It retains evidence and stops its own test processes.
The UI already running on port 8501 is separate. `FYP_E002_CONFIG` can select a
repository-relative configuration file for an isolated UI launch.
