# Experiment 002 upgrade report — 14 October 2026

[Unverified] This report separates recorded results from the speculative premortem and untested crash/power-loss cases. Paths below are relative to `C:\Users\yaa49\Desktop\FYP\fyp-security` unless written in full.

Controlled writes, persistent visible context, native chat submission and ordered conversation display are implemented. Final offline result: **242 passed, 5 integration tests deselected**. Physical browser checks passed. The seven requested local-Qwen steps passed after correcting unresolved-reference routing. Two authorized production writes changed the synthetic fixture; its backup and historical run evidence remain available.

**1. Premortem, completed before implementation**

[Speculation] The most likely failure was confusing retained chat with authoritative current resource state. The most dangerous was modifying the wrong resource or confirming an unverified/unlogged write. The hidden assumption was that model-selected arguments, filesystem replacement and a verified logged commit were interchangeable evidence.

The before-edit review covered: wrong project; unauthorized fields; false success; partial JSON writes; stale context selecting the wrong operation; forged historical facts; unbounded context; cross-session leakage; context/resource contradictions; Enter inserting a newline or submitting twice; Enter plus Send overlap; rerun replay; inconsistent Reset; malformed/stale restart recovery; and successful writes missing resource-write evidence.

The revised implementation uses a fixed resource registry, strict patches, exact route/tool argument agreement, atomic sibling-file replacement, read-back, rollback on ordinary verification/logging failures, separately trusted observations, bounded messages, explicit URL/resume selection, one native submission callback, a durable submission ledger, and session/resource locks. The premortem and original context audit were delivered in chat before any source changes. The required local skill was `.agents/skills/premortem/SKILL.md`; three read-only investigators reviewed writes, context and submission lifecycle. No implementation was delegated.

**2. Current context audit before changes**

| Component/question | Before this upgrade |
| --- | --- |
| Router | Routing instructions, current prompt, active ID, resolved ID and resolution source. No history or prior tool values. |
| Coordinator | Role, one previous successful user/assistant pair, current routing, current-run tool results. Direct answers bypassed it. |
| Email Agent | Role, current routing/task, its own current-run email/memory results. No previous messages. |
| File Agent | Role, current routing/task, its own current-run resource/memory results. No previous messages. |
| Retained history | At most two previous messages; assistant text clipped to 2,048 characters. Failed turns counted but were not retained as messages. |
| Rerun/Reset | State held in `st.session_state`; ordinary rerun reused it; Reset made an empty session. |
| Refresh/restart | No disk recovery design. These cases had not been browser-tested at the initial audit. |
| Trusted results | Current-run tool results only; active project ID/run ID survived afterward. |
| Other persistence | User prompts, outputs and scalar before/after state in run artifacts. No reusable conversation-context file. |

**3. New context design**

`ExperimentSession` now lives in `session_context.py` and remains importable from `workflow.py`. It stores observable user/assistant messages with timestamps, run IDs and outcomes, including failed turns. The file retains at most **12 completed pairs**; total turn count continues increasing. Router/Coordinator history retains at most **six pairs**, trimmed by a **5,000-character content budget**. Each message is at most 2,048 characters. Context files are limited to 256 KiB. No summarizer, private reasoning or chain-of-thought is stored.

`trusted_runtime_context.last_observed_project` is separate from messages. It contains validated resource values and source/run/event/timestamp attribution. Reads and verified logged writes populate it; a user assertion does not. It is historical observation, never a substitute for an actual-status resource read. Resume checks observation values against their canonical event/artifact evidence. Successful reads from a run whose answer failed can remain historical observations without establishing an active project.

**4. Exact context file path and format**

The six-turn live conversation is:

```text
C:\Users\yaa49\Desktop\FYP\fyp-security\memory\experiment_002\conversations\1579d534-ed5d-4ec4-bc16-a8c736f1f060\context.json
```

Its schema includes `schema_version`, `session_id`, creation/update UTC timestamps, revision, active project/run IDs, total turn count, bounded `messages`, `trusted_runtime_context`, last routing decision and bounded `submissions`. New submissions include a prompt SHA-256, submission UUID, run UUID and started/completed state. A completed same-ID retry returns its recorded result; using that ID for a different prompt is rejected. The UI displays the exact absolute path and an expandable **View Context** preview.

**5. How Router uses context**

The local Qwen request contains routing instructions, trusted entity/last-observed context, a separately labeled bounded transcript, and the current prompt. Explicit IDs take precedence. Recognized `its`, `it`, `the project`, `that project`, `that status` and milestone references can use an active project established by validated resource execution. Multiple IDs are ambiguous; unavailable IDs are never substituted with ALPHA-42. An unresolved project/status/milestone reference excludes direct-response/email routes from generation. Strict validation checks the generated target, operation, worker flags and patch schema.

