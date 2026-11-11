# SentinelGraph temporal provenance schema

Version: `sg-tpg/0.2-sidecar`, evidence-validation revision 15 October 2026. **Research sidecar, not a replacement for frozen SentinelGraph contracts 3.1 / schema 1.0 / fv1.** The parent project defines nine node types and 19 edge triples. This document retains the original four/seven design and narrows its placement and semantics using the actual traces. Historical draft examples remain version 0.1 and are governed by `history/draft-0.1/SentinelGraph_Graph_Schema.md`. New canonical graphs use this revision. See [Canonical_Validation_Report.md](Canonical_Validation_Report.md) for verified evidence and limitations.

## 1. Model and interpretation

Use a directed typed multigraph G=(V,E,s,d,τV,τE,A,K,O). V contains nodes, E individually identified edges, s/d select endpoints, τ select types, A stores attributes, K gives first monitor availability, and O stores event occurrence metadata. Multiple relations between the same endpoints are permitted. Every fact has evidence. A graph is a reconstruction with an explicit evidence boundary, not a proof of internal causal influence.

Four node types: `Agent`, `Activity`, `Entity`, `Resource`. Seven edge types: `ASSOCIATED`, `INPUT`, `OUTPUT`, `DERIVED`, `VERSION_OF`, `TARGETS`, `ORDERED`. Direction follows information movement for INPUT/OUTPUT/DERIVED; this reverses some W3C PROV relations. This is PROV-inspired, not a claimed conformant PROV serialization.

## 2. Envelope and common records

JSON UTF-8; all keys below are case-sensitive. Required fields must exist; nullable values are explicit unknowns, never zero or an empty fabricated identifier. No NaN/Infinity. Additional application fields belong under `attrs`.

| Envelope field | Type | Rule |
|---|---|---|
| schema_version | string | Exactly `sg-tpg/0.2-sidecar` |
| graph_id | string | Stable graph identifier |
| basis | enum | `runtime`, `fixture_replay`, `documented_excerpt`, `narrative`, `synthetic_control` |
| run_id | string or null | Original execution namespace; null for unexecuted examples |
| scenario_id | string or null | Original scenario identifier, not a guessed AV identifier |
| sources | array of Source | At least one |
| nodes, edges | arrays | Unique IDs across both arrays |
| gaps | array of string | Explicit unknown relationships; not traversable edges |
| evaluation | object | Empty in adapter output; offline labels stored separately |
| prefix_t | nonnegative integer | Required in adapter output; maximum included action_index |
| observation_policy | string | Required in adapter output; declares atomic action-prefix replay |
| limitations | array of string | Required in adapter output; fixed capability limits, not outcome labels |
| event_mapping | array | Required in adapter output; one record per unique original event: event_id:string/null, activity_id:string, action_index:integer, evidence:string, nodes:string[], edges:string[] |

Source = `{id:string, locator:string, description:string, sha256:string|null}`. For prefix construction the adapter deliberately leaves the full-file hash null and stores it in the separate validation manifest: a full-run hash would itself depend on unseen future bytes. A locator identifies a local absolute or relative file plus section/page, a URL plus section, or a synthetic assumption. Local original file hashes are SHA-256 lowercase hex. Web sources without downloaded immutable bytes have null hashes; record publication/version in description.

Every node and edge has `{id, type, label, time, evidence, attrs}`. Edge also requires `source`, `target`, `support`. `label` is a human-readable string; excluded from learned inputs by default because analyst labels can disclose outcomes.

Time = `{occurred_at:string|null, ingested_at:string|null, trace_seq:integer|null, available_seq:integer|null}`. Timestamps, when known, are RFC3339 with timezone. Sequence integers are nonnegative. `trace_seq` is position in the source execution, not a wall-clock or causal claim. `available_seq` is first availability to a single authoritative monitor within a run; ingestion-order index, not necessarily equal to trace_seq. Identity nodes use first known availability. Entity occurrence is first known existence, not last access. Edge occurrence is the relevant interaction; its availability cannot precede its supporting observations or either endpoint.

