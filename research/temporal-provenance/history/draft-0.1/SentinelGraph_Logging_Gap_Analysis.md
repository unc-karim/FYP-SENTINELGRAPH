# Logging and instrumentation gap analysis

14 October 2026 · Proposed requirements, not a migration of a verified existing contract

## Evidence boundary

The supplied directory contained only `mega_table-2.pdf`. All five pages were reviewed. No contract, logger, trace extractor, runtime configuration, scenario JSON or fixture was available. Thus **no runtime field below is verified implemented or verified absent**. “Unverified” must not be interpreted as “the team has not implemented it.” The matrix's “Observable trace” column suggests what to observe; it is not an event schema.

M = mandatory for the corresponding minimal construction capability. R = recommended for reliable provenance. O = optional richer analysis. U = unavailable from ordinary logs without specialized instrumentation, or fundamentally unobservable. P0 = inspect/resolve first, P1 = add if missing for pilot, P2 = later enhancement. Fields are proposed normalized names; preserve original names in a read-only adapter once the contract is available.

## Field-level comparison

| Requirement / proposed field | Existing field/source | Status | Missing information | Suggested change and reason | Priority |
|---|---|---|---|---|---|
| M: `run_id` | No trace available | Unverified | Execution namespace | Require stable run ID; prevents cross-run joins | P0 |
| R: `scenario_id`, `contract_version` | Matrix attack IDs are literature row IDs | Narrative only | Runtime scenario and revision | Add manifest metadata; exclude scenario name from model features | P0 |
| M: `event_id` | User mentions canonical 14 events but no IDs | Unverified | Original event identity | Reuse event ID; fallback source-hash/offset surrogate only for offline parsing | P0 |
| M: source locator and digest | PDF bytes and page/row available | Implemented only in this deliverable's manifest | Runtime evidence pointer | Preserve raw record JSON pointer + file hash; makes assertions auditable | P0 |
| M: `trace_seq` or preserved source order | Narrative order, not executable order | Documented only | Actual event sequence | Preserve source order, no renumbered canonical claims | P0 |
| M for online view: `available_seq` | None supplied | Unverified | Monitor knowledge order | Append monitor ingestion ordinal; distinguishes late facts | P1 |
| R: `occurred_at`, `ingested_at`, clock domain | No runtime timestamps | Unverified | Occurrence versus receipt | Capture both; RFC3339 with timezone and clock precision | P1 |
| R: `local_seq`, logical ordering | None supplied | Unverified | Cross-agent partial order | Per-emitter sequence plus explicit correlation; vector clocks optional | P1 |
| M when actor known: `agent_id` | Research/Finance narrative names; matrix agent categories | Narrative only | Stable actor identity | Reuse runtime identity; do not merge by role name alone | P0 |
| R: `invocation_id` | None supplied | Unverified | Which model context consumed inputs | Assign at invocation boundary; prevents whole-agent over-linking | P1 |
| R: `parent_event_id` | None supplied | Unverified | Orchestration parent | Preserve parent separately from data input | P1 |
| R: `correlation_id`, `call_id`, `attempt_id` | Matrix row 7 recommends call/result IDs | Requirement, not implementation | Pairing and retries | Propagate across dispatch/completion and retry attempts | P1 |
| M: `operation`, `phase`, `outcome` | Matrix rows 7–9 distinguish call/execution/state | Documented semantics only | Real status and error meaning | Normalize proposal/start/completion; unknown by default | P0 |
| M for tools: `tool_name`, `args_ref` | InjecAgent paper names read/send tools | External documented excerpt | SentinelGraph tools/arguments | Log structured argument artifact references, restricted content store | P1 |
| M for returned artifacts: `result_id`, `result_ref` | Matrix describes results | Documented only | Stable result identity and consumed portion | Record actual response artifact and completion status | P1 |
| R: `content_hash`, content encoding | PDF hash available, no payload bytes | No runtime content | Immutable bytes/version verification | Hash exact stored bytes; record encoding/redaction policy; hash is not semantics | P1 |
| M for message flow: `message_id`, sender, receiver | Matrix row 4 suggests sender/receiver sequence | Requirement only | Per-delivery identity | Log send and receipt; delivery does not guarantee inclusion in context | P1 |
| R: `context_input_ids`, delivered selectors | Not present as a verified field | Unverified | Which tool results/messages survived context selection/truncation | Instrument prompt/context assembly and record actual versions/selected portions | P1 |
| M for memory identity: namespace, key | Matrix rows 1–3 discuss persistent records | Narrative only | Namespace and entry identifier | Log stable memory identity at service boundary | P1 |
| M for exact memory provenance: `memory_version`, operation, returned version | No memory trace | Unverified | Which historical value was read | Assign immutable write versions and log returned version on read | P1 |
| R: external URI, fetched version/hash, retrieval ID | Assignment webpage; matrix external sources | Narrative only | Exact source snapshot | Keep URI and fetched payload digest; do not re-fetch to reconstruct history | P1 |
| M for resource links: `resource_id`, registry namespace | Narrative vendor bank record, matrix resource categories | Documented concept only | Registry identity | Resolve with resource-model teammate; no guessed production identifiers | P0 |
| R: `before_version`, `after_version`, commit receipt | No backend logs | Unverified | Actual state transitions | Capture receipt/transaction ID and changed fields where allowed | P1 |
| M for write interpretation: explicit operation result | User says bank modification; no result record | Narrative only | Successful/rejected/failed/ambiguous | Record completion; unknown on timeout until reconciliation | P0 |
| R: rejection reason / `error_code` | Matrix discusses limits but no execution logs | Unverified | Why operation did not complete | Retain reason and retryability; error alone does not prove rollback | P1 |
| R: authentic authorization artifact / policy revision | Legitimate task described in narrative | Insufficient for write authorization | Scope, actor, resource, fields, expiry | Resource owner provides decision reference and authenticated scope | P0 |
| R: trust domain and source identity | Matrix contrasts external/internal sources | Narrative only | Versioned domain assignment | Reference configuration available online; keep unknown explicit | P1 |
| O: asserted authority claims | Matrix row 9 describes fabricated policies | Documented concept | Claims in payload | Store as untrusted content metadata, separate from authentication | P2 |
| U/R: deterministic field-copy manifest | None | Additional instrumentation needed if absent | Source selector → output selector mapping | Add only to wrappers doing deterministic transformations; cannot instrument away LLM uncertainty | P2 |
| O: heuristic lineage score | None | Proposed | Method/calibration/availability | Separate inference annotations with method/version; never confirmed by score alone | P2 |
| O: retrieval rank/similarity/query reference | Matrix row 1 discusses retrieval | Documented concept only | Retrieval versus delivered inputs | Record for diagnostics, not as proof of use | P2 |
| R: drop counter, emitter sequence, retention metadata | None | Unverified | Log completeness | Detect loss; missing record is not a negative observation | P1 |
| R: ground truth / attack labels | Literature scenarios labeled in PDF | Offline descriptive labels | Per-run outcome oracle | Separate evaluation file; never inject future labels into online graph | P0 |
| U: true internal semantic influence / hidden reasoning | No such measurement | Not recoverable from ordinary logs | Whether input actually changed decision | Do not promise it; counterfactual studies are separate and limited | — |

