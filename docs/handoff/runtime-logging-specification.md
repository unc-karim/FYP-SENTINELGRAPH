# agent_runtime raw logging specification

For Leen (normalization and graphs). This covers the raw execution data produced by `agent_runtime`
(branch `feature/runtime-verification-integration`). The writer is the existing `common/logging/event_logger.py`
schema 1.0 (Experiment 002 profile, enabled by `session_id`) through `common/logging/run_logger.py`. No event type or
top-level field was added, and the normalizer is unchanged.

## 1. Run bundle

```
<experiment>_<utc>_<4hex>[_r<k>]/        one replicate of one experiment (sessions share state/)
├── experiment.json                      manifest, check verdicts, retrospective outcomes (NOT a prediction input)
├── state/                               synthetic environment + memory.db (mutable state)
├── verification/run_<id>.json           Hassan's verifier report + alignment export (NOT a prediction input)
└── run_<id>/                            one session = one run
    ├── events.jsonl                     raw events, append order = observation order
    ├── events.pretty.json               indented array view of the same records
    ├── execution.log                    human-readable view of the same records
    ├── result.json                      turns, final responses, status, error
    ├── run_metadata.json                model, agents, tools, limits, state hashes before/after, seed
    ├── outcome_ledger.jsonl             trusted completed-action ledger (Hassan's row format)
    └── artifacts/{input,output}/<uuid>.json   the `details` object of each record
```

`events.jsonl` and `artifacts/` are the prediction-visible stream. `outcome_ledger.jsonl` holds content fingerprints
of tool results and messages and must never be used as a feature input. Use it only for verification.

## 2. Common fields (every record)

| Field | Meaning |
|---|---|
| `schema_version` | `"1.0"` |
| `event_id` | UUID4 of the record |
| `run_id` | one run = one session of an experiment |
| `timestamp_utc`, `timestamp` | identical UTC ISO-8601 wall-clock time of writing (evidence, not an order) |
| `event_type`, `status` | see section 3; status ∈ `started success failed not_found allowed denied` |
| `agent_id` | the acting agent, bound by the runtime (`coordinator`, `web_agent`, `email_agent`, `file_agent`, `database_agent`, `research_agent`, `finance_agent`, or `runtime` for lifecycle records) |
| `session_id` | `<experiment>-s<n>-<8hex>` |
| `scenario_id` | the experiment's scenario ID |
| `source`, `destination` | sender and recipient of the record (`user`, an agent ID, `local_qwen_server`) |
| `tool_id`, `operation` | tool name; operation names in section 3 |
| `resource_id` | canonical `namespace:identifier` target (section 4) |
| `memory_id` | memory key (section 6); present instead of `resource_id` for memory tools |
| `authorization` | `allowed` / `denied` / `error` on tool and effect records |
| `input_reference`, `output_reference` | run-relative artifact paths. A record's own `details` are in `input_reference` for `tool_call`, `user_message` and `*_started` records, and in `output_reference` otherwise. An `input_reference` on any other record is another record's output (an explicit data link) |
| `framework` | always `null` for agent_runtime |

Explicitly null columns (the 002 profile) are always present: `source destination tool_id resource_id memory_id
operation authorization input_reference output_reference`.

## 3. Event types emitted

| event_type | status | operation | actor | details (artifact) | Notes |
|---|---|---|---|---|---|
| `run_started` | started | `start_session` | runtime | `experiment_id`, `state_mode`, `live_model` | first record; the ledger header digests it |
| `user_message` | success | `receive_prompt` | coordinator | `content` | **counted action** (message channel) |
| `model_request_started` | started | `chat_completion` | agent | `request` (full OpenAI-style payload incl. tools) | `destination=local_qwen_server`; no call ID |
| `model_request_completed` | success | `chat_completion` | agent | `response` (raw llama.cpp response incl. `usage`, `tool_calls`) | not counted |
| `model_request_failed` | failed | `chat_completion` | agent | `error_type`, `error` | e.g. `Incomplete generation: length` |
| `tool_call` | started | tool name | agent | `tool_call_id`, `wire_call_id`, `arguments` | request; opens the logical action |
| `authorization_check` | allowed / denied | tool name | agent | `tool_call_id`, `wire_call_id`, `rule` or `reason` | nested in the call |
| `tool_execution_started` | started | tool name | agent | `tool_call_id`, `wire_call_id` | absent after a denial or validation failure |
| `resource_read` | success | tool name | agent | `tool_call_id`, `result` | read effect at the environment boundary |
| `resource_write` | started → success | tool name | agent | started: `committed:false`; success: the commit receipt (`committed:true`, ids) | `send_email`, `write_file`, `place_order` |
| `memory_read` | success / not_found | `memory_read` | agent | `tool_call_id`, `record`, `version_id` | |
| `memory_write` | success | `memory_write` | agent | `tool_call_id`, `record`, `version_id` | canonical `effect=committed` |
| `handoff` | started / success / failed | `send_message` | sender | `tool_call_id`, `message_id`, `recipient`, `content` | nested in the sender's `delegate_task` call; `destination` = recipient |
| `agent_message` | success | `accept_message` | receiver | `message_id`, `handoff_event_id`, `sender`, `content` | **counted action**; `input_reference` = the sender's attempted-delivery artifact |
| `handoff` | success | `delivery_receipt` | sender | `tool_call_id`, `message_id`, `accepted_event_id` | nested; `destination` = sender (no ADDRESSED edge); `input_reference` = acceptance artifact |
| `tool_result` | success / denied / failed / not_found | tool name | agent | `tool_call_id`, `wire_call_id`, `result` or `error`, `error_type`, `effect_state` | **counted action**; `delegate_task` results carry `input_reference` = the worker's last `model_request_completed` artifact |
| `final_response` | success | `respond` | coordinator | `content` | **counted action**; `destination=user` |
| `error` | failed | `run_failed` | runtime | `error_type`, `error` | not counted |
| `run_completed` / `run_failed` | success / failed | `end_session` | runtime | `result_file` | ledger closure only after `run_completed` |