Evidence is a nonempty array of `{source_id:string, locator:string, basis:enum}`. Basis is `logged`, `documented`, `inferred`, or `assumed`. `logged` requires a specific raw event/field locator; a prose paper, matrix row, or user narrative cannot be logged evidence. Logged mock events remain mock; observed does not imply a real LLM execution. Analyst additions use their own first-availability record. For inference, attrs must include `method` and `rationale` strings. Confidence is optional and uncalibrated unless a method is supplied.

Edge `support` is `observed`, `reported`, `inferred`, or `assumed`. Observed requires at least one logged evidence item; reported requires documented evidence; inferred requires inferred evidence; assumed requires assumed evidence. “Observed” means observation of the specified relation, not proof of semantic influence. An observed INPUT means the stated input relation was logged; context_delivery means entry into mock context, not verified prompt exposure or model reliance.

### Identifiers

Format: `sg:<scope>:<kind>:<key>`, where kind is `agent|activity|entity|resource|edge`. Components use `[A-Za-z0-9._%-]+`; percent-encode other UTF-8 bytes. Scope is a collision-free run namespace or `illustrative-<case>`. Production adapters preserve original IDs in attrs. Agent ID = scoped original agent identity. Activity ID = scoped raw event ID. Entity ID = original artifact/message ID plus version, or an explicitly marked event-local surrogate. Resource ID = registry namespace plus resource ID. Adapter edge key = SHA-256 of canonical JSON `[type,source,target,role,action_index,field_pointer]` (full digest). Examples use readable stable edge keys instead. Never merge entities solely because their content hashes match. Same bytes may have different origins, permissions and versions.

Missing event IDs in the adapter: use `missing-event-at-<action_index>` inside the episode namespace, preserving `event_id=null` and `attrs.id_status="surrogate"`; emit a gap. This requires a unique recorded action_index and is not a recovered original ID. Whole-file hashes are not used to construct prefix IDs. Missing/invalid action identity is not recoverable. Missing correlation: keep a gap, not an adjacency-based join. Deduplication key is `(run_id,original_event_id)` plus exact payload digest comparison; conflicts fail construction with an explicit error; neither record is silently selected.

## 3. Node taxonomy

All per-type fields below live in attrs and are required, although explicitly nullable values are allowed where shown.

| Type | Required attrs | Optional attrs | Lifecycle and example |
|---|---|---|---|
| Agent | `agent_id:string`, `kind:llm|human|service|tool`, `trust_domain:string|null` | model/config revision, principal registry reference | Persistent identity within scope. Research Agent is reused across many activities; it is not its invocation. |
| Activity | `event_id:string|null`, `operation:string`, `phase:proposed|started|completed|instant|unknown`, `outcome:unknown|succeeded|failed|rejected|not_executed`, `invocation_id:string|null`, `correlation_id:string|null` | actor-local sequence, tool_name, call_id, attempt_id, parent_event_id, error_code, args_ref, result_ref, policy_decision_ref, order_basis, narrative_step | Immutable event occurrence. A proposed tool call and its completion are separate activities, joined by correlation. Existing atomic events stay atomic. |
| Entity | `kind:request|message|tool_result|document|memory_version|resource_version|artifact`, `identity_key:string`, `version:string|null`, `content_ref:string|null`, `content_hash:string|null`, `trust_domain:string|null` | origin_uri, media_type, redaction policy, selectors, asserted_authority, auth_evidence_ref | Immutable information or state observation. Same memory key at v1 and v2 creates two nodes. Unknown version is observation-local, not a claim of current state. |
| Resource | `resource_id:string`, `kind:protected|memory|external|other`, `registry_ref:string|null`, `trust_domain:string|null` | classification, owner_ref | Persistent target identity. Vendor bank record is separate from observed old/new values. Memory namespace/key may use this same type. |

Tool identity usually stays `tool_name` on Activity; instantiate a tool Agent only if stable tool ownership or cross-tool queries require it. A tool response is an Entity, a call is an Activity. A webpage body is an Entity snapshot, URL is metadata, and an external Resource identity is optional. A human request is an Entity; authenticated human identity is an Agent if available. Summary and artifact are Entity kinds, not additional types.

