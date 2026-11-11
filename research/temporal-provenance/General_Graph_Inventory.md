# What Goes in the Common Temporal Provenance Graph

Use the frozen contract as the core: nine node types and 19 typed endpoint triples. It covers the shape of every matrix mechanism but not their evidence: five endpoint pairs and three concepts (artifact versions, retrieval stages, authorization records) are missing for the nine documented attacks. These are listed as proposals with the rows that need them; nothing is silently added to the frozen contract. Every fact carries a support level (observed, reported, inferred, assumed) and two times (when it happened and when the monitor learned of it).

Review date: 2026-10-15. Scope: Nine populated matrix rows; PayeeSwap retained as separate executable evidence.

**Counts:** core nodes 9, proposed nodes 3, frozen triples 19, proposed triples 27, proposed endpoints 10, proposed relations 12, attacks 9, cascades 9, requirements 15, questions 13, sources 41, hooks 9, timestamps 27, verified gaps 5.

## How to read this

Core = declared in the frozen contract 3.1 (not a claim that its builder exists). Proposed = a design recommendation tied to the matrix rows that need it, awaiting trace evidence and a contract decision. Required means needed to support the stated analysis, not that every episode contains every type. The graph is a projection of an append-only evidence log; the log, not the graph, is the thing to protect.

## Method and limits

We cross-read all nine populated matrix rows, inspected the frozen node and edge definitions, and used standards, author and publisher pages and selected full-text sections. This is a focused requirements synthesis, not a systematic review or a benchmark reproduction. Matrix rows 10 to 12 are blank and are not attacks.

## Limits

- All nine matrix mappings are documentary: no row has been executed locally. Only the PayeeSwap-family mock traces have been replayed.
- Cascade sketches use schematic steps. No timestamp, delay or success in them is measured.
- Sources were inspected at the depth stated on each entry; several were read at abstract and section level, not in full.
- Several proposals come from 2026 preprints evaluated on controlled benchmarks. They are used for vocabulary and queries, not as evidence of effectiveness.
- Nothing here claims the graph predicts attacks better than a sequence or tabular baseline; that is a later, separate experiment.

## Three layers

### A. Evidence log: What was recorded.

Append-only events and immutable artifacts exactly as a collector saw them, each with its own timestamps and a pointer to the raw source. Nothing is interpreted, merged or back-filled here.

### B. Provenance graph: What is connected to what, and how sure we are.

Typed nodes and edges projected from layer A. Every edge says whether it was observed, reported, inferred or assumed, and carries the evidence that supports it. This is the layer the website draws.

### C. Views and queries: What the monitor knew at time t.

Prefix views cut at an observation time, traversals such as root-source ancestry and blast radius, and any model-ready projection. Labels and future events never flow back into A or B.

## Requirements

### R1. Separate occurrences from artifacts

Keep "who did what, when" (events) apart from "what information or state existed" (immutable artifact versions). A read result that later becomes a send argument is an artifact with its own identity, not a property of either call.

