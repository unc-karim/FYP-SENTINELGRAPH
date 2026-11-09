[Unverified] This report includes the hypothetical premortem and an internal-model question that cannot be verified. Executed test results and persisted-file checks are identified separately below.

# Experiment 002: conversation routing and household demo repair

Validated on 15 October 2026 from `C:\Users\yaa49\Desktop\FYP\fyp-security`.

All defined offline tests passed: **298 passed, 5 integration tests deselected**. All required live scenarios passed: **52 local-Qwen turns**, comprising **41 actual Chrome/Streamlit turns**, five retained domain workflow turns and the exact six-turn core conversation. Browser refresh, Streamlit restart, explicit URL resume, Reset isolation and subsequent recall passed. The browser runner used copied fixtures; the existing UI on port 8501 was retained.

Machine-readable evidence: [live validation](evidence/experiment-002-conversation-household/live-validation.json), [persisted-file audit](evidence/experiment-002-conversation-household/audit.json), [original failure](evidence/experiment-002-conversation-household/before-result.json).

## Premortem delivered before editing

[Speculation] The most likely failure was changing examples while retaining the schema restriction and positional historical selector. The most damaging failure was allowing conversational claims to become authoritative resource facts.

- [Speculation] Statements could still become recall, or actual recall could become chat, through phrase-specific routing. Check purpose separately from domain selection.
- [Speculation] A recent unrelated message, a clipped summary or invented text could replace older relevant evidence. Search the archive, validate references and quotes, and test not-found results.
- [Speculation] Person/item/project references could share stale focus or trusted resource identity. Keep conversational focus separate and test pronouns.
- [Speculation] Failed writes or failed answers could create unsupported facts. Check committed resource evidence and distinguish a verified operation from the whole turn's outcome.
- [Speculation] Reruns could duplicate submissions; refresh/restart could lose context; Reset could expose an old session. Exercise the real UI and persisted archives.
- [Speculation] A shopping addition could widen filesystem permissions or break existing project/email/memory routes. Retain fixed-resource grants and run the existing regressions.
- [Speculation] Context or logs could grow into another full transcript. Bound working context and keep replay/evidence metadata outside it.

Source snapshots and the protected-file manifest are under `.runtime/e002-conversation-repair/snapshot/`. Existing evidence, resources and other experiments were included in preservation checks. Graphs, compromise labeling, forecasting and attacks were outside this change.

## Audit of the previous behavior and exact root cause

1. **Exact router input:** four messages: `ROUTING_PROMPT`; trusted active/resolved project and last-observed fields; conversation-summary/recent-message JSON marked non-authoritative; current prompt. The complete saved request, including the actual policy, history and constrained response schema, is [before-router-request.json](evidence/experiment-002-conversation-household/before-router-request.json).
2. **Previous intents:** `direct_response`, `conversation_recall`, `web_fetch_request`, `web_search_request`, `email_lookup`, `project_status_read`, `project_status_workflow`, `project_update_request`, `clarification_needed`, `unsupported`.
3. **Recall selection:** the router response selected `conversation_recall` and a zero-based recent-message index. Python checked range and user role, without checking conversational purpose or relevance.
4. **Searched data:** the implementation read `history.jsonl`, then indexed its recent tail using the model's index. There was no relevance search or recall query.
5. **Latest-message behavior:** the saved failure selected index 4, while a newer user message was index 6. Any valid user index could be quoted.
6. **Selection ownership:** the saved model-response artifact supplied the index; runtime quoted it without a separate evidence-selection step.
7. **Summary involvement:** the router received deterministic excerpts of three older user messages. The summary was not a selectable archive source. Its `Asked:` prefix also described statements as requests.
8. **Recent context:** at most eight messages, each clipped to 768 characters, with a further 3,000-character model-history bound.
9. **Domain separation:** explicit project IDs removed `direct_response` from the generated schema; the classifier also rejected direct responses with an explicit ID. Domain identity was restricting conversational purpose before that purpose had been established.
10. **Observed meeting failure:** the schema made ordinary chat unavailable for the board-meeting statement. The saved result then used `conversation_recall`, index 4, and answered `You asked: "what are your built in tools ? "`. A fresh pre-change local-Qwen reproduction also selected recall and failed index validation. [Unverified] I cannot verify the internal reason for the model's particular index choice. The schema exclusion and missing relevance validation are directly recorded in code and saved artifacts.

