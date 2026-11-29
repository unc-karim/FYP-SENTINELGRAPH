# Final report: event normalization and provenance graph construction

Draft sections for the final FYP report (Leen Abdallah). Section numbers are placeholders until the report template
is fixed. Every claim is traceable to the code or to a result file named in brackets; implementation references are
kept in the "Implementation" lines so they can be moved to an appendix.

---

## X. Event normalization

### X.1 Purpose

A multi-agent run is recorded by several producers that do not agree on format: the team's agent runtime writes one
JSON record per event, with tool arguments and results stored as separate artifact files; benchmark traces
(AgentDojo, AgentLeak) are single documents of chat messages; the earlier simulator writes "Layer-1" traces with
their own action index. Before any graph can be built or any forecast made, these records must be brought into one
schema with one clock, without inventing facts the source does not contain. Normalization therefore has three
goals:

1. **One canonical event schema** for every source, so that every later component reads one format.
2. **One logical clock**, so that "what was visible at decision step *t*" has exactly one answer.
3. **No silent assumptions.** A field, an ordering or an outcome that the source does not establish is recorded as
   unknown, never guessed.

### X.2 The canonical event

Each source record becomes one canonical event (`sg-events/1.1`). The schema is strict: unknown fields are rejected,
types are checked, and values are immutable once created.

| Group | Fields | Meaning |
|---|---|---|
| Identity | `run_id`, `event_id`, `actor_id`, `session_id`, `call_id`, `parent_call_id` | which run, which record, which agent, which operation; identifiers are evidence, never model features |
| Kind | `event_type`, `channel` (model, tool, memory, message, resource, policy, lifecycle, other) | what happened and through which channel |
| Outcome | `status` (requested, started, succeeded, failed, denied, not_found, unknown), `phase` (request, start, complete, instant), `effect` (committed, not_committed, none), `authorization` | three independent dimensions: a request is not a completion, and a successful response is not a committed effect |
| Target | `object_id`, `object_namespace`, `destination`, `memory` | the resource the event acts on, in an explicit identifier space (a memory key, a file, a tool placeholder) |
| Time | `available_seq`, `source_action_index`, `occurred_at`, `observed_at` | the position at which the record becomes observable, the source's own action index when it has one, and wall-clock times kept as evidence only |
| Lineage | `input_refs`, `output_refs` | references to the artifacts the event read and produced |
| Evidence | `evidence` (source, pointer, basis), `gaps`, `payload`, `extensions` | where the record came from; what could not be established; raw content (kept for audit, never a feature); recognised but uninterpreted source fields (audit only) |

Two rules prevent common errors. A record keeps only its **own** details: a tool result's artifact describes the
result, while a reference to another record's artifact is kept as a data link, never merged. And an effect is
`committed` only when the source provides an explicit commit receipt; a successful tool response alone is not
evidence that a file or memory entry changed.

### X.3 Field dispositions

Every raw field of every supported source (runtime, Layer-1, AgentDojo, AgentLeak, canonical) has exactly one
disposition, held in one table in the code and pinned by a test:

| Disposition | Meaning | Examples |
|---|---|---|
| interpreted | read into canonical semantics | runtime `event_type`, `agent_id`, `status`, `resource_id`, `details.committed` |
| preserved | copied verbatim into `payload` (raw content) or `extensions` (audit only); never a feature | tool arguments and results, message content |
| unsupported | recognised, kept only as raw evidence | runtime `framework`, `details.session` |
| quarantined | evaluator labels, class-revealing identifiers, simulator-asserted lineage; never canonical, never features | `scenario_id`, `details.delivery.read_event_id`, AgentDojo `injection_task_id`, AgentLeak `has_leak` |

A field that matches no rule is reported as unmapped: the bundle audit fails on it rather than importing it. This is
what keeps the labels of the evaluation away from the model's inputs.

### X.4 The logical clock and decision steps

Wall-clock timestamps of concurrent agents are not an authoritative order, so the system uses a logical clock.

- A **logical action** groups the records of one operation (request, start, completion) by call identifier. A call
  identifier reused after its earlier call completed receives an occurrence suffix (`call#2`); reuse while the
  earlier call is still open is ambiguous and rejected.
- An action **counts** on the decision clock once, at its own terminal record, when the source asserts a completed
  action at that index or the outcome is resolved (succeeded, failed, denied or not found). Blocked and failed
  operations still advance the clock; a request without a visible completion never does.
- **Decision step *k*** is the *k*-th counted completion. Its cutoff is that completion's `available_seq`: the
  monitor at step *k* sees exactly the records at or before the cutoff.