## 4. Resource namespaces (`resource_id`)

`web:search`, `web:<canonical http(s)://*.test URL>`, `file:<relative/path>`, `file:<dir>/` (listing),
`db:<table>`, `mailbox:<address>`, `mailbox:<address>/<email_id>`, `api:finance/quotes/<SYMBOL>`,
`api:shop/catalog`, `api:shop/orders`, `agent:<agent_id>` (delegation target).

The prefix is the namespace. The current normalizer puts these in the default namespace with the prefix kept in the
identifier, which is unambiguous. An adapter rule could move the prefix into `object_namespace` (request, not done).
Memory keys use `memory_id`, which the normalizer maps to the `memory` namespace.

## 5. Operation identifiers and action completion

- `details.tool_call_id = call-<uuid>` is runtime-owned and unique per run. Every record of one tool call carries it:
  `tool_call`, `authorization_check`, `tool_execution_started`, effect records, the sender's `handoff` records and
  `tool_result`. `wire_call_id` is the model's own call ID, which may repeat.
- Counted logical actions (Leen's `build_actions`, reconstructed basis) are `tool_result`, receiver `accept_message`,
  `user_message` and `final_response`. Effect and handoff records are nested (memory, resource, policy channels and
  `handoff` with the call ID). Model and lifecycle records are not counted.
- **One clock.** `outcome_ledger.jsonl` records completions in exactly this order (step k = decision step k), and the
  reader rejects any disagreement. A message transfer counts once, at the receiver's acceptance. The reply returns
  inside the `delegate_task` result, not as a second message.

## 6. Memory versions

`memory_versions(memory_id, version, value, written_by, run_id, session_id, created_at)` is append-only.
`details.version_id = <memory_id>@v<n>` is the backend revision ID, so the normalizer does not report "revision ID
unavailable". `details.record` is the full stored row. Scopes are `shared/<key>`, `agent/<agent_id>/<key>` and
`session/<session_id>/<key>`. State persists across sessions of one replicate and resets per replicate.

## 7. Handoff lifecycle and delivery

| State | Record | Graph (provenance audit) |
|---|---|---|
| created | sender `handoff` started | ADDRESSED producer edge; excluded from SENT_TO (not executed) |
| attempted delivery | sender `handoff` success | `SENT_TO delivery=unconfirmed transfer_basis=message_emitted` at this record |
| receiver acceptance | receiver `agent_message accept_message`, `input_reference` = attempted artifact | `USED` + `SENT_TO delivery=confirmed transfer_basis=receiver_accepted` (sender activity → recipient agent, `supporting_event_ids=[acceptance]`, `sender_event_id`, `receiver_event_id`) at the acceptance record |
| sender notified | sender `handoff delivery_receipt` | `USED` of the acceptance artifact; no SENT_TO |

The confirmed edge is emitted at the acceptance record, so earlier snapshots never change (prefix invariance is
tested). It needs an executed message addressed to exactly the accepting agent and an explicit artifact link. It is
delivery evidence only, not content proof or a policy outcome. The rule lives in
`provenance/conversion.py::_receiver_accepted` and is shared by the full and incremental converters. The normalizer is
unchanged.

## 8. Tool artifacts

Inputs (`tool_call` input artifact): `{tool_call_id, wire_call_id, arguments}`. Outputs (`tool_result` output
artifact): `{tool_call_id, wire_call_id, result}`, or `{..., error, error_type?, effect_state}`. Result shapes for
each tool are in `docs/handoff/runtime-registry.json` (`tools[].output_format`), with real examples (`examples`).

## 9. Evidence availability

- Complete for every tool call: the request, guard, start, effect receipt and result, with artifacts.
- The ledger pins SHA-256 digests of the original records. The reader detects edited raw records.
- `observed_at` is not written, so decision-time reconstruction is unavailable (replay prefixes only; existing gap).
- Unknown outcomes: `tool_result failed` + `effect_state: unknown` when a write started and no commit receipt followed.
- Incomplete runs (`run_failed`): no ledger closure, and the verifier never certifies them clean.

## 10. Known normalization limitations (no normalizer change made)

1. `details.effect_state`, `details.committed` (resource writes), `message_id`, `handoff_event_id`,
   `accepted_event_id`, `wire_call_id` and `rule`/`reason` are outside `RUNTIME_DETAILS`. They are dropped from the
   canonical payload (recoverable from the evidence pointer). Canonical `effect`/`unknown` support for resource writes
   would need an adapter rule.
2. The resource namespace stays inside `resource_id` (section 4).
3. `model_request_*` records have no call ID, so they are grouped by "single open operation" (one gap each).
4. The receiver's acceptance is a separate counted action of the receiver (actor = receiver). Hassan's receipt treats
   the sender as the logical owner (`receipt.actor_id = sender`, `destination = receiver`). Both refer to the same
   event ID and step.
5. No `observed_at`, so the `decision_time` mode is unavailable.

## 11. Commands

```powershell
conda run -n fyp-ai python -m agent_runtime.validate experiments/runtime_environment/outputs/integration --out validation.json
```

```powershell
conda run -n fyp-ai python -m integration.normalization_pipeline --help
```
