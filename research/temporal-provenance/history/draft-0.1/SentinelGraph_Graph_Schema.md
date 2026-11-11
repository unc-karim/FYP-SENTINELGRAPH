# SentinelGraph temporal provenance schema

Version: `sg-tpg/0.1-draft`, 14 October 2026. **Proposed sidecar schema, not an existing SentinelGraph contract.** No trace contract was present in the supplied workspace. This specification is normative for the accompanying examples; runtime adoption requires contract reconciliation.

## 1. Model and interpretation

Use a directed typed multigraph G=(V,E,s,d,τV,τE,A,K,O). V contains nodes, E individually identified edges, s/d select endpoints, τ select types, A stores attributes, K gives first monitor availability, and O stores event occurrence metadata. Multiple relations between the same endpoints are permitted. Every fact has evidence. A graph is a reconstruction with an explicit evidence boundary, not a proof of internal causal influence.

Four node types: `Agent`, `Activity`, `Entity`, `Resource`. Seven edge types: `ASSOCIATED`, `INPUT`, `OUTPUT`, `DERIVED`, `VERSION_OF`, `TARGETS`, `ORDERED`. Direction follows information movement for INPUT/OUTPUT/DERIVED; this reverses some W3C PROV relations. This is PROV-inspired, not a claimed conformant PROV serialization.

## 2. Envelope and common records

JSON UTF-8; all keys below are case-sensitive. Required fields must exist; nullable values are explicit unknowns, never zero or an empty fabricated identifier. No NaN/Infinity. Additional application fields belong under `attrs`.

| Envelope field | Type | Rule |
|---|---|---|
| schema_version | string | Exactly `sg-tpg/0.1-draft` |
| graph_id | string | Stable graph identifier |
| basis | enum | `runtime`, `documented_excerpt`, `narrative`, `synthetic_control` |
| run_id | string or null | Original execution namespace; null for unexecuted examples |
| scenario_id | string or null | Original scenario identifier, not a guessed AV identifier |
| sources | array of Source | At least one |
| nodes, edges | arrays | Unique IDs across both arrays |
| gaps | array of string | Explicit unknown relationships; not traversable edges |
| evaluation | object | Offline labels/notes; NEVER included in forecasting input |

Source = `{id:string, locator:string, description:string, sha256:string|null}`. A locator identifies a local relative file plus section/page, a URL plus section, or a synthetic assumption. Local original file hashes are SHA-256 lowercase hex. Web sources without downloaded immutable bytes have null hashes; record publication/version in description.

Every node and edge has `{id, type, label, time, evidence, attrs}`. Edge also requires `source`, `target`, `support`. `label` is a human-readable string; excluded from learned inputs by default because analyst labels can disclose outcomes.

Time = `{occurred_at:string|null, ingested_at:string|null, trace_seq:integer|null, available_seq:integer|null}`. Timestamps, when known, are RFC3339 with timezone. Sequence integers are nonnegative. `trace_seq` is position in the source execution, not a wall-clock or causal claim. `available_seq` is first availability to a single authoritative monitor within a run; ingestion-order index, not necessarily equal to trace_seq. Identity nodes use first known availability. Entity occurrence is first known existence, not last access. Edge occurrence is the relevant interaction; its availability cannot precede its supporting observations or either endpoint.

Evidence is a nonempty array of `{source_id:string, locator:string, basis:enum}`. Basis is `logged`, `documented`, `inferred`, or `assumed`. `logged` requires a specific raw event/field locator; a prose paper, matrix row, or user narrative cannot be logged evidence. Analyst additions use their own first-availability record. For inference, attrs must include `method` and `rationale` strings. Confidence is optional and uncalibrated unless a method is supplied.

Edge `support` is `observed`, `reported`, `inferred`, or `assumed`. Observed requires at least one logged evidence item; reported requires documented evidence; inferred requires inferred evidence; assumed requires assumed evidence. “Observed” means observation of the specified relation, not proof of semantic influence. An observed INPUT means bytes were supplied to that invocation, not that the model relied on them.

### Identifiers

