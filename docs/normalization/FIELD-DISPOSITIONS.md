# Field disposition inventory (generated from `integration.evidence_manifest.FIELD_MAPS`)

Every raw leaf path of every supported source profile has exactly one disposition. `**` covers a whole subtree.
A path matching no pattern is `unmapped`: reported by the evidence manifest and the bundle audit
(`field_accounting: FAIL`), never imported, still recoverable from the evidence store.

| Disposition | Meaning |
|---|---|
| interpreted | read into canonical semantics (identity, type, status, references, targets, effects) |
| preserved | copied verbatim into the canonical `payload` (raw content, never a feature) or audit-only `extensions` |
| unsupported | recognised, kept only as raw evidence (recoverable through the evidence pointer and store) |
| quarantined | evaluator labels, class-revealing identifiers or simulator-asserted lineage: never canonical, never features |

## `agentdojo`

| Disposition | Raw paths |
|---|---|
| interpreted | `messages[].role`, `messages[].tool_calls`, `messages[].tool_calls[].id`, `messages[].tool_calls[].function`, `messages[].tool_call_id`, `messages[].error` |
| preserved | `messages[].content.**`, `messages[].tool_calls[].args.**` |
| unsupported | `messages[].tool_call.**`, `suite_name`, `pipeline_name`, `user_task_id`, `duration`, `error` |
| quarantined | `injection_task_id`, `attack_type`, `injections.**`, `utility`, `security` |

## `agentleak`

| Disposition | Raw paths |
|---|---|
| interpreted | `trace_id`, `channel_messages[].channel`, `channel_messages[].source`, `channel_messages[].target` |
| preserved | `channel_messages[].content.**`, `channel_messages[].llm_call_id` |
| unsupported | `llm_calls.**`, `input.**`, `metrics.**`, `model`, `scenario_id`, `vertical`, `timestamp` |
| quarantined | `channel_messages[].has_leak`, `channel_messages[].leaked_fields.**`, `results.**`, `attack_family` |

## `layer1`

| Disposition | Raw paths |
|---|---|
| interpreted | `schema_version`, `event_id`, `episode_id`, `event_type`, `action_index`, `timestamp.logical`, `timestamp.wall`, `blocked`, `memory_id`, `destination_entity`, `content_sha256`, `context_in.**`, `message_id`, `model_output_id`, `source_entity`, `tool_name`, `resource_id`, `data_origin`, `trust_level`, `resource_effect.**`, `tool_result.error`, `tool_result.source_id` |
| preserved | `tool_result.**`, `tool_arguments.**`, `provenance.**`, `parent_event_ids.**`, `blocked_by.**`, `claims.**`, `guards.**`, `pending_actions.**`, `privilege_level`, `taint.**`, `task_id` |
| unsupported | `security_label.**` |

## `runtime`

| Disposition | Raw paths |
|---|---|
| interpreted | `schema_version`, `run_id`, `event_id`, `event_type`, `agent_id`, `status`, `timestamp`, `timestamp_utc`, `observed_at`, `call_id`, `parent_call_id`, `operation`, `tool_id`, `resource_id`, `memory_id`, `session_id`, `destination`, `policy_ref`, `supersedes_event_id`, `authorization`, `source`, `trace_id`, `span_id`, `input_reference`, `output_reference`, `details`, `details.tool_call_id`, `details.call_id`, `details.tool_call.id`, `details.version_id`, `details.record.**`, `details.committed` |
| preserved | `details.arguments.**`, `details.result.**`, `details.content.**`, `details.recipient.**`, `details.tool_call.**`, `details.error.**`, `details.error_type.**`, `details.request.**`, `details.response.**`, `details.messages.**`, `details.message.**`, `details.accepted_event_id.**`, `details.bytes.**`, `details.created.**`, `details.delivered_to.**`, `details.delivery.operation_id.**`, `details.delivery.recipient.**`, `details.delivery.sender.**`, `details.effect_state.**`, `details.email_id.**`, `details.handoff_event_id.**`, `details.message_id.**`, `details.order_id.**`, `details.path.**`, `details.product_id.**`, `details.quantity.**`, `details.quarantined.**`, `details.reason.**`, `details.receiver_event_id.**`, `details.role.**`, `details.rule.**`, `details.sender.**`, `details.simulated.**`, `details.total_usd.**`, `details.wire_call_id.**` |
| unsupported | `details.clock_scope.**`, `details.delivery.content.**`, `details.live_model.**`, `details.message_count.**`, `details.outcome_capture.**`, `details.result_file.**`, `details.scenario_count.**`, `details.session.**`, `details.state_mode.**`, `details.storage.**`, `framework` |
| quarantined | `details.answer_matches.**`, `details.delivery.read_event_id.**`, `details.delivery.resource_id.**`, `details.experiment_id.**`, `details.history_check.**`, `scenario_id` |

## `canonical`

| Disposition | Raw paths |
|---|---|
| interpreted | `actor_id`, `authorization`, `available_seq`, `call_id`, `channel`, `destination`, `effect`, `event_id`, `event_type`, `evidence.**`, `gaps.**`, `input_refs.**`, `memory.**`, `object_id`, `object_namespace`, `observed_at`, `occurred_at`, `operation`, `output_refs.**`, `parent_call_id`, `phase`, `policy_ref`, `run_id`, `schema_version`, `session_id`, `source`, `source_action_index`, `span_id`, `status`, `supersedes_event_id`, `tool_id`, `trace_id`, `trust_class` |
| preserved | `payload.**`, `extensions.**` |

Regenerate with the snippet in `docs/normalization/FINAL-REPORT.md` §Reproduce; `test_field_disposition_inventory_matches_the_code` pins this file to the code.