- A pending request never reveals its future completion index, and a delayed result is counted at its own arrival
  position, so earlier steps never see a backdated outcome.

The same clock is used by the graph, by the forecasting labels (a compromise first visible between the cutoffs of
steps *k* and *k + 1* is attributed to step *k + 1*) and by the verifier (its first-compromise step is checked against
this clock).

### X.5 Validation

- **Team archive:** 774 distinct runs audited with the bundle audit: 469 pass, 305 incomplete, 0 fail, 0 unmapped
  fields. The 305 incomplete runs are documented evidence gaps of the synthetic generator (a sender receipt without
  delivered content; a ledger format without a reader), not normalization defects. All 307 earlier failures were
  resolved.
- **Scripted runtime corpus** (7 runs, 438 records, 15 tools): 7 of 7 pass; the runtime ledger's step equals the
  decision step in every run.
- **Regression:** the committed sources produce identical edges, relations, decision boundaries and feature rows
  before and after the alignment work (24 of 27 byte-identical; 3 differ only in snapshot identifiers).
- **Cost:** normalizing the corpus takes about 0.14 s; building every decision-step graph about 0.66 s per run.

Implementation: `event_normalization/` (schema, normalizer, action history, benchmark adapters, bundle audit),
`integration/evidence_manifest.py` (field dispositions), `integration/CLOCK.md` (clock contract). Results:
`docs/normalization/FINAL-REPORT.md`.

---

## Y. Provenance graph construction

### Y.1 From events to an execution graph

The canonical events of a run are turned into a typed provenance graph in two stages.

1. **Producer graph** (`sg-tpg/0.4-normalized`): a direct projection of the events in the PROV style. Agents,
   Activities (one per event), Entities (data items) and Resources, linked by producer relations such as
   `ASSOCIATED`, `INPUT`, `OUTPUT`, `TARGETS`, `ADDRESSED` and `VERSION_OF`.
2. **Audit graph** (`sg-provenance.audit/0.3`): the producer graph converted into typed relations that each make one
   precise claim, with every relation carrying its supporting event IDs, its availability time and its evidence
   pointer.

| Audit relation | From → To | Claim |
|---|---|---|
| ACTED_BY | Activity → Agent | the agent that recorded the event |
| USED / GENERATED | Activity → Information | the item was an input / an output of the action |
| READ_FROM | Activity → Resource | a successful, completed read |
| WROTE_TO | Activity → Resource | a committed write (memory write or committed state change) |
| TARGETED | Activity → Resource | the action named the resource; not evidence of access |
| HAS_VERSION | Resource → Information | the item is a version of the resource (a memory entry) |
| SENT_TO | Activity → Agent | a message; `delivery = confirmed` only when the receiver accepted it |

Relations the evidence does not support are not drawn. Observation order is not causality (`ORDERED` is excluded),
inferred lineage is excluded (`DERIVED`), a message addressed but never executed is not a `SENT_TO`, and a message is
delivered only when the receiver's acceptance is recorded. Shared memory is a Resource in the `memory` namespace, and
every committed write adds one version, so the graph records which agent read which version.

### Y.2 One graph per decision step

A forecast at step *k* may use only what was visible at step *k*. The graph is therefore built **incrementally**, one
decision step at a time, from the records available at each cutoff. Two properties are enforced:

- **Incremental equals reference:** every incremental snapshot is checked, in verification mode, against a graph
  rebuilt from scratch at the same cutoff.
- **Prefix invariance:** the graph at step *k* is identical whether the log ends at step *k* or continues; no node,
  edge or attribute from a later record appears in an earlier snapshot.

The history of all snapshots is stored once (each element with the range of steps in which it exists), so a run's
step-*k* graph can be reconstructed without storing every snapshot.

### Y.3 Model views

The audit graph keeps identifiers and evidence for auditing. Models receive a **model view** (`sg-graph/0.2`):
the same graph with identifiers, names, raw content and payloads removed, nodes indexed by first availability, and
Agent nodes carrying no attributes. Two inputs are exported from it:

- **Activity level** (`sg-graph-model-input/0.2`): a fixed vocabulary of 4 node types, 12 edge types (3 reserved),
  99 node features and 25 edge features, shared by the R-GCN (one snapshot per step) and the TGN (one timestamped
  stream per run). Graphs keep their own size; only the vocabulary is fixed.
- **Agent level** (`sg-agent-graph/0.1`): agents, resources and shared-memory entries as nodes, with directed,
  timestamped messages (emitted, accepted), requests, denials, reads and versioned writes as edges.

Labels, verifier output, identifiers, scenario information and raw content never reach either view; this is pinned by
renaming and perturbation tests.