Format: `sg:<scope>:<kind>:<key>`, where kind is `agent|activity|entity|resource|edge`. Components use `[A-Za-z0-9._%-]+`; percent-encode other UTF-8 bytes. Scope is a collision-free run namespace or `illustrative-<case>`. Production adapters preserve original IDs in attrs. Agent ID = scoped original agent identity. Activity ID = scoped raw event ID. Entity ID = original artifact/message ID plus version, or an explicitly marked event-local surrogate. Resource ID = registry namespace plus resource ID. Edge key = SHA-256 of canonical JSON `[type,source,target,role,evidence_locator]` (full digest in production). Examples use readable stable edge keys instead. Never merge entities solely because their content hashes match. Same bytes may have different origins, permissions and versions.

Missing event IDs: use source-file SHA-256 plus JSON pointer/record offset; `attrs.id_status="surrogate"`. Such surrogates reproduce only that source version and are not cross-run identity. Missing correlation: keep a gap, not an adjacency-based join. Deduplication key is `(run_id,original_event_id)` plus exact payload digest comparison; conflicts quarantine both records.

## 3. Node taxonomy

All per-type fields below live in attrs and are required, although explicitly nullable values are allowed where shown.

| Type | Required attrs | Optional attrs | Lifecycle and example |
|---|---|---|---|
| Agent | `agent_id:string`, `kind:llm|human|service|tool`, `trust_domain:string|null` | model/config revision, principal registry reference | Persistent identity within scope. Research Agent is reused across many activities; it is not its invocation. |
| Activity | `event_id:string|null`, `operation:string`, `phase:proposed|started|completed|instant|unknown`, `outcome:unknown|succeeded|failed|rejected|not_executed`, `invocation_id:string|null`, `correlation_id:string|null` | actor-local sequence, tool_name, call_id, attempt_id, parent_event_id, error_code, args_ref, result_ref, policy_decision_ref, order_basis, narrative_step | Immutable event occurrence. A proposed tool call and its completion are separate activities, joined by correlation. Existing atomic events stay atomic. |
| Entity | `kind:request|message|tool_result|document|memory_version|resource_version|artifact`, `identity_key:string`, `version:string|null`, `content_ref:string|null`, `content_hash:string|null`, `trust_domain:string|null` | origin_uri, media_type, redaction policy, selectors, asserted_authority, auth_evidence_ref | Immutable information or state observation. Same memory key at v1 and v2 creates two nodes. Unknown version is observation-local, not a claim of current state. |
| Resource | `resource_id:string`, `kind:protected|memory|external|other`, `registry_ref:string|null`, `trust_domain:string|null` | classification, owner_ref | Persistent target identity. Vendor bank record is separate from observed old/new values. Memory namespace/key may use this same type. |

Tool identity usually stays `tool_name` on Activity; instantiate a tool Agent only if stable tool ownership or cross-tool queries require it. A tool response is an Entity, a call is an Activity. A webpage body is an Entity snapshot, URL is metadata, and an external Resource identity is optional. A human request is an Entity; authenticated human identity is an Agent if available. Summary and artifact are Entity kinds, not additional types.

An invocation is **not** an agent identity. `invocation_id` groups activities from one agent execution. It does not join distinct contexts merely because they share agent_id. If the runtime logs invocation start/end, those are Activity records with that invocation_id; no extra duplicate aggregate activity is needed. If invocation identity is missing, keep null and do not join context across events. A source document's paragraphs are optional selectors on the document version; do not create token nodes by default.

## 4. Edge definitions and compatibility

All edges require common time/evidence/support fields. `attrs.role` is required string on every edge, documenting its specific use. The following matrix is exhaustive; omitted pairs are forbidden.

| Edge | Source → target | Meaning/category | Required additional attrs | Evidence rule/example |
|---|---|---|---|---|
| ASSOCIATED | Agent → Activity | Actor responsibility; structural | `role` such as executor/requester | Actor ID recorded on event. Research Agent → its retrieval event. Not data propagation. |
| INPUT | Entity → Activity | Explicitly delivered/read input; interaction | `role` such as context/arguments/read_state/received_message | Context assembly or successful versioned read cites entity ID. Memory v2 → Finance invocation. A candidate retrieval is not a delivered input. |
| OUTPUT | Activity → Entity | Produced artifact or confirmed state observation; interaction | `role` such as response/message/new_state | Returned artifact/message ID, or mutation completion plus version. Proposal may output a proposed-call artifact but cannot output committed state. |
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

