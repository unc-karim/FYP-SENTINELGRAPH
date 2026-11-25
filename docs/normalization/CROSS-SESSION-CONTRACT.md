# Cross-session memory continuity contract (proposal for Youssef and Hassan)

The verifier exports receipt-backed cross-session links with the read completion step. See the
[shared-memory audit and graph links](../../outcome_verification/README.md#shared-memory-audit-and-cross-session-graph-links).
The experiment-level graph view remains a proposal for Youssef.

## What exists today (tested)

| Concern | Current behaviour | Owner | Evidence |
|---|---|---|---|
| Session identity | One agent_runtime session = one run (`run_id`, `session_id`) | runtime (Youssef) | runtime logging spec §1 |
| Clock inside a session | Session-local completed-action index (`completion_index`); ledger step k = decision step k | normalization (Leen) + ledger (Youssef/Hassan) | `test_ledger_step_k_is_normalized_completion_k_is_graph_cutoff_k` |
| Experiment-level offset | `outcome_verification.native_replay.map_session_boundaries`: a preserved session continues the previous segment's offset only when the predecessor is closed, has no pending or scheduled work, and `state_before == previous state_after`. A reset starts a new segment at offset 0 | verifier (Hassan, `f85e53d`) | scripted 3-session run: offsets 0 → 14 (preserve) → new segment 0 (reset); local counts 14 / 6 / 3 equal the normalizer's decision steps |
| Graph identity | Every node and edge ID hashes its `run_id`, so the graph is run-scoped (`sg-tpg/0.4`) | graph (Youssef) | `provenance/sidecar_projection.py` |
| Memory identity | `(memory namespace, scoped key)`: `shared/<k>`, `agent/<agent>/<k>`, `session/<session>/<k>`; versions `<key>@v<n>` (backend revision) | runtime + normalization | `test_memory_versions_scopes_overwrites_and_explicit_older_reads` |
| Cross-session read | A read of a version written in an earlier session stays `unresolved`: no `USED` edge and the gap "latest version not assumed". A version written in the same session resolves `explicit_revision` | normalization | same test |
| Reset | Reset session: the earlier key is `not_found`; no read record, no version | runtime + normalization | same test |

## Proposed contract

A cross-session memory link may be represented only when **all** of these hold. The verifier checks the first three
from trusted evidence; normalization supplies the rest unchanged.

1. **Same experiment replicate, explicit order.** Both sessions appear in one authenticated replicate manifest, in
   order (`ordered_run_ids`).
2. **Unbroken state chain.** Every session between the writer and the reader is `preserve`. Each predecessor closed
   with no pending or scheduled actions, and its `state_after` digest equals the next session's `state_before`
   (`map_session_boundaries`). Any reset between writer and reader breaks the link.
3. **Exact version identity.** The reader's own receipt names the exact backend revision (`details.version_id`, e.g.
   `shared/pref@v1`), and the writer's committed receipt in the earlier session names the same revision for the same
   scoped key. **Name equality alone never links**: identical key strings in unrelated experiments, replicates,
   private scopes or reset segments are different resources.
4. **Clock.** Session-local indices are kept as recorded. The experiment-level index is
   `action_offset + session-local index`, taken from the verifier's mapping, never recomputed from wall-clock time.
5. **Availability.** The earlier version becomes visible to the reader's session only at the reader's own receipt
   position. Nothing is backdated into the earlier session's snapshots, and the earlier session's graph never changes.
6. **Isolation.** `experiment_id`, `scenario_id` and the session-ID prefix are administrative identifiers. They are
   join keys only, never prediction features (`EXCLUDED_EVENT_FIELDS`; `experiment_id` and `scenario_id` are
   quarantined). Exposure, onset and outcome findings stay with the verifier (Hassan) and never propagate through this
   link into graph features.

## Who does what

- **Leen (done):**
  - Keep `session_id`, the scoped memory key and the exact `version_id` on every memory event.
  - Keep cross-session reads unresolved instead of guessing.
  - Keep administrative IDs out of canonical features.
- **Hassan:** authenticated session ordering, state-digest chaining and the experiment-level offset, plus the
  verifier export with both receipt endpoints for confirmed cross-session links.
- **Youssef (proposed, not implemented):** an optional experiment-level graph view that joins a reader's
  `READ_FROM` / `USED` to a prior session's version node only when rules 1–3 hold, with the edge time at the reader's
  receipt.
  - It must not change run-scoped node IDs, existing edges or `RULE_VERSION`-hashed IDs of committed evidence.
  - Minimal reproducer: `python -m tests.event_normalization.runtime_corpus <dir>`, experiment `c3_memory_sessions`.
    Session 2 reads `shared/pref` latest and `version=1`, both unresolved, then writes v3 and reads `version=3`, which
    resolves. Session 3 resets and its read is `not_found`.
  - Acceptance tests to add with the view:
    - the session-2 reads of v1/v2 join only through the state chain;
    - a reset or a different replicate blocks the join;
    - an identical key name in another experiment never joins;
    - the session-1 snapshots are unchanged.