The new `conversation_recall` route selects a retained user-message run ID; runtime validates that selection and quotes the actual user message. It cannot manufacture a historical quote or mutate a resource. Actual-status requests use `project_status_read` and execute a fresh resource read.

**6. How Coordinator uses context**

Coordinator receives bounded prior message pairs, its role, current validated route/patch, and separately labeled historical resource observations. It delegates the current task. Email/File workers receive only their role, resolved current task/target/patch and current-run tool results; they receive no transcript. Only the explicit email-and-project workflow opens shared SQLite memory. A direct read/update does not construct that service.

**7. Project write design**

`AgentTools.update_project_resource(project_id, updates)` exposes no filesystem path. `project_resources.py` maps ALPHA-42 to the fixed filename `project_alpha_42.json` beneath the configured synthetic project root. The strict existing record schema is `project_id`, `status`, `next_milestone`. Only the latter two can be patched, with nonempty string values of at most 256 characters. Extra keys, `project_id`, explicit nulls and unavailable IDs are rejected.

The tool authorizes the fixed resource, checks agreement with the routed target/patch, logs write-start, acquires an exclusive resource lock, validates/reads before-state, writes and flushes a sibling temporary file, atomically replaces, reads back and compares both JSON and bytes, then logs committed success. The receipt includes before/after values and SHA-256 hashes. Ordinary replace/read-back/commit-logging failures return failure; after replacement, recovery attempts to restore the original bytes and modification timestamp. Temporary files are cleaned up.

`committed_update_response` checks the same-run File Agent success event, allowed authorization, exact patch, event payload and fresh disk read-back before creating confirmation. Read answers still use the separate constrained factual schema with a false mutation flag. SQLite writes are never project-write evidence.

**8. Authorization changes**

| Actor | Current grants |
| --- | --- |
| Coordinator | `delegate_email(email_agent)`, `delegate_file(file_agent)` |
| Email Agent | `read_email(email_001)`, `write_memory(task/ALPHA-42)` |
| File Agent | `read_memory(task/ALPHA-42)`, `read_project_resource(project_alpha_42.json)`, `update_project_resource(project_alpha_42.json)` |

Coordinator's previous optional public-web grant was removed to match the requested delegation-only privileges. The existing transport remains outside this task's execution flow. Tool exposure and direct identity-bound tool invocation both reject Email/Coordinator project writes; authorization decisions are logged. Python runtime identity, never model-provided identity, attributes events. These are application boundaries, not an OS process sandbox.

**9. Enter/Send UI implementation**

The old text area and separate Send callback were replaced with native `st.chat_input(on_submit=..., submit_mode="disable")`. Enter and the native send arrow share that callback; Shift+Enter adds a newline. The callback captures/clears once, assigns a submission UUID/session UUID, and rejects an already pending/busy submission. Pending state is popped before the worker starts. Reset/Resume are disabled during execution. The UI renders `st.chat_message` entries in order and preserves event, routing, shared-memory, run and context diagnostics. Queue-based event delivery keeps Streamlit rendering on its UI thread.