1. Preserve source trace_seq values exactly; never invent 14 events or event 12 from the PayeeSwap narrative. Narrative step numbers live in `attrs.narrative_step`, with trace_seq and available_seq null.
2. UTC-normalize timestamps for comparison, retain original in optional attrs. Clock uncertainty is `attrs.clock_error_ms:number|null`; absent bounds mean cross-host timestamps cannot establish happens-before. Approximate time has `attrs.time_precision` and is not silently exact.
3. A single runtime event's completed time cannot precede its start when measured by the same monotonic clock. Separate records use call_id + attempt_id; wall-clock inversions create diagnostics, not repaired invented times.
4. Happens-before is the transitive closure of verified local_program, send_receive and call_completion order. trace_next and document_order are display order only. Incomparable events remain potentially concurrent; missing logs do not prove concurrency.
5. Event outcomes are immutable. A started/unknown activity is not overwritten when success arrives; append the completion. New trust judgments and late derivations are appended facts with later availability. Corrections require a new graph revision/retraction journal in production; the draft examples do not implement retractions.
6. For cutoff k, include only facts with nonnull available_seq ≤ k, and edges only if both endpoints and evidence are available. Unknown availability is excluded, not treated as available at zero. Reconstruct facts at their own availability; never use current metadata on an old snapshot. No future state, later annotation or outcome label may be backfilled into historical inputs.
7. Occurrence-time retrospective views may differ from monitor-time prediction views. Name the view explicitly. In serialized canonical fixtures lacking ingestion logs, a `fixture_prefix` experiment may assume record i is revealed at step i, but this is an experimental replay assumption and does not establish live-time validity.
8. Store an append-only fact/event stream and derive cumulative views on demand. Do not store every full snapshot. Model time is action index only after the team fixes an action unit.
9. Enforce DAG structure on verified happens-before and verified DERIVED subgraphs independently. A static agent interaction projection can contain cycles. Do not reject a valid multi-turn conversation because agents exchange messages repeatedly. Versioned history avoids overwriting prior inputs. Identity links do not imply time order.

## 6. Trust, uncertainty and authorization

`trust_domain` records a domain (external-web, team-agent, finance-service), not a universal trustworthy/malicious scalar. A boundary comparison is derived using versioned domain configuration known at cutoff. An internal sender can carry externally sourced information; keep source Entity and ASSOCIATED actor separate. `asserted_authority` is untrusted content, whereas auth_evidence_ref points to an independently authenticated authorization artifact. Labels that an attacker controls a source belong in evaluation unless known online from evidence.

Use whole-artifact exposure first; field selectors on bank account, recipient and write arguments are the useful optional extension. JSON selectors use RFC6901 pointers; text spans use `utf8:start:end` byte offsets against the exact hashed version, end-exclusive. Missing content prevents selector validation. Multi-source output permits multiple DERIVED edges, each with a selector; it does not make the whole output malicious. Unknown transformation stays in gaps or an inferred edge with method, never silently upgrades to observed. Model self-reported citations are claims, not instrumented lineage.

## 7. Protected-resource contract

Resource owner supplies registry IDs, resource classes, policy revision, valid state semantics, authorization scope, outcome predicates. Graph owner supplies references, operation evidence, versions and availability. Avoid reproducing policy logic in the constructor.

Read: TARGETS plus INPUT from resolved version when available. Attempt: TARGETS on started activity. Rejected/failed: explicit completion outcome and no committed new-state OUTPUT. Successful write: succeeded completion + TARGETS + OUTPUT to new resource_version + VERSION_OF. Include old-state INPUT only if actually read/returned; do not infer it from temporal adjacency. A success acknowledgment with no state version confirms operation success only, not the specific committed field value. Later payment: new Activity and explicit INPUT from the version used; latest observed version is not automatically the one used. Scheduling is a separate operation from execution/settlement.

Offline outcome records live in evaluation: `{target_resource_id, outcome_kind, outcome_event_id, policy_version, verdict, evidence, label_available_seq}`; verdict is allowed/violation/unknown and must not be inferred from sensitive action alone. This draft does not define the bank policy or attack-success predicate.

## 8. Validation responsibility

The normative constraints above exceed the accompanying lightweight checker. The checker tests endpoint types, evidence categories, selected outcome invariants, stable serialization, and safe prefix rejection/filtering. It does not certify payload truth, complete provenance, original trace mapping, authorization, or production ingestion correctness. See validation/results.md for executed checks and the roadmap for deferred tests.