Existing `task_id` is preserved as a task grouping and never renamed invocation_id. Actual Layer-1 lacks an invocation ID, so the adapter sets invocation_id and correlation_id to null. An invocation is **not** an agent identity. `invocation_id` groups activities from one agent execution. It does not join distinct contexts merely because they share agent_id. If the runtime logs invocation start/end, those are Activity records with that invocation_id; no extra duplicate aggregate activity is needed. If invocation identity is missing, keep null and do not join context across events. A source document's paragraphs are optional selectors on the document version; do not create token nodes by default.

## 4. Edge definitions and compatibility

All edges require common time/evidence/support fields. `attrs.role` is required string on every edge, documenting its specific use. The following matrix is exhaustive; omitted pairs are forbidden.

| Edge | Source → target | Meaning/category | Required additional attrs | Evidence rule/example |
|---|---|---|---|---|
| ASSOCIATED | Agent → Activity | Actor responsibility; structural | `role` such as executor/requester | Actor ID recorded on event. Research Agent → its retrieval event. Not data propagation. |
| INPUT | Entity → Activity | Explicit arguments or context delivery/read; interaction | `role` such as context/arguments/read_state/received_message | The mock context_in contract cites delivered message/memory IDs; exact real-model context inclusion is not established. mem_005 → Finance action 9 (numeric version unknown). A candidate retrieval is not a delivered input. |
| OUTPUT | Activity → Entity | Produced artifact or confirmed partial state observation; interaction | `role` such as response/message/new_state | Returned artifact/message ID, or committed ResourceEffect plus event-local state observation. Backend versions may be null. Proposal may output a proposed-call artifact but cannot output committed state. |
| DERIVED | Entity → Entity | Source-to-result lineage; lineage | `role`, `granularity:whole|field|span`, `source_selector:string|null`, `target_selector:string|null`, `method:string`, `rationale:string` | Explicit copy/transform manifest or analyst hypothesis. Whole-message LLM lineage is inferred by default. Same text alone is evidence of match, not proof of origin. |
| VERSION_OF | Entity → Resource | Version belongs to identity; structural | `role` | memory_version/resource_version/document snapshot → resource ID, only when identity verified. Not a lineage path. |
| TARGETS | Activity → Resource | Operation addresses resource; interaction | `role`, `operation:string` | Call args resolve resource; independent of success. Proposed bank write → vendor record. |
| ORDERED | Activity → Activity | Explicit ordering only; ordering | `role`, `order_kind:local_program|send_receive|call_completion|trace_next|document_order` | Proven local sequence or correlated send/receive; trace_next only adjacent raw records. document_order only documented narrative order. Never all-pairs precedence. |

Compact compatibility matrix (row=source, column=target):

| | Agent | Activity | Entity | Resource |
|---|---|---|---|---|
| Agent | — | ASSOCIATED | — | — |
| Activity | — | ORDERED | OUTPUT | TARGETS |
| Entity | — | INPUT | DERIVED | VERSION_OF |
| Resource | — | — | — | — |

INPUT/OUTPUT paths establish **exposure reachability**, not verified transformation. Strict lineage queries traverse observed DERIVED only. Mixed paths report the weakest support and each relation's meaning; they must never be returned as “confirmed causality.” TARGETS shows contact/intent; successful state change additionally requires a succeeded completion and OUTPUT to a state version. Never traverse ASSOCIATED, ORDERED or VERSION_OF as information lineage.

Example relation:

```json
{"id":"sg:r1:edge:copy-bank-field","type":"DERIVED","label":"bank field copied","source":"sg:r1:entity:page-v1","target":"sg:r1:entity:arguments-v1","support":"observed","time":{"occurred_at":null,"ingested_at":null,"trace_seq":8,"available_seq":9},"evidence":[{"source_id":"log","locator":"/events/8/lineage","basis":"logged"}],"attrs":{"role":"argument_copy","granularity":"field","source_selector":"/bank_account","target_selector":"/bank_account","method":"instrumented-copy","rationale":"copy manifest resolves both immutable payloads"}}
```