## Construction coverage by graph type

| Node/edge | Minimum observation | Better observation | Unsafe shortcut |
|---|---|---|---|
| Agent | Original actor ID and namespace | Config/principal reference | Same display name means same actor |
| Activity | Event identity, operation, source pointer, order | Invocation, phase, outcome, times | A described step is a runtime event |
| Entity | Artifact identity or observation-local reference, kind | Immutable bytes/hash and version | Same hash means same provenance |
| Resource | Target identity/namespace | Registry version and classification | Tool name alone identifies resource |
| ASSOCIATED | Actor field on event | Authenticated executing principal | Parent agent necessarily executed tool |
| INPUT | Explicit delivered/read entity reference | Context assembly manifest and selector | Tool returned it, so model used all of it |
| OUTPUT | Produced artifact identity | Tool completion or commit evidence | Call proposal means resource changed |
| DERIVED | Explicit transformation evidence, or declared inference | Deterministic field-copy lineage | Every available input influenced every output |
| VERSION_OF | Entity version and resource identity | Backend version token | Last observed value is latest real state |
| TARGETS | Resolved target in operation | Field-level scope and outcome | Sensitive action is malicious |
| ORDERED | Local order/correlation or source adjacency | Sender/receiver pairing and monotonic clocks | Earlier timestamp establishes causality |

## Capture points and minimal rollout

1. **Orchestrator:** run/event/agent/invocation IDs; lifecycle and per-emitter sequence. Preserve start and completion as separate facts.
2. **Tool wrapper:** structured arguments, call/attempt IDs, result artifact, status and error. Keep generated proposals distinct from dispatched calls.
3. **Context assembler:** actual message/tool/memory versions included in the model request, including truncation or selected sections. This is the highest-value provenance addition after IDs/status.
4. **Message transport:** sender, recipients, message ID, send/receipt evidence. A fan-out is multiple deliveries of the same entity, not multiple independent origins.
5. **Memory service:** namespace/key, write version, returned read version and operation receipt; retain tombstones/history references.
6. **Resource adapter:** registry ID, transaction/idempotency key, commit acknowledgment, changed field/version or later reconciliation observation. Backend confirmation outranks a natural-language success claim.
7. **Evaluation pipeline:** independently maintained attack conditions and policy outcomes, separated from runtime facts and joined only for labels.

Do not change an existing contract before inspecting it. Prefer a versioned sidecar and optional fields. A minimal pilot should add no external services. Payload retention and redaction must preserve selector semantics: hash/reference the stored representation and distinguish it from the original. Avoid recording unrelated secrets; use access-controlled artifacts. These are practical evidence requirements, not a new security framework.

## Observability limits and honest fallbacks

| Limitation | Practical strategy | Guarantee boundary |
|---|---|---|
| Hidden reasoning | Capture invocation inputs/outputs | Exposure only; no internal causal reconstruction |
| Summaries lose citations | Keep source references at transformation boundary | Inferred lineage unless deterministic/certified mapping exists |
| Mixed-source outputs | Per-field manifests where available; whole-artifact exposure otherwise | Do not label entire output malicious |
| Async arrival | Monitor ordinal + pending references | Historical availability retained; physical total order unknown |
| Overwritten memory | Immutable versions and returned-version IDs | Old value unrecoverable if never retained |
| Opaque external service | Wrapper results plus backend receipt where possible | Tool acknowledgment can be weaker than state evidence |
| Failure/retry | Attempt IDs and reconciliation | Timeout does not prove absence of side effect |
| Missing IDs | Source-local surrogates and gaps | Reproducible local representation, not cross-run identity |
| Incomplete/aggregate logs | Missingness flags and loss counters | Cannot infer the unrecorded sequence |
| Compromised logger/source | Separate collector provenance and integrity controls | Graph faithfully mirrors potentially false observations, not truth |

Existing matrix prose can establish narrative order and candidate instrumentation points. It cannot recover timestamps, original event IDs, invocation identities, message IDs, committed versions or monitor arrival times. These gaps require the original fixtures or new capture; no post-processing algorithm can safely infer them all.
