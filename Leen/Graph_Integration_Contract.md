# Normalization to provenance handoff

Version: `sg-events/1.0` -> `sg-pipeline/1.0` -> `sg-tpg/0.3-normalized`.

The integration is implemented locally in `integration/normalization_pipeline.py` (orchestration and CLI) and `provenance/sidecar_projection.py` (graph projection) at the repository root; `adapter/pipeline.py` remains a compatibility wrapper with the same API and CLI; it does not send messages to teammates or replace the frozen fv1 tensor contract. Pydantic's generated event JSON Schema is in `benchmark_validation/results/canonical-event.schema.json`.

## APIs and invariants

`run_pipeline(records, cutoff=..., source=..., lines=..., artifact_root=...)` accepts source records and returns `events`, `actions`, `event_actions`, `memory`, `graph`, `gaps`, and `coverage`. `project(canonical_events, cutoff=..., decision_time=...)` accepts validated canonical records. Both are importable from `Leen.adapter.pipeline`.

- One run and source profile per stream; runtime order is append order. IDs are scoped by run/session/actor where relevant. Mixed runs and conflicting duplicate IDs fail.
- `available_seq` selects event visibility. The original Layer-1 action clock is preserved as `source_action_index`. A derived completion index must not be treated as an authoritative concurrent execution clock.
- `actions` groups lifecycle records. `event_actions` maps every canonical event ID to a logical action ID. IDs are stable before and after completion. At an earlier cutoff a pending action contains no future result or completion index.
- The sidecar retains **one Activity per canonical event record**, matching the original viewer's inspection model. A graph consumer wanting one Activity per logical operation must use the supplied action grouping and retain each fact's individual availability; it must not collapse the final action summary back onto the request time.
- Graph nodes/edges include time and source evidence. Evidence is a physical JSONL line or benchmark JSON pointer. Every prefix is rebuilt from only selected records; relations have no unavailable endpoints.
- Memory versions carry an immutable source revision or observed-write ID, previous observed version ID, content hash, source write record, and first availability. Resource/session scope must match along the predecessor relation.
- A matched old-version read links the old version. Missing/ambiguous revisions remain gaps. Numeric observation ordinals are never described as backend revisions.
- Late lineage assertions and policy/correction records remain late. Assertions are not elevated to proven semantic influence. No global resource node is retroactively overwritten with a later policy or state.

## Vocabulary compatibility

The original `sg-tpg/0.2-sidecar` and its seven relations remain unchanged. The normalized graph keeps Agent/Activity/Entity/Resource and adds `PREVIOUS_VERSION` to the same sidecar relation vocabulary. It is explicitly a different schema version. An Entity of kind `memory_version` or `resource_version` corresponds to the report's information-state concept.

| Report concept | Existing sidecar representation | Direction / caution |
|---|---|---|
| ACTED_BY | ASSOCIATED | Agent -> Activity; opposite direction to report ACTED_BY |
| USED | INPUT | Entity -> Activity; opposite direction to report USED |
| GENERATED | OUTPUT | Activity -> Entity |
| HAS_VERSION | VERSION_OF | Entity -> Resource; opposite direction to report HAS_VERSION |
| TARGETED | TARGETS | Activity -> Resource; does not establish execution or authorization |
| PRECEDES | ORDERED | Normalized sidecar records observation order, explicitly not causal or authoritative completion order |
| Successive memory observations | PREVIOUS_VERSION | New version -> previous observed version; inferred ordering relation, not semantic derivation |
| Lineage assertion | DERIVED | Entity -> Entity; inferred support only |

No inverse edges are automatically inserted. A future model exporter must name and distinguish derived inverses, declare the chosen directions, and test typed path reachability at its GNN depth. Configured `CAN_REACH`, verified `SENT_TO`, `READ_FROM`, `WROTE_TO` and deletion receipts require dedicated evidence semantics; they are not inferred from a generic target or from text. Existing Layer-1 resource-effect receipts also produce partial before/committed-after state entities, with full source assertions retained for audit.

## Security and evaluator boundary

The projection is a forensic/audit artifact, **not** a predictor tensor. Source IDs, text, raw tool results, observed state values and hashes are retained for inspection. A model owner must apply a separate feature whitelist and match cutoffs across sequence/event/graph baselines. Source evaluation labels and future benchmark results are excluded by adapters and mutation-tested. The independent checker has not been implemented here; `forecasting_eligible` is false rather than inventing labels.

The normalizer trusts the selected logger/benchmark as an evidence source; it does not authenticate its author or make the file tamper-proof. Browser uploads cannot select local files or artifact roots. The local catalog is a fixed allowlist. Runtime artifact resolution is limited to the selected run's `artifacts/` directory and rejects traversal, symlinks and oversized payloads.

## Compatibility checks

`test_pipeline.py` checks every available project prefix, preservation of the source clock, delayed evidence, policy changes, correction handling, old reads and graph invariants. `test_benchmarks.py` checks every selected published benchmark prefix and resolves all evidence pointers. `test_pipeline_http.py` verifies that UI/API projections equal direct Python results. The original graph adapter and frontend regression suites continue to exercise the unchanged specialized Layer-1 behavior.

## Runtime fields still needed for primary live evaluation

The runtime owner should emit an immutable event ID; a per-attempt call ID; a parent call ID for internal receipts; storage namespace and backend memory revision IDs on writes and reads; actual occurred/observed timestamps; trusted decision boundaries and authoritative completion order; policy revision references; and explicit resource effect/delivery receipts. Effects and audit writes should be durably coordinated. These capture changes are not retroactively fabricated by this adapter.