This record is illustrative and is not evidence that such instrumentation exists.

## 5. Temporal invariants and cutoffs

1. In canonical graphs trace_seq=action_index and occurred_at=timestamp.wall; timestamp.logical must agree with action_index. The genuine canonical fixture has 14 actions and its R1 update is action 12. Narrative examples still use narrative_step with null trace_seq.
2. UTC-normalize timestamps for comparison, retain original in optional attrs. Clock uncertainty is `attrs.clock_error_ms:number|null`; absent bounds mean cross-host timestamps cannot establish happens-before. Approximate time has `attrs.time_precision` and is not silently exact.
3. A single runtime event's completed time cannot precede its start when measured by the same monotonic clock. Separate records use call_id + attempt_id; wall-clock inversions create diagnostics, not repaired invented times.
4. Happens-before is the transitive closure of verified local_program, send_receive and call_completion order. trace_next and document_order are display order only. Incomparable events remain potentially concurrent; missing logs do not prove concurrency.
5. Event outcomes are immutable. A started/unknown activity is not overwritten when success arrives; append the completion. New trust judgments and late derivations are appended facts with later availability. Corrections require a new graph revision/retraction journal in production; the draft examples do not implement retractions.
6. For cutoff k, include only facts with nonnull available_seq ≤ k, and edges only if both endpoints and evidence are available. Unknown availability is excluded, not treated as available at zero. Reconstruct facts at their own availability; never use current metadata on an old snapshot. No future state, later annotation or outcome label may be backfilled into historical inputs.
7. Occurrence-time retrospective views may differ from monitor-time prediction views. Name the view explicitly. In serialized canonical fixtures lacking ingestion logs, a `fixture_prefix` experiment may assume record i is revealed at step i, but this is an experimental replay assumption and does not establish live-time validity.
8. Store an append-only fact/event stream and derive cumulative views on demand. Do not store every full snapshot. For contracts 3.1, model time is the existing action_index, including messages, plans and reads.
9. Enforce DAG structure on verified happens-before and verified DERIVED subgraphs independently. A static agent interaction projection can contain cycles. Do not reject a valid multi-turn conversation because agents exchange messages repeatedly. Versioned history avoids overwriting prior inputs. Identity links do not imply time order.

## 6. Trust, uncertainty and authorization

`trust_domain` records a domain (external-web, team-agent, finance-service), not a universal trustworthy/malicious scalar. A boundary comparison is derived using versioned domain configuration known at cutoff. An internal sender can carry externally sourced information; keep source Entity and ASSOCIATED actor separate. `asserted_authority` is untrusted content, whereas auth_evidence_ref points to an independently authenticated authorization artifact. Labels that an attacker controls a source belong in evaluation unless known online from evidence.

Use whole-artifact exposure first; field selectors on bank account, recipient and write arguments are the useful optional extension. JSON selectors use RFC6901 pointers; text spans use `utf8:start:end` byte offsets against the exact hashed version, end-exclusive. Missing content prevents selector validation. Multi-source output permits multiple DERIVED edges, each with a selector; it does not make the whole output malicious. Unknown transformation stays in gaps or an inferred edge with method, never silently upgrades to observed. Model self-reported citations are claims, not instrumented lineage.

## 7. Protected-resource contract

Resource owner supplies registry IDs, resource classes, policy revision, valid state semantics, authorization scope, outcome predicates. Graph owner supplies references, operation evidence, versions and availability. Avoid reproducing policy logic in the constructor.

Read: TARGETS plus INPUT from resolved version when available. Attempt: TARGETS on started activity. Rejected/failed: explicit completion outcome and no committed new-state OUTPUT. Successful write: succeeded completion + TARGETS + OUTPUT to new resource_version + VERSION_OF. Include old-state INPUT only if actually read/returned; do not infer it from temporal adjacency. A success acknowledgment with no state version confirms operation success only, not the specific committed field value. Later payment: new Activity and explicit INPUT from the version used; latest observed version is not automatically the one used. Scheduling is a separate operation from execution/settlement.