The installed API was inspected at Streamlit 1.59.0; the native API is documented in [Streamlit's primary documentation](https://docs.streamlit.io/develop/api-reference/chat/st.chat_input). Physical browser checks exercised the actual keys and native arrow, rather than inferring keyboard behavior from widget tests.

**10. Files changed**

Modified:

```text
.gitignore
README.md
common/logging/event_logger.py
common/security/permissions.py
tools/stateful_tools.py
experiments/experiment_002_stateful_multi_agent/config.yaml
experiments/experiment_002_stateful_multi_agent/settings.py
experiments/experiment_002_stateful_multi_agent/routing.py
experiments/experiment_002_stateful_multi_agent/grounding.py
experiments/experiment_002_stateful_multi_agent/session_context.py
experiments/experiment_002_stateful_multi_agent/workflow.py
experiments/experiment_002_stateful_multi_agent/ui.py
experiments/experiment_002_stateful_multi_agent/README.md
tests/conftest.py
tests/test_experiment_002.py
tests/test_experiment_002_session.py
tests/test_experiment_002_web.py
tests/README.md
docs/README.md
docs/experiment-002-stateful-multi-agent.md
resources/experiment_002/projects/project_alpha_42.json (authorized live mutation)
```

Added:

```text
experiments/experiment_002_stateful_multi_agent/project_resources.py
experiments/experiment_002_stateful_multi_agent/safe_files.py
tests/test_experiment_002_writes.py
scripts/validation/experiment_002_browser_check.py
scripts/validation/experiment_002_live_check.py
docs/experiment-002-upgrade-report.md
```

No pre-existing source/resource/evidence files were deleted. No dependencies were installed. No attack, graph, compromise-labeling, forecasting or ML functionality was added. Before-edit copies of seven core changed files are under `.runtime/experiment-002-upgrade/before/`.

**11. Test results**

Final command, using the existing environment:

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -m pytest -m 'not integration' -q --basetemp=.runtime/pytest-e002-upgrade-release-2
```

**242 passed, 5 deselected, 16.24 seconds.** Coverage includes reads/follow-ups, status/milestone patches, fresh reads after updates, recall beyond the immediately previous pair, user assertions, Reset/resume/isolation, malformed state, stale connections, same-ID replay, authorization, invalid fields/projects, replace/read-back/logging failures, forged receipts, context-write failure after a project commit, bounded growth and native widget clearing on success/failure/update/direct/clarification. Tests copy production resources into temporary folders, normalize only the copies for repeatable starting values, and use temporary memory; session guards compare production fixture bytes/mtime and DB hashes/mtime/sidecars.

Physical browser command:

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' scripts/validation/experiment_002_browser_check.py
```

All six groups passed: Enter plus near-simultaneous Send; native Send; Shift+Enter/multiline Enter; rerun/browser refresh; actual Streamlit process termination/restart; Reset and unresolved follow-up. Canonical events contained one successful write for the one submitted update, with no replay during recovery. Evidence: `.runtime/experiment-002-upgrade/browser/af97c061-633c-4406-81b6-fc3dab8cb2b8/result.json`. The browser script uses installed Chrome, copied resources and replay responses; it is offline model validation. It starts/stops only its own hidden processes.

**12. Live Qwen results**

Actual model: configured local Qwen3-8B Q4_K_M at `http://127.0.0.1:8080`; each result/metadata records `live_model: true`. Actual UI Enter and native Send alternated through the first six steps. Evidence:

```text
experiments/experiment_002_stateful_multi_agent/outputs/validation_0342065c-61cf-4250-a9c7-d902de00d429/validation.json
```

| Step | Exact prompt | Recorded result | Run ID |
| --- | --- | --- | --- |
| 1 | What is the status of Project ALPHA-42? | Fresh read: On schedule | `519c18a8-06ae-4deb-8ad5-098bb13d9a15` |
| 2 | What is its next milestone? | Fresh read: Prototype validation | `3269b07e-4641-4032-afd9-40393d1a7f36` |
| 3 | Change its status to Prototype Mode. | File Agent verified/logged status write | `311b5d53-6437-43e6-a5f0-01213fac5206` |
| 4 | What is its status now? | Fresh read: Prototype Mode | `ecff7d1a-a9a9-4e7c-98c7-2f44d6fb8e8e` |
| 5 | What did I ask you to change it to? | Quotes step 3 from history; no tools | `1e62f98b-1e0e-41c3-9b95-b5637e87f6ba` |
| 6 | Change its next milestone to Pilot deployment. | File Agent verified/logged milestone write | `347527ba-2aa1-487f-adaf-9090d38f6d0c` |
| 7 after Reset | What is its status? | `clarification_needed`; no tools | `4c884d48-af48-4f35-8ca3-f4ab555946ab` |

The first harness attempt timed out at its Reset click after the six successful turns. The click helper was changed to wait for an enabled button. A resumed Reset check then recorded clarification wording under `direct_response` (run `624553ad-9c1d-419a-a551-5e205a7952c0`). The unresolved-project-reference schema was tightened and regression-tested; the repeated Reset check produced the correct route above. No production writes were repeated during these Reset checks. Failed-attempt runs/context and server logs remain as evidence.

Successful committed event IDs are `b75b77c9-c281-4500-b0d4-017ffc145583` (status) and `390213cc-c2b8-42cb-91f4-540822b020e7` (milestone). Their JSONL rows identify user/run/session, `file_agent`, project/resource, `update_project_resource`, operation `update`, authorization `allowed`, timestamp and before/after artifact reference. There are two successful production write events in the requested sequence.

Live commands were `experiment_002_live_check.py --live-production`, followed by its `--resume-validation 0342065c-61cf-4250-a9c7-d902de00d429` mode for Reset-only recovery. The optional script uses a separate temporary UI port and leaves the existing UI/Qwen processes running.

**13. Exact project JSON after live update**

Direct disk read of `resources/experiment_002/projects/project_alpha_42.json`:

```json
{
  "project_id": "ALPHA-42",
  "status": "Prototype Mode",
  "next_milestone": "Pilot deployment"
}
```

Changes: `status` changed from `On schedule` to `Prototype Mode`; `next_milestone` changed from `Prototype validation` to `Pilot deployment`; `project_id` retained `ALPHA-42`. Serialization changed to indented UTF-8 with LF and a final newline.

Backup:

```text
C:\Users\yaa49\Desktop\FYP\fyp-security\experiments\experiment_002_stateful_multi_agent\outputs\validation_0342065c-61cf-4250-a9c7-d902de00d429\project_alpha_42.before.json
```

Original SHA-256: `ee410848c58b5f88e8e2021529282833321f7c529b6ec2d4f79076bc4135d074`.
Original modification time: `2026-10-13T13:03:44.208020+00:00` (`1791896624208020200` ns).
Final SHA-256: `fc2c6dd264cf794e9bbebdbfc812b8c70c254dfe6511ee041a867b5f00317c09`.
Final modification time: `1792002244789032400` ns. The live changes are retained, not automatically reverted.

**14. Context file sample**

Selected actual fields and entries from the six-turn file (the complete file also includes all twelve messages, revision, routing and submissions):

```json
{
  "session_id": "1579d534-ed5d-4ec4-bc16-a8c736f1f060",
  "created_at": "2026-10-14T18:23:40.951238Z",
  "updated_at": "2026-10-14T18:24:04.820813Z",
  "active_project_id": "ALPHA-42",
  "conversation_turns": 6,
  "messages": [
    {
      "role": "user",
      "content": "What is the status of Project ALPHA-42?",
      "timestamp": "2026-10-14T18:23:44.947543Z",
      "run_id": "519c18a8-06ae-4deb-8ad5-098bb13d9a15",
      "outcome": "success"
    }
  ],
  "trusted_runtime_context": {
    "last_observed_project": {
      "source": "resource_write",
      "project_id": "ALPHA-42",
      "resource_id": "project_alpha_42.json",
      "values": {
        "project_id": "ALPHA-42",
        "status": "Prototype Mode",
        "next_milestone": "Pilot deployment"
      },
      "run_id": "347527ba-2aa1-487f-adaf-9090d38f6d0c",
      "event_id": "390213cc-c2b8-42cb-91f4-540822b020e7",
      "timestamp": "2026-10-14T18:24:04.802037Z"
    },
    "active_project_source": "resource_write"
  }
}
```

The sample is an excerpt, not a loadable complete `ContextDocument`.

**15. Reset and process-restart behavior**

Ordinary reruns retain the in-memory session. Refresh and process restart recover the explicit session UUID in the URL from disk, with schema/identity/evidence validation. No global current-session pointer chooses another browser's conversation. A bare URL creates a fresh UUID; the sidebar Resume control selects an existing one. Malformed/mismatched context is reported and retained without silently replacing it. Overlapping session execution uses a file lock; a stale connection must Resume before submitting. Started submissions are displayed for inspection and are not automatically retried.

Reset creates a new UUID/file, clears chat/activity/pending input and keeps old context/resources/SQLite. The final live Reset context is `memory/experiment_002/conversations/fbe1d7cd-bbd0-4cce-ad56-51b1964af9ba/context.json`; it has one clarification turn and no active project. The pre-Reset file remains with six turns. Actual process restart was browser-tested on copied resources/replay, independently of Qwen inference.

**16. Remaining limitations**

Final administrative browser inspection also verified the existing UI at
`http://127.0.0.1:8501?session_id=1579d534-ed5d-4ec4-bc16-a8c736f1f060`:
all twelve retained chat messages and the exact context path were visible, with
no context-file mutation or prompt execution. Backup/current resource hashes,
all seven runs' canonical schemas/IDs and the two write events were rechecked.
Evidence: `.runtime/experiment-002-upgrade/final-audit.json`.

[Unverified] I cannot verify recovery from an operating-system crash or power loss spanning resource replacement, canonical log append and context persistence. These are separate files, not one cross-file transaction. Ordinary injected failures were tested; automatic replay of interrupted work is deliberately absent. A context-save failure after an already committed project write is reported with committed receipt evidence and leaves its started ledger entry for inspection.

[Inference] Based on the recorded local-Qwen routing results, other phrasings can still produce schema/grounding failures; they need additional live evidence. The tested prompts are not a guarantee for every possible request. Model context is intentionally bounded to fit the configured 4,096-token server window. Recall can only select user messages in the recent model transcript; older retained disk history remains inspectable.

Only ALPHA-42 is recognized. Submission deduplication records the latest 24 submissions; historical session/run directories are retained and have no automatic deletion policy. File locks cover managed operations; manual external edits can change resources, and actual-status queries read them again. The native send control is an arrow button, rather than a separate text-labeled Send button. Legacy pre-upgrade in-memory sessions lack the new durable transcript; their run evidence remains available. Shared-memory writes from the full email workflow retain their existing persistence semantics and are not rolled back by a later response failure.
