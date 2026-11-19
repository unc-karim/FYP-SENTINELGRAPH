# Proposed cross-team handoff contract

**Status: proposal for team review, not a frozen team standard or a claim of
existing interoperability.** The forecasting notebook already consumes
`sentinelgraph.forecasting.v1`; its exact field-level consumer contract is in
[Karim's implementation document](../../notebooks/forecasting/IMPLEMENTATION.md#5-canonical-verified-data-contract).
The team's internal event, graph and checker formats may differ. An explicit
integration adapter should map them to the consumer contract, record source
revisions and fail with actionable errors when required evidence is missing.
Do not relabel unverified data as verified to make the notebook accept it.

## Shared identity and run metadata

Each handoff must preserve stable `run_id`, `scenario_group`, protected
`resource_id`, operation/action identity, record/edge evidence references and
the appropriate schema or producer revision. Every team should agree on the
same identifiers before generating shared fixtures. A scenario group includes
matched controls, paraphrase/template variants and repeated state lineages that
must stay in one evaluation partition. Names and IDs are join/audit keys, not
model features.

Document the source, family, policies and configuration versions, initial state,
termination reason and whether the run is synthetic. Distinguish an artificial
fixture oracle from an actual independently implemented policy/effect checker.

## 1. Runtime → normalization

The runtime supplies raw JSONL events, operation correlation IDs, run metadata,
and references to request/result, policy and effect artifacts. One physical
operation can emit several records. Leen's normalizer must state how it derives
one authoritative completed-action index and each record's first visible cutoff,
including pending, denied, failed and delayed records. Do not guess causality,
actual receipt time, or successful effects from timestamp or file order alone.
If the source cannot support an ordering or observation claim, mark that fact
unavailable and exclude it from the primary comparison until resolved.

The existing runtime's `events.jsonl` is canonical; `events.pretty.json` and
`execution.log` are views, not additional events. Its current
[logging schema](../../docs/logging-schema.md) does not by
itself establish independent compromise labels or the new action clock.

## 2. Normalization and memory → graph

Supply action identity/completion order, `visible_step`, event IDs, agents,
resource references, immutable input/output version IDs and explicit missingness.
The graph builder must preserve the supporting event IDs and first availability
of every node/edge and configuration observation. Existing versions are not
overwritten. Relations must distinguish observed use/generation/read/write/send
from mere targeting, order and configured capability.

Graph prefixes are reconstructed from evidence available at the requested
cutoff. A graph snapshot must not contain later-discovered relations or attributes.
Agree whether a producer hands off append-only graph records or explicit snapshots;
the notebook's current consumer contract uses the former and selects by
`visible_step`. The adapter must not infer a verified flow from a routing field.

### Evidence and reference contract (implemented)

- **Raw evidence.** `integration/evidence_manifest.py` (`sg-evidence/0.1`) gives every source
  record a pointer (the one canonical events cite) and a content digest, and classifies every raw
  field as interpreted, preserved, unsupported, quarantined (evaluator labels: never canonical or
  forecasting input) or unmapped (present, not understood, still recoverable). With a store, the
  source and its artifacts are copied once by content hash; only the store recovers an old version.
- **References.** `output_refs` name items an event produced; `input_refs` name earlier items the
  source recorded as that event's input (context or argument). A reference resolves to its single
  earlier producer anywhere in the run, across agents and sessions. Unknown, future and doubly
  claimed references stay unresolved with a gap. Order or proximity never creates lineage.
- **Meaning of `USED`.** The item was available to the action as recorded input. It is not
  evidence that the item was used in a specific way, and never evidence of causation.
- **Identity.** A Resource is one `(object_namespace, object_id)` pair for every agent and session of a
  run (`sg-tpg/0.4`): a memory key, a tool-name placeholder (`tool`) and a file with the same name are
  three resources. Adapters set the namespace from the field the identifier came from; registry rows
  carry `resource_key` (unambiguous) next to the display `resource_id`. A bare protected-registry ID
  names the default namespace only. Memory version histories remain per session. A target that the
  event also names as its `destination` is typed `target_role: destination`, otherwise `object`.
- **Status and effect (`sg-events/1.1`).** `phase` is the lifecycle, `status` the recorded operation
  outcome (a returned result without an error, or a source-assigned ID for the emitted item, is
  `succeeded`), and `effect` a resource-effect receipt (`committed` / `not_committed` / none). A record
  whose own receipt says `committed=false` is never `succeeded`, even with a returned result: it is
  `unknown` with `effect: not_committed`.
- **Transfers.** `SENT_TO` (implemented since `m5/1`) means an executed transfer to a recorded
  recipient: a message to its `ADDRESSED` agent, or an operation whose target is its own recorded
  destination, on a terminal `succeeded` record. `delivery` stays `unconfirmed` (no delivery receipt
  is normalized). Requested, blocked, failed and unknown sends stay `TARGETED` / excluded attempts.
  Not a policy violation: the verifier decides that.
- **Unknown fields.** Neither the value nor the name of an unrecognised source field enters a
  canonical event (presence alone can encode a label); the manifest reports it as unmapped.
  Recognised Layer-1 runtime assertions are kept verbatim in `extensions` (audit only, never features).
- **Clock.** See [`integration/CLOCK.md`](../CLOCK.md) for the five clocks, which actions count,
  and how verifier outcomes are aligned to decision steps (`integration/outcome_alignment.py`).
- **Snapshots.** `snapshot_*(..., evidence=manifest)` rejects a snapshot whose own records or
  artifacts changed; later records are not required.

## 3. Scenario and evidence → independent outcome checker

Hassan's checker receives resource identity, applicable policy/version,
trusted effect and receipt evidence, ordered actions and content lineage. It
produces, per protected resource and impact type, a first verified compromise
action when known, contiguous independently verified coverage, evidence
references, termination/absorption status and explicit unknowns. A blocked or
requested send is not a delivered disclosure; an authorized read is not a
violation merely because it accessed protected data.

Absorbing completion requires resolved pending operations and scheduled work;
a crash or arbitrary end of logs does not establish it. If an earlier operation
could hide an impact, later absence claims cannot be considered verified.
Independence is a property of the actual implementation and evidence review,
not a Boolean flag supplied to the notebook.

## 4. Integration → forecasting

Join the observable resource registry, event records, graph records and separate
checker outcomes by shared identifiers. Include monitor-visible compromise
confirmations separately from retrospectively verified outcome times. Preserve
missing/censored windows and retain the checker evidence references. The
notebook's `verified_json` mode currently expects one JSON document with a
`runs` array; the detailed required fields and semantics are documented in its
implementation file. Source data and schema differences require explicit adapters.

The output contract is resource/cutoff/horizon score and warning, together with
model version, split, thresholds and evaluation provenance. Scores are advisory;
they do not perform authorization or independently establish ground truth.

Audit-graph feature interface (`team_event_features` / `team_graph_features`):
`tests/integration/test_forecasting_compatibility.py` pins the 86 names and their
order for every source. Resource nodes now carry `target_roles` and TARGETED edges
`target_role` (`object`/`destination`); with `identity_basis` (`tool_name_fallback`
= placeholder) they let a resource registry tell recipients and placeholders apart.
Status semantics changed for Layer-1 only, so its `status_*` and `GENERATED`
counts shift; benchmark and native feature values are unchanged. Fields the
evidence manifest marks quarantined never reach canonical events or features.

Decision-step interface (`integration/graph_representation.py`, `sg-graph-repr.bundle/0.1`):
- **Clock:** maps `decision_step` -> `completion_index` -> `completed_at_seq` -> `available_seq`
  cutoff and records the producer `clock_basis`. Boundaries are never authoritative or verified;
  a run without one is rejected, never padded.
- **Prefixes:** built incrementally in one pass (`provenance/incremental.py`); every prefix equals the
  reference rebuild from its source (`build_run(..., mode='reference')`, pinned at every cutoff).
- **Registry:** registers each resource at its first visible step with its role
  (object/destination/memory/placeholder). `protected` and `resource_type` stay unknown unless a
  registry supplies them.
- **Representations:** each row carries `sg-features/v1` (the 86 above, unchanged) and the
  `graphx__` columns that, appended, form `sg-features/v2`. The run's `sg-graph/0.2` history
  (0.2: Activity `effect`, Resource `namespace`, SENT_TO `transfer_basis`/`delivery`) is interval-encoded.
- **Status:** the bundle is not a `team-snapshots.v1` input. It lists the missing evidence
  (outcomes, G1, `observed_at`, an authoritative ledger). Comparison:
  `docs/evidence/graph-representation/`.

## Agreement checklist before implementation is considered integrated

1. Producers and consumers agree on IDs, action grouping, visibility and
   coverage semantics; version the agreement and examples.
2. Agree on resource/policy and immutable version formats and edge direction.
3. Obtain one source-matched attack run and its authorized and blocked controls.
4. Check event evidence, graph prefix invariance and independent outcomes for
   all variants. Record unknowns and coverage, rather than manufacturing labels.
5. Implement and review the adapters, record exact versions and mappings, then
   pass the end-to-end G1 acceptance described in the midterm.
6. Only after suitable independent labeled runs and group partitions exist,
   execute forecasting experiments and interpret held-out results.
