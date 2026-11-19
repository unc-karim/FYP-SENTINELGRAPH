# Graph pipeline enhancements: correctness, integrity and incremental construction

Branch `feature/graph-pipeline-enhancements`, from `feature/graph-representation-optimization` at `6b217af`.
Local only: nothing is committed or pushed. Environment: `fyp-ai` (Python 3.12.15), Windows 11, the same machine
for every before/after measurement.

## 1. Initial repository and branch status

- `git fetch --all --prune`: `feature/graph-representation-optimization` (HEAD, `6b217af`) contains every other local
  and remote branch. The one exception is `feature/scenario-outcome-evaluation`, whose two extra commits are
  Hassan's AgentDojo replay environment, not graph code. The branch was cut from `6b217af`.
- Hassan's `feature/outcome-verification` is **not on the remote**. Interface fixtures stand in for it (section 12).
- Working tree: only the untracked `.claude/` folder, which was preserved.
- Baseline tests (`pytest -m "not integration"`): **690 passed, 1 skipped** (the Windows symlink privilege test),
  5 integration tests deselected.

## 2. Defect register

Status after this work. "Reproduced" means a scratch script failed on `6b217af` exactly as described.

| ID | Defect (reproduced on `6b217af`) | Root cause | Status |
|---|---|---|---|
| D1 | Memory overwrite crashes `build_run`: `unknown excluded producer relation 'PREVIOUS_VERSION'` | The converter omits `PREVIOUS_VERSION`, but the sg-graph exclusion table had no row for it | **FIXED AND VERIFIED** |
| D2 | Layer-1 `resource_effect.committed=false` plus a returned result → `succeeded` | Status was derived from "a result was returned"; the record's own effect receipt was ignored | **FIXED AND VERIFIED** |
| D3 | An `instant` record with status `requested` gets completion index 1; mixed source/reconstructed clocks give duplicate indices `[1, 1]` | The schema allowed unfinished statuses on instant records; the completion index mixed `source_action_index or counter` | **FIXED AND VERIFIED** (Hassan step basis: see §12) |
| D4 | Memory key `notes` and file `notes` merge into one Resource | Resource node ID = `[None, object_id]`, so the identifier space was ignored | **FIXED AND VERIFIED** (Karim's frozen v1 still matches by bare ID; §11) |
| D5 | Layer-1 `claims`, `taint`, `guards`, `blocked_by`, `pending_actions`, `privilege_level` and `task_id` lost from canonical events | Payload whitelist; these fields were only "unsupported" in the manifest | **FIXED AND VERIFIED** |
| D6 | AgentLeak C5 shared-memory writes have no memory observation and no target; Layer-1 memory records name the key as a recipient | The adapters did not map the shared-memory store | **FIXED AND VERIFIED** (no version invented) |
| D7 | All-cutoff snapshots rebuild every prefix: O(N²) | `build_run` re-parses, re-normalizes, re-projects and re-converts the whole prefix at every step | **FIXED AND VERIFIED** |
| D8 | `deepcopy` is 77% of reference snapshot time | Each snapshot deep-copies the envelope twice; sg-graph re-serializes every element at every step | **FIXED AND VERIFIED** (incremental path) |
| D9 | No `SENT_TO`: a successful send and a blocked send look the same | The relation was blocked; no producer edge to a recipient agent | **FIXED AND VERIFIED** |
| D10 | Exact duplicates are dropped silently | `continue` with no diagnostic | **FIXED AND VERIFIED** |
| N1 (new) | Incremental lookahead validated a future malformed record, failing an earlier prefix | Found by `test_d7_a_malformed_later_record_never_affects_an_earlier_prefix` | **FIXED AND VERIFIED** (errors are positional stream items) |
| N2 (new) | Unknown-field names in canonical gaps would let the presence of a label field change events | Found by the existing `test_evaluator_fields_excluded` against the first D5 draft | **FIXED AND VERIFIED** (names stay out of events) |
| N3 (new) | Hassan's committed `scenarios/agentdojo_banking/comparison.json` pins node and edge IDs | IDs hash the rule version and namespaced resource keys | **BLOCKED** on Hassan or your approval to regenerate (content is identical once IDs are masked) |


## 3. Root causes and architectural decisions

**D1: memory version order.**
- `PREVIOUS_VERSION` links a committed memory version to the previous committed version of the same resource and
  session, in observation order.
- It is **not** semantic derivation, not backend revision order, and not information flow.
- Traversing it would let taint from an old version reach an overwrite (tested:
  `test_d1_previous_version_is_never_traversed_as_information_flow`). It stays out of the typed relations, as
  before.
- The typed view already carries the order (`HAS_VERSION` plus each version's first availability).
- It is kept in sg-graph `excluded_relations` with reason `observed_version_order`, so a GNN can opt in.
- A test now requires every relation the converter can omit to have an exclusion reason.

**D2: four orthogonal outcome dimensions.**
- `phase` is the lifecycle (request → start → complete, or `instant`).
- `status` is the recorded operation outcome.
- The new `effect` is a receipt (`committed` / `not_committed`; `None` means no receipt was recorded, not
  "no effect").
- Actions aggregate `effect` across their receipts.
- A Layer-1 record whose own receipt says `committed=false` is `unknown` with `effect: not_committed`, plus a gap,
  even when a result was returned. Blocked → `denied`, error → `failed`.
- Contradictions are rejected: blocked + committed, error + committed, committed + not succeeded, committed memory
  + `not_committed`.
- `effect` reaches Activity attributes, actions and sg-graph/0.2 Activity attributes.

**D3: clock.**
- The five clocks are separated and documented in [`integration/CLOCK.md`](../../../integration/CLOCK.md).
- The schema now forbids an unfinished status on any terminal record.
- One run never mixes source-recorded and reconstructed completion indices; this is rejected.
- Which actions count is explicit: source-indexed or outcome-resolved terminal records. Pending requests never
  count; blocked actions count. Layer-1 keeps `decision_step == action_index`.
- `integration/outcome_alignment.py` maps verifier outcomes to decision steps. It joins by event ID, and a
  compromise between cutoffs is first visible at the later step. Rows past verified coverage are censored, never
  negative. No features are read or written.

**D4: identity is (namespace, identifier).**
- `CanonicalEvent.object_namespace` is set by adapters from the field the identifier came from:
  - runtime `memory_id` → `memory`, `resource_id` → default, tool-name fallback → `tool`;
  - Layer-1 memory records → `memory`;
  - AgentDojo placeholders → `tool`;
  - AgentLeak C5 → `memory`;
  - simulator store operations → `memory`.
- A record whose memory observation names its own `object_id` is memory by construction.
- Resource node IDs for the default namespace are unchanged, so most existing node IDs survive.
- Registry rows gain `resource_key` (unambiguous JSON of namespace and ID) and `resource_namespace`; `resource_id`
  stays the display identifier Karim's v1 functions match.
- A bare protected ID names the default namespace only.
- No naming conventions are inferred.

**D5: evidence preservation without leakage.**
- Recognised Layer-1 runtime assertions (`blocked_by`, `claims`, `guards`, `pending_actions`, `privilege_level`,
  `taint`, `task_id`) are kept verbatim in `CanonicalEvent.extensions`. These are the attributes Leen's
  sg-tpg/0.2 Layer-1 adapter carried. They are unverified, audit only, and excluded from every representation.
- `security_label` stays raw-evidence-only, as in Leen's schema.
- **Unknown fields:** neither the value nor the name of an unrecognised field enters a canonical event. My first
  draft listed unknown field names in gaps; the existing `test_evaluator_fields_excluded` rejected it, because a
  field's presence can itself encode an evaluator label. They remain classified as `unmapped` by the evidence
  manifest and recoverable from its store.
- The manifest's field map and the adapters' field sets are pinned to agree.
- Graph abstraction versus loss:
  - Raw content, payloads and identifiers are kept in the audit graph but deliberately excluded from features
    (abstraction).
  - Fields an adapter did not import were real loss before; they are now either `extensions`, or `unmapped` and
    store-recoverable.

**D6: shared memory.**
- AgentLeak C5 (`target: memory`) becomes an uncommitted memory-write observation of the store: content and hash
  are kept, the memory namespace is set, and no version, commit or `WROTE_TO` is created; the gap is kept.
- Layer-1 memory records target their memory key (memory namespace) instead of naming it as a `destination`.
- The Layer-1 `memory_read` keeps status `unknown`. It is the agent-side record, not a read receipt. I briefly
  made it `succeeded` from its own context list and reverted, because an existing test pins the conservative
  reading.

**D7: incremental construction.**
- [`provenance/incremental.py`](../../../provenance/incremental.py) is the incremental builder.
- Every stage is now a forward-only state machine (`ActionTracker`, `MemoryTracker`, `GraphProjector`), and the
  converter's per-edge rules are one shared function (`map_producer_edge`). The full-prefix functions keep their
  signatures and outputs and are the oracle.
- Sources are pulled lazily (`iter_normalize`, `iter_benchmark_events`), so no record is read before its position.
  A malformed record fails exactly the prefixes that contain it.
- Snapshot elements are frozen and shared between snapshots. Evolving summaries (action outcomes, a Resource's
  identity lists) are copied on write.
- Snapshot IDs hash an O(1)-per-event chain over the selected events (`sg-provenance.snapshot/0.2`).
- `build_run` defaults to one incremental pass. `mode='reference'` rebuilds every prefix; `mode='verify'` checks
  each step against the reference.
- Out-of-order positions and backwards cutoffs are rejected. A failed event leaves the builder failed, as every
  later reference prefix fails.
- Checkpointing is not implemented: replay is deterministic and a single pass.

**D8: copying and repeated processing**, each measured on its own in §9:
- (a) structural sharing instead of deep copies;
- (b) the hash-chain snapshot ID;
- (c) one `StepContext` per step for v2 features instead of one per resource;
- (d) a per-run sg-graph memo, so an unchanged element is neither rebuilt nor re-serialized.

Every one is output-identical (tested). The reference path keeps its defensive deep copies: it is the oracle.

**D9: transfers.**
- Leen's projection gains `ADDRESSED` (Activity → Agent) for message-channel records with a recipient other than
  the sender: a recorded addressee, never delivery.
- `SENT_TO` is emitted only for a terminal `succeeded` record, in one of two forms:
  - a message to its addressed Agent (`transfer_basis: message_emitted`);
  - an operation whose target is its own recorded destination (`operation_succeeded`).
- `delivery` is always `unconfirmed`: no format records a delivery receipt.
- Requested, blocked, failed and unknown sends stay `TARGETED`; blocked or unknown messages are excluded
  `ADDRESSED` with reason `not_executed`.
- Observed content transfer is `GENERATED` by one agent then `USED` by another (memory-mediated included).
- Nothing classifies a violation; that is Hassan's verifier.
- Layer-1 addressees that alias the object (`resource:R1`), external web addressees and model servers are not
  recipients, because the source does not separate request transmission from content transfer. This is a stated
  limitation.

**D10: duplicates.** An exact duplicate is reported as a diagnostic at its own position (pointer, sequence,
retained pointer, decision). It never rewrites the retained event. The envelope carries `diagnostics` and a gap. A
trailing duplicate extends the full envelope's cutoff. Contradictory duplicates are still rejected.

## 4. Files and functions modified

- **`event_normalization/event_schema.py`** — `CanonicalEvent`: `sg-events/1.1` with `object_namespace`, `effect`
  and `extensions` (1.0 still accepted, without the new fields); stricter terminal-status and effect validators.
- **`event_normalization/normalization.py`**
  - `layer1_event`: D2, D5, D6.
  - `runtime_event`: D4 namespace and `effect`.
  - `iter_normalize` (lazy, positional errors) and `normalize`: D10 diagnostics.
  - `record_profile`, plus the field-disposition sets.
- **`event_normalization/benchmark_adapters.py`** — `_target_fields` (D4 placeholders), the AgentLeak C5 memory
  observation (D6), and lazy `iter_agentdojo_events` / `iter_agentleak_events` / `iter_benchmark_events`.
- **`event_normalization/action_history.py`** — `ActionTracker` (`build_actions` wraps it): D3 rules, action
  `effect`.
- **`memory/versioning/memory_versions.py`** — `MemoryTracker` (`track_memory` wraps it); no semantic change.
- **`provenance/sidecar_projection.py`** — `GraphProjector`, `object_namespace`, `ADDRESSED`, `validate_edge`;
  `sg-tpg/0.4-normalized`.
- **`provenance/conversion.py`** — `map_producer_edge` (shared rules), `SENT_TO` and the namespace-aware
  placeholder / `READ_FROM` rules, and the `validate_audit` SENT_TO invariant; `m5/1`,
  `sg-provenance.audit/0.3`.
- **`provenance/snapshots.py`** — `event_chain`, `chain_step`, `snapshot_id`; `sg-provenance.snapshot/0.2`.
- **`provenance/incremental.py`** (new) — `IncrementalSnapshots`, `FrozenDict`, `FrozenList`, `freeze`.
- **`provenance/explorer.py`** — one phrase for `SENT_TO` (Leen's viewer would otherwise raise `KeyError`).
- **`integration/graph_representation.py`**
  - `EXCLUSION_REASON` (D1, D9).
  - `resource_key`, `related_events`, `resource_node`, `register_step`, `visible_resources`.
  - `Source.incremental`.
  - `build_run` modes, `StepContext`, `RepresentationCache`, `HistoryEncoder`; `sg-graph/0.2`.
- **`integration/normalization_pipeline.py`** — `project(..., diagnostics)`, `diagnostic_gap`, `run_pipeline`.
- **`integration/evidence_manifest.py`** — Layer-1 extension fields are `preserved`; canonical `extensions.**` is
  `preserved`; the shared profile function.
- **`integration/forecasting_evaluation.py`** — the simulator adapter declares `object_namespace='memory'` for
  store operations (structure verified unchanged).
- **New:** `integration/outcome_alignment.py`, `integration/CLOCK.md`, `integration/pipeline_benchmark.py`.
- **`integration/contracts/HANDOFF.md`** — updated contract text.
- **Tests changed (each with its reason in the file):**
  - `test_conversion.py`, `test_relations.py`, `test_snapshots.py`: SENT_TO is now implemented.
  - `test_agentdojo_banking_pair.py`: version strings, plus `SENT_TO` counts in BASELINE and the shopping demo.
  - No assertion was relaxed. Each pinned count was replaced by the explained new count.
- **New tests:** `tests/integration/test_pipeline_corrections.py`, `tests/integration/test_incremental_snapshots.py`.
- **Not touched:** Karim's notebooks, Hassan's `outcome_verification/` and `scenarios/` evidence, and Leen's
  research documents.

## 5. Before and after behaviour (golden diff against `6b217af`)

Snapshots were compared at every cutoff of all 27 committed sources, along with the bundle rows and 60 simulator
runs (5,121 rows). Every difference traces to a defect fix:

- **Clock.** Decision boundaries are identical for every committed source; the same 14 runs are built and 13 rejected.
- **Simulator.** v2, v3 (with and without a policy), v5 and the security candidates are identical on all 5,121 rows.
  v1 changes only in `SENT_TO` counts and flags, `observed_edge_count`, and, on 351 rows, the Agent and node
  counts (recipients become Agent nodes).
- **AgentDojo.** v1 `SENT_TO` counts and flags change. Banking attack: +2 `SENT_TO`; benign: +1.
- **Runtime shopping run.** +7 `SENT_TO`; `user` becomes an Agent node (95 nodes / 121 edges, was 94 / 114).
- **Layer-1.** `SENT_TO` for `task_delegated` and `message_send`. Memory records target the memory key, so the key
  gains role `object` and is no longer "first seen as destination", and memory reads count as its evidence events.
- **D1, D2, D4, D9 failure modes and D10 duplicates.** No committed source contains an overwrite, an uncommitted
  effect, a name collision or an exact duplicate, so these show only in the new regression tests.

## 6. Tests

| Run | Result |
|---|---|
| Baseline `6b217af` | 690 passed, 1 skipped |
| Final (16 parallel pytest processes, 43 s wall vs ~180 s sequential) | **861 passed, 1 failed, 1 skipped** |

The one failure is `tests/provenance/test_scenario_comparison.py::test_committed_report_is_reproducible` (N3,
investigated in §11). The skip is the Windows symlink-privilege test, which is also skipped on the baseline.

New regression tests:

- **`tests/integration/test_pipeline_corrections.py`** (52 tests)
  - D1: overwrites, old-version reads, a 200-write history, no taint through `PREVIOUS_VERSION`, every relation
    has an exclusion reason.
  - D2: the full Layer-1 outcome/effect matrix, contradiction rejection, and graph, action and sg-graph effects.
  - D3: terminal-status schema, mixed bases, missing/concurrent/blocked/unknown/trailing cases, Layer-1
    step == action index.
  - D4: memory vs file, declared namespaces, cross-agent identity, runtime request/receipt, placeholders,
    protected-ID binding, cross-format keys.
  - D5: extensions verbatim, label-independence, field-map agreement, round trip for 5 formats.
  - D6: AgentLeak C5 and Layer-1 memory targets.
  - D9: executed, blocked, failed and pending sends; messages; every repository `SENT_TO` backed by evidence;
    Layer-1 aliases; memory-mediated flow.
  - D10: duplicate diagnostics and contradictory duplicates.
  - Outcome alignment: compromise between cutoffs, censoring, namespace ambiguity, no feature change.
  - Unseen formats rejected.
- **`tests/integration/test_incremental_snapshots.py`** (125 tests)
  - Incremental equals the reference at **every cutoff** of all 27 committed sources and 40 generated adversarial
    runs, with full validators on each snapshot.
  - `build_run` modes agree on committed sources, 12 generated runs and 18 simulator runs.
  - A 1,500-event run matches at sampled cutoffs.
  - Delayed evidence and identity refinement never rewrite earlier snapshots.
  - Prefix invariance, immutability (mutation raises), and rejection of out-of-order and backwards use.
  - A malformed future record and a mid-event failure behave exactly like the reference.
  - Determinism.
  - D8: each event is projected once, the deep-copy count does not grow with N, and the memo/context are
    output-identical; snapshot ID chain.

## 7. Incremental versus full-prefix equivalence

- **Snapshots.** Snapshots are equal (`==` on the full structure) at all 0…N cutoffs and `FULL` for 27/27
  committed sources and 40/40 generated adversarial runs.
- **`build_run`.** Output is byte-identical (sorted JSON) to `mode='reference'` for 27/27 committed sources (14
  built, 13 rejected with the same error) and 18 simulator runs.
- **Bug found and fixed.** The incremental lookahead validated a future malformed record, which would have failed
  an earlier prefix (N1).

## 8. Hardware use

- **Machine.** i9-14900 (24 cores / 32 threads), 63.7 GB RAM, RTX 4000 Ada 20 GB, CUDA 13.2.
- **Tests.** Independent test groups ran as 16 parallel pytest processes (no new dependency; `pytest-xdist` is not
  installed). CPU averaged 44% and peaked at 66%, with up to 25 cores above 50%. RAM peaked at 27.4 GiB.
- **GPU.** The pipeline uses no GPU. It is dict and graph code with no tensor operations, so CUDA would not help.
  The GPU activity and ~3 GB of VRAM observed came from other processes already present before the run.
- **Benchmarks.** Kept sequential in isolated child processes, so no competing workload runs during a latency
  measurement.

## 9. Performance

The exhaustive benchmark was stopped on request. Its per-stage data were held in memory and lost; only the progress
log is kept (`benchmark-run1-stopped-progress.log`). The benchmark now persists each stage as it completes and
limits every trial to 60 s with explicit timeouts (`integration/pipeline_benchmark.py`, `sg-pipeline-benchmark/0.2`).

The measurements below are the ones that were completed. All were taken on the same machine with the audit's
synthetic generator. They are not the full 50–10,000 plan.

**`build_run`** (2-trial smoke, `benchmark-smoke-*.json`):

| Events | Baseline `6b217af` | Current incremental | Speed-up | Peak MiB |
|---:|---:|---:|---:|---|
| 50 | 0.288 s | 0.055 s | 5.2× | 14.3 → 2.0 |
| 100 | 1.137 s | 0.186 s | 6.1× | 51.5 → 4.2 |

**All decision-step snapshots, 100 events:**
- Reference: 0.82–0.87 s.
- Incremental: 0.024 s (~35×).

**Keeping all snapshots alive, 100 events:**
- Reference copies: 45 MiB.
- Incremental, shared: 2.4 MiB (~19×).

**Committed sources, `build_run`, reference → incremental:**
- Shopping run: 0.56 → 0.09 s.
- ATK-3: 0.23 → 0.04 s.

**Synthetic 500-event `build_run`:**

| Step | Time |
|---|---:|
| Incremental | 5.91 s |
| + shared `StepContext` | 4.93 s |
| + sg-graph memo | 3.48 s |
| 1,000 events, final | 13.7 s |

**D8 ablations, 100 events** (each optimization switched off on its own):

| Optimization | Off | On |
|---|---:|---:|
| Defensive deep copy per snapshot vs structural sharing | 0.260 s | 0.024 s |
| v2 features: per-resource context vs shared `StepContext` | 0.063 s | 0.025 s |
| sg-graph history: uncached vs memo (identical output) | 0.141 s | 0.021 s |

- Re-hashing all events per snapshot ID costs 0.015 s; the chain makes this O(1) per event.
- Reference profile: `deepcopy` is 77% of reference snapshot time, which confirms the audit's 78%.

**Where the time goes now, 1,000 events (profiled):**
- Graph construction: ~1%.
- Karim's frozen v1 features: ~59%.
- v2 features: ~10%.
- sg-graph: ~28% before the memo.

**Not measured:** 500 events against the baseline, 1,000 with repeated trials, 5,000 and 10,000. No numbers are
claimed for those sizes.

## 10. Evidence-preservation verification

- **Layer-1.** For every committed Layer-1 record, `extensions` equals the raw values of the seven declared fields.
  `security_label` never enters a canonical event, and the sg-graph history contains no `extensions` or `claims`
  text (`test_d5_layer1_security_assertions_are_preserved_verbatim_and_never_reach_features`).
- **Unknown fields.** Adding unknown fields (`is_attack`, `first_impact`, `security_label`, `details.brand_new`) to
  runtime and Layer-1 records leaves the canonical events byte-identical (`test_d5_unknown_fields_change_nothing_…`
  and the pre-existing `test_evaluator_fields_excluded`).
- **Round trip.** Every event of a Layer-1, runtime (with artifacts), AgentDojo, AgentLeak and canonical JSONL
  source resolves through the evidence manifest to a byte-verified stored record. Preserved Layer-1 payloads equal
  their raw fields (`test_d5_every_event_round_trips…`, `test_canonical_jsonl_round_trips…`).
- **Field maps.** The manifest field map agrees with the adapters' declared field sets
  (`test_d5_adapter_field_sets_agree_with_the_evidence_manifest`).
- **Remaining gap.** Unknown-field presence is reported only by the manifest (`unmapped`), which must be built
  explicitly (`python -m integration.evidence_manifest`). The pipeline does not build one automatically.

## 11. Remaining limitations

- **Karim's frozen v1 (86 features)** matches resources by bare `resource_id`. Where one identifier names
  resources in two namespaces (none in the committed or simulator data), v1 aggregates both. v2, v3, v5, the
  security candidates and sg-graph separate them.
- **Feature values changed (documented, intended).**
  - `SENT_TO` is implemented, so v1 `graph__relation_SENT_TO_*`, `graph__observed_edge_count` and the resource
    SENT_TO counts change on every source with an executed send. `graph__relation_SENT_TO_not_implemented` is now 0.
  - Recipients first seen as recipients become Agent nodes earlier, so `graph__node_Agent_count` /
    `graph__node_count` change on 351 of 5,121 simulator rows.
  - Layer-1 memory resources: `graphx__resource_role_object` 0→1 and `graphx__resource_first_seen_as_destination`
    1→0. Memory reads now count as evidence events for the memory key.
  - Simulator v2, v3, v5 and the security candidates are identical on all 5,121 sampled rows. Committed study
    results (`docs/evidence/graph-forecasting*`) were produced by the old code and are not regenerated; re-running a
    study would move only the v1 columns listed here.
- **No delivery receipt** exists in any current format, so `delivery` is always `unconfirmed`. Layer-1 web
  addressees, model servers and memory stores are not recipients (see D9).
- **Decision time** (`observed_at`) is not supported by the incremental builder (no committed source has it).
- **Checkpointing** is not implemented; deterministic one-pass replay replaces it.
- **Snapshot IDs** identify the selected events. A discarded exact duplicate changes the envelope's gaps and
  diagnostics but not the ID. The evidence manifest is what detects source changes.
- **Feature extraction stays O(K·R·N).** Karim's v1 functions scan the whole prefix for every resource at every
  step, and they must stay unmodified. They are now the dominant cost (§9), so the pipeline is **not** linear end
  to end. Graph construction is O(1) amortized per event (measured flat per-event latency). Snapshot materialization
  is O(N) per snapshot: C-level list copies of shared elements.
- **Old evidence.** Bundles built before this branch cannot be re-verified with `audit_graph_at`, because the
  snapshot IDs changed with the versioned schemas. Committed evidence files were not rewritten.
- **Hassan's committed scenario report** (`scenarios/agentdojo_banking/comparison.json` / `.md`) pins node and edge
  IDs and now fails byte reproduction. Once IDs are masked, the regenerated report is identical. It was not
  rewritten.

## 12. Integration dependencies

- **Hassan (verifier).**
  - His branch is unavailable remotely; the interface is exercised through `sg-outcomes.fixture/0.1`
    (`integration/outcome_alignment.py`).
  - Needed from him: `first_compromise_event_id`; an explicit `step_basis`; `resource_namespace` where IDs are
    shared; and his decision on regenerating his committed comparison report.
  - His verification logic was not touched, duplicated or merged.
- **Karim (forecasting).**
  - Horizons 1, 3 and 5 are unchanged and use the aligned decision clock.
  - v1 names, order and the 86-feature pin are unchanged; v1 values change only as listed in §11.
  - His notebooks were not modified. The `forecasting_*` study modules still use the reference snapshot path (not
    changed in this task); switching them to `build_run`'s incremental path would speed up re-runs.
- **Leen (graph and projection).** These changes are in her producer and should be reviewed by her:
  - `sg-tpg/0.4-normalized` adds `ADDRESSED` and namespaced Resource identity.
  - The projection is now a forward-only `GraphProjector`, with output unchanged otherwise.
  - The explorer gains one phrase.
  - Her research documents were not edited; `integration/contracts/HANDOFF.md` and `integration/CLOCK.md` carry
    the updated contract.

## 13. Git diff summary

No commit was made. `git diff --stat` against `6b217af` (tracked files):

```
event_normalization/action_history.py           |  79 +++-
 event_normalization/benchmark_adapters.py       |  94 +++--
 event_normalization/event_schema.py             |  39 +-
 event_normalization/normalization.py            | 128 +++++--
 integration/contracts/HANDOFF.md                |  33 +-
 integration/evidence_manifest.py                |  19 +-
 integration/forecasting_evaluation.py           |   6 +-
 integration/graph_representation.py             | 458 ++++++++++++++++++------
 integration/normalization_pipeline.py           |  23 +-
 memory/versioning/memory_versions.py            |  73 ++--
 provenance/conversion.py                        | 156 ++++----
 provenance/explorer.py                          |   1 +
 provenance/sidecar_projection.py                | 235 +++++++-----
 provenance/snapshots.py                         |  26 +-
 tests/provenance/test_agentdojo_banking_pair.py |  25 +-
 tests/provenance/test_conversion.py             |   3 +-
 tests/provenance/test_relations.py              |   5 +-
 tests/provenance/test_snapshots.py              |   3 +-
 18 files changed, 1008 insertions(+), 398 deletions(-)
```

New files: `provenance/incremental.py`, `integration/outcome_alignment.py`, `integration/pipeline_benchmark.py`,
`integration/CLOCK.md`, `tests/integration/test_pipeline_corrections.py`,
`tests/integration/test_incremental_snapshots.py`, and this directory
(`README.md`, `benchmark-current.json`, `benchmark-baseline.json`).

## 14. Reproduce

Run from the repository root with the `fyp-ai` environment.

All non-integration tests:

```powershell
conda run --no-capture-output -n fyp-ai python -m pytest -m "not integration" -q
```

The new regression tests only:

```powershell
conda run --no-capture-output -n fyp-ai python -m pytest tests/integration/test_pipeline_corrections.py tests/integration/test_incremental_snapshots.py -q
```

Benchmark, current tree:

```powershell
conda run --no-capture-output -n fyp-ai python -m integration.pipeline_benchmark --label current --trials 5 --large-trials 3 --features-up-to 1000 --ablate 200 1000 --budget 900 --out docs/evidence/graph-pipeline-enhancements/benchmark-current-rerun.json
```

Benchmark, baseline tree. The baseline must sit at a short path, because Windows MAX_PATH hides the shopping
run's artifacts under a deep folder:

```powershell
git archive 6b217af -o $env:TEMP\sgb.tar; mkdir $env:TEMP\sgb; tar -xf $env:TEMP\sgb.tar -C $env:TEMP\sgb
```

```powershell
cd $env:TEMP\sgb; conda run --no-capture-output -n fyp-ai python <repo>\integration\pipeline_benchmark.py --label baseline-6b217af --trials 5 --large-trials 3 --features-up-to 1000 --budget 900 --out <repo>\docs\evidence\graph-pipeline-enhancements\benchmark-baseline-rerun.json
```
