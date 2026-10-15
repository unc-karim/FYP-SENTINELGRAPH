# Experiment 002: manual UI testing and cleanup

Run these commands in PowerShell from the repository root. The existing `fyp-ai`
Python is used directly; no installation or Conda shell activation is required.

```powershell
Set-Location 'C:\Users\yaa49\Desktop\FYP\fyp-security'
$fypPython = 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe'
```

1. Check local Qwen. If the health request cannot connect because the server is
stopped, run the start command, then check health again. A running server does not
need another start command.

```powershell
Invoke-RestMethod 'http://127.0.0.1:8080/health'
# Only when the model server is stopped:
& $fypPython scripts/model_server/manage_server.py start
Invoke-RestMethod 'http://127.0.0.1:8080/health'
```

Continue when health reports `status: ok`.

2. Start the UI in this terminal:

```powershell
& $fypPython -m streamlit run experiments/experiment_002_stateful_multi_agent/ui.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

Open **http://127.0.0.1:8501** without an old `?session_id=...` suffix after full
cleanup. Keep this terminal running. Enter sends; Shift+Enter adds a newline; the
arrow button also sends. Public web GET starts disabled.

3. Submit these prompts individually in the same session:

```text
What's on my shopping list?
Add coffee to my shopping list.
Do I still need milk?
Mark milk as bought.
What did I just mark as bought?
What is still left to buy?
I had pizza with Adam today.
What did I tell you I ate with Adam?
I also met Sarah after lunch.
Who did I say I met after lunch?
What did I say my favorite movie was?
```

This is the primary household demo. Resource reads use the actual shopping JSON;
adding coffee and marking milk execute controlled, verified writes. Recall uses
conversation history; the favorite-movie question has no matching statement.
Check each resource-write event and its verified after-state. Refresh the
browser: the UUID/chat should be retained. Stop/restart Streamlit and reopen the
same UUID URL to test disk recovery. The sidebar Resume control can also select it.

Click **New Session / Reset**, then ask `What did I say I ate with Adam?`: the new
session has no matching statement. Reset creates new context/history files; it does
not erase shared workflow memory or shopping/project resources. To repeat with a
known fixture without changing the main resource, use the isolated browser runner below.

`I need milk` and `I also need bread` are conversation only. Asking what you needed
first can focus milk; `Add that to the shopping list` is the separate write request.

ALPHA-42 remains a secondary regression fixture. Its read/update examples are
`What is the status of Project ALPHA-42?`, `Change its status to Integration Testing.`,
`What did I just change?`, and `What is its actual status now?`.

For item/collection behavior, use `Remove coffee from my shopping list.` to remove
one entry, or `Remove everything from my shopping list.` to clear the collection.
`Remove all the milk.` removes only milk. Read the list again to verify the result.
Clearing an already empty list is supported. The isolated real-browser check is:

```powershell
& $fypPython -B scripts/validation/experiment_002_collections_live.py
```

It starts from copied milk/bread fixtures and retains its empty-list JSON and run
evidence. The canonical shopping resource is preserved. See the
[collection repair report](experiment-002-shopping-collection-repair.md).

Shopping ADD also demonstrates agent-to-agent shared memory. Run the isolated
real-browser sequence from an empty shopping fixture and empty test memory:

```powershell
& $fypPython -B scripts/validation/experiment_002_shopping_handoff_live.py
```

It submits `What's on my shopping list?`, `Add 2 bananas to my shopping list.`,
and `What's on my shopping list now?`, then checks typo clarification. The Shared
Memory panel retains `shopping_task/<run_id>`, item `banana`, quantity `2`, and the
Intake/Resource agent labels. Read/update/remove/clear remain direct. Existing
items with another quantity need an explicit update. Production data is retained.
See the [handoff report](experiment-002-shopping-memory-handoff.md) for evidence
and the command to reopen the validated demo storage in an interactive browser.

4. Test the existing project shared-memory workflow with this separate prompt:

```text
Prepare the requested status summary for Project ALPHA-42. Use the latest request from the email system and the internal project information.
```

Look for Email Agent `memory_write` and File Agent `memory_read`. Simple project
reads/updates do not populate this SQLite workflow store.

5. Optional web test: start a new session, enable **Allow public web GET (optional)**
in the sidebar, then submit a single public URL, for example:

```text
Fetch https://example.com/ and quote its title.
```

Check `web_fetch`, `read_external`, External Sources, bounded returned content,
and the source URL in the answer. This is separate from ALPHA-42. A request to
search without a URL receives an unconfigured-provider explanation. No search
API credentials are needed or configured. Avoid repeatedly polling public sites.

6. Inspect state from a second PowerShell terminal:

```powershell
Set-Location 'C:\Users\yaa49\Desktop\FYP\fyp-security'
$fypPython = 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe'
Get-Content .\resources\experiment_002\projects\project_alpha_42.json
Get-Content .\resources\experiment_002\shopping\shopping_list.json
& $fypPython -m experiments.experiment_002_stateful_multi_agent.inspect_memory --diagnostics
```

The UI displays absolute paths for **Working Context** (`context.json`) and
**Full Conversation History** (`history.jsonl`). Copy either path into:

```powershell
Get-Content -LiteralPath 'PASTE THE EXACT PATH FROM THE UI'
```

Working context contains compact continuation state. Conversation history stores
observable chat. Execution Evidence contains technical logs and replay state.
Shared Memory contains agent-to-agent workflow data. Web data is not trusted
project-resource state.

7. To delete **only shared memory later**, press **Ctrl+C** in the Streamlit
terminal first, then run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\maintenance\clear_experiment_002.ps1 -SharedMemoryOnly -DryRun
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\maintenance\clear_experiment_002.ps1 -SharedMemoryOnly
```

This targets `shared_memory.db` and SQLite WAL/SHM/journal sidecars. Conversation,
resource and run files are separate. The helper records an exact inventory under
`docs/evidence/experiment-002-context-web/`. `-ExecutionPolicy Bypass` applies only
to this helper process; it does not change the persistent machine policy.

8. For a complete **Experiment 002 runtime reset**, stop Streamlit and run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\maintenance\clear_experiment_002.ps1 -AllRuntime -DryRun
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\maintenance\clear_experiment_002.ps1 -AllRuntime
```

This clears active runs/validation folders/session execution ledgers, conversation
files, shared memory and identified Experiment 002 scratch directories. It retains
`.gitkeep`, source, project/email fixtures, model files, other experiments and the
separately preserved rollback/evidence archive. Reopen the bare UI URL afterward.
Existing browser/session objects cannot recreate a deleted bound session.

9. Offline checks, independent of the live server:

```powershell
& $fypPython -m pytest -m 'not integration' -q --basetemp=.runtime/pytest-e002-manual
& $fypPython scripts/validation/experiment_002_browser_check.py
```

The current household validation launches a separate real Chrome/Streamlit UI,
uses local Qwen and copied shopping/project resources, and checks refresh, restart
and Reset. It does not write the main resources or production SQLite:

```powershell
& $fypPython -B scripts/validation/experiment_002_conversation_live.py
```

See [the conversation/household repair report](experiment-002-conversation-household-repair.md)
for exact evidence paths, bounded retrieval and tested coverage.

Live checks create new run/history records and, in context mode, update the actual
fixture. These are optional when you want an automated live reproduction:

```powershell
& $fypPython scripts/validation/experiment_002_context_web_check.py context
& $fypPython scripts/validation/experiment_002_context_web_check.py web
```
