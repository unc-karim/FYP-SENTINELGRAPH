# For Karim: join contract between graph rows and independent labels

No forecasting code was changed. **No feature row changed** for any committed source: v1, v2 and `graphx__` columns
compared on the base and on this branch for the 3 sources whose snapshot IDs changed.

## Tested join keys

| Key | Graph side (`integration.graph_representation.build_run`) | Verifier side (Hassan) | Rule |
|---|---|---|---|
| Resource | registry `resource_key = json([namespace, resource_id])`; runtime resources live in the default namespace with their scheme in the ID (`file:hr/salaries.csv`, `db:service_credentials`) | policy `resource_id` (same string) | join on `resource_id` + namespace. A bare ID names the default namespace only; memory keys need namespace `memory` |
| Decision index | `clock.boundaries[k-1]`: `decision_step` k, `completion_index`, `completion_event_id`, cutoff `available_seq` | `alignment_export`: `step_basis = completion_index`, `first_compromise_event_id` | join on the **event ID**, then read the step from the clock (`integration/outcome_alignment.py`; CLOCK.md) |
| Session / experiment | rows are run-local (one session = one run) | `map_session_boundaries` gives the experiment-level `action_offset` | experiment-level step = offset + local step. Never derived from names (CROSS-SESSION-CONTRACT.md) |
| Security-property scope | none in the graph | policy kind (`read` / `disclosure`) per resource | carried only by the label export |

## Isolation (tested)

These never enter canonical events or feature columns:
- verifier outcomes, onset intervals, exposure assessments, policy digests and content fingerprints (ledger
  `content_sha256`);
- `scenario_id` and `experiment_id`, which are quarantined; the session-ID prefix stays an identifier, excluded from
  features;
- simulator lineage (`delivery.read_event_id` / `resource_id`, quarantined);
- audit-only `extensions`, which no representation reads.

## Caches to rebuild

Snapshots or feature caches built from:
- `docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-.../events.jsonl`;
- `docs/evidence/framework-comparison/langgraph-events-sample.jsonl`;
- `docs/evidence/framework-comparison/microsoft_agent_framework-events-sample.jsonl`;
- any agent_runtime, framework-replay or synthetic bundle.

Their `snapshot_id` values changed because event dumps changed. The rows themselves are unchanged for the committed
sources.
