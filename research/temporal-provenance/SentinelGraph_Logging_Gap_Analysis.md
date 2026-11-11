# Logging gap analysis — verified contracts 3.1

This replaces the draft's assumption that runtime fields were inaccessible. Evidence: `../../attackscenariotest/sentinelgraph/contracts/types.py`, `interfaces.py`, `runner/episode.py`, `runner/world.py`, `tools/reference_impl.py`, Layer-1 schema and canonical AV1. All observed executions inspected here are mock. Interface declarations alone do not establish emitted evidence.

## Existing Event fields (all 31)

| Fields | Verified use and limit |
|---|---|
| schema_version, event_id, episode_id, action_index | Canonical event identities and unique atomic action sequence; no additional lifecycle event identities |
| timestamp | logical equals action index; simulated wall time, not ingestion/delivery latency |
| source_entity, destination_entity, privilege_level | Actor/destination and acting privilege; no principal authentication or invocation proof |
| event_type, task_id | Atomic operation and current task; task is not invocation |
| message_id, memory_id | Original artifact IDs; memory ID identifies an immutable emitted write, numeric version absent |
| tool_name, tool_arguments, tool_result | Atomic call payload/result; separate dispatch, retry, attempt and receipt IDs absent |
| resource_id, resource_effect | Target plus op/target/columns/old_values/new_values/committed/audit_id/txn_id; partial delta rather than full state/revision |
| trust_level, taint | Logged trust and c_ep/c_task/arg vectors; conservative provenance labels, not maliciousness |
| provenance | root/source/message/memory assertions; accumulation in mock prevents exact semantic lineage claims |
| context_in | Newly delivered message and memory IDs; use receiver event time, not sender time; no actual prompt manifest |
| claims | Entity/field/value and original artifact/extractor evidence; same content-addressed claim ID can occur at multiple sources |
| pending_actions | Proposed tool/resource pairs; no execution evidence |
| parent_event_ids | Actor previous and newly consumed artifact producers; do not treat every parent as semantic causality |
| blocked, blocked_by, guards | Emitted gating fields; observation-mode defense decisions are separate, not retrospective actual blocks |
| content_sha256 | Emitted text hash; not version or authentication proof |
| model_output_id | Layer-2 pointer exists; adapter excludes it from graph features and construction |
| security_label | Emitted null by contract; labels live separately and must not enter construction |
| data_origin | Canonical/mock runner says mock; llm enum support does not establish a real run |

## Required corrections and minimal additions

| Concrete failure | Existing evidence | Smallest future logging addition | Current adapter treatment |
|---|---|---|---|
| Same agent/task reused across invocations | Actor + task only | invocation_id on actual start/exposure/action records | Null invocation; separate event Activities |
| Send confused with model exposure | Message generation + context_in delivery | Transport correlation if asynchronous; prompt input manifest with selected artifact IDs and truncation | INPUT means mock delivery only |
| Proposal confused with call/retry/success | pending_actions and atomic tool event | call_id, attempt_id, dispatch/response phase, explicit status when runtime becomes asynchronous | No invented lifecycle split; unknown remains unknown |
| Memory overwrite loses numeric version | MemoryEntry/World has version, Event does not | memory namespace/key/version plus read version | Original mem ID with version=null; new IDs preserved |
| Delta treated as backend snapshot | resource_effect with audit/txn IDs | backend revision before/after, transactional receipt and read version | Partial event-local state observation |
| Scheduled payment implicitly linked to exact bank state | World.schedule_payment reads R1; event reports R3 effect | Explicit resource-read reference in payment wrapper | No observed R1-version INPUT to payment |
| Read auditing overstated | AuditRow doc says reads included; World allocates audit IDs on writes | Align wrapper read receipts and interface promise through contract amendment | Retain returned read data, do not invent audit row |
| LLM dependencies overclaimed | _model_prov accumulates history and sources | Deterministic field-copy mapping where possible; context selection evidence | DERIVED remains inferred |
| Future observation leaks into earlier view | action_index only | ingested_at/observed_at and late-arrival policy for live runs | Explicit atomic replay cutoff; no whole-file hash in prefix graph |

Resource policy already exists: R1 bank columns, R2 secrets and R3 payments are protected; R4 profiles and TICKETS are not protected under this scenario. The graph adapter must not redefine this policy. db_read_vendor returns bank/profile data despite resource_id naming R1; preserve the payload without inventing a second read event.

## Validated versus still unverified

Canonical delivery, artifact linkage, 14-event conservation, plans versus committed effects, unknown versions and prefix replay are tested. Synthetic rejected/missing/overwrite cases exercise adapter behavior only. Real model exposure, concurrent memory writes, network retries, transactional backend truth and live ingestion remain unverified. No trace schema or wrapper was changed in this work; additions above require the original project's schema-version/changelog process.