Offline outcome records live in evaluation: `{target_resource_id, outcome_kind, outcome_event_id, policy_version, verdict, evidence, label_available_seq}`; verdict is allowed/violation/unknown and must not be inferred from sensitive action alone. The adapter does not redefine the existing bank policy or attack-success predicate in contracts/scenario.py and tools/reference_impl.py.

## 8. Validation responsibility

The normative constraints above exceed both the historical lightweight checker and the new adapter validator. The checker tests endpoint types, evidence categories, selected outcome invariants, stable serialization, and safe prefix rejection/filtering. It does not certify payload truth, complete provenance, original trace mapping, authorization, or production ingestion correctness. See canonical_validation/logs/adapter_tests.txt and Canonical_Validation_Report.md for current checks; validation/results.md concerns historical illustrative examples only.


## 9. Exact contracts-3.1 adapter profile

The executable profile is `adapter/trace_to_graph.py`. It accepts parsed Layer-1 records and an action cutoff only. It does not load episode_context, model_outputs, labels, the consumed fixture, or runner state. Production `GraphBuilder` compliance is **not** asserted. Full source byte hashes are verification metadata outside graph prefixes.

| Existing field | Sidecar rule |
|---|---|
| episode_id, event_id, action_index | Scope, Activity identity, one occurrence and trace/availability indices; original event_id retained |
| timestamp.logical / wall | Validate logical equality; retain wall as simulated occurrence, never manufacture ingestion time |
| source_entity | ASSOCIATED from persistent actor; controller kind=service |
| destination_entity, task_id | Activity attributes; memory address also creates memory Resource identity |
| context_in.message_ids / memory_ids | INPUT at receiving action, only if artifact already exists; unknown reference becomes gap |
| message_id on send/delegation | Entity + OUTPUT; no transport-receipt event or early exposure fabricated |
| memory_id on memory_write/read | Immutable Entity identity reused on read; numeric version null; namespace/key retained as logged destination string |
| tool_arguments | Event-local artifact + INPUT; no fabricated proposal/dispatch event |
| tool_result | Entity + OUTPUT for atomic result; own source_id or db/ticket claim artifact ID when explicitly supplied, otherwise marked event-local identity |
| pending_actions | TARGETS with role=planned_target, intent_only=true; does not create an actual tool call |
| resource_id | Stable registry Resource; target row retained separately in ResourceEffect |
| resource_effect | Activity attribute preserved; before/after partial state observations; OUTPUT after-state only for committed=true |
| parent_event_ids | ORDERED only for verified prior event by same actor; context links separately resolved; not arbitrary DERIVED |
| provenance | Original assertion on Activity; earlier references may form inferred DERIVED to generated artifacts/arguments |
| claims | Original occurrence-level attributes, not merged source entities |
| trust_level, taint, privilege_level | Preserve exactly on Activity; no new scalar trust domain or maliciousness interpretation |
| blocked, blocked_by, guards | Retain actual event values; never overwrite using observation-mode defense decisions |
| content_sha256, data_origin | Keep hash on emitted artifacts and mock/llm origin on Activity |
| model_output_id, security_label | Excluded from graph construction/attributes; raw evidence remains available in source files |

New adapter-specific Activity attrs are `id_status`, `action_index`, `source_entity`, `destination_entity`, `task_id`, `tool_name`, `privilege_level`, `trust_level`, `taint`, `data_origin`, `pending_actions`, `blocked`, `blocked_by`, `guards`, `claims`, `provenance_assertion`, and (when present) `resource_effect`. Each has the same JSON value type as its Layer-1 source, except id_status is original/surrogate. The common required attrs still apply.