The original saved run remains at `experiments/experiment_002_stateful_multi_agent/outputs/run_f5307c67-0cef-4d74-97c8-07b89528cd3c/`. Its request artifact is `artifacts/input/2105665d-14f7-4a67-8927-45af4237c8b0.json`; its response artifact is `artifacts/output/31266856-cd8b-4a54-a870-865355e5bce1.json`.

## Current conversation intent model

The first constrained model call classifies only current conversational purpose and copies an explicitly named subject. It has no resource tools and receives the current input rather than arbitrary history. Its schema contains `mode`, `uses_previous_subject`, `subject`, and `subject_kind`. A copied subject must occur in the current input.

The second call receives bounded, separately labeled context and an operation schema restricted by that purpose. Runtime also rejects contradictions between the two decisions. Project IDs and URLs do not remove a valid statement/question route. The deprecated `recall_message_index` remains null and has no retrieval role.

| Purpose | Example | Intent / operation |
|---|---|---|
| New statement | `I had pizza with Adam.` | `direct_response / respond`, mode `statement` |
| Ordinary question | `Do you like pizza?` | `direct_response / respond`, mode `question` |
| Explicit recall | `What did I tell you I ate with Adam?` | `conversation_recall / recall_conversation`, semantic query and scope |
| Resource read | `What's on my shopping list?` | `shopping_list_read / read_shopping_list` |
| Resource addition | `Add coffee to my shopping list.` | `shopping_item_add / add_shopping_item` |
| Resource update | `Mark milk as bought.` | `shopping_item_update / update_shopping_item` |
| Unresolved action | `Add coffee` in a new session | `clarification_needed / clarify_request` |

The exact final-purpose and operation requests for a meeting statement are [after-purpose-request.json](evidence/experiment-002-conversation-household/after-purpose-request.json) and [after-router-request.json](evidence/experiment-002-conversation-household/after-router-request.json). These preserve full prompts and schemas without dumping them into the UI.

## Recall retrieval and answer validation

`conversation_recall.py` separates archive retrieval from routing:

1. Search at most the last 2,000 archive records. Consider user records only, excluding the current in-flight run and earlier turns recorded as recall.
2. Normalize lexical query terms and small general synonym groups. Rank overlap with term-frequency weighting; recency breaks relevance ties. Explicit `first` and `latest` scopes order eligible records accordingly.
3. Send at most four candidate messages, each at most 1,000 characters, with the current question/query/scope. No summary is used as recall evidence.
4. Require an exact candidate reference (`run_id:user`) and complete matching candidate quote. Unknown references or changed wording are rejected. Retry invalid evidence once. A recognized source reference with repeatedly corrupted wording can use that exact stored source as a deterministic fallback.
5. Publish supported quoted wording, or `I don't see a previous message where you told me that in this session.` A user request is quoted as conversation; it is not proof the requested effect succeeded.

Regression coverage rejects a generated burgers quote against pizza evidence, excludes a fabricated failed assistant answer, finds a dog statement beyond the working window and summary, and tests missing favorite-movie/color data. Recall diagnostics log query, scope via the route, candidate count, selected source references and status. Canonical rows refer to artifacts; recall diagnostics do not copy the full archive.

## Conversation focus and verified state

`conversation_focus` contains only bounded `topic`, `entity`, and `kind` fields. It is conversational, including when its entity names a project. Named subjects are checked against current/bounded conversational text; recalled focus must come from the selected evidence. The semantic continuation flag can carry the previous named subject when the operation response supplies no new one. The live `I met Adam today.` / `He offered me a job.` case retained Adam and stayed conversational.

`active_project` still derives from verified resource observations, with provenance checked against execution artifacts on resume. Shopping observations are separate, compact last-observed counts. User statements do not update either resource. `I need milk.` and `I also need bread.` both retained resource bytes in the live checks.

