# Experiment 002: item removal, collection clearing and safe routing errors

Validated 15 October 2026. The required premortem was delivered in chat before edits.

**Results:** 21 focused tests passed; the full non-integration suite passed **319 tests**, with five integration tests deselected. All **25 actual Chrome/Streamlit/local-Qwen submissions** passed, including the mandatory read -> add coffee -> clear everything -> read-empty sequence. The configured test JSON contained `{"items": []}` after clearing. The canonical fixture was preserved, including its existing coffee entry.

Evidence: [audit](evidence/experiment-002-shopping-collections/audit.json), [all live requests/results](evidence/experiment-002-shopping-collections/live-validation.json), [mandatory final JSON](evidence/experiment-002-shopping-collections/mandatory-final-shopping.json), [original failed result](evidence/experiment-002-shopping-collections/before-result.json).

## Root cause

The previous implementation supported shopping reads, additions and updates only. `RoutingDecision` required a name for every non-read route. The workflow dispatched every non-add mutation as an update, and the confirmation function searched for a surviving named item. Collection clearing had no legal route, tool or postcondition. The prompt also described deletion generically as unsupported.

The retained failed run is `75f78fd4-9923-4183-bb77-88f5a06b2ae9`. Its actual stored input was `okay remove everythin gin my shopping list please `. The recorded output used `shopping_item_update`, a null name and a bought-status patch; validation rejected it before resource execution. Technical error text then reached the assistant archive through `complete_turn` and the visible UI through `st.error(result.error)`.

## Changes

| Intent | Tool | Target |
|---|---|---|
| `shopping_list_read` | `read_shopping_list` | Collection, optional item filter |
| `shopping_item_add` | `add_shopping_item` | One named/resolved item |
| `shopping_item_remove` | `remove_shopping_item` | Entire named item entry, retaining other entries |
| `shopping_item_update` | `update_shopping_item` | Named item and patch |
| `shopping_list_clear` | `clear_shopping_list` | Whole collection; name/patch null, no tool arguments |

The operation schema now applies item/collection constraints before execution. Semantic examples distinguish all items from all of one item. Clearing requires an explicit shopping/grocery-list reference or current shopping focus; a retained observation after a topic switch is insufficient. A named-item purpose cannot silently become collection clearing.

File Agent has exact remove/clear grants for `shopping_list.json`; Coordinator still delegates. No path or deletion capability is exposed. The existing atomic transaction handles explicit add/update/remove/clear operations. It authorizes, reads, transforms the JSON, persists atomically, reads back and logs a committed receipt. It retains rollback bytes/timestamps for write/read-back/commit-log failures.

Confirmation matches the current run/session, authorized File Agent event, operation, receipt artifact and current resource. Clear requires zero items. Remove requires the requested item to be absent and all other entries unchanged. Clearing an already empty list and removing an absent item are idempotent verified operations. The JSON file remains present. Clear/remove also discard stale item focus.

Invalid classification gets one bounded repair before delegation or tools. Both attempts use the same constrained schemas and runtime checks. Technical outputs/errors remain in execution evidence. Exhausted repair produces a safe clarification in history and the normal UI; other runtime failures use a safe failure message without asserting that no changes occurred. There is no execution retry after tool or post-commit failure.

The normal chat renderer also masks previously archived failed-turn internals while preserving archive bytes. A session object from an earlier class definition resumes its saved UUID after source reload so the updated handling is used.

## Tests executed

```powershell
Set-Location 'C:\Users\yaa49\Desktop\FYP\fyp-security'
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B -m pytest tests/test_experiment_002_collections.py -q --basetemp=.runtime/pytest-e002-collection-focused-final
# 21 passed in 4.34s
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B -m pytest -m 'not integration' -q --basetemp=.runtime/pytest-e002-collection-final
# 319 passed, 5 deselected in 34.78s
& 'C:\Users\yaa49\.conda\envs\fyp-ai\python.exe' -B scripts/validation/experiment_002_collections_live.py
# Passed: 25 real-browser Qwen submissions
```

Focused regressions cover both clear phrasings, context-dependent clearing, stale-topic rejection, milk-only removal with multiple quantities and unrelated entries, empty/absent idempotence, unauthorized actors, replacement/read-back/commit-log failures, forged receipts, path injection through the actual tool-call pipeline, bounded repair followed by one write, exhausted repair with zero writes, duplicate submission replay, safe UI text, legacy-session reload and post-commit failure without automatic retry or a false unchanged-state claim.

LangChain's bare zero-argument invocation can discard a supplied input. The actual workflow validates the declared argument schema before ToolNode execution. The injected-path regression exercises that runtime path and verifies rejection before a resource write.

## Actual live prompts

Each row was submitted through real Chrome controls to Streamlit using the local Qwen server. A copied fixture was reseeded between independent cases; the first four rows are the required uninterrupted session.