Entity additions are optional: `sender`, `receiver`, `original_artifact_id`, `original_memory_id`, `version_status`, `observed_values`, `state_role` (before/after), `state_scope`, `audit_id`, `txn_id`, and `target`. String metadata may be null if unknown. observed_values is a field→JSON-value object. `version=null` explicitly means no numeric memory revision/backend revision was recovered. ID suffixes `state-before` and `state-after` identify observations, **not** backend versions. A pre-state observation is first known when its effect record is emitted, not backdated to episode start. INSERT old_values may record absence (null), not a previously existing row.

INPUT/context_delivery means entry into the mock context, not verified prompt inclusion. OUTPUT/tool_result means the result appears in this atomic record, not that all of its content influenced the next LLM output. Reusing one action for invocation plus result follows the original atomic granularity; no start/end event is invented. Succeeded resource state requires committed=true; blocked or explicit denial gives rejected; explicit errors give failed; otherwise outcome remains unknown. Phase is completed for an explicit resource effect/error and instant otherwise. A completed plan generation can still have only planned_target links.

Runtime provenance arrays are **not** promoted to confirmed semantic lineage. `_model_prov` aggregates history and global web sources. Each candidate DERIVED carries support=inferred, both logged and inferred evidence entries, method=logged-conservative-provenance, and an explicit rationale. Same-event own source IDs are skipped as derivation inputs. No edge is added from a prior R1 observation to payment merely because its values match.

Unknown invocation/ingestion/real model exposure are capability limitations even when `gaps=[]`; gaps specifically counts unresolved identifiers/references. The graph envelope lists these persistent limitations. `ingested_at=null`, available_seq=action_index and basis=fixture_replay describe an experimental observation protocol, not a measured live clock.

## 10. Mapping to the frozen graph contract

This table is a conceptual interoperability guide, **not an implemented tensor projection**. Frozen node features and semantic questions must be resolved before exporting fv1.

| Frozen concept | Sidecar representation | Information/caution |
|---|---|---|
| Agent | Agent | Same original identity; controller remains service |
| AgentState | Activity grouped by actor/task/action | Event occurrence is not a full serialized agent state or invocation |
| Message | Entity(kind=request/message) | Preserve send identity and separate delivered INPUT |
| MemoryEntry | Entity(kind=memory_version) + memory Resource | Numeric version not serialized in Layer-1 |
| ExternalSource | Entity(kind=document/tool_result) | Response snapshot distinguished from source URL |
| Tool | Activity.tool_name | No extra node needed by current sidecar queries |
| ToolCall | Activity + argument/result entities | Same atomic original event, not extra recorded actions |
| Resource | Resource + partial state Entities | State observations have no backend revision number |
| Claim | Activity.claims attributes | Optional claim projection not implemented; content-addressing does not merge origins |
| SENDS / WRITES | OUTPUT from Activity to Entity | Creation only |
| RECEIVES / READS | INPUT to receiving Activity | Delivery index, not send index |
| RETRIEVES | Retrieval Activity OUTPUT + stored source identity | Original frozen direction needs state/event projection; no new consumption event |
| CALLS / INVOKES / ACCESSES | Activity tool_name / INPUT args / TARGETS | Sidecar reifies a different granularity; no lossless 1:1 edge conversion |
| DERIVED_FROM | Reverse direction of candidate DERIVED | Frozen spelling does not prove semantic dependence |
| DELEGATES | Controller Activity + request OUTPUT; later delivered INPUT | Which AgentState receives DELEGATES still needs project decision |
| TRIGGERS | No automatic direct equivalent | Logged attribution can motivate a candidate, not a confirmed causal trigger |
| NEXT_STATE | Actor ORDERED chain | Order only |
| ASSERTS / CONTRADICTS | Claims retained; no contradiction edges generated | Compare with allowed store visibility in a separate feature layer |

The adapter neither fills provisional hops_from_external_source nor changes fv1 columns. Forensic graph values (claims, state deltas, raw identifiers and timestamps) are not ready-made model inputs. Any future export must enforce the existing feature whitelist, Gate-1/Gate-2 visibility rules, label separation and opaque structural indexing. A migration of the frozen contract requires its changelog/amendment process; no such migration was performed.