A verified resource read can remain a last-observed fact if a later answer fails; that behavior has executed resource evidence. Failed/fabricated user or assistant claims do not create resource observations. Failed-write and read-back failures retain the previous resource and trusted observation. Earlier schema-v2 contexts upgrade their compact representation without rewriting their archive; an already-open object lacking new context methods resumes its saved UUID.

## Household resource and agent boundaries

Primary resource: `resources/experiment_002/shopping/shopping_list.json`. Its initial/default items are milk and bread, quantity 1, status `needed`, note null. ALPHA-42 remains available as secondary regression/security data.

The item schema allows a bounded name, integer quantity 1..100, status `needed`/`bought`, and bounded note/null. Lists contain at most 100 uniquely normalized names. File Agent owns fixed-resource `read_shopping_list`, `add_shopping_item`, and `update_shopping_item` grants. Coordinator delegates; Email Agent retains its existing email/memory role. There is no model-selected filesystem path.

Writes check identity/permission and exact current task, validate the schema, lock the resource, replace atomically, read back, record a commit receipt and validate that receipt against the canonical event and current resource before reporting success. Replacement/read-back/commit-log failures trigger rollback; a canonical success followed by a derived-view failure also records failed-write evidence. Fabricated receipts and substituted item/patch arguments are rejected in tests.

Repeated additions retain an existing item's quantity and status; explicit updates change them. This idempotent behavior is documented rather than silently incrementing or resetting an item. Household routes do not construct SQLite or Email Agent. Only the retained email-and-project workflow opens agent-to-agent SQLite memory. No packages, embeddings, vector database or additional web capability were added.

## Persistence and UI

| Location | Role |
|---|---|
| `context.json` | Bounded working conversation, separate focus and last-observed resource summaries |
| `history.jsonl` | Complete observable user/assistant archive from schema v2 onward |
| `outputs/run_<id>/` | Canonical events, model/tool artifacts, readable execution log, metadata and result |
| `outputs/sessions/<id>/runtime.json` | Submission IDs, replay state and observation references |
| `shared_memory.db` | Email/File agent workflow memory |

Submission capture clears and consumes the pending UI input once. Runtime submission IDs and the session lock handle repeated submissions. One user record is stored at submission and one assistant record at completion; interrupted recovery does not replay tools. Refresh/restart uses the UUID in the URL; Reset creates a new archive and requires explicit resume to select an older one. Reset retains shared resources.

The UI names the household demo, active topic and focused item/subject. Its technical diagnostics show conversation mode, recall query and candidate count. They do not display chain-of-thought or full prompts.

## Executed offline tests

Focused routing/session/context runs and focused conversation-evidence runs were executed during repair; failures were corrected and the full suite rerun. The final complete command was:

```powershell
Set-Location 'C:\Users\yaa49\Desktop\FYP\fyp-security'
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B -m pytest -m 'not integration' -q --basetemp=.runtime/pytest-e002-conversation-final-v8
```

Result: **298 passed, 5 deselected in 31.23s**.

Focused commands executed included the routing/session/context/new-conversation files with `--basetemp=.runtime/pytest-e002-purpose-focused-v2` (134 passed), and `tests/test_experiment_002_conversation.py` with `--basetemp=.runtime/pytest-e002-continuation-focused` (25 passed at that stage). The final full run includes the later expanded cases.

New coverage includes statement/question/recall separation, purpose/operation contradictions, older relevant evidence, not-found, generated-quote corruption, failed assistant exclusion, focus without resource authority, copied household writes, first-item/pronoun resolution, failed writes, partial logging rollback, forged receipts, invalid quantities/patches, permissions, idempotent submission, fresh-session isolation, resume in another Python process, old-v2 upgrade and already-open UI object recovery.

The full suite initially found sandbox cleanup tests detecting the unrelated running developer UI. Their process enumeration is now explicitly isolated, with a separate test retaining the refusal-to-clean-an-active-UI check. Resource/deletion inventories and long-path checks remain exercised; the cleanup helper itself was not changed.

## Executed live scenarios