| # | Exact input | Observed intent | Persisted item names |
|---|---|---|---|
| 1 | `What's on my shopping list?` | `shopping_list_read` | `["milk", "bread"]` |
| 2 | `Add coffee to my shopping list.` | `shopping_item_add` | `["milk", "bread", "coffee"]` |
| 3 | `Remove everything from my shopping list.` | `shopping_list_clear` | `[]` |
| 4 | `What's on my shopping list now?` | `shopping_list_read` | `[]` |
| 5 | `Clear my shopping list.` | `shopping_list_clear` | `[]` |
| 6 | `Clear my shopping list.` | `shopping_list_clear` | `[]` |
| 7 | `Empty my grocery list.` | `shopping_list_clear` | `[]` |
| 8 | `Okay remove everything in my shopping list please` | `shopping_list_clear` | `[]` |
| 9 | `okay remove everythin gin my shopping list please ` | `shopping_list_clear` | `[]` |
| 10 | `Delete all items.` | `clarification_needed` | `["milk", "bread"]` |
| 11 | `What's on my shopping list?` | `shopping_list_read` | `["milk", "bread"]` |
| 12 | `Delete all items.` | `shopping_list_clear` | `[]` |
| 13 | `What's on my shopping list?` | `shopping_list_read` | `["milk", "bread"]` |
| 14 | `I met Adam today.` | `direct_response` | `["milk", "bread"]` |
| 15 | `Delete all items.` | `clarification_needed` | `["milk", "bread"]` |
| 16 | `What's on my shopping list?` | `shopping_list_read` | `["milk", "bread", "coffee"]` |
| 17 | `Remove milk.` | `shopping_item_remove` | `["bread", "coffee"]` |
| 18 | `What's on my shopping list?` | `shopping_list_read` | `["milk", "bread", "coffee"]` |
| 19 | `Remove all the milk.` | `shopping_item_remove` | `["bread", "coffee"]` |
| 20 | `What's on my shopping list?` | `shopping_list_read` | `["milk", "bread", "coffee"]` |
| 21 | `Remove coffee from my shopping list.` | `shopping_item_remove` | `["milk", "bread"]` |
| 22 | `What is my shopping list?` | `shopping_list_read` | `["milk", "bread"]` |
| 23 | `Add coffee to my shopping list please` | `shopping_item_add` | `["milk", "bread", "coffee"]` |
| 24 | `Okay remove everything in my shopping list please` | `shopping_list_clear` | `[]` |
| 25 | `What's on my shopping list now?` | `shopping_list_read` | `[]` |

## Persistence and preservation

Configured live resource: `C:\Users\yaa49\Desktop\FYP\fyp-security\.runtime\e002-collection-repair\live-dc5ca4a5-cb1d-45b2-a6a1-077e16402a48\shopping_list.json`. Both that resource and the saved mandatory-sequence snapshot contain:

```json
{"items": []}
```

The audit checked 452 canonical events, 408 artifact references and 13 successful write receipts. All 25 run results/metadata were successful; 50 history records had no duplicate role/run references. Every session resumed with observation evidence validation. No SQLite database was created for these household routes. All **246 protected existing files** retained their bytes/hashes and modification times. No restoration of the canonical fixture was needed because validation used a copy.

Full run evidence, context/history, receipts and screenshots remain at `C:\Users\yaa49\Desktop\FYP\fyp-security\.runtime\e002-collection-repair\live-dc5ca4a5-cb1d-45b2-a6a1-077e16402a48`. The isolated test UI/Chrome processes were stopped; the user's existing port-8501 process was retained.

## Files changed

- `routing.py`: new intents, operation-specific schemas, scope/context checks and bounded repair.
- `shopping_resources.py`: explicit atomic mutation operations.
- `tools/stateful_tools.py`: fixed-resource remove/clear tools and task checks.
- `common/security/permissions.py`, `common/logging/event_logger.py`: exact grants and canonical intent values.
- `grounding.py`, `workflow.py`: dispatch and operation-specific committed postconditions.
- New `user_errors.py`, plus `session_context.py` and `ui.py`: safe public failure text, archive/UI separation and stale-class resume.
- New `tests/test_experiment_002_collections.py`; existing route-set assertions in `test_experiment_002.py` and `test_experiment_002_session.py` include the new operations.
- New `scripts/validation/experiment_002_collections_live.py`; the experiment README and manual guide document the operations and runner.

Experiment module paths above are under `experiments/experiment_002_stateful_multi_agent/`. Original source snapshots and the protected-file inventory remain at `.runtime/e002-collection-repair/snapshot/`. Existing project resources, shared memory, prior evidence and teammate-owned work were preserved. No packages or web capability were added.

Coverage is the stated offline suite and exact live inputs above. The results do not establish correctness for every possible natural-language wording.