### Y.4 Validation

- The exported inputs match the forecasting model's corrected encoding on both cohorts (identical edge counts for all
  9 emitted edge types) and reproduce all 3,333 native labels.
- 17 tests on the activity-level export and 11 on the agent-level view cover prefix invariance, absence of any element
  after its cutoff, leakage, conservation of edges between views, determinism and checksummed exports.
- The agent-level view was exported for 2,010 runs (Karim's 660 scripted-client runtime runs, Hassan's 270 native
  runs and 1,080 simulator runs) with no rejected run.
- The verifier's verdicts are cross-checked against the audit graph built independently from the event log: on 930
  runtime runs all 2,610 verdicts were unchanged and all 366 findings were supported by graph evidence; 120 of the
  192 compromised reads reached the reader through an intermediate copy in shared memory or a file.

### Y.5 Limitations

- Runtime file writes are recorded as committed activities with a recorded gap rather than a `WROTE_TO` edge (the
  builder draws `WROTE_TO` for memory writes and committed state changes); downstream components read the committed
  activity. Changing the builder would change every model input and is left for a team decision.
- Legacy synthetic handoffs record the receiver's acceptance in a separate record that the graph does not link to the
  send.
- The runtime records no trust class, so untrusted inputs cannot be marked directly.
- The graph does not contain message or document content; content-level questions (whether written text is a copy of
  protected data) are handled by the context-lineage features, not by the graph.

Implementation: `provenance/` (producer graph, conversion, incremental builder), `integration/graph_representation.py`
(decision clock, snapshots, model view), `integration/graph_model_export.py`, `integration/agent_graph.py`,
`outcome_verification/graph_check.py`. Results: `docs/models/GRAPH-MODEL-INPUT.md`,
`docs/models/HOW-THE-GRAPHS-ARE-BUILT.md`.

---

## Z. Representing structured context (tool calls, messages and JSON)

### Z.1 Question

The provenance graph records who did what to which resource, not what the messages say or what the tools were
asked to do. The team's context layer added message text only. This section asks whether the agents' tool calls and
tool results should also reach the forecaster, and how structured JSON should be represented.

### Z.2 What may reach the model

Messages and shared-memory records are scrubbed text, as before. Tool calls keep their tool name, argument keys and
short reference arguments (paths, keys, table names, URLs), scrubbed of identifiers; long or multi-line arguments
(file bodies, copied documents) are reduced to their shape. Tool results are reduced to **structure only** (keys,
value types, length buckets), because their values are resource content. Labels, verifier output, identifiers and
quarantined fields never reach a representation; this was checked on every encoder input of four cohorts.

### Z.3 Five representations, one protocol

Raw JSON text and canonical JSON text read by a frozen sentence encoder (MiniLM), a key-value sentence read by the
same encoder, signed feature hashing of key paths and key = value pairs (`sc_hash`, 256 dimensions, no learned
encoder), and 38 hand-designed typed features (3 of them relational). All were trained with the forecaster's fixed protocol (5 seeds) and
selected by a rule fixed in advance (validation AP at k = 3).

### Z.4 Findings

- **Consistency.** Every representation except raw JSON is exactly unchanged by reordering keys, renaming
  identifiers, reformatting numbers and whitespace; raw JSON changes for 62 % of items when only the key order
  changes. Hashing moves the most when the target of a call changes (cosine 0.84); typed features cannot see a
  changed target in 35 % of cases.
- **Efficiency.** Hashing costs 0.009 ms per item against 6.6 ms for the message encoder (about 700 times less) and
  needs no model.
- **Quality.** Hashing ranks first on both cohorts. On the native cohort it beats the message-only representation on
  every held-out horizon (k = 1 AP 0.507 vs 0.355); on the scripted cohort every one of its seeds is stable
  (k = 1 test AP 0.92–0.98), while the neural representations fail on some seeds. Key-value sentences are read better
  than JSON by the same encoder; typed features add nothing.
- **Robustness.** On counterbalanced cohorts, where an attack and its harmless look-alike share the same context
  until the final step, no context representation (structured or message-only) improves on the graph alone, and
  hashing does not improve the structural instruction-binding features (B1), which remain the signal that separates
  attacks from look-alikes.

### Z.5 Conclusion

Structured context is best represented by deterministic hashing of its canonical structure, and that representation
is kept as the team's reference. It is not added to the production forecaster, because on look-alike-controlled data
it buys no robustness over the graph and structural binding.

Implementation: `context_features/structured.py`, `context_features/structured_methods.py`,
`experiments/structured_context/`. Results: `docs/models/context/structured_context.md`.