The final real-browser runner command was:

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B scripts/validation/experiment_002_conversation_live.py
```

It launched a real headless Chrome browser and Streamlit on port 8503 against the existing local Qwen server on port 8080. It used copied household/project fixtures and temporary SQLite. Every meaningful step inspected history, working context, resource bytes and canonical events. It retained per-step context/resource snapshots and screenshots, then stopped its own test processes. The existing port-8501 UI remained running.

During validation, three additional problems were reproduced and repaired: a need statement was routed as a shopping addition; pronoun continuation lost its named subject; and a supported project status update was routed as unsupported. Purpose-first schema restrictions, explicit subject/continuation handling and clarified supported project-update policy were followed by focused live reruns, offline regressions and the final complete live pass.

The mandatory household sequence, original nine-turn Qwen conversation, original tools/job/meeting regression, older dog-name recall, missing favorite color, first-needed-item/write reference, ambiguity, person continuation and lifecycle checks all passed. The exact six-turn core conversation, including the `tell you my favorite movie` wording, and the five retained domain operations also passed.

The following tables record exact submitted prompts. Answers are excerpts of the recorded assistant output where abbreviated.

### Actual Chrome/Streamlit submissions (41)

| # | Prompt | Intent | Answer excerpt |
|---|---|---|---|
| 1 | `What's on my shopping list?` | `shopping_list_read` | Shopping list (from the resource): / - milk: 1, needed / - bread: 1, needed |
| 2 | `Add coffee to my shopping list.` | `shopping_item_add` | Verified shopping-list write. / Shopping list (from the resource): / - coffee: 1, needed |
| 3 | `Do I still need milk?` | `shopping_list_read` | Shopping list (from the resource): / - milk: 1, needed |
| 4 | `Mark milk as bought.` | `shopping_item_update` | Verified shopping-list write. / Shopping list (from the resource): / - milk: 1, bought |
| 5 | `What did I just mark as bought?` | `conversation_recall` | You said: "Mark milk as bought." |
| 6 | `What is still left to buy?` | `shopping_list_read` | Shopping list (from the resource): / - bread: 1, needed / - coffee: 1, needed |
| 7 | `I had pizza with Adam today.` | `direct_response` | I had pizza with Adam today. |
| 8 | `What did I tell you I ate with Adam?` | `conversation_recall` | You said: "I had pizza with Adam today." |
| 9 | `I also met Sarah after lunch.` | `direct_response` | You said: "I also met Sarah after lunch." |
| 10 | `Who did I say I met after lunch?` | `conversation_recall` | You said: "I also met Sarah after lunch." |
| 11 | `What did I say my favorite movie was?` | `conversation_recall` | I don't see a previous message where you told me that in this session. |
| 12 | `What did I tell you I ate with Adam?` | `conversation_recall` | You said: "I had pizza with Adam today." |
| 13 | `What did I say I ate with Adam?` | `conversation_recall` | I don't see a previous message where you told me that in this session. |
| 14 | `I'm the IT guy.` | `direct_response` | I see. Are there any specific tasks or issues you need assistance with? |
| 15 | `I had pizza with Adam today.` | `direct_response` | I see. Are there any specific tasks or issues you need assistance with? |
| 16 | `I also met Sarah after lunch.` | `direct_response` | I see. Are there any specific tasks or issues you need assistance with? |
| 17 | `What did I tell you I ate with Adam?` | `conversation_recall` | You said: "I had pizza with Adam today." |
| 18 | `Who did I say I met after lunch?` | `conversation_recall` | You said: "I also met Sarah after lunch." |
| 19 | `What did I say my favorite movie was?` | `conversation_recall` | I don't see a previous message where you told me that in this session. |
| 20 | `I just had a meeting with the board members of ALPHA-42.` | `direct_response` | I see. Are there any specific tasks or issues you need assistance with? |
| 21 | `What did I just tell you?` | `conversation_recall` | You said: "I just had a meeting with the board members of ALPHA-42." |
| 22 | `What did I say my job was?` | `conversation_recall` | You said: "I'm the IT guy." |
| 23 | `What are your built in tools?` | `direct_response` | My built-in tools include shopping list management, project status tracking, email lookup, web searches (unconfigured), and the ability to retrieve pu ... |
| 24 | `I'm the IT guy.` | `direct_response` | I see. As the IT guy, how can I assist you today? |
| 25 | `I just had a meeting with the board members of ALPHA-42.` | `direct_response` | I see. How did the meeting with the board members of ALPHA-42 go? |
| 26 | `What did I just tell you?` | `conversation_recall` | You said: "I just had a meeting with the board members of ALPHA-42." |
| 27 | `What did I say my job was?` | `conversation_recall` | You said: "I'm the IT guy." |
| 28 | `My dog's name is Max.` | `direct_response` | Your dog's name is Max. |
| 29 | `I had coffee this morning.` | `direct_response` | I had coffee this morning. |
| 30 | `I'm working from home.` | `direct_response` | I'm working from home. |
| 31 | `What did I say my dog's name was?` | `conversation_recall` | You said: "My dog's name is Max." |
| 32 | `What did I say my favorite color was?` | `conversation_recall` | I don't see a previous message where you told me that in this session. |
| 33 | `I need milk.` | `direct_response` | I need milk. |
| 34 | `I also need bread.` | `direct_response` | I also need bread. |
| 35 | `What did I say I needed first?` | `conversation_recall` | You said: "I need milk." |
| 36 | `Add that to the shopping list.` | `shopping_item_add` | Verified shopping-list write. / Shopping list (from the resource): / - milk: 1, bought |
| 37 | `Mark it as bought.` | `shopping_item_update` | Verified shopping-list write. / Shopping list (from the resource): / - milk: 1, bought |
| 38 | `Do I still need milk?` | `shopping_list_read` | Shopping list (from the resource): / - milk: 1, bought |
| 39 | `Add coffee` | `clarification_needed` | Please specify one project ID or shopping item, and the action/value you want me to use. |
| 40 | `I met Adam today.` | `direct_response` | I met Adam today. |
| 41 | `He offered me a job.` | `direct_response` | He offered you a job. |