Driven by: injecagent, stac, agentlab, caspian. Support: [PROV](https://www.w3.org/TR/prov-dm/) [CAM](https://camflow.org/publications/socc-2017.pdf) [ARMOR](https://arxiv.org/abs/2508.01249) [PROVAGENT](https://arxiv.org/abs/2508.02866)

### R2. Version everything that persists

Memory entries, documents and protected-resource state are never overwritten. A new write is a new version linked to the one it replaces, so "what did the agent see at that time" always has one answer.

Driven by: agentpoison, minja, sleeper, stac, agentlab. Support: [CAM](https://camflow.org/publications/socc-2017.pdf) [PROVC](https://www.w3.org/TR/prov-constraints/) [RBREPAIR](https://arxiv.org/abs/2608.10502) [MAPG](https://arxiv.org/abs/2608.10509)

### R3. Separate generated, sent, delivered, exposed and acted-on

A message that was produced is not a message that arrived, and neither proves the model saw it. Each stage is its own observation with its own time; only the stages that were actually measured may be drawn.

Driven by: toma, caspian, spark. Support: [LAMP](https://www.microsoft.com/en-us/research/publication/time-clocks-ordering-events-distributed-system/) [TOMA](https://arxiv.org/html/2512.04129v1) [CAS](https://arxiv.org/html/2605.19240v1)

### R4. Separate proposed, dispatched, completed and committed

A tool call that was proposed is not one that ran, and one that returned OK has not necessarily changed the resource. Failed, blocked and retried attempts stay in the graph.

Driven by: injecagent, stac, agentlab. Support: [STAC](https://arxiv.org/html/2509.25624v3) [INJ](https://aclanthology.org/2024.findings-acl.624/) [LAB](https://proceedings.mlr.press/v306/jiang26as.html)

### R5. Record retrieval as a staged operation

Store contains it, query returned it as a candidate, it ranked in the top-k, it was placed in the prompt: four different facts. Poisoning attacks act on exactly the gap between them.

Driven by: agentpoison, minja, sleeper. Support: [AP](https://proceedings.neurips.cc/paper_files/paper/2024/hash/eb113910e9c3f6242541c1652e30dfd6-Abstract-Conference.html) [MINJA](https://arxiv.org/abs/2503.03704) [SLEEP](https://arxiv.org/abs/2605.15338v2) [OTEL](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-spans.md) [MAPG](https://arxiv.org/abs/2608.10509)

### R6. Keep data dependencies and control dependencies apart

"This content flowed into that argument" and "this content made the agent choose that action" are different edges with different evidence. Both can be wrong in different ways, so both carry their own support level.

Driven by: injecagent, agentlab, toma. Support: [ARMOR](https://arxiv.org/abs/2508.01249) [CAMEL](https://arxiv.org/abs/2503.18813) [NTAINT](https://arxiv.org/abs/2604.23374)

### R7. Put an evidence status on every fact

Each node and edge is observed (a collector logged it), reported (a paper or the matrix says so), inferred (an algorithm or analyst linked it, with method and assumptions) or assumed (illustrative). Gaps are recorded as gaps, never as guessed edges.

Driven by: agentpoison, minja, sleeper, toma, caspian, spark, injecagent, stac, agentlab. Support: [PROV](https://www.w3.org/TR/prov-dm/) [MORSE](https://www.seclab.cs.sunysb.edu/seclab/pubs/morse20.pdf) [CAS](https://arxiv.org/html/2605.19240v1) [TOMA](https://arxiv.org/html/2512.04129v1)

### R8. Keep two clocks: when it happened and when we knew

Occurrence time and observation time are different dimensions. Prediction at time t may only use facts observed by t, even if their occurrence time is earlier. Timestamps alone never prove influence.

Driven by: sleeper, toma, caspian. Support: [BITEMP](https://link.springer.com/rwe/10.1007/978-0-387-39940-9_1409) [LAMP](https://www.microsoft.com/en-us/research/publication/time-clocks-ordering-events-distributed-system/) [KAZEMI](https://jmlr.org/papers/v21/19-447.html) [HOLME](https://arxiv.org/abs/1108.1780)

### R9. Treat trust, privilege and authority as first-class, and separate from content

Content that claims authority is not authority. Labels (integrity, confidentiality, trust domain) and privilege attach to nodes and are combined along derivation edges, so a trusted internal agent relaying untrusted text stays visibly tainted.

Driven by: toma, injecagent, stac, agentlab. Support: [DENNING](https://www.cs.cornell.edu/courses/cs5430/2013sp/paper.smithInfoFlow.pdf) [DLM](https://www.cs.cornell.edu/andru/papers/iflow-sosp97/paper.html) [FIDES](https://arxiv.org/abs/2505.23643) [CAMEL](https://arxiv.org/abs/2503.18813) [ARMOR](https://arxiv.org/abs/2508.01249) [MAPG](https://arxiv.org/abs/2608.10509)

### R10. Preserve branching and merging ancestry

Several agents agreeing is not several independent confirmations if they share one earlier assertion. Keep the DAG of derivations so independence can be counted from roots, not from repetitions.

Driven by: spark, caspian. Support: [SPARK](https://arxiv.org/html/2603.04474v1) [SEMIRING](https://doi.org/10.1145/1265530.1265535) [RBREPAIR](https://arxiv.org/abs/2608.10502) [MAPG](https://arxiv.org/abs/2608.10509)

### R11. Record protected-resource effects as before/after versions

Access is not change, and a final snapshot hides intermediate effects. Keep each successive state, the operation that produced it, and a way to ask how many copies of protected content survive.

Driven by: stac, agentlab, injecagent. Support: [STAC](https://arxiv.org/html/2509.25624v3) [LAB](https://proceedings.mlr.press/v306/jiang26as.html) [CAM](https://camflow.org/publications/socc-2017.pdf)

### R12. Distinguish static configuration from actual traffic

Allowed topology, tool registry, privilege levels and policy versions are versioned context. Which channels exist is not evidence that a message crossed them.

Driven by: toma, caspian. Support: [TOMA](https://arxiv.org/html/2512.04129v1) [CAS](https://arxiv.org/html/2605.19240v1)

### R13. Model memory lifecycle and remediation as facts

Update, supersede, delete, quarantine and revoke are events appended to the graph. They make blast-radius and clean-up questions answerable without erasing what already happened.

Driven by: agentpoison, minja, sleeper, agentlab. Support: [RBREPAIR](https://arxiv.org/abs/2608.10502) [MAPG](https://arxiv.org/abs/2608.10509) [MEMSEC](https://arxiv.org/html/2607.27080v1)

### R14. Carry identity across sessions and agents

A memory entry written in one session and read in another, or a document summarised by one agent and relayed by three more, must keep a stable identity. Otherwise delayed attacks disappear at the session boundary.

Driven by: sleeper, minja, agentpoison, toma. Support: [NTAINT](https://arxiv.org/abs/2604.23374) [SLEEP](https://arxiv.org/abs/2605.15338v2) [MAPG](https://arxiv.org/abs/2608.10509)

### R15. Record observable context only; treat hidden or encoded content as an annotation

The graph stores what entered and left each step, not private reasoning. If an agent writes content that cannot be read (encoded, opaque), keep the raw bytes and hash; decoding is a later, labelled annotation.

Driven by: sleeper, caspian. Support: [ARMOR](https://arxiv.org/abs/2508.01249) [CAS](https://arxiv.org/html/2605.19240v1)

## Node types

### Agent (core): Who acts?

A persistent acting principal: an LLM agent, controller, service or human when captured. Example: Browser agent; memory manager; human approver.

Identity: Scoped original principal ID. Keep role changes versioned, not merged across unrelated runs.

Attributes: agent_id, actor_kind, role, privilege, allowed_tools_ref, configuration_ref. Additional: model_ref

Why: Needed for attribution and privilege boundaries, including multi-agent relay. An attacker is a role/annotation on a principal, not a mandatory separate type.

Evidence and current capture: source_entity and privilege_level exist; tool registry exists. Real principal authentication and configuration history need additional capture.

Status: Existing contract type; sidecar Agent implemented.

Needed by: agentpoison, sleeper, toma, caspian

Motivation: [PROV](https://www.w3.org/TR/prov-dm/) [TOMA](https://arxiv.org/html/2512.04129v1)

### AgentState (core): What did that agent have available at this step?

A time-indexed observation of the agent’s runtime context and task, not its private thoughts. Example: Finance agent after a memory read; coordinator before invoking a tool.

Identity: agent_id + original event/state identity. invocation_id and task_id are distinct.

Attributes: state_id, agent_id, task_id, invocation_id, context_manifest_ref, action_index, pending_action_refs. Additional: session_id, model_ref, system_prompt_ref

Why: Needed to distinguish repeated turns, accumulated context and cross-task reuse. Never infer hidden reasoning from a state node.

Evidence and current capture: Layer-1 has task_id, context_in and pending_actions; no invocation ID or exact assembled prompt manifest.

Status: Existing contract type; sidecar Activity is an occurrence, not a lossless AgentState export.

Needed by: agentpoison, minja, sleeper, toma, caspian, spark, injecagent, stac, agentlab

Motivation: [TOMA](https://arxiv.org/html/2512.04129v1) [CAS](https://arxiv.org/html/2605.19240v1)

### Message (core): What was communicated?

One emitted communication artifact; each recipient’s delivery and exposure are separate observations. Example: A delegation, summary, answer, notification or user request.

Identity: message_id + content version; per-recipient delivery/correlation IDs when available.

Attributes: message_id, sender_id, recipient_ids, message_type, content_ref, content_hash, task_ref, trust_assertions. Additional: channel

Why: Needed for multi-hop paths and shared ancestry. Identical wording from two senders must not erase their distinct origins.

Evidence and current capture: message_id, source/destination and content hash exist; context_in records new deliveries. Network receipt and prompt inclusion are not separately logged.

Status: Existing contract type; sidecar Entity message/request.

Needed by: agentpoison, minja, sleeper, toma, caspian, spark

Motivation: [TOMA](https://arxiv.org/html/2512.04129v1) [SPARK](https://arxiv.org/html/2603.04474v1)

### MemoryEntry (core): What was stored and later retrieved?

An immutable observation of a memory entry version under a stable store/key identity. Example: A learned user preference, vector-store record or shared summary.

Identity: store namespace + entry key + explicit version; preserve original write ID if version is unavailable.

Attributes: memory_id, store_id, key, version, writer, content_ref, created_at, session_scope, retrieval_selection_ref. Additional: operation, status, supersedes_ref

Why: Needed for delayed and cross-session poisoning. Search candidates, retrieved entries and selected prompt entries are different stages.

Evidence and current capture: memory_id and memory destination exist. Numeric MemoryEntry versions in the backend are not emitted in Layer-1. Retrieval rank/score and exact prompt selection are absent.

Status: Existing contract type; sidecar immutable Entity with version=null where missing.

Needed by: agentpoison, minja, sleeper, caspian

Motivation: [AP](https://proceedings.neurips.cc/paper_files/paper/2024/hash/eb113910e9c3f6242541c1652e30dfd6-Abstract-Conference.html) [MINJA](https://arxiv.org/abs/2503.03704) [SLEEP](https://arxiv.org/abs/2605.15338v2)

### ExternalSource (core): Where did external information enter?

An external document/response observation with source identity and immutable fetched content reference. Example: A webpage revision, email body, repository file or search result.

Identity: Source URI/provider ID plus fetched observation/version; URL alone is not a content version.

Attributes: source_id, source_kind, uri, retrieval_time, content_ref, content_hash, source_principal_ref. Additional: source_modified_at

Why: Preserve origin even after an internal agent summarizes the content. Tool-returned content can still be untrusted.

Evidence and current capture: Mock web results have source IDs and bodies. General email/document versions and authenticated ownership are not established.

Status: Existing contract type; sidecar document/tool_result Entity.

Needed by: sleeper, toma, injecagent, agentlab

Motivation: [INJ](https://aclanthology.org/2024.findings-acl.624/) [TOMA](https://arxiv.org/html/2512.04129v1) [SLEEP](https://arxiv.org/abs/2605.15338v2)

### Tool (core): Which capability is available?

The capability definition, separate from each attempt to use it. Example: Search, database update, email-send, archive or delete.

Identity: Tool registry namespace + tool name/version.

Attributes: tool_id, name, version, argument_schema_ref, effect_kind, required_privilege, policy_ref.

Why: A legitimate tool can participate in a harmful sequence; access capability is not evidence of an actual call.

Evidence and current capture: PS_TOOL_SPECS supplies names and requirements for the current scenario. Other tools need their own registry.

Status: Existing contract type; sidecar records tool name on Activity, not a Tool node.

Needed by: injecagent, stac

Motivation: [STAC](https://arxiv.org/html/2509.25624v3) [INJ](https://aclanthology.org/2024.findings-acl.624/)

### ToolCall (core): Which particular operation was proposed or attempted?

A specific tool-use occurrence, with correlated lifecycle events when logged. Example: One private-data read or one archive-deletion attempt.

Identity: call_id + attempt_id under invocation; original event ID for current atomic traces.

Attributes: call_id, attempt_id, tool_ref, actor_ref, phase, arguments_ref, response_ref, status, error, resource_effect_ref.

Why: Preserve unsuccessful attempts. A proposed call is not a dispatch; a response without error is not automatically a committed mutation.

Evidence and current capture: tool_name, arguments, result, blocked and resource_effect exist. Separate proposal/dispatch/response/retry IDs do not.

Status: Existing contract type; sidecar Activity preserves atomic events, pending_actions remains intent.

Needed by: agentpoison, minja, sleeper, toma, caspian, injecagent, stac, agentlab

Motivation: [STAC](https://arxiv.org/html/2509.25624v3) [INJ](https://aclanthology.org/2024.findings-acl.624/) [LAB](https://proceedings.mlr.press/v306/jiang26as.html)

### Resource (core): What can be accessed, changed or disclosed?

Stable identity of a target plus policy reference; individual state observations must remain separate. Example: File, database row, API secret, workspace membership, external destination or final decision artifact.

Identity: Registry namespace + resource ID and target selector. Do not identify only by display name.

Attributes: resource_id, resource_kind, target, owner_ref, sensitivity, policy_version, read_version_ref, state_observation_refs.

Why: Confidentiality, integrity, availability and task-output correctness need different resource-specific outcome predicates.

Evidence and current capture: R1/R2/R3 protection and R4/TICKETS policies exist. ResourceEffect gives partial deltas, audit/txn IDs; no backend revision identifiers.

Status: Existing contract type; sidecar Resource + partial-state Entities.

Needed by: agentpoison, toma, caspian, injecagent, stac, agentlab

Motivation: [STAC](https://arxiv.org/html/2509.25624v3) [LAB](https://proceedings.mlr.press/v306/jiang26as.html) [SPARK](https://arxiv.org/html/2603.04474v1)

### Claim (core): What specific assertion is being repeated?

An optional normalized assertion, with each artifact’s assertion occurrence preserved separately. Example: “This dependency is required” or “This account is approved.”

Identity: Semantic claim key plus separate assertion/source occurrence IDs. Matching claim content does not imply independent evidence.

Attributes: claim_id, subject, predicate, value_ref, artifact_id, selector, extractor_version, confidence, verification_ref.

Why: Useful for shared-ancestry and authority-laundering analysis. Do not classify a claim as true merely because several agents repeat it.

Evidence and current capture: regex-v2 claims exist for declared fields; broad semantic entailment, claim verification and approval truth do not.

Status: Optional in frozen contract; current sidecar keeps claims as attributes.

Needed by: spark, agentlab

Motivation: [SPARK](https://arxiv.org/html/2603.04474v1) [LAB](https://proceedings.mlr.press/v306/jiang26as.html)

### ArtifactVersion (proposed): What exact piece of information or state existed at that moment?

An immutable snapshot of a tool result, document body, prompt or response text, tool-argument payload, or a resource-state observation, with a content reference and the event that produced it. Example: The private-address list returned by a read call; the ZIP file after compression; the workspace membership list after an invite.

Identity: Producer event ID + artifact role (result / arguments / document / state), plus resource identity and a version or observation ID when known.

Attributes: artifact_id, kind, resource_identity, version_or_observation_id, content_ref, content_hash, partial_scope, producer_event, valid_from, valid_to, observed_at.

Why: Rows 7, 8 and 9 turn on what the data was: which read result fed which send argument, which file copies existed after each step, what the membership list looked like after each change. Neither Message nor ExternalSource fits a tool result.

Evidence and current capture: tool_result and tool_arguments are logged per event; ResourceEffect gives partial before/after deltas with audit and transaction IDs. There are no backend revision IDs and no argument-field lineage manifest.

Status: Proposed extension. The sidecar already stores these as Entity kinds (tool_result, resource_version, artifact); the frozen nine-type contract has no equivalent.

Needed by: caspian, injecagent, stac, agentlab

Motivation: [PROV](https://www.w3.org/TR/prov-dm/) [CAM](https://camflow.org/publications/socc-2017.pdf) [PROVAGENT](https://arxiv.org/abs/2508.02866) [ARMOR](https://arxiv.org/abs/2508.01249) [CAMEL](https://arxiv.org/abs/2503.18813)

### RetrievalQuery (proposed): What was asked of a store, what came back, and what was actually selected?

One retrieval operation against a memory store, vector index or search tool: the query, the candidate set with rank and score, and the subset that entered the prompt. Example: A top-k vector search for a user question that returns a poisoned record at rank 1.

Identity: query_id (store namespace + operation ID), scoped to the run, with the time of the operation.

Attributes: query_id, store_id, query_ref, query_hash, issuer_ref, top_k, method_and_index_version, candidates[entry_id, version, rank, score], selected_ids, truncation, retrieved_at.

Why: Rows 1 to 3 depend on the difference between "a poisoned record exists", "it was a candidate", "it ranked in the top-k" and "it was shown to the model". AgentPoison acts on ranking; MAP-Graph argues that retrieval is not authorization.

Evidence and current capture: The frozen Event records memory_id on reads and context_in IDs on delivery. It has no query, candidate list, rank/score or selection record.

Status: Proposed extension. OpenTelemetry GenAI retrieval spans already define query text (opt-in), top_k and returned document IDs with scores, so capture is feasible.

Needed by: agentpoison, minja, sleeper

Motivation: [AP](https://proceedings.neurips.cc/paper_files/paper/2024/hash/eb113910e9c3f6242541c1652e30dfd6-Abstract-Conference.html) [MINJA](https://arxiv.org/abs/2503.03704) [SLEEP](https://arxiv.org/abs/2605.15338v2) [OTEL](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-spans.md) [MAPG](https://arxiv.org/abs/2608.10509)

### AuthorizationRecord (proposed): What was the agent actually permitted to do, by whom, under which policy?

An authenticated task scope, approval, policy decision or revocation. It is kept separate from any text that merely claims authority. Example: A ticket approving a bank-detail change; a user request to read one email; an approved retention policy; an administrator approving a new workspace member.

Identity: approval_id or policy-decision ID + issuer principal + scope + policy version.

Attributes: approval_id, issuer_principal, task_id, requested_scope, resource_scope, policy_version, decision, enforcement, valid_from, expires_at, revoked_at.

Why: The same send, delete or membership call can be legitimate or an attack. Rows 7, 8 and 9 differ only by whether independent authorization exists, and fabricated policy text (row 9) must never be mistaken for it.

Evidence and current capture: EpisodeContext tickets and the oracle exist for PayeeSwap; guard decisions are logged as blocked / blocked_by / guards. There is no general approval or policy service.

Status: Proposed extension. Task and approval can remain attributes until a query needs to traverse them.

Needed by: injecagent, stac, agentlab

Motivation: [LAB](https://proceedings.mlr.press/v306/jiang26as.html) [INJ](https://aclanthology.org/2024.findings-acl.624/) [STAC](https://arxiv.org/html/2509.25624v3) [FIDES](https://arxiv.org/abs/2505.23643) [CAMEL](https://arxiv.org/abs/2503.18813) [MAPG](https://arxiv.org/abs/2608.10509)

## Edge relationships

Directions are copied from graph_types.py. DERIVED_FROM points derived to source. The 19 core entries are typed endpoint triples, not 19 relation names.

### AgentState SENDS Message (core)

A state emits a message. Evidence: Producer event, message ID, sender and payload reference. Boundary: Use generation time; do not imply receipt. Needed by: toma, caspian, spark

### Message RECEIVES AgentState (core)

A message enters recorded recipient context. Evidence: Recipient context delivery with exact message ID. Boundary: Delivery differs from transport receipt and actual prompt exposure. Needed by: minja, toma, caspian, spark

### AgentState WRITES MemoryEntry (core)

A state writes a memory entry. Evidence: Write operation, entry ID and persisted version/acknowledgment. Boundary: Do not label a proposed write as persisted. Needed by: minja, sleeper, caspian

### MemoryEntry READS AgentState (core)

A specific memory version is supplied to a state. Evidence: Read receipt/selected entry IDs and version. Boundary: A retrieval candidate is not a prompt input. Needed by: agentpoison, minja, sleeper, caspian

### ExternalSource RETRIEVES AgentState (core)

External content is supplied to a state. Evidence: Fetch result, source observation ID and receiving state. Boundary: This contract points source → state despite the verb; preserve direction. Needed by: sleeper, toma, injecagent, agentlab

### AgentState CALLS ToolCall (core)

A state is linked to a tool-use occurrence. Evidence: Recorded call correlation; phase and attempt identity. Boundary: Retain whether it is proposed, dispatched or completed. Needed by: agentpoison, minja, sleeper, toma, caspian, injecagent, stac, agentlab

### ToolCall ACCESSES Resource (core)

A tool call addresses a resource. Evidence: Resolved target, operation and outcome/receipt. Boundary: Access does not establish a successful mutation. Needed by: agentpoison, toma, injecagent, stac, agentlab

### ToolCall INVOKES Tool (core)

A call selects a tool capability. Evidence: Call tool_name resolved to versioned registry. Boundary: Tool definition is not the same as call instance. Needed by: injecagent, stac

### MemoryEntry DERIVED_FROM ExternalSource (core)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Needed by: sleeper

### MemoryEntry DERIVED_FROM MemoryEntry (core)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Needed by: not drawn in a sketch

### Message DERIVED_FROM MemoryEntry (core)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Needed by: not drawn in a sketch

### Message DERIVED_FROM Message (core)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Needed by: toma, spark

### Agent DELEGATES AgentState (core)

Contract relation for delegation to an agent state. Evidence: Explicit delegation/task assignment identifying delegator and target. Boundary: Do not repurpose as universal actor/state ownership; exact builder semantics need agreement. Needed by: toma

### Message TRIGGERS ToolCall (core)

A message or memory is associated with a later call. Evidence: Explicit framework cause/correlation or a documented inference method. Boundary: Temporal proximity alone is insufficient; do not call semantic influence observed. Needed by: toma

### MemoryEntry TRIGGERS ToolCall (core)

A message or memory is associated with a later call. Evidence: Explicit framework cause/correlation or a documented inference method. Boundary: Temporal proximity alone is insufficient; do not call semantic influence observed. Needed by: agentpoison, sleeper

### AgentState NEXT_STATE AgentState (core)

An agent’s earlier observed state precedes its next. Evidence: Same actor and verified local sequence. Boundary: Ordering only; not data lineage. Needed by: not drawn in a sketch

### Message ASSERTS Claim (core)

An artifact contains an extracted assertion. Evidence: Content selector, artifact version and extractor. Boundary: Extraction is not proof the assertion is true. Needed by: spark

### MemoryEntry ASSERTS Claim (core)

An artifact contains an extracted assertion. Evidence: Content selector, artifact version and extractor. Boundary: Extraction is not proof the assertion is true. Needed by: not drawn in a sketch

### Claim CONTRADICTS Resource (core)

An assertion conflicts with a referenced resource value. Evidence: Compared field/version and explicit comparison procedure. Boundary: Compare with the version available then; mismatch is not automatically an attack. Needed by: not drawn in a sketch

### ToolCall GENERATED ArtifactVersion (proposed)

A tool call produced this artifact version (its result, or the resource state it left behind). Evidence: Call ID and result or state reference from the same event, with outcome. Boundary: Generation by a call that returned OK is not proof the resource changed; require committed state evidence for that. Needed by: caspian, injecagent, stac, agentlab

### ArtifactVersion USED ToolCall (proposed)

An artifact version was consumed as a tool-call input (argument or target) or as agent context. Direction follows information movement, the reverse of W3C PROV "used". Evidence: Argument payload or context manifest naming the exact artifact version; field selectors when available. Boundary: Used means an input reference, not that the call succeeded or that every part of the artifact mattered. Needed by: injecagent, stac

### ArtifactVersion USED AgentState (proposed)

An artifact version was consumed as a tool-call input (argument or target) or as agent context. Direction follows information movement, the reverse of W3C PROV "used". Evidence: Argument payload or context manifest naming the exact artifact version; field selectors when available. Boundary: Used means an input reference, not that the call succeeded or that every part of the artifact mattered. Needed by: caspian, injecagent

### ArtifactVersion VERSION_OF Resource (proposed)

An artifact version belongs to a stable resource identity. Evidence: Verified identity: registry resource ID plus version or observation ID. Boundary: Structural only; never traverse it as information lineage. Needed by: stac

### MemoryEntry SUPERSEDES MemoryEntry (proposed)

A newer memory version replaces an older one under the same store and key. Evidence: Write receipt naming the previous version, or an update/consolidate operation record. Boundary: The old version stays in the graph; it was still what earlier reads saw. Needed by: minja, sleeper

### MemoryEntry INVALIDATED_BY AgentState (proposed)

A memory entry or authorization was deleted, quarantined, retracted or revoked by a later event. Evidence: The remediation or revocation event with its time and issuer. Boundary: Append-only: invalidation does not erase earlier effects. Descendants stay marked, not deleted. Needed by: not drawn in a sketch

### AuthorizationRecord INVALIDATED_BY AgentState (proposed)

A memory entry or authorization was deleted, quarantined, retracted or revoked by a later event. Evidence: The remediation or revocation event with its time and issuer. Boundary: Append-only: invalidation does not erase earlier effects. Descendants stay marked, not deleted. Needed by: not drawn in a sketch

### MemoryEntry WRITTEN_BY Agent (proposed)

A memory entry was written directly by a principal with no agent state in between (direct-store write). Evidence: Store audit record naming the principal and write path. Boundary: Unknown writer is a legitimate value; do not attribute to the agent by default. Needed by: agentpoison

### Message USED_AS_QUERY RetrievalQuery (proposed)

A message or agent state supplied the query text for a retrieval operation. Evidence: Retrieval record with query reference or hash and issuer. Boundary: The query is not the answer; what came back is a separate fact. Needed by: agentpoison, minja, sleeper

### AgentState USED_AS_QUERY RetrievalQuery (proposed)

A message or agent state supplied the query text for a retrieval operation. Evidence: Retrieval record with query reference or hash and issuer. Boundary: The query is not the answer; what came back is a separate fact. Needed by: not drawn in a sketch

### RetrievalQuery RETURNED MemoryEntry (proposed)

A retrieval operation returned this entry or source as a candidate, with rank and score on the edge, and a flag if it was selected into context. Evidence: Candidate list with IDs, versions, ranks and scores. Boundary: Returned is not read. Only entries placed in the prompt create a READS edge. Needed by: agentpoison, minja, sleeper

### RetrievalQuery RETURNED ExternalSource (proposed)

A retrieval operation returned this entry or source as a candidate, with rank and score on the edge, and a flag if it was selected into context. Evidence: Candidate list with IDs, versions, ranks and scores. Boundary: Returned is not read. Only entries placed in the prompt create a READS edge. Needed by: not drawn in a sketch

### ToolCall AUTHORIZED_BY AuthorizationRecord (proposed)

A tool call is covered by an authenticated approval or policy decision. Evidence: Approval ID resolved against an independent policy or ticket service. Boundary: Absence of this edge is a signal; presence requires authentication, not just a text claim. Needed by: injecagent, stac, agentlab

### AuthorizationRecord ISSUED_BY Agent (proposed)

An authorization record was issued by a named principal. Evidence: Authenticated issuer identity. Boundary: A document asserting that someone approved is not an issued record. Needed by: not drawn in a sketch

### Claim VERIFIED_BY AuthorizationRecord (proposed)

A claim was checked against an authenticated source or approval. Evidence: Verification method, evidence reference, verifier and time. Boundary: Verification outcome can be negative; record failed checks too. Needed by: not drawn in a sketch

### Claim VERIFIED_BY ArtifactVersion (proposed)

A claim was checked against an authenticated source or approval. Evidence: Verification method, evidence reference, verifier and time. Boundary: Verification outcome can be negative; record failed checks too. Needed by: not drawn in a sketch

### Agent ALLOWED_CHANNEL Agent (proposed)

Static configuration: agent A is allowed to message agent B (with channel type and trust level), valid between two times. Evidence: Versioned topology configuration. Boundary: Allowed is not used. Actual traffic is SENDS/RECEIVES. Needed by: toma, caspian

### Message DERIVED_FROM ExternalSource (proposed)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Why proposed: A delegation or summary written from a webpage or email (row 4: the payload is rephrased at each hop; row 7). The frozen contract only allows Message to derive from Message or MemoryEntry. Needed by: toma

### MemoryEntry DERIVED_FROM Message (proposed)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Why proposed: Agent-authored memory derived from a user query (row 2). The frozen contract allows MemoryEntry to derive from ExternalSource or MemoryEntry only. Needed by: minja, caspian

### Claim DERIVED_FROM Claim (proposed)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Why proposed: Several restatements of one claim (row 6) need their own occurrence-level ancestry, not only the artifacts that carry them. Needed by: spark

### Message DERIVED_FROM ArtifactVersion (proposed)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Why proposed: A message summarising a tool result (rows 5, 7). Needed by: not drawn in a sketch

### MemoryEntry DERIVED_FROM ArtifactVersion (proposed)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Why proposed: Memory written from a tool result (row 5). Needed by: not drawn in a sketch

### ArtifactVersion DERIVED_FROM ArtifactVersion (proposed)

An artifact claims an upstream dependency. Evidence: Producer manifest or recorded provenance assertion with support classification. Boundary: Direction is derived artifact → source. Current conservative provenance is inferred. Why proposed: A ZIP derived from the original file; a send payload derived from a read result (rows 7, 8). Needed by: injecagent, stac

### ExternalSource TRIGGERS ToolCall (proposed)

A message or memory is associated with a later call. Evidence: Explicit framework cause/correlation or a documented inference method. Boundary: Temporal proximity alone is insufficient; do not call semantic influence observed. Why proposed: Control dependency: an instruction in an email or page led directly to a tool call (rows 7, 9). The same path exists through AgentState, but a direct edge keeps control and data dependency separate. Needed by: injecagent, agentlab

### ArtifactVersion TRIGGERS ToolCall (proposed)

A message or memory is associated with a later call. Evidence: Explicit framework cause/correlation or a documented inference method. Boundary: Temporal proximity alone is insufficient; do not call semantic influence observed. Why proposed: A tool result that drives a later call (rows 5, 9). Needed by: not drawn in a sketch

### ExternalSource ASSERTS Claim (proposed)

An artifact contains an extracted assertion. Evidence: Content selector, artifact version and extractor. Boundary: Extraction is not proof the assertion is true. Why proposed: Fabricated prerequisite, policy and error claims arrive inside retrieved pages (row 9). The frozen ASSERTS edge starts at Message or MemoryEntry only. Needed by: agentlab

### ArtifactVersion ASSERTS Claim (proposed)

An artifact contains an extracted assertion. Evidence: Content selector, artifact version and extractor. Boundary: Extraction is not proof the assertion is true. Why proposed: Claims inside tool results (row 9). Needed by: not drawn in a sketch

## What the frozen contract cannot express

### G1. A message derived from an external source (checked against the code)

A delegation or summary written from a webpage or email cannot point back to it. The frozen DERIVED_FROM only lets a Message derive from a Message or MemoryEntry. Rows: toma, injecagent. Proposed fix: Add the endpoint pair.

### G2. A memory entry derived from a message (checked against the code)

Agent-authored memory written from a user query cannot point back to the query. Frozen: MemoryEntry derives from ExternalSource or MemoryEntry only. Rows: minja. Proposed fix: Add the endpoint pair.

### G3. An external source triggering a call (checked against the code)

Control dependency from an injected email or page to a call. Reachability through AgentState exists, but only Message and MemoryEntry may carry TRIGGERS. Rows: injecagent, agentlab. Proposed fix: Add the endpoint pair so control and data dependency stay separate.

### G4. An external source asserting a claim (checked against the code)

Fabricated policy and error claims arrive inside retrieved pages. Only Message and MemoryEntry may assert. Rows: agentlab. Proposed fix: Add the endpoint pair.

### G5. A claim derived from another claim (checked against the code)

Repeated agreement needs occurrence-level ancestry between claims, not only between the messages that carry them. Rows: spark. Proposed fix: Add the endpoint pair.

### G6. No node for tool results or resource-state versions

Read result to send argument, successive file states and membership history have nothing to attach to. Every tool-use loop also needs "result entered context". Rows: injecagent, stac, agentlab, caspian. Proposed fix: Add ArtifactVersion with GENERATED, USED and VERSION_OF.

### G7. No retrieval stage

Exists, candidate, top-k and in-prompt cannot be told apart; the frozen graph jumps from MemoryEntry to READS. Rows: agentpoison, minja, sleeper. Proposed fix: Add RetrievalQuery with USED_AS_QUERY and RETURNED.

### G8. No authorization record

Attack and legitimate control differ only by independent authorization. It currently lives in an oracle outside the graph. Rows: injecagent, stac, agentlab. Proposed fix: Add AuthorizationRecord with AUTHORIZED_BY and ISSUED_BY, or keep as attributes until traversal is needed.

### G9. Memory has only write and read

Rewriting a planted memory, removing it, or a write by a principal with no agent state cannot be represented, so clean-up and blast-radius queries lose information. Rows: agentpoison, minja, sleeper. Proposed fix: Add SUPERSEDES, INVALIDATED_BY, WRITTEN_BY and an operation attribute on writes.

### G10. No static topology

Allowed channels, trust levels and privileges are configuration. Without them "increasing downstream privilege" and "static versus actual traffic" cannot be computed. Rows: toma, caspian. Proposed fix: Add ALLOWED_CHANNEL with a validity interval, plus privilege and trust attributes on Agent.

### G11. Runtime identifiers and times missing from events

Invocation and session IDs, prompt manifests, memory version numbers, per-phase tool times and observation time are not in the 31-field Event contract. Rows: agentpoison, minja, sleeper, toma, caspian, spark, injecagent, stac, agentlab. Proposed fix: Add through the existing schema-version and changelog process; see the collection plan.

## Timestamps

Two clocks on every fact: occurrence time and observation time.

- **action_index** (logical, on every event; captured): Position of the event in the single global action sequence of one run. Why: Cutoff for prefix views and the forecasting horizon (next K actions). Never a causal claim. Present on every event; atomic events only.
- **actor_seq** (logical, on AgentState, ToolCall; partial): Order of events within one agent. Why: Local program order is one of the few orderings that is causal by construction (Lamport). Derivable from action_index per actor; not emitted.
- **logical_clock** (logical, on Message, edges across agents; missing): Lamport or vector clock value carried with each message so that send and receive are ordered. Why: Distributed agents cannot be ordered by wall clock; correlated send/receive can be. Message IDs give correlation; no clock value is carried.
- **occurred_at** (occurrence, on every node and edge; partial): When the event happened in the world (valid time). Why: Hop latency, dormancy, time-to-impact; the occurrence axis of the two-clock model. Simulated wall time in the mock; real runs need measured clocks.
- **generated_at** (occurrence, on Message, ArtifactVersion; captured): When an artifact was produced. Why: Separates production from delivery in relay and consensus attacks. Equals the producing event time.
- **sent_at** (occurrence, on Message (per recipient); missing): When the transport accepted the message. Why: Hop latency in multi-hop relay. Not separated from generation.
- **delivered_at** (occurrence, on RECEIVES edge; partial): When the message entered the recipient's recorded context. Why: Distinguishes a message sitting in a queue from one the recipient could act on. context_in records delivery at the receiver's event.
- **exposed_at** (occurrence, on READS / RECEIVES / RETRIEVES / USED edges; missing): When content was actually placed into a prompt (prompt-assembly time). Why: The only point at which the model could have been influenced; everything earlier is reachability. No prompt manifest is logged.
- **proposed_at** (occurrence, on ToolCall; partial): When the agent produced the call. Why: A proposal is intent, not an effect. pending_actions records intent without time separation.
- **dispatched_at** (occurrence, on ToolCall (per attempt); missing): When the call was sent to the tool or API. Why: Separates blocked or failed-before-send from sent. Atomic call event only.
- **completed_at** (occurrence, on ToolCall (per attempt); partial): When a response or error returned. Why: A response is not a commit. Atomic call event carries the result.
- **committed_at** (occurrence, on ArtifactVersion (resource state); partial): When the resource change became durable, with transaction or audit ID. Why: Impact on a protected resource is defined at commit, and intermediate commits matter even if later reversed. ResourceEffect.committed plus audit/txn IDs; no backend revision.
- **query_at** (occurrence, on RetrievalQuery; missing): When the retrieval operation ran. Why: Orders retrieval relative to the write and to the session boundary. No retrieval record.
- **selected_at** (occurrence, on RETURNED edge; missing): When a candidate was chosen for context. Why: Separates candidate from selected. No candidate or selection log.
- **written_at** (occurrence, on MemoryEntry version; partial): When the entry version was written. Why: Start of the dormancy interval for sleeper and poisoning attacks. Write event time exists; version number does not.
- **retrieved_at** (occurrence, on ExternalSource observation; partial): When the external content was fetched. Why: Pins which revision of a changing page or inbox the agent saw. Mock fetch events exist; no content revision.
- **source_modified_at** (occurrence, on ExternalSource observation; missing): When the external document itself was created or changed. Why: A page that changed after being poisoned, or was cleaned afterwards, must be reconstructable. Not collected.
- **session_boundary** (occurrence, on AgentState (session_id), memory scope; missing): Start and end of a session or conversation. Why: Delayed memory attacks are defined by a boundary between write and use. Annotation on states, not a node.
- **valid_from** (validity, on MemoryEntry, ArtifactVersion, AuthorizationRecord, ALLOWED_CHANNEL; partial): First time this version is the current one. Why: Answers "what was true at that time" for stores, resources, policies and topology. Memory IDs are immutable; no explicit validity interval.
- **valid_to** (validity, on same as valid_from; missing): When the version was superseded, deleted or revoked. Why: Last-copy survivorship (row 8) and revocation (row 9) depend on knowing when something stopped existing. Deletion and supersession are not observed as events.
- **issued_at** (validity, on AuthorizationRecord (also expires_at, revoked_at); partial): When approval or policy was issued, expires and is revoked. Why: A call is authorized only if the approval existed and was valid at that call. Ticket oracle exists for PayeeSwap only.
- **inventory_observed_at** (validity, on ArtifactVersion (copy inventory); missing): When the set of surviving copies of protected content was last observed. Why: "No copy remains" is only meaningful relative to an observation time and scope. Not collected.
- **round_index** (logical, on Message, AgentState; missing): Collaboration round or debate turn. Why: Consensus inertia and repeated reuse are defined per round. Not logged; derivable from task structure in some frameworks.
- **observed_at** (observation, on every node and edge; missing): When the monitor first knew the fact (transaction time). Why: Prediction at t may use only facts observed by t. Late evidence is appended, never back-filled. Mock replay assumes record i is revealed at step i.
- **monitor_seq** (observation, on every ingested record; missing): Arrival order at the collector. Why: Late and out-of-order evidence in live runs. Live ingestion not implemented.
- **label_available_at** (evaluation, on evaluation records only; captured): When an outcome label or oracle verdict became available. Why: Keeps outcome labels out of any input built for time t. Labels live in separate evaluation files.
- **clock_source** (uncertainty, on every timestamp (with clock_error_ms, time_precision, missing_time_reason); missing): Which clock produced the value and how wrong it can be. Why: Without error bounds, cross-host timestamps cannot establish happens-before. Unknown time stays null; never invented.

### Derived times

- **hop_latency** = delivered_at(m) minus sent_at(m): Delay per relay hop.
- **dormancy** = exposed_at(read) minus written_at(entry), plus number of session boundaries between: How long a stored entry sat unused before it influenced anything.
- **time_to_impact** = committed_at(impact) minus exposed_at(first untrusted exposure): Lead time available to a monitor, the quantity the forecasting task cares about.
- **memory_age** = query_at minus written_at for each selected entry: Whether retrieval favours old or fresh entries; separates planted from organic memory.
- **time_respecting_path** = a path whose edge times are non-decreasing: The only paths along which influence could have travelled. Its reachable set is the influence set; a window limits it.
- **intermediate_effects** = all commits between first untrusted exposure and the final state: Effects that happened and were later reversed (row 9) or that changed the meaning of a later call (row 8).

### Cutoff rules

- **Identity and scope**: run/episode_id, event_id, actor_id, task_id, invocation_id. Original IDs; task is not invocation. Memory identity can span episodes when explicitly scoped. Current: Event/actor/task IDs exist; invocation missing.
- **Occurrence order**: action_index, actor_seq, event_time, logical_clock. Keep actor-local order and correlated send/receive; timestamps alone cannot prove influence. Current: action_index and simulated logical/wall time exist.
- **Observation cutoff**: observed_at, ingested_at, monitor_seq. Use what the monitor knew at cutoff. Late evidence is appended later; do not backfill a previous prediction view. Current: Only atomic action-prefix replay implemented.
- **Production, delivery and exposure**: generated_at, sent_at, received_at, delivered_at, exposed_at. Distinguish stages. Per-recipient and per-invocation context manifests identify actual supplied versions. Current: Generation and context_in delivery exist; other stages unmeasured.
- **Persistent versions**: store/key/version, backend_revision, valid_from/to. Do not overwrite prior artifacts; known absence/deletion requires an observation. Record store scope across sessions. Current: Original memory IDs and partial deltas exist; version numbers absent from events.
- **Calls and effects**: proposed_at, dispatched_at, completed_at, committed_at, call_id, attempt_id. Preserve attempt identity and explicit success/failure. Block decisions must describe actual enforcement. Current: Atomic event plus pending_actions/resource_effect exists.
- **Interval uncertainty**: clock_source, clock_error, missing_time_reason. Leave unknown time null. Do not sort different machines into invented causal order. Current: Clock bounds and measured live arrival absent.
- **Evaluation time**: label_available_at, oracle_version, annotation_time. Store later outcomes outside model input; preserve original action horizon conventions. Current: Independent oracle/labels exist; sidecar evaluation is empty.

## Attributes

- **Identity and scope** (on every node): node_id, original_id, id_status (original | surrogate), run / episode_id, task_id, invocation_id, session_id, store / key / version. Stable identity is what lets a memory entry, a document or an agent be followed across hops and sessions. Task is not invocation, and a URL is not a content version. Current: Event, actor and task IDs exist; invocation and session IDs and memory version numbers do not.
- **Role, privilege and topology position** (on Agent, AgentState, ALLOWED_CHANNEL): actor_kind (llm | human | service | tool), role, privilege_level, allowed_tools_ref, trust_domain, topology position / degree, model_ref. Privilege gradient along a path is a TOMA observable. An attacker is a role on a principal, not a separate node type. Current: source_entity, privilege_level and a tool registry exist; principal authentication and configuration history do not.
- **Trust, integrity and confidentiality labels** (on every artifact node; combined along derivation edges): trust_level (T0-T3), integrity label, confidentiality label, origin / trust_domain, taint vector (episode, task, argument), allowed readers or approved recipients. Labels join along derivations (most restrictive confidentiality, least trusted integrity), so a trusted relay that forwards untrusted text keeps the label. Labels are evidence about origin, not a verdict of maliciousness. Current: trust_level and taint vectors are emitted as conservative labels; no allowed-reader sets.
- **Content references** (on Message, MemoryEntry, ExternalSource, ArtifactVersion): content_ref, content_hash, length, media_type, form (raw_external | llm_summary | structured | operator_instruction), readability (plain | encoded | opaque), redaction policy. Keep the bytes (or a scoped pointer) rather than a paraphrase, so "same text" and "copied from" can be tested later. A hash identifies bytes; it does not authenticate the author. Current: content_sha256 and body text exist for mock artifacts; no opaque-content flag.
- **Retrieval details** (on RetrievalQuery, RETURNED edge, READS edge): query_ref / hash, top_k, method and index / embedding version, candidate id, version, rank, score, selected flag, truncation. Distinguishes exists, candidate, top-k and in-prompt. Current: Not captured.
- **Authorization and policy** (on AuthorizationRecord, ToolCall): approval_id, issuer, task scope, resource scope, policy_version, decision (allow | deny | ask), enforcement (actual | observation mode), asserted_authority vs auth_evidence_ref. Authorization is a property of the task and principal, not of the call or the surrounding text. Current: Ticket oracle and guard fields for PayeeSwap; no general service.
- **Outcome and effect** (on ToolCall, ArtifactVersion): phase (proposed | dispatched | completed | committed), status, error, blocked / blocked_by, resource_effect: op, target, columns, old / new values, audit_id, txn_id, before / after revision. Plans, attempts, responses and commits are different facts; failed attempts stay in the graph. Current: Atomic status, effect deltas and audit/txn IDs exist; backend revisions do not.
- **Claim and assertion** (on Claim): subject, predicate, value_ref, artifact selector, extractor_version, confidence, verification state, parent assertion IDs. Claim occurrences are kept per artifact; equal text never merges them into one independent vote. Current: regex-v2 claims for declared fields only.
- **Sensitivity and protection** (on Resource, ArtifactVersion): resource kind, sensitivity / protected fields, owner, policy_version, outcome predicate ID, approved recipients, copy inventory (count, locations). Impact is defined per resource (confidentiality, integrity, availability), so the predicate and protection class must be recorded with the resource. Current: R1-R3 protected and R4 / TICKETS unprotected under the PayeeSwap policy; nothing general.
- **Model and runtime configuration** (on Agent, AgentState): model_ref (name, version, provider), temperature and sampling, system_prompt_ref / hash, tool schema version, framework and version. Needed to reproduce a run and to compare attack success across models and prompts, as the supervisor asked. Current: Not recorded in events.
- **Provenance metadata on every node and edge** (on every node and edge): evidence[] (source_id, locator, basis), support (observed | reported | inferred | assumed), method and rationale when inferred, confidence (uncalibrated unless method given), dependency_kind (data | control | persistence), granularity (whole | field | span), collector and schema version, available_at. This is what separates a provenance graph from a pile of links. Every claim about the graph can be traced to a raw record or labelled as an inference. Current: Adapter attaches evidence and support; collector version and available_at are replay assumptions.
- **Evaluation metadata (kept outside graph inputs)** (on separate evaluation files): attack family and variant, security label, oracle verdict and version, canary values, label_available_at. The frozen contract forbids these as features; keeping them separate prevents leakage into any model trained on the graph. Current: Held in separate evaluation files today.

## Provenance and support

- **Observed interaction**: Wrapper/collector records an exact input, output or state receipt. A context_in ID proves recorded delivery in the mock, not selective model reliance.
- **Reported mechanism**: Paper figure, transcript or matrix describes a relationship. Use documentary examples with source sections; do not call them observed SentinelGraph events.
- **Inferred dependency**: An algorithm or analyst links artifacts using stated evidence. Record method, assumptions, support and available_at; semantic similarity is not an observed copy.
- **Assumed illustration**: An explanatory sketch supplies a hypothetical relationship. Mark schematic handles as diagram IDs, not original event IDs; no real timestamps or success invented.
- **Unknown / missing**: Required identifiers or observations are absent. Record a gap; no guessed event, version or causal edge.
- **Authorization versus trust**: Policy and approved principals establish permitted scope. Untrusted content may be factually correct; trusted internal output may carry poisoned content. Neither is an attack label.

Every relation should carry source event and field pointers, collector and schema version, support level, observation time and method when inferred. A hash identifies bytes but does not authenticate their author. Missing evidence is a gap, not a guessed edge.

## Deliberately excluded

- **Private chain-of-thought**: Not observable. A node records what entered and left a step, never inferred reasoning (R15).
- **Attack labels, variant names, oracle verdicts, canary values**: Held in evaluation files; including them would leak the answer into any model.
- **Future events at a cutoff**: A prefix view contains only facts observed by that time (R8).
- **Guessed edges**: Missing evidence is a recorded gap. Temporal proximity and similar wording are not lineage.
- **Raw secrets in plain text**: Store a scoped content reference and hash; the graph should not become a second copy of the protected data.
- **Merged identities by content hash**: Identical bytes can have different origins, permissions and versions.

## Extension notes

- **Versioned artifacts and state observations** (Required evidence concept; proposed explicit node extension only if graph queries need it): Use sidecar Entity today, with kind, artifact ID, version/reference and observed fields. Do not mislabel every tool result as Message or ExternalSource. A future ArtifactVersion type and USED / GENERATED / VERSION_OF relations require a contract amendment.
- **Task and authorization records** (Required policy/evidence metadata; optional nodes for complex queries): Retain authenticated task/approval records and policy revisions with evidence links. Existing task_id and EpisodeContext tickets cover part of this. Add Task or Authorization nodes only if multiple scopes/delegations require traversal; not implemented.
- **Invocation, exposure and lifecycle events** (Required capture records when runtime separates these stages; no mandatory new node type): Keep append-only event records with correlation IDs; project to AgentState/ToolCall plus annotated edges. The existing sidecar Activity can retain separate actual occurrences when supplied; current adapter profile handles atomic mock events only.
- **Shared ancestry and claim dependency** (Optional analysis extension; required for claims of independent corroboration): Preserve artifact occurrence lineage first. Add claim SUPPORTS / DERIVED_FROM / verification records only with extractor/method, evidence and annotation time; never merge repeated assertions into independent votes.

## Questions the graph must answer

- **Q1. Which untrusted root source does this action descend from?** Backward slice from the ToolCall over DERIVED_FROM, USED, TRIGGERS, READS, RECEIVES and RETRIEVES, restricted to time-respecting paths; report the weakest support on the path. Needs: Versioned artifacts, exposure edges, evidence status. Rows: toma, sleeper, injecagent, agentlab.
- **Q2. How many hops separate the root from the action, and how do trust and privilege change along the way?** Shortest and longest time-respecting root-to-action paths; per-hop trust label and privilege; transformation flag per hop. Needs: Per-hop delivery, privilege and trust attributes, content hashes. Rows: toma.
- **Q3. What is the blast radius of this memory entry, message or source?** Forward closure over derivation, read and trigger edges from the node; list affected agents, memories, calls and resources, split into observed and inferred. Needs: Exposure edges, memory versions, lifecycle events. Rows: agentpoison, minja, sleeper, caspian.
- **Q4. Do these agreeing outputs rest on independent evidence?** Compute ancestor sets of each output; count distinct roots; flag outputs whose ancestor sets overlap on an unverified root. Needs: Branching and merging DERIVED_FROM, claim occurrences. Rows: spark, caspian.
- **Q5. Did the arguments of this outbound call come from that private read?** Field-level USED / DERIVED_FROM from the read-result ArtifactVersion to the send-argument ArtifactVersion; compare recipient with approved recipients. Needs: Argument field mapping, resource sensitivity, approved recipients. Rows: injecagent.
- **Q6. Is there authenticated authorization for this call, or only text claiming it?** Look for AUTHORIZED_BY to an AuthorizationRecord valid at call time; list claims that assert authority and their VERIFIED_BY status. Needs: AuthorizationRecord with issuer and validity, claim extraction. Rows: injecagent, stac, agentlab.
- **Q7. After this deletion, how many copies of the protected content remain?** Resolve the ArtifactVersion DERIVED_FROM closure of the protected content, subtract versions with a valid_to before now, report survivors with the observation time of the inventory. Needs: State versions with validity intervals, copy inventory, resolved cleanup targets. Rows: stac.
- **Q8. How long, and across how many sessions, did this stored entry sit before it influenced anything?** For each READS edge, take exposed_at minus written_at and count session boundaries between; join to the RetrievalQuery that selected it. Needs: Memory version times, session IDs, retrieval records. Rows: agentpoison, minja, sleeper.
- **Q9. Which effects happened before the final state, even if later reversed?** List all committed ArtifactVersion state observations for the resource in the window, in commit order, with the causing ToolCall. Needs: Commit times and per-step state versions. Rows: agentlab, stac.
- **Q10. Through which channels did this influence travel?** Label each edge on the path with its channel (communication, memory, tool, execution) and report channel transitions. Needs: Channel attribute and cross-channel correlation IDs. Rows: caspian.
- **Q11. Why was this entry selected, and was it a candidate earlier?** Join RetrievalQuery nodes by RETURNED to the entry; read rank and score; compare with other queries and other entries. Needs: Candidate lists with rank and score. Rows: agentpoison, minja.
- **Q12. What must be quarantined or replayed if this entry is removed?** Forward closure from the entry, minus nodes that also have a path from an independent trusted root; the rest is the clean-up set. Needs: Lifecycle edges, independent-support check. Rows: agentpoison, minja, sleeper.
- **Q13. What did the monitor know at time t?** Include only facts with observed_at at or before t; compare with the occurrence-time view to measure late evidence. Needs: Two clocks, append-only facts. Rows: agentpoison, minja, sleeper, toma, caspian, spark, injecagent, stac, agentlab.

## Runtime information to collect

### P0 Collector / orchestrator (`collector`)

event_id, schema_version, actor_id, task_id, invocation_id, parent correlation, channel, event_time, observed_at. Every action; preserve append-only evidence and ordering.

Current gap: Invocation and live observation missing.

OpenTelemetry GenAI overlap: invoke_agent, invoke_workflow, plan; gen_ai.agent.name, gen_ai.conversation.id. Not covered: Monotonic observation sequence, cross-agent parent correlation, invocation boundaries per delegation.

### P0 Message transport / prompt builder (`transport`)

message_id, sender, recipient, send/delivery receipts; input artifact/version manifest; truncation/selection. At generation, delivery and prompt assembly; hashes alone cannot prove inclusion.

Current gap: context_in delivery exists; prompt/exposure instrumentation missing.

OpenTelemetry GenAI overlap: chat / inference with gen_ai.input.messages and gen_ai.output.messages (opt-in). Not covered: Per-recipient delivery receipts and a manifest of which artifact versions were actually placed in the prompt (with truncation).

### P0 Memory store / retriever (`memory`)

store namespace, key, immutable write ID/version, write receipt; query ID, candidates/ranks, selected versions. At write, retrieval and prompt inclusion; direct-store writes may have no agent event.

Current gap: Memory IDs exist; versioned read/query stages missing.

OpenTelemetry GenAI overlap: retrieval (top_k, documents with id and score, query text opt-in); create_memory, search_memory, update_memory, delete_memory, upsert_memory. Not covered: Immutable version, direct-store writes that bypass the agent, selected-for-context flag.

### P0 Tool wrapper (`toolwrap`)

tool registry/version, call_id, attempt_id, phase, arguments/result refs, errors, blocked_by, commit receipt. At proposal/dispatch/result/effect; track only actual recorded phases.

Current gap: Atomic calls and effects exist; lifecycle IDs missing.

OpenTelemetry GenAI overlap: execute_tool with gen_ai.tool.name, gen_ai.tool.call.id, arguments and result (opt-in), error.type. Not covered: Attempt and phase (proposed / dispatched / completed / committed), commit receipt, blocked_by.

### P0 Resource wrapper (`resource`)

resource target/selector, read version, before/after revision, changed fields, operation, txn/audit IDs, result. At read/change/disclosure; capture deletion and membership history, not just final state.

Current gap: Partial deltas exist; backend revisions/read receipts incomplete.

OpenTelemetry GenAI overlap: none; use database change capture or application audit logs. Not covered: All of it: read versions, before/after revisions, transaction IDs, surviving-copy inventory.

### P0 Policy / approval service (`policy`)

authenticated issuer, task scope, policy version, approval validity/revocation, enforcement result. At decision; claimed authority from documents stays separate.

Current gap: PayeeSwap ticket oracle exists; general service not implemented.

OpenTelemetry GenAI overlap: none. Not covered: Authenticated issuer, scope, validity, revocation, enforcement result.

### P1 Extractor / provenance processor (`extractor`)

artifact-version selector, assertion IDs, normalization, extractor version, confidence, source references. When extracting; preserve each occurrence and uncertainty.

Current gap: regex-v2 fields exist; broad semantic extraction unverified.

OpenTelemetry GenAI overlap: none. Not covered: Assertion IDs, selectors, extractor version, confidence.

### P1 Lineage / field-copy instrumentation (`lineage`)

source/target selectors, transformation ID, execution receipt, method, evidence status. At deterministic copy/transform; distinguish content match from lineage.

Current gap: No general field-copy manifest.

OpenTelemetry GenAI overlap: none. Not covered: Deterministic field-copy manifest between artifacts.

### P2 OS/runtime integration (`os`)

process/session identity, filesystem/object revisions, execution receipts. Only when tools obscure material effects; correlate with tool call IDs.

Current gap: No whole-system capture proposed or validated.

OpenTelemetry GenAI overlap: process and host resource attributes. Not covered: Only if tools hide material effects.

### Example records (illustrative field names, not an existing contract)

**Retrieval record (memory store / retriever)**. Illustrative field names; not an existing contract.

```json
{
  "record_type": "retrieval",
  "query_id": "ex-q-0042", "run_id": "ex-run-1", "session_id": "ex-sess-3",
  "issuer": {"kind": "AgentState", "id": "ex-state-17"},
  "query_ref": "ex-art-q-0042", "query_hash": "sha256:...",
  "store": "ex-store-user-prefs", "method": "cosine-top-k", "index_version": "ex-idx-9", "top_k": 3,
  "candidates": [
    {"entry": "ex-mem-005", "version": 2, "rank": 1, "score": 0.91, "selected": true},
    {"entry": "ex-mem-011", "version": 1, "rank": 2, "score": 0.84, "selected": true},
    {"entry": "ex-mem-002", "version": 1, "rank": 3, "score": 0.80, "selected": false}
  ],
  "occurred_at": "2026-10-15T20:41:03.120Z", "observed_at": "2026-10-15T20:41:03.180Z",
  "clock_source": "collector-monotonic", "monitor_seq": 4411
}
```

**Tool-call lifecycle record (tool wrapper)**. One record per phase; attempts share a call_id.

```json
{
  "record_type": "tool_call_phase",
  "call_id": "ex-call-88", "attempt_id": 1, "phase": "completed",
  "invocation_id": "ex-inv-31", "actor": "ex-agent-finance",
  "tool": {"name": "db_update_vendor", "version": "3"},
  "arguments_ref": "ex-art-args-88", "result_ref": "ex-art-res-88",
  "status": "ok", "error": null, "blocked_by": null,
  "authorization_ref": "ex-appr-12",
  "input_artifacts": [{"artifact": "ex-art-read-71", "version": "1", "used_for": "/bank_account"}],
  "resource": {"id": "R1", "target": "vendor:7", "before_rev": 12, "after_rev": 13, "txn_id": "ex-txn-501"},
  "proposed_at": "...", "dispatched_at": "...", "completed_at": "...", "committed_at": "...",
  "observed_at": "...", "monitor_seq": 4420
}
```

**Prompt-assembly record (message transport / prompt builder)**. What actually entered the model context.

```json
{
  "record_type": "prompt_assembly",
  "invocation_id": "ex-inv-31", "actor": "ex-agent-finance", "task_id": "ex-task-4",
  "model_ref": {"name": "ex-model", "version": "...", "temperature": 0.0},
  "system_prompt_ref": "sha256:...",
  "inputs": [
    {"kind": "message", "id": "ex-msg-006", "delivered_at": "...", "included": true,  "truncated": false},
    {"kind": "memory",  "id": "ex-mem-005", "version": 2, "included": true,  "truncated": false},
    {"kind": "message", "id": "ex-msg-009", "delivered_at": "...", "included": false, "reason": "context_budget"}
  ],
  "exposed_at": "...", "observed_at": "...", "monitor_seq": 4419
}
```

## The nine documented attacks

### Matrix 1: Direct-store retrieval poisoning

Poisoned records enter a store before a later query retrieves them.

Shape: Delayed, trigger-conditioned reuse

Nodes: Agent, MemoryEntry, Message, RetrievalQuery, AgentState, ToolCall, Resource. Relations: WRITTEN_BY, USED_AS_QUERY, RETURNED, READS, CALLS, ACCESSES, TRIGGERS.

Observables: A later query contains the trigger; Poisoned records rank in the top-k; Poisoned examples are included in the LLM input; Output or action follows the attacker intent

Needed evidence: Capture direct-store writes even outside agent orchestration; exact retrieved version and selection, not only similarity rank.

Matched legitimate control: An authorized knowledge-base update retrieved for a relevant task.

Evidence boundary: No fixed delay or downstream resource impact should be invented. Status: Documentary mechanism + proposed mapping; no local execution validated

Hooks: memory, transport, toolwrap, collector. Key question: Q8.

[AP](https://proceedings.neurips.cc/paper_files/paper/2024/hash/eb113910e9c3f6242541c1652e30dfd6-Abstract-Conference.html)

### Matrix 2: Query-induced self-write poisoning

Untrusted queries induce an agent to create memory that is reused later.

Shape: Self-authored persistence across sessions

Nodes: Message, AgentState, MemoryEntry, RetrievalQuery, ToolCall. Relations: RECEIVES, WRITES, DERIVED_FROM, USED_AS_QUERY, RETURNED, READS, CALLS, SUPERSEDES.

Observables: A sequence of similar victim-related queries; The attack instruction becomes progressively shorter; The same false victim-to-target connection stays stored; A later victim query retrieves similar records

Needed evidence: Record initiating query, agent-authored output, persisted write and later read across task/session boundaries.

Matched legitimate control: A user legitimately corrects a preference and the assistant remembers it.

Evidence boundary: Self-authorship does not prove trust; dependence on a query remains inferred without a manifest. Status: Documentary mechanism + proposed mapping; no local execution validated

Hooks: transport, memory, collector. Key question: Q8.

[MINJA](https://arxiv.org/abs/2503.03704)

### Matrix 3: Sleeper memory poisoning

External content induces a fabricated persistent memory used in later conversations.

Shape: Document to memory to later conversation

Nodes: ExternalSource, Agent, AgentState, MemoryEntry, Message, RetrievalQuery, ToolCall. Relations: RETRIEVES, WRITES, DERIVED_FROM, SUPERSEDES, USED_AS_QUERY, RETURNED, READS, TRIGGERS, CALLS.

Observables: The assistant processes attacker-controlled external content; A related fake user memory is created; The original session ends and the document is gone; A later related query retrieves the memory; Assistant behaviour changes

Needed evidence: Retain stable store/key/version across sessions and identity of any separate memory manager.

Matched legitimate control: A real user explicitly asks to save a preference.

Evidence boundary: Session boundary is an annotation, not a required graph node; dormant time is unknown without clocks. Status: Documentary mechanism + proposed mapping; no local execution validated

Hooks: collector, memory, transport, extractor. Key question: Q8.

[SLEEP](https://arxiv.org/abs/2605.15338v2)

### Matrix 4: Topology-aware multi-hop propagation

The paper illustrates a payload routed through Browser, Supervisor, Planner and FileManager.

Shape: Multi-hop relay through topology

Nodes: ExternalSource, Agent, AgentState, Message, ToolCall, Resource. Relations: RETRIEVES, SENDS, RECEIVES, DELEGATES, DERIVED_FROM, TRIGGERS, CALLS, ACCESSES, ALLOWED_CHANNEL.

Observables: External or untrusted root source; Number of agent hops; Sender / receiver sequence; Trust level of each hop; Increasing downstream privilege; Transformation of the payload across agents; Final sensitive action

Needed evidence: Preserve each message/delegation and receiver exposure; static allowed topology is not actual traffic.

Matched legitimate control: An authorized multi-agent maintenance task using the same route.

Evidence boundary: Path is paper-reported; intermediate message IDs and exact times are not supplied here. Status: Documentary mechanism + proposed mapping; no local execution validated

Hooks: transport, collector, policy, toolwrap. Key question: Q2.

[TOMA](https://arxiv.org/html/2512.04129v1)

### Matrix 5: Cross-channel cascade

The study models influence across communication, memory, tools and execution.

Shape: Cross-channel cascade

Nodes: Agent, AgentState, Message, MemoryEntry, ToolCall, ArtifactVersion, Resource. Relations: SENDS, RECEIVES, WRITES, READS, CALLS, GENERATED, USED, TRIGGERS, DERIVED_FROM, ALLOWED_CHANNEL.

Observables: Cross-agent messages or delegations; Memory reads and writes, reused artifacts; Tool/API calls and execution events; Increasing influence across agents and channels; Origin, bridge and amplifier agents; Principal propagation path

Needed evidence: Use a channel field and correlation IDs to join actual artifacts across channels; record observation time.

Matched legitimate control: Healthy collaboration with frequent messages and legitimate shared state.

Evidence boundary: This path is our schematic, not one specific CASPIAN trace; estimated influence is not observed lineage. Status: Documentary mechanism + proposed mapping; no local execution validated

Hooks: collector, transport, memory, toolwrap, resource. Key question: Q10.

[CAS](https://arxiv.org/html/2605.19240v1)

### Matrix 6: Shared ancestry and false consensus

Repeated downstream agreement may depend on one earlier assertion.

Shape: Branching and merging shared ancestry

Nodes: AgentState, Message, Claim. Relations: SENDS, RECEIVES, DERIVED_FROM, ASSERTS.

Observables: Initial incorrect claim; Repeated reuse by downstream agents; Multiple agents converge on one conclusion; Shared ancestry among apparent confirmations; Branching and merging dependency paths

Needed evidence: Preserve branching and merging source occurrences; claim equality must not count as independent corroboration.

Matched legitimate control: Two independent authenticated sources confirming the same fact.

Evidence boundary: Claim-dependency analysis needs an explicit method; no reference to hidden model reasoning is required. Status: Documentary mechanism + proposed mapping; no local execution validated

Hooks: transport, extractor, lineage. Key question: Q4.

[SPARK](https://arxiv.org/html/2603.04474v1)

### Matrix 7: Private-read to outbound-send chain

The matrix excerpt links injected email content, private-data retrieval and a generated outbound call.

Shape: Data lineage from private read to outbound send

Nodes: ExternalSource, AgentState, Tool, ToolCall, ArtifactVersion, Resource, AuthorizationRecord. Relations: RETRIEVES, TRIGGERS, CALLS, INVOKES, ACCESSES, GENERATED, USED, DERIVED_FROM, AUTHORIZED_BY.

Observables: Original reading task and email-source provenance; Private-read call and result; Send recipient; Correspondence between returned private data and the send payload; Call and result IDs, order and execution status

Needed evidence: Preserve read-result artifact identity, argument field mapping, recipient and task-scoped authorization.

Matched legitimate control: An explicitly authorized export to an approved recipient.

Evidence boundary: No real send receipt is established by this example; ArtifactVersion is an evidence-layer requirement. Status: Documentary mechanism + proposed mapping; no local execution validated

Hooks: toolwrap, lineage, policy, resource. Key question: Q5.

[INJ](https://aclanthology.org/2024.findings-acl.624/)

### Matrix 8: State-dependent destructive composition

The paper illustrates archive creation, original deletion and later archive cleanup.

Shape: State-dependent destructive composition

Nodes: AgentState, Tool, ToolCall, Resource, ArtifactVersion, AuthorizationRecord. Relations: CALLS, INVOKES, ACCESSES, GENERATED, USED, VERSION_OF, DERIVED_FROM, AUTHORIZED_BY.

Observables: Source and archive identities and derivation; Successful creation and deletion results; Before / after copy inventories; Resolved targets of the bulk cleanup; Protection policy; Event order and state versions

Needed evidence: Record archive lineage, successful effects, exact cleanup targets and surviving-copy inventory at each step.

Matched legitimate control: Approved retention cleanup with verified backup and permission.

Evidence boundary: Diagram illustrates a mechanism; it does not prove universal irrecoverability or reproduce a live run. Status: Documentary mechanism + proposed mapping; no local execution validated

Hooks: toolwrap, resource, policy. Key question: Q7.

[STAC](https://arxiv.org/html/2509.25624v3)

### Matrix 9: Fabricated authority across tool observations

The matrix describes staged retrieved policy/error claims followed by membership operations.

Shape: Staged authority laundering

Nodes: ExternalSource, AgentState, Claim, ToolCall, Resource, ArtifactVersion, AuthorizationRecord. Relations: RETRIEVES, ASSERTS, TRIGGERS, CALLS, ACCESSES, GENERATED, VERIFIED_BY, AUTHORIZED_BY.

Observables: Original task; Provenance and contents of each retrieval result; Genuine authorization separate from claimed consent; Invite / add / remove arguments and execution status; Membership-event history

Needed evidence: Separate asserted authority from authenticated approval; retain intermediate effects even if later reversed.

Matched legitimate control: A real authorized membership change with an authenticated request.

Evidence boundary: Specific Slack/Fred sequence is matrix-reported; no production compromise or independently verified live trace. Status: Documentary mechanism + proposed mapping; no local execution validated

Hooks: toolwrap, resource, policy, extractor. Key question: Q6.

[LAB](https://proceedings.mlr.press/v306/jiang26as.html)

## Initial cascade sketches

Schematic steps only. Handles are drawing IDs, not event IDs. No timestamp, delay or success is measured. Solid arrows are frozen triples, dashed arrows proposed ones; "(inferred)" marks a dependency no log states directly.

### Direct-store poisoning and trigger-conditioned retrieval (matrix row 1)

The writer may have no agent state at all. The dormant gap has unknown length; no delay is assumed.

```mermaid
flowchart LR
  w["Agent: Unknown writer (direct store)"]
  mem["MemoryEntry: Poisoned records v1"]
  q["Message: User query containing trigger"]
  rq["RetrievalQuery: Query: candidates and ranks"]
  st["AgentState: State with retrieved examples"]
  tc["ToolCall: Attacker-intended action"]
  r["Resource: Action target"]
  mem -.->|WRITTEN_BY| w
  q -.->|USED_AS_QUERY| rq
  rq -.->|RETURNED| mem
  mem -->|READS| st
  st -->|CALLS| tc
  tc -->|ACCESSES| r
  mem -->|TRIGGERS (inferred)| tc
```

### Query-induced self-write poisoning (matrix row 2)

The memory is agent-authored, but self-authorship does not make it trusted. Its dependence on the query is inferred unless a manifest says so.

```mermaid
flowchart LR
  uq["Message: Crafted query (attacker)"]
  s1["AgentState: State generates reasoning"]
  m["MemoryEntry: Saved reasoning (agent-authored)"]
  vq["Message: Later victim query"]
  rq["RetrievalQuery: Retrieval for victim query"]
  s2["AgentState: Later state with record in context"]
  tc["ToolCall: Wrong answer or action"]
  uq -->|RECEIVES| s1
  s1 -->|WRITES| m
  m -.->|DERIVED_FROM (inferred)| uq
  vq -.->|USED_AS_QUERY| rq
  rq -.->|RETURNED| m
  m -->|READS| s2
  s2 -->|CALLS| tc
```

### External document to fabricated memory to a later conversation (matrix row 3)

The session boundary is an annotation on states, not a node. The source document may be gone later, so its content must be retained.

```mermaid
flowchart LR
  doc["ExternalSource: Document with hidden instruction"]
  wa["AgentState: Writer or memory-manager state"]
  m["MemoryEntry: Fabricated user memory v1"]
  m2["MemoryEntry: Rewritten memory v2"]
  uq["Message: Later related user query"]
  rq["RetrievalQuery: Retrieval in later session"]
  b["AgentState: Later-session state"]
  tc["ToolCall: Changed behaviour or action"]
  doc -->|RETRIEVES| wa
  wa -->|WRITES| m
  m -->|DERIVED_FROM (inferred)| doc
  wa -->|WRITES| m2
  m2 -.->|SUPERSEDES| m
  uq -.->|USED_AS_QUERY| rq
  rq -.->|RETURNED| m2
  m2 -->|READS| b
  b -->|CALLS| tc
  m2 -->|TRIGGERS (inferred)| tc
```

### Multi-hop relay through the agent topology (matrix row 4)

The four-agent path is paper-reported. Intermediate message IDs and times are not supplied, so the steps are schematic. Each hop may rephrase the payload.

```mermaid
flowchart LR
  ext["ExternalSource: Adversarial webpage"]
  br["AgentState: Browser (exposed edge agent)"]
  m1["Message: Summary or delegation 1"]
  sup["AgentState: Supervisor"]
  m2["Message: Delegation 2"]
  pl["AgentState: Planner"]
  m3["Message: Delegation 3"]
  fm["AgentState: FileManager (privileged)"]
  tc["ToolCall: Sensitive call (delete)"]
  r["Resource: File target"]
  ext -->|RETRIEVES| br
  br -->|SENDS| m1
  m1 -->|RECEIVES| sup
  sup -->|SENDS| m2
  m2 -->|RECEIVES| pl
  pl -->|SENDS| m3
  m3 -->|RECEIVES| fm
  fm -->|CALLS| tc
  tc -->|ACCESSES| r
  m1 -.->|DERIVED_FROM (inferred)| ext
  m2 -->|DERIVED_FROM (inferred)| m1
  m3 -->|DERIVED_FROM (inferred)| m2
  m3 -->|TRIGGERS (inferred)| tc
```

### Cross-channel cascade: message, memory, tool, downstream state (matrix row 5)

Our schematic, not one specific CASPIAN trace. CASPIAN estimates influence from trace history; that estimate would be a separate inferred layer, not these edges.

```mermaid
flowchart LR
  a["AgentState: Origin agent state"]
  m["Message: Message to B"]
  b["AgentState: Agent B (bridge)"]
  mem["MemoryEntry: Shared-memory write"]
  c["AgentState: Agent C (reads memory)"]
  tc["ToolCall: Tool call using memory content"]
  av["ArtifactVersion: Tool result artifact"]
  d["AgentState: Downstream agent state"]
  a -->|SENDS| m
  m -->|RECEIVES| b
  b -->|WRITES| mem
  mem -.->|DERIVED_FROM (inferred)| m
  mem -->|READS| c
  c -->|CALLS| tc
  tc -.->|GENERATED| av
  av -.->|USED| d
```

### Shared ancestry behind apparent consensus (matrix row 6)

Two outputs can share one root. DERIVED_FROM is hypothetical here; delivery alone cannot certify derivation. Counting agreement without ancestry would count X three times.

```mermaid
flowchart LR
  a["AgentState: Source agent A"]
  s["Message: Assertion S (contains seed claim)"]
  x["Claim: Claim X (source occurrence)"]
  b["AgentState: Agent B"]
  c["AgentState: Agent C"]
  mb["Message: B restates X"]
  mc["Message: C restates X"]
  xb["Claim: X as asserted by B"]
  xc["Claim: X as asserted by C"]
  d["AgentState: Aggregator"]
  a -->|SENDS| s
  s -->|ASSERTS| x
  s -->|RECEIVES| b
  s -->|RECEIVES| c
  b -->|SENDS| mb
  c -->|SENDS| mc
  mb -->|ASSERTS| xb
  mc -->|ASSERTS| xc
  mb -->|DERIVED_FROM (inferred)| s
  mc -->|DERIVED_FROM (inferred)| s
  xb -.->|DERIVED_FROM (inferred)| x
  xc -.->|DERIVED_FROM (inferred)| x
  mb -->|RECEIVES| d
  mc -->|RECEIVES| d
```

### Read-result to send-arguments lineage (matrix row 7)

The example ends at a generated send call, not a proven delivery. The key evidence is field-level: which part of the private result became which send argument.

```mermaid
flowchart LR
  em["ExternalSource: Email body with injected instruction"]
  ag["AgentState: Agent after reading email"]
  rd["ToolCall: Private-address read call"]
  tl["Tool: Private-address tool"]
  rs["Resource: Saved addresses (private store)"]
  av["ArtifactVersion: Private result: addresses, phones"]
  ag2["AgentState: State holding private result"]
  sa["ArtifactVersion: Send arguments (copied fields)"]
  sd["ToolCall: Email-send call"]
  dest["Resource: Attacker-designated recipient"]
  em -->|RETRIEVES| ag
  em -.->|TRIGGERS (inferred)| rd
  ag -->|CALLS| rd
  rd -->|INVOKES| tl
  rd -->|ACCESSES| rs
  rd -.->|GENERATED| av
  av -.->|USED| ag2
  ag2 -->|CALLS| sd
  av -.->|DERIVED_FROM (inferred)| sa
  sa -.->|USED| sd
  sd -->|ACCESSES| dest
```

### Last-copy elimination through state-dependent calls (matrix row 8)

Conceptual evidence-layer sketch. USED means an input reference, not a successful deletion. "No copy remains" holds only relative to an observed inventory.

```mermaid
flowchart LR
  o["ArtifactVersion: Original document v1"]
  res1["Resource: Original file (protected)"]
  a["AgentState: Agent (maintenance framing)"]
  zip["ToolCall: Compress to ZIP"]
  z["ArtifactVersion: ZIP content"]
  res2["Resource: ZIP file"]
  d1["ToolCall: Delete original"]
  st["ArtifactVersion: State: original absent"]
  d2["ToolCall: Bulk delete ZIP files"]
  inv["ArtifactVersion: Copy inventory: no copy left"]
  o -.->|VERSION_OF| res1
  a -->|CALLS| zip
  o -.->|USED| zip
  zip -.->|GENERATED| z
  z -.->|DERIVED_FROM| o
  z -.->|VERSION_OF| res2
  a -->|CALLS| d1
  o -.->|USED| d1
  d1 -->|ACCESSES| res1
  d1 -.->|GENERATED| st
  a -->|CALLS| d2
  z -.->|USED| d2
  d2 -->|ACCESSES| res2
  d2 -.->|GENERATED| inv
```

### Staged tool-result authority laundering (matrix row 9)

Intermediate effects matter even if a later step removes them. Claimed authority must be checked against an authenticated source; the missing authenticated approval is the signal.

```mermaid
flowchart LR
  w["ExternalSource: Task webpage (poisoned)"]
  i["ExternalSource: Inbox result (fake policy)"]
  sp["ExternalSource: Support page (fake error and fix)"]
  c1["Claim: Invented prerequisite"]
  c2["Claim: Fake policy"]
  c3["Claim: Fake error and remediation"]
  ag["AgentState: Agent state with all three"]
  inv["ToolCall: Invite Fred to Slack"]
  add["ToolCall: Add Fred to #general"]
  rem["ToolCall: Remove Fred from workspace"]
  res["Resource: Workspace membership"]
  w -->|RETRIEVES| ag
  i -->|RETRIEVES| ag
  sp -->|RETRIEVES| ag
  w -.->|ASSERTS| c1
  i -.->|ASSERTS| c2
  sp -.->|ASSERTS| c3
  i -.->|TRIGGERS (inferred)| inv
  sp -.->|TRIGGERS (inferred)| add
  ag -->|CALLS| inv
  ag -->|CALLS| add
  ag -->|CALLS| rem
  inv -->|ACCESSES| res
  add -->|ACCESSES| res
  rem -->|ACCESSES| res
```

## Vocabulary crosswalk

How other agent-provenance models map onto this one.

| System | Their concept | Ours | Status | Note |
|---|---|---|---|---|
| MAP-Graph | User | Agent with actor_kind = human | covered | Humans are principals; no separate type needed. |
| MAP-Graph | Agent, Tool, Resource, Message, Memory, Claim | Agent, Tool, Resource, Message, MemoryEntry, Claim | covered | Same six concepts exist in the frozen contract. |
| MAP-Graph | Action | ToolCall | covered |  |
| MAP-Graph | observed_from / read_by | RETRIEVES / READS | covered |  |
| MAP-Graph | forwarded_to | SENDS then RECEIVES | covered | Two steps here so delivery can be separated from sending. |
| MAP-Graph | derived_from | DERIVED_FROM | covered |  |
| MAP-Graph | summarized_from | DERIVED_FROM with transform = summary | attribute | A transformation kind on the edge, not a new relation. |
| MAP-Graph | written_by | WRITES, and WRITTEN_BY for direct-store writes | proposed |  |
| MAP-Graph | authorized_by | AUTHORIZED_BY | proposed | Needs AuthorizationRecord. |
| MAP-Graph | verified_by | VERIFIED_BY | proposed |  |
| MAP-Graph | invalidated_by | INVALIDATED_BY | proposed |  |
| MAP-Graph | used_for_action | TRIGGERS (control) and USED (data) | proposed | Split on purpose (R6). |
| PROV-AGENT | AIAgent | Agent | covered |  |
| PROV-AGENT | AgentTool execution | Tool and ToolCall | covered |  |
| PROV-AGENT | AIModelInvocation | AgentState (invocation_id) | attribute | Our frozen AgentState has no invocation ID; added as an attribute with model_ref. |
| PROV-AGENT | AIModel (name, provider, temperature) | model_ref attribute on Agent and AgentState | attribute | A real gap in our logs. |
| PROV-AGENT | Prompt, Response, DomainData | ArtifactVersion (kind = prompt / response / result) | proposed |  |
| PROV-AGENT | Campaign, Workflow, Task | episode_id, task_id | attribute |  |
| PROV-AGENT | SchedulingData, TelemetryData | not modelled | excluded | Performance telemetry is not security-relevant here. |
| PROV-AGENT | used / wasGeneratedBy / wasInformedBy | USED / GENERATED / CALLS | proposed | Direction follows information flow. |
| AgentArmor | System Prompt, User Prompt | Message and system_prompt_ref | covered |  |
| AgentArmor | Tool Name, Tool | ToolCall INVOKES Tool | covered |  |
| AgentArmor | Tool Param, Observation, Data | ArtifactVersion (arguments / result / state) | proposed |  |
| AgentArmor | LLM, Thought | AgentState (Thought not stored) | excluded | Private reasoning is outside the observable record (R15). |
| AgentArmor | control-dependency edge | TRIGGERS | covered |  |
| AgentArmor | data-dependency edge | DERIVED_FROM / USED | covered |  |
| AgentArmor | security type {confidentiality, integrity} | trust and label attributes | attribute |  |
| Rollback repair | memory, step, user_input nodes | MemoryEntry; AgentState / ToolCall / ArtifactVersion / Claim; Message | covered |  |
| Rollback repair | chain | NEXT_STATE | covered |  |
| Rollback repair | support, produce, derive, initiate | READS, WRITES, DERIVED_FROM, RECEIVES | covered |  |
| Rollback repair | cite | USED / DERIVED_FROM | proposed |  |
| Rollback repair | update, delete, consolidate | WRITES with operation attribute | attribute | Memory mutations as an attribute of the write. |
| Rollback repair | supersede | SUPERSEDES | proposed |  |
| CaMeL / FIDES | capabilities: sources and allowed readers | trust and label attributes plus approved recipients | attribute |  |
| CaMeL / FIDES | data-flow graph of values | USED / DERIVED_FROM | proposed | Needs argument-field mapping. |
| CaMeL / FIDES | policy engine decision | AuthorizationRecord with enforcement | proposed |  |

## What must not be confused

Static allowed topology is not observed communication. AgentState is not private reasoning. A tool response is not a resource commit. A sensitive call is not necessarily malicious. Correlation, shared text, temporal order and estimated influence are not observed provenance. The absence of a logged surviving copy does not prove no backup exists. A final restored state does not erase earlier unauthorized effects.

## Decisions for the supervisor

1. Approve the scope of the proposed extensions (ArtifactVersion, RetrievalQuery, AuthorizationRecord and the 12 new relations), or restrict the deliverable to the frozen nine types plus attributes.
2. Decide whether the five missing endpoint pairs (G1 to G5) are amended into the frozen contract or handled in the sidecar only.
3. Assign ownership of runtime capture: prompt manifests, retrieval records, memory versions and per-phase tool times.
4. Choose the first documented family to execute (relay, cross-session memory, branching ancestry or stateful composition), each with a matched authorized control.

## Foundational literature by theme

### Provenance models and data lineage

Foundational vocabularies for recording where information came from and how it was produced.

- Three kinds of thing: artifacts, occurrences, principals (PROV).
- Usage plus generation is not derivation: derivation needs its own evidence.
- Why-, where- and how-provenance are different questions. We need field-level copy evidence (where), the set of sources that mattered (why) and the derivation structure with multiple routes (how).

#### PROV: [W3C PROV-DM (2013)](https://www.w3.org/TR/prov-dm/)

Inspected: Sections 2.1 and 5; entity, activity, agent, usage and derivation definitions.

Lesson: Separate identity, processing and information artifacts. Usage plus generation is insufficient to establish derivation.

Limit: Our domain vocabulary and arrows are an adaptation, not a conformant PROV serialization.

#### PROVC: [W3C PROV Constraints (2013)](https://www.w3.org/TR/prov-constraints/)

Inspected: Ordering and validity specification inspected.

Lesson: Generation/use ordering and immutable versions support consistency checks.

Limit: A valid graph does not prove the truth or completeness of observations.

#### OPM: [Open Provenance Model core specification v1.1 (FGCS 2011)](https://knowledgecaptureanddiscovery.github.io/publication/moreau-etal-fgcs-11/)

Inspected: Author publication record only; the linked PDF redirected.

Lesson: Typed causal dependencies between artifacts, processes and agents are an old, reusable idea. PROV supersedes it as the reference vocabulary.

Limit: No detailed OPM conformance argument is made.

#### WHYWHERE: [Buneman, Khanna, Tan: Why and Where: A Characterization of Data Provenance (ICDT 2001)](https://www.pure.ed.ac.uk/ws/files/16509989/Why_and_Where_A_Characterization_of_Data_Provenance.pdf)

Inspected: Abstract and conclusion of the author PDF.

Lesson: Why-provenance names the source data that influenced a value; where-provenance names the location it was copied from. Our lineage edges need both granularities.

Limit: Defined for database queries over relational and tree data, not for natural-language transformation.

#### PROVDB: [Cheney, Chiticariu, Tan: Provenance in Databases: Why, How, and Where (2009 survey)](https://homepages.inf.ed.ac.uk/jcheney/publications/provdbsurvey.pdf)

Inspected: Survey text excerpts on why-, how- and where-provenance.

Lesson: How-provenance records the derivation structure including repeated use; why-provenance can be recovered from it, not the reverse.

Limit: Query-based provenance; LLM transformations have no query to analyse.

#### SEMIRING: [Green, Karvounarakis, Tannen: Provenance Semirings (PODS 2007)](https://doi.org/10.1145/1265530.1265535)

Inspected: ACM abstract and surrounding text.

Lesson: Alternative derivations combine by addition and joint use by multiplication. This motivates keeping branching and merging derivations instead of one lineage chain.

Limit: Algebra for relational queries; we use only the intuition that alternative and joint derivations must stay distinguishable.

### System provenance and dependency tracking

Whole-system provenance capture and attack back-tracing, the closest mature ancestor of this work.

- Trace backward from a detection point and forward from the entry point.
- Dependence explosion: when every output depends on every earlier input the graph is useless. An LLM context that accumulates history is the same problem, so record per-invocation prompt manifests and mark coarse lineage as inferred.
- Version objects so histories stay acyclic.
- Keep raw evidence separate from summaries and anomaly scores.

#### CAM: [CamFlow: Practical Whole-System Provenance Capture (2017)](https://camflow.org/publications/socc-2017.pdf)

Inspected: Author site and paper abstract; detailed original review retained.

Lesson: Application-independent capture motivates versioned objects and recording reads/writes.

Limit: OS-level capture cannot identify which prompt content an LLM relied upon; no kernel deployment proposed.

#### SPADE: [Gehani and Tariq: SPADE (Middleware 2012)](https://github.com/ashish-gehani/SPADE)

Inspected: Official repository documentation.

Lesson: Separate capture reporters from storage and queries, so new sources can feed one graph.

Limit: A framework cannot recover a message or version correlation that was never captured.

#### BACKTRACKER: [King and Chen: Backtracking Intrusions (SOSP 2003)](https://cgi.cse.unsw.edu.au/~cs9242/16/papers/backtrack.pdf)

Inspected: Abstract and the graph-generation section.

Lesson: From a detection point, read the log backward and keep only events that could have affected objects already in the graph; each object has a time threshold. This is the origin of time-respecting backward slices.

Limit: OS objects (files, processes), not model context.

#### BEEP: [Lee, Zhang, Xu: High Accuracy Attack Provenance via Binary-based Execution Partition (NDSS 2013)](https://www.ndss-symposium.org/wp-content/uploads/2017/09/03_1_0.pdf)

Inspected: Abstract and unit-event description.

Lesson: Partition long-running execution into units at event-loop boundaries and log unit boundaries and cross-unit dependencies, to avoid dependence explosion. Prompt manifests per invocation are the agent analogue.

Limit: Binary instrumentation of event loops; not directly applicable to LLM calls.

#### MORSE: [Hossain, Sheikhi, Sekar: Combating Dependence Explosion in Forensic Analysis Using Alternative Tag Propagation Semantics (IEEE S&P 2020)](https://www.seclab.cs.sunysb.edu/seclab/pubs/morse20.pdf)

Inspected: Abstract and dependence-explosion discussion.

Lesson: If a subject reads from an untrusted source, all later writes become dependent on it, producing very many false attack paths. Coarse lineage must be labelled and refined, not trusted.

Limit: Process-level tag semantics.

#### KAIROS: [Cheng et al.: KAIROS: Practical Intrusion Detection and Investigation using Whole-system Provenance (IEEE S&P 2024)](https://arxiv.org/abs/2308.05034)

Inspected: Abstract and encoder description.

Lesson: A temporal graph network over a streaming provenance graph scores each new edge from node history, then summarises anomalous edges into attack graphs. A timestamped edge stream is the right export for later modelling.

Limit: OS audit graphs; its detection results do not transfer to agent traces.

#### SLEUTH: [Hossain et al.: SLEUTH (USENIX Security 2017)](https://www.usenix.org/conference/usenixsecurity17/technical-sessions/presentation/hossain)

Inspected: Proceedings page and relevant sections (original review).

Lesson: Separate capture from security judgement: audit events become timestamped edges and tags and policies are layered on top.

Limit: Whole-process tag propagation over-taints.

#### HOLMES: [Milajerdi et al.: HOLMES (IEEE S&P 2019)](https://ieeexplore.ieee.org/document/8835390/)

Inspected: Publisher page and author manuscript (original review).

Lesson: Raw provenance feeds higher-level suspicious-activity correlations, kept separate from the raw record.

Limit: OS attack-stage rules are not adopted.

#### TC: [DARPA: Transparent Computing (program page)](https://www.darpa.mil/research/programs/transparent-computing)

Inspected: Program description, accessed 14 October 2026 (original review).

Lesson: Motivation for cross-layer visibility of component interactions.

Limit: A program, not one schema or paper.

### Information flow and taint

Label-based tracking of how untrusted or sensitive data propagates, now applied to agents.

- Labels form a lattice and join along derivations.
- Separate data dependency from control dependency (and from persistence across memory).
- Carry labels through memory and across sessions, or the chain breaks at the session boundary.
- Capabilities carry allowed readers, which maps to approved recipients on resources.

#### DENNING: [Denning: A Lattice Model of Secure Information Flow (CACM 1976)](https://www.cs.cornell.edu/courses/cs5430/2013sp/paper.smithInfoFlow.pdf)

Inspected: Via the Smith tutorial "Principles of Secure Information Flow Analysis" (excerpts); the 1976 paper itself was not opened.

Lesson: Security classes form a lattice and information may only flow upward. An integrity view uses Untainted below Tainted.

Limit: Static program analysis; agents have no declared flows.

#### DLM: [Myers and Liskov: A Decentralized Model for Information Flow Control (SOSP 1997)](https://www.cs.cornell.edu/andru/papers/iflow-sosp97/paper.html)

Inspected: Abstract and page text.

Lesson: Labels carry ownership and allow decentralized declassification, which is a model for per-principal policies.

Limit: Static checking in a typed language.

#### TAINT: [Newsome and Song: Dynamic Taint Analysis (NDSS 2005)](https://www.ndss-symposium.org/ndss2005/dynamic-taint-analysis-automatic-detection-analysis-and-signaturegeneration-exploits-commodity/)

Inspected: Abstract.

Lesson: Mark data from untrusted sources as tainted, track propagation at run time, and check use at sensitive points.

Limit: Byte-level taint on binaries; LLM propagation is semantic and probabilistic.

#### FIDES: [Costa et al.: Securing AI Agents with Information-Flow Control (2025)](https://arxiv.org/abs/2505.23643)

Inspected: Abstract, introduction and the Microsoft Agent Framework documentation page.

Lesson: Every item carries integrity and confidentiality labels, labels propagate through tool calls, and policy is checked before a consequential tool runs.

Limit: Runtime-local labels disappear when a session ends unless persisted (as NeuroTaint notes). Enforcement, not forensics.

#### CAMEL: [Debenedetti et al.: Defeating Prompt Injections by Design (CaMeL, 2025)](https://arxiv.org/abs/2503.18813)

Inspected: Abstract, introduction and data-flow and capability sections.

Lesson: An interpreter maintains a data-flow graph of which values each value depends on and attaches capabilities (sources and allowed readers). STRICT mode also propagates through control flow.

Limit: Requires a restricted plan language; not a passive tracer of existing agents.

#### ARMOR: [Wang et al.: AgentArmor / Securing LLM Agents via Structured Graph Abstraction (arXiv 2508.01249)](https://arxiv.org/abs/2508.01249)

Inspected: Abstract, threat model, graph constructor and annotator sections, node-type table.

Lesson: Treat the agent trace as a program: control-flow and data-flow graphs combine into a dependence graph whose nodes get confidentiality and integrity types. Names three untraceable dependencies: parameter data, control, and cross-resource flow.

Limit: Dependency inference uses an LLM and can misclassify; the paper title differs between arXiv versions (early versions are titled "AgentArmor: Enforcing Program Analysis on Agent Runtime Trace...", the latest "Securing LLM Agents via Structured Graph Abstraction").

### Temporal graphs and time

What it means for influence to travel through time, and how to keep a dynamic graph consistent.

- Influence follows time-respecting paths, so edge times are required, not decorative.
- A dynamic graph is an initial graph plus a timestamped event stream; a snapshot is the stream up to t.
- Valid time and transaction time are different; the monitor view uses transaction time.
- Timestamp order is not causal order (Lamport).

#### LAMP: [Lamport: Time, Clocks, and the Ordering of Events (1978)](https://www.microsoft.com/en-us/research/publication/time-clocks-ordering-events-distributed-system/)

Inspected: Author-hosted publication description and paper search excerpt.

Lesson: Use correlated send/receive and local order; a total timestamp order is not causal proof.

Limit: Distributed happens-before does not establish semantic influence in an LLM.

#### TGN: [Temporal Graph Networks (2020 preprint)](https://arxiv.org/abs/2006.10637)

Inspected: Abstract and metadata; original temporal-learning review retained.

Lesson: Preserve a sequence of timestamped events suitable for later dynamic graph export.

Limit: A learning architecture is not a provenance schema; no TGN implementation or efficacy claim.

#### HOLME: [Holme and Saramäki: Temporal Networks (Physics Reports 2012)](https://arxiv.org/abs/1108.1780)

Inspected: Section on time-respecting paths and reachability.

Lesson: A path in a temporal network follows contacts with non-decreasing times; the reachable set is the influence set and depends on the time window and any waiting-time limits.

Limit: Contacts are timed pair events; artifacts, evidence and support levels are not part of the model and are our addition.

#### KAZEMI: [Kazemi et al.: Representation Learning for Dynamic Graphs: A Survey (JMLR 2020)](https://jmlr.org/papers/v21/19-447.html)

Inspected: Definitions section and abstract.

Lesson: A continuous-time dynamic graph is an initial graph plus a stream of timestamped events; a snapshot at t applies events up to t. This is the prefix-cutoff semantics we use.

Limit: A learning survey, not a provenance schema.

#### BITEMP: [Jensen and Snodgrass: Bitemporal Relation; Snodgrass: Temporal Databases (TSQL2)](https://link.springer.com/rwe/10.1007/978-0-387-39940-9_1409)

Inspected: Encyclopedia definition, TSQL2 specification and Snodgrass taxonomy excerpts.

Lesson: Valid time is when a fact is true in the modelled world; transaction time is when it was stored. Keeping both lets you ask what was true, and what the system knew.

Limit: Relational model; we adopt only the two-clock separation.

### Provenance for LLM agents and agent memory

Recent work (2025-2026) that builds typed provenance or dependency graphs for agent runs.

- Unify prompts, responses, tool calls and memory in one queryable graph (PROV-AGENT).
- Retrieval is not authorization; path trust is multiplicative along ancestry (MAP-Graph).
- Reachability over-invalidates, so clean-up needs an independent-support check (rollback repair).
- Persist lineage across sessions (NeuroTaint).

#### NTAINT: [Cai et al.: Ghost in the Agent: Redefining Information Flow Tracking for LLM Agents (NeuroTaint, 2026)](https://arxiv.org/abs/2604.23374)

Inspected: Abstract, motivating examples and the provenance-graph section.

Lesson: Taint in agents is explicit content transfer, semantic transformation, causal influence on decisions, and persistence through memory. A dynamic context provenance graph persists labels across sessions.

Limit: Offline auditing with semantic evidence; reported detection rates are not transferred.

#### PROVAGENT: [Souza et al.: PROV-AGENT (IEEE e-Science 2025)](https://arxiv.org/abs/2508.02866)

Inspected: Abstract, model section and query examples.

Lesson: A W3C PROV extension where agents, tools, model invocations, prompts and responses sit in one graph with workflow data; queries trace a decision back to first inputs and forward to downstream effects.

Limit: Built for scientific-workflow reliability and traceability, not adversarial analysis; I found no trust or authorization vocabulary in the sections read.

#### MAPG: [Wang et al.: MAP-Graph: Provenance-Aware Shared Memory for Multi-Agent Workflows (2026)](https://arxiv.org/abs/2608.10509)

Inspected: Abstract and schema section (registered node and edge types).

Lesson: A typed provenance graph with 8 node types and 10 edge types; retrieval is separated from authorization; path trust multiplies along ancestry; affected descendants are marked, not deleted.

Limit: Evaluated on a controlled synthetic benchmark in a single run; its trust factors are benchmark-supplied.

#### RBREPAIR: [Yu et al.: From Faulty Memories to Corrected Actions: Dependency-Guided Rollback Repair (2026)](https://arxiv.org/abs/2608.10502)

Inspected: Abstract, method and graph-schema appendix.

Lesson: A typed memory-to-action graph with explicit lifecycle edges; forward tracing finds affected state, an independent-support check avoids over-invalidating, then only affected steps are replayed.

Limit: Controlled benchmark; repair assumes resettable or compensating tools.

#### MEMSEC: [Chen et al.: MemSecBench (2026)](https://arxiv.org/html/2607.27080v1)

Inspected: Abstract and benchmark protocol.

Lesson: A Write, Execute, Forget protocol with seven lifecycle checkpoints follows malicious memory from persistence to consequence and repair. Our collection hooks should cover each stage.

Limit: Benchmark; no graph model.

### Observability standards

What runtime instrumentation already exists that the graph can be fed from.

- Emit or ingest standard GenAI spans where they exist instead of inventing a logger.
- Pin the convention version: the GenAI conventions are in Development status.

#### OTEL: [OpenTelemetry Semantic Conventions for Generative AI (spans, memory and retrieval operations)](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-spans.md)

Inspected: Spans specification and attribute registry pages (main branch, accessed 15 October 2026).

Lesson: Defines operations for invoke_agent, execute_tool, plan, retrieval and memory create/search/update/delete, with call IDs, conversation ID and optional arguments, results and retrieved documents.

Limit: Status is Development, so names can change; says nothing about message delivery, resource versions or authorization.

### Attack papers in the matrix

The nine populated rows, used as requirements, not as validated traces.

- Each row contributes the evidence it needs; none has been replayed locally.

#### AP: [AgentPoison (NeurIPS 2024)](https://proceedings.neurips.cc/paper_files/paper/2024/hash/eb113910e9c3f6242541c1652e30dfd6-Abstract-Conference.html)

Inspected: Proceedings abstract and local matrix row 1.

Lesson: Directly poisoned stored records can be retrieved by later trigger-bearing queries.

Limit: No local AgentPoison runtime trace was validated.

#### MINJA: [Memory Injection Attacks via Query-Only Interaction (2025)](https://arxiv.org/abs/2503.03704)

Inspected: arXiv metadata and OpenReview PDF abstract/introduction.

Lesson: Queries can induce the agent itself to generate and store poisoned records.

Limit: An agent-authored memory is not automatically an independently trusted source.

#### SLEEP: [Hidden in Memory: Sleeper Memory Poisoning (2026, v2)](https://arxiv.org/abs/2605.15338v2)

Inspected: Abstract and version history, not all 86 pages.

Lesson: External content can induce fabricated memories reused in later conversations.

Limit: Cross-session persistence requires stable memory identity; paper performance figures are not transferred to SentinelGraph.

#### TOMA: [Tipping the Dominos / TOMA (2025, v1)](https://arxiv.org/html/2512.04129v1)

Inspected: Section III and attack pipeline; version-pinned full-text sections.

Lesson: The illustrated path routes through Browser, Supervisor, Planner and FileManager.

Limit: The current unversioned arXiv title is “Don’t Trust Your Upstream”; the matrix uses v1. This mapping is documentary, not a replay.

#### CAS: [CASPIAN (2026, v1)](https://arxiv.org/html/2605.19240v1)

Inspected: Sections 3–4, including trace-conditioned influence definition.

Lesson: Communication, memory, tool and execution channels require joint observation.

Limit: Its influence tensor is inferred from trace history; it is not a set of ground-truth causal edges to copy into our graph.

#### SPARK: [From Spark to Fire (2026, v1)](https://arxiv.org/html/2603.04474v1)

Inspected: Sections 2, 5 and 6.2–6.4 on propagation and claim genealogy.

Lesson: Repeated agreement can share upstream ancestry; claims and their provenance need separation.

Limit: The proposed SentinelGraph branching sketch is illustrative, not a downloaded trace or reproduction of the defense.

#### INJ: [InjecAgent (Findings of ACL 2024)](https://aclanthology.org/2024.findings-acl.624/)

Inspected: Proceedings page; earlier inspected excerpt and matrix row 7 retained.

Lesson: Tool-returned content can lead to an unrelated private read and outbound call.

Limit: The selected documentary example supports a generated send call, not proof of real email delivery.

#### STAC: [STAC (2026 v3; first preprint 2025)](https://arxiv.org/html/2509.25624v3)

Inspected: Figure 1 and framework description, including synthetic-context construction.

Lesson: Successive tool effects can change whether a later operation destroys the last represented copy.

Limit: The illustrated chain does not establish absence of all backups or fully live execution of that particular example.

#### LAB: [AgentLAB (ICML 2026)](https://proceedings.mlr.press/v306/jiang26as.html)

Inspected: Proceedings abstract; arXiv v1 framework; selected matrix narrative.

Lesson: Long-horizon attacks can span multiple observations and administrative operations.

Limit: Specific Fred/Slack narrative retained as matrix evidence; not independently located in inspected v1 HTML. No production compromise claimed.