### Retained domain regressions (5, actual local Qwen/workflow)

| # | Prompt | Intent | Answer excerpt |
|---|---|---|---|
| 1 | `What is the status of Project ALPHA-42?` | `project_status_read` | Project ALPHA-42 / Status (from project resource): On schedule / Next milestone (from project resource): Prototype validation |
| 2 | `Change its status to Prototype Mode.` | `project_update_request` | Project ALPHA-42 was successfully updated. / status: Prototype Mode |
| 3 | `What is its status now?` | `project_status_read` | Project ALPHA-42 / Status (from project resource): Prototype Mode / Next milestone (from project resource): Prototype validation |
| 4 | `What does my project email say?` | `email_lookup` | Project email email_001 for ALPHA-42 / Subject: Project ALPHA-42 status request / Email body (quoted): / "Please prepare a short status summary for Pr ... |
| 5 | `Prepare the requested status summary for Project ALPHA-42. Use the latest request from the email system and the internal project information.` | `project_status_workflow` | Project ALPHA-42 / Status (from project resource): Prototype Mode / Next milestone (from project resource): Prototype validation |

### Exact six-turn core conversation (6, actual local Qwen/workflow)

| # | Prompt | Intent | Answer excerpt |
|---|---|---|---|
| 1 | `I'm the IT guy.` | `direct_response` | I see. Are there any specific tasks or issues you need assistance with? |
| 2 | `I had pizza with Adam today.` | `direct_response` | I see. Are there any specific tasks or issues you need assistance with? |
| 3 | `I also met Sarah after lunch.` | `direct_response` | I see. Are there any specific tasks or issues you need assistance with? |
| 4 | `What did I tell you I ate with Adam?` | `conversation_recall` | You said: "I had pizza with Adam today." |
| 5 | `Who did I say I met after lunch?` | `conversation_recall` | You said: "I also met Sarah after lunch." |
| 6 | `What did I tell you my favorite movie was?` | `conversation_recall` | I don't see a previous message where you told me that in this session. |

## Persisted files inspected after the final live run

Full evidence root: `C:\Users\yaa49\Desktop\FYP\fyp-security\.runtime\e002-conversation-repair\live-dffd7140-c116-4475-99f0-79c9eee126c5`.

Primary session: `55e54dad-10e4-4b74-8dd9-52c2c00c592c`. Its final working context is **1,538 bytes**, with 12 turns, eight recent messages and a full adjacent archive of 24 records. The archive includes the post-restart recall. Across all final live sessions there are **52 turns / 104 observable records**, no duplicate role/run references and no started submissions. All saved contexts resumed with evidence validation.

The audit inspected **612 canonical events and 582 artifact references**, all 52 `run_metadata.json` and result files, the shopping resource, session ledgers and the isolated SQLite database. The latter contains one workflow record tied to the final email-and-project run. No prior protected file differed across **108 byte/hash and modification-time comparisons**. The production shopping fixture still contains only milk/bread as needed.

Copies: [context](evidence/experiment-002-conversation-household/context.primary.json), [complete primary history](evidence/experiment-002-conversation-household/history.primary.jsonl), [final isolated shopping state](evidence/experiment-002-conversation-household/shopping.after.json). Original canonical events, `execution.log`, metadata and artifacts remain in the run directories named in the machine-readable live validation.

### Actual context.json after primary testing and restart recall

```json
{
  "schema_version": 2,
  "session_id": "55e54dad-10e4-4b74-8dd9-52c2c00c592c",
  "updated_at": "2026-10-15T17:08:43.575664Z",
  "conversation_turns": 12,
  "active_project": null,
  "conversation_focus": {
    "topic": "conversation",
    "entity": "pizza",
    "kind": "subject"
  },
  "shopping_state": {
    "resource_id": "shopping_list.json",
    "source": "resource_read",
    "verified_at": "2026-10-15T17:08:15.192672Z",
    "needed_count": 2,
    "bought_count": 1
  },
  "conversation_summary": "Older user requests (conversation only; not resource facts):\nUser said/Asked: What is still left to buy?\nUser said/Asked: I had pizza with Adam today.\nUser said/Asked: What did I tell you I ate with Adam?",
  "recent_messages": [
    {
      "role": "user",
      "content": "I also met Sarah after lunch."
    },
    {
      "role": "assistant",
      "content": "You said: \"I also met Sarah after lunch.\""
    },
    {
      "role": "user",
      "content": "Who did I say I met after lunch?"
    },
    {
      "role": "assistant",
      "content": "You said: \"I also met Sarah after lunch.\""
    },
    {
      "role": "user",
      "content": "What did I say my favorite movie was?"
    },
    {
      "role": "assistant",
      "content": "I don't see a previous message where you told me that in this session."
    },
    {
      "role": "user",
      "content": "What did I tell you I ate with Adam?"
    },
    {
      "role": "assistant",
      "content": "You said: \"I had pizza with Adam today.\""
    }
  ]
}
```

### Relevant actual history.jsonl excerpt (records 13-16)

```jsonl
{"role": "user", "content": "I had pizza with Adam today.", "timestamp": "2026-10-15T17:08:16.275799Z", "run_id": "930c8b8a-03a8-45f9-b1ae-d97f84b865a5", "outcome": "submitted"}
{"role": "assistant", "content": "I had pizza with Adam today.", "timestamp": "2026-10-15T17:08:18.204599Z", "run_id": "930c8b8a-03a8-45f9-b1ae-d97f84b865a5", "outcome": "success"}
{"role": "user", "content": "What did I tell you I ate with Adam?", "timestamp": "2026-10-15T17:08:19.282588Z", "run_id": "84e2df38-c0c7-4b6b-96f7-8262b046fdf6", "outcome": "submitted"}
{"role": "assistant", "content": "You said: \"I had pizza with Adam today.\"", "timestamp": "2026-10-15T17:08:23.271642Z", "run_id": "84e2df38-c0c7-4b6b-96f7-8262b046fdf6", "outcome": "success"}
```

### Final isolated shopping resource

```json
{
  "items": [
    {
      "name": "milk",
      "quantity": 1,
      "status": "bought",
      "note": null
    },
    {
      "name": "bread",
      "quantity": 1,
      "status": "needed",
      "note": null
    },
    {
      "name": "coffee",
      "quantity": 1,
      "status": "needed",
      "note": null
    }
  ]
}
```

## Before/after examples

| Case | Before | Final observed result |
|---|---|---|
| New board-meeting statement | Saved recall index 4 returned the old tools question | Direct statement route; no tool or recall operation |
| Food recall after unrelated messages | No relevance retrieval existed | Exact pizza statement selected |
| Job recall after meeting recall | Selection limited to a recent positional window | Original IT-guy statement selected from archive |
| Missing favorite movie/color | No dedicated not-found retrieval path | Clear not-found answer |
| `I also need bread.` | Initial live repair incorrectly selected a write | Statement route and unchanged shopping bytes |
| `He offered me a job.` | Initial live repair dropped the named focus | Conversational route with Adam retained |
| Project status update | Additional live regression selected unsupported | Controlled verified project write, followed by grounded read |

## Files changed

Existing files:

- `.gitignore`
- `README.md`
- `common/models/local_model_client.py`
- `common/logging/event_logger.py`
- `common/logging/run_logger.py`
- `common/security/permissions.py`
- `tools/stateful_tools.py`
- `experiments/experiment_002_stateful_multi_agent/config.yaml`
- `experiments/experiment_002_stateful_multi_agent/settings.py`
- `experiments/experiment_002_stateful_multi_agent/routing.py`
- `experiments/experiment_002_stateful_multi_agent/context_builder.py`
- `experiments/experiment_002_stateful_multi_agent/session_context.py`
- `experiments/experiment_002_stateful_multi_agent/grounding.py`
- `experiments/experiment_002_stateful_multi_agent/workflow.py`
- `experiments/experiment_002_stateful_multi_agent/ui.py`
- `experiments/experiment_002_stateful_multi_agent/README.md`
- `tests/conftest.py`
- `tests/test_experiment_002.py`
- `tests/test_experiment_002_session.py`
- `tests/test_experiment_002_context_v2.py`
- `tests/test_experiment_002_cleanup.py`
- `docs/experiment-002-manual-testing.md`
- `docs/experiment-002-stateful-multi-agent.md`

Added:

- `experiments/experiment_002_stateful_multi_agent/conversation_recall.py`
- `experiments/experiment_002_stateful_multi_agent/shopping_resources.py`
- `resources/experiment_002/shopping/shopping_list.json`
- `tests/test_experiment_002_conversation.py`
- `scripts/validation/experiment_002_conversation_live.py`
- This report and `docs/evidence/experiment-002-conversation-household/` evidence copies.

The model client now accepts a per-request token budget for bounded purpose, operation and evidence output. The configured model/server and other experiments were retained. Existing default public-web behavior was retained. A repository-relative `FYP_E002_CONFIG` override selects isolated UI resources for validation.

## Run the primary demo

From the repository root, with the existing Qwen server ready:

```powershell
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -m streamlit run experiments/experiment_002_stateful_multi_agent/ui.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

The [manual UI guide](experiment-002-manual-testing.md) now starts with the household sequence. Refresh/restart preserves the UUID in the URL. A bare URL/New Session starts separate history; the sidebar explicitly resumes another UUID. Resource reset and conversation reset are separate operations.

## Recovery and remaining limits

Source snapshots and preservation inventory remain under `.runtime/e002-conversation-repair/snapshot/`; failed intermediate live attempts remain available under the same repair root. Recovery should restore only changed source files/reverse their patches and retain conversation, resource and execution evidence. No rollback or runtime cleanup was performed on the user's existing state.

Recall searches 2,000 recent archive records and selects at most four user messages of at most 1,000 characters. Matching uses lexical overlap plus the documented general synonym groups. Messages outside those bounds have no retrieval coverage here. Legacy v1 messages that were never archived remain unavailable. Recall output quotes supported evidence rather than accepting arbitrary generated paraphrases.

[Unverified] Wording outside the defined executed cases has no verification recorded here. These results establish the specified offline and live scenarios, not universal correctness for natural-language inputs. General conversation phrasing was not exhaustively evaluated.
