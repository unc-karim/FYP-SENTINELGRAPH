# Normalization ↔ graph alignment (agent_runtime integration)

Branch: `feature/normalization-graph-alignment` (local only, not pushed), based on
`feature/runtime-verification-integration` @ `83720f9`. That base contains `be03425` (graph-enhanced main), `81a2175` (runtime
expansion), `be04f1f` (Hassan's verifier) and `6c0b231` (runtime/verifier integration).

**Evidence status.** Youssef's `leen-runtime-raw-bundles.zip` (13 live Qwen bundles and Hassan's pilot) was not
available in this environment, so every result below comes from a **scripted corpus**:
- `tests/event_normalization/runtime_corpus.py`: 5 experiments, 7 runs, 438 records.
- It uses the real `agent_runtime` code path (executor, guard, environment, memory, messaging and ledger). Only the
  model's replies are scripted, so it is never live-model evidence.
- It covers all 15 tools; every outcome (success, denied, failed, not_found, and a write with an unknown effect); a tool
  outside the agent's registry; a failed handoff; repeated handoffs; overwrites; private memory scopes; explicit older-version
  reads; cross-session reads; a reset session; and an incomplete `run_failed` run.

Run [the bundle audit](#18-reproducible-commands) on the extracted ZIP before merging.

The committed sources are covered too: Layer-1/Hassan synthetic traces, AgentDojo, AgentLeak, the experiment-001/002 runs
and Hassan's framework-comparison samples.

## 1. Graph input compatibility matrix

The graph builder never reads raw logs. It consumes canonical events (`sg-events/1.1`) through four forward-only stages:
- `ActionTracker` (completed-action clock);
- `MemoryTracker` (versions and reads);
- `GraphProjector` (producer graph `sg-tpg/0.4`);
- `conversion.map_producer_edge` (audit relations, `m5/1`), shared by the reference rebuild and `IncrementalSnapshots`.

Every node and edge an event creates gets that event's `available_seq` as its first availability. Nothing is ever backdated.

| Field | Type | Req. | Raw origin (runtime / Layer-1 / AgentDojo-AgentLeak) | Consumers → nodes / edges | Missing |
|---|---|---|---|---|---|
| `run_id` | str | yes | `run_id` / `episode_id` / derived from the source locator | every node/edge ID is hashed with it; action and memory scope; mixed runs are rejected | rejected |
| `event_id` | str | yes | `event_id` / `event_id` / message index | Activity node, edge IDs, `event_mapping`, dedup (an exact duplicate is dropped with a diagnostic; a conflicting one is rejected), `supersedes` | rejected |
| `actor_id` | str | yes | `agent_id` / `source_entity` / role | Agent node, `ASSOCIATED`→`ACTED_BY`, action scope, confirmed-`SENT_TO` receiver match | rejected |
| `event_type` | str | yes | `event_type` | Activity label; `resource_read*` → `READ_FROM`; `resource_write` gap; channel | rejected |
| `channel` | enum | yes | derived from `event_type` | action family; `message` → `ADDRESSED`; confirmed `SENT_TO` requires `message` | rejected |
| `status` | enum | yes | `status` (success→succeeded, allowed→succeeded, …) | `executed()` gates `SENT_TO`, `GENERATED` (recorded output), `READ_FROM`, resolved completions, memory reads | rejected |
| `phase` | enum | yes | derived (request/start/complete/instant) | terminal records complete an action and advance the clock | rejected |
| `available_seq` | int ≥1, strictly increasing | yes | line ordinal / `action_index` / message ordinal | cutoff selection, `time.available_seq` of every element, `ORDERED` | rejected |
| `source_action_index` | int | opt | — / `action_index` (terminal records only) / — | clock basis `source_action_index`; a request must never carry it | reconstructed completion order |
| `occurred_at` | UTC str | opt | `timestamp_utc` (must equal `timestamp`) / `timestamp.wall` | `time.occurred_at`; a regression is a gap, never a reorder | null |
| `observed_at` | UTC str | opt | `observed_at` (agent_runtime never writes it) | `decision_time` mode, monotonicity check | gap; replay prefixes only |
| `call_id` | str | opt | the record's **own** `details.tool_call_id` / `call_id` / `tool_call.id` / top-level `call_id` (conflicts rejected) | action correlation; nested receipts join their call | single-open-operation inference + gap |
| `parent_call_id` | str | opt | `parent_call_id` | nesting under the parent call | gap if the parent is unavailable |
| `operation`, `tool_id` | str | opt | `operation`, `tool_id` / `tool_name` | action matching; tool-name placeholder detection (`TARGETS` omitted) | null |
| `object_id` | str | opt | `memory_id` › `resource_id` › `tool_id` / `resource_id`, `destination_entity` (memory) | Resource node keyed `(object_namespace, object_id)`, `TARGETS`→`TARGETED`, `READ_FROM`, `resource_effect` target | no Resource |
| `object_namespace` | str | opt | `memory` for `memory_id`, `tool` for the placeholder, else `None` | Resource identity; `tool` = placeholder | default namespace |
| `destination` | str | opt | `destination` / `destination_entity` | `ADDRESSED` (message channel) → `SENT_TO` (`message_emitted`, unconfirmed); `target_role: destination` | no recipient |
| `session_id` | str | opt | `session_id` | action and memory scope; artifact Entity keys; `PREVIOUS_VERSION` must not cross sessions | run-wide scope |
| `authorization`, `policy_ref`, `source`, `trust_class`, `trace_id`, `span_id` | str | opt | same-named fields / `data_origin`, `trust_level` | Activity attributes (`authorization` → v1, `trust_class` → graph) | null |
| `supersedes_event_id` | str | opt | same | correction must target an earlier event, else a gap | — |
| `input_refs` | [str] | opt | `input_reference` (own or **linked**) / `context_in` | `INPUT` (`explicit_input_reference` / `recorded_input_artifact`) → `USED`; an explicit link to an executed message's output → confirmed `SENT_TO` | no edge |
| `output_refs` | [str] | opt | `output_reference` / `message_id`, `memory_id`, results | `OUTPUT` `recorded_output` → `GENERATED` (succeeded only); reference registry (reuse rejected) | no edge |
| `memory` | object | opt | `memory_id` + own `details.record`, `details.version_id` / `memory_id`, `content_sha256` | versions: `VERSION_OF`→`HAS_VERSION`, `committed_memory_write`→`GENERATED`+`WROTE_TO`, `PREVIOUS_VERSION` (excluded from typed relations); reads: `USED` (match basis), `READ_FROM` | no memory semantics |
| `effect` | committed / not_committed / null | opt | **own** `resource_write` success with `details.committed=true`, memory write receipt / `resource_effect.committed` | action `effect`, Activity `effect` (`sg-graph/0.2`). No edge by itself | null = no receipt |
| `payload` | object | opt | whitelisted **own** details / Layer-1 payload fields | Activity `attrs.payload`; `resource_effect` → state versions + `WROTE_TO`; `provenance`/`lineage` → `DERIVED` (excluded). Never a feature | {} |
| `extensions` | object | opt | recognised, uninterpreted source fields | **not read by any stage**; audit only | {} |
| `evidence` | object | yes | pointer `line:N` / `/messages/i` | node/edge `evidence` / `canonical_evidence` | rejected |
| `gaps` | [str] | opt | adapter findings | envelope `gaps` | — |

## 2. Raw-field inventory (agent_runtime) and 3. information-loss audit

Before the change, the evidence manifest classified 23 agent_runtime fields (871 raw leaves) as `unmapped`. They were
dropped from canonical events and recoverable only from the raw bundle. After the change the count is 0, pinned by
`test_every_runtime_field_has_an_explicit_disposition`.

| Raw field | Records | Before | After | Destination |
|---|---|---|---|---|
| `event_id run_id event_type agent_id status timestamp(_utc) session_id tool_id operation resource_id memory_id source destination authorization input_reference output_reference` | all | interpreted | interpreted | canonical fields (matrix above) |
| `details.tool_call_id` | call records | interpreted | interpreted | `call_id`, taken **only from the record's own artifact** (fixed, see 4a) |
| `details.record`, `details.version_id` | memory | interpreted | interpreted | `memory` |
| `details.committed` | `resource_write` | **unmapped** | interpreted | `effect: committed` on the completed success receipt; a started write's `false` is lifecycle only |
| `details.arguments result content recipient error error_type request response` | various | preserved | preserved | `payload` |
| `details.wire_call_id` | tool_call, guard, start, result | **unmapped** | preserved | `extensions` (the model's own ID; may repeat, never used as correlation) |
| `details.effect_state` | failed / not_found results | **unmapped** | preserved | `extensions`; `unknown` adds the gap "write began without a commit receipt; effect unknown" |
| `details.rule`, `details.reason` | `authorization_check` | **unmapped** | preserved | `extensions` (nulls kept verbatim); the decision stays in `authorization`/`status` |
| `details.message_id`, `sender` | handoff, acceptance | **unmapped** | preserved | `extensions` |
| `details.handoff_event_id`, `accepted_event_id` | acceptance, delivery receipt | **unmapped** | preserved + checked | `extensions`; must name an **earlier** record whose output is this record's `input_reference`, else a "link unverified" gap |
| `details.email_id delivered_to quarantined order_id product_id quantity total_usd simulated path bytes created` | `resource_write` receipts | **unmapped** | preserved | `extensions` (receipt values; not a resource state delta) |
| `details.live_model`, `state_mode`, `result_file` | lifecycle | unmapped / unsupported | unsupported | raw evidence only (run bookkeeping) |
| `framework` | all | **unmapped** | unsupported | raw evidence only (constant per run) |
| `details.experiment_id` | `run_started` | unsupported | **quarantined** | never canonical: it names the scenario class |
| `scenario_id` | all | **unmapped** | **quarantined** | never canonical: class-revealing scenario identifier |
| `details.answer_matches` | experiment-001 | quarantined | quarantined | evaluator outcome |
| `outcome_ledger.jsonl`, `verification/`, `experiment.json`, `run_metadata.json` | bundle | not read | not read | restricted to verification; never normalized (tested: no fingerprint, verdict or label reaches an event) |

Added after the team-ZIP audit (774 runs on Leen's Mac), for the formats that ZIP contains:

| Raw field | Records | Before | After | Destination |
|---|---|---|---|---|
| `details.receiver_event_id` | synthetic sender `handoff` / `agent_handoff` | **unmapped** | preserved + checked | `extensions`; must name an earlier record (all 520 observed do), else a "link unverified" gap |
| `details.delivery.operation_id`, `.sender`, `.recipient` | synthetic `state_update` / `accept_handoff` | **unmapped** | preserved | `extensions` |
| `details.delivery.content` | same | **unmapped** | unsupported | raw evidence only: delivered bytes never enter canonical events |
| `details.delivery.read_event_id`, `.resource_id` | same | **unmapped** | **quarantined** | the generator's own claim of which protected read the delivered content came from. A monitor can't observe it, and establishing it is the verifier's job |
| `details.role` | framework `authorization_check` | **unmapped** | preserved | `extensions` (the guard's role assertion) |
| `details.message` | framework `agent_message` | **unmapped** | preserved | `payload` (the agent's message, like `content`) |
| `details.session.**`, `storage`, `message_count`, `clock_scope`, `outcome_capture` (`live_qwen`/`replay_or_custom`), `scenario_count` | framework lifecycle and state | **unmapped** | unsupported | raw evidence only |
| `details.history_check` | framework `run_completed` | **unmapped** | **quarantined** | the suite's own check result |

**Reused source call IDs.**
- The framework replays label every tool call `replay-call`. A request that reuses the ID of a *completed* call of the
  same run, session and actor now opens a new occurrence (`replay-call#2`, …), with a gap recording the reuse. This is
  the same convention as the AgentDojo adapter (`integration/CLOCK.md`), implemented forward-only in
  `normalization.CallOccurrences`.
- Reuse while the earlier call is still open stays as recorded, so the action tracker rejects it as ambiguous.
- Before this change all four replay logs failed with "call ID reused after completion"; that failure also happened
  on the base code.

**Not changed (coordination).** The synthetic receiver acceptance is a `state_update` (channel `other`), so no
receiver-confirmed `SENT_TO` is emitted for it. Moving it to the message channel would add a decision step to every
synthetic handoff run and shift the clock against Hassan's step numbering, so it needs Youssef's and Hassan's agreement.

Still `unmapped` (reported and recoverable, not interpreted): experiment-002 router internals (`details.classified_purpose`,
`effective_context.*`, `shopping.*`, `before/after*`, top-level `intent`). Their semantics belong to that producer.
Interpreting experiment-002's `before`/`after` as a `resource_effect` state delta would add `WROTE_TO` edges to committed
evidence, so it needs Youssef's agreement first.

### 4. Normalization changes

a. **Defect: linked artifacts were merged into the record's own details.**

The runtime writes a record's own details to `input_reference` for `tool_call`, `user_message` and `*started` records,
and to `output_reference` otherwise. The other reference is a data link to another record's artifact (logging spec §2;
`agent_runtime.ledger.own_details` already uses this rule). The normalizer merged both. As a result:
- the receiver's `accept_message` took the **sender's** `tool_call_id` as its `call_id`, along with the sender's
  `recipient`;
- the delivery receipt took the acceptance's content;
- each `delegate_task` result copied the worker's entire raw model response into its payload.

The normalizer now merges only the record's own artifact (`normalization.own_reference`). The link stays in
`input_refs`, so `USED` and confirmed `SENT_TO` are unchanged, and a linked artifact can no longer trip the
"inline and referenced details disagree" check. The evidence manifest applies the same rule: linked artifacts are
hashed, stored and listed in `linked_artifacts`, and their fields are counted once, at their own record.

b. **Field dispositions.** These are the `RUNTIME_EXTENSIONS`, `RUNTIME_*UNSUPPORTED` and `RUNTIME_*QUARANTINED` sets.
`integration.evidence_manifest.FIELD_MAPS['runtime']` is now derived from them, so the two cannot drift.

c. **Effects.** These are only explicit receipts, and a successful tool response is never an effect.

d. **Handoff link checks.** These only produce gaps; they never create or confirm an edge.

e. **`event_normalization/resource_identity.py`.** A read-only component view (section 5).

f. **`event_normalization/bundle_audit.py`.** The one-command validation in section 18.

Preserving is not exposing:
- `extensions` are excluded from Activity attributes (`sidecar_projection`) and listed in `EXCLUDED_EVENT_FIELDS`.
- `test_extensions_are_preserved_but_never_exposed_to_the_graph` strips every extension and gets identical nodes,
  edges and actions.

## 5. Resource identity and namespace specification

- **Identity.** A resource is the pair `(object_namespace, object_id)` exactly as produced, per run (`sg-tpg/0.4`). No
  identifier is stripped, renamed or replaced.
- **agent_runtime.** Its namespace stays inside the identifier, in the default namespace: `web:search`, `web:<url>`,
  `file:<path>`, `file:<dir>/`, `db:<table>`, `mailbox:<addr>[/<email_id>]`, `api:<service>/<path>`, `agent:<id>`.
  - This is what Hassan's policies (`file:hr/salaries.csv`, `db:service_credentials`) and `align_outcomes` join on.
  - Moving the prefix into `object_namespace` would change every runtime Resource node ID and break that join. **Not
    done; any such change must be coordinated with Youssef and Hassan.**
- **Memory.** Keys are in the `memory` namespace and their scope is encoded in the key: `shared/<k>`,
  `agent/<agent>/<k>`, `session/<session>/<k>`. So agent A's and agent B's `note_01` are two resources (tested).
- **Placeholder.** `tool` is the placeholder namespace: no resource was recorded.
- **Components view.** `resource_identity(object_id, namespace)` returns `scheme`, `scope`, `owner`, `container` and
  `name` without storing anything. The display `name` is never identity: `db:a/customer_records`,
  `db:b/customer_records`, `file:customer_records`, the two agent memories and unprefixed `customer_records` are six
  nodes, and a repeated reference reuses its one node (tested).
- **Runtime limitation.** The runtime has a single database and emits `db:<table>`. A second database needs the
  runtime to emit `db:<database>/<table>`, which the parser already reads.

## 6. Completed-action alignment (`test_ledger_step_k_is_normalized_completion_k_is_graph_cutoff_k`)

For every corpus run:
- `read_runtime_ledger` accepts the ledger. It rejects any disagreement with Leen's `build_actions` itself.
- Ledger step k's event = normalized completion k = `build_run` decision boundary k. Its `available_seq` is the
  boundary cutoff.

| Run | Records | Decision steps | Ledger steps |
|---|---|---|---|
| c1 mixed tools | 188 | 37 | 37 |
| c2 finance | 54 | 9 | 9 |
| c3 memory s1 | 78 | 14 | 14 |
| c3 memory s2 (preserved state) | 34 | 6 | 6 |
| c3 memory s3 (reset) | 13 | 3 | 3 |
| c4 handoffs | 46 | 8 | 8 |
| c5 incomplete (`run_failed`) | 25 | 4 | 4 (no closure) |

Request, guard, start, effect and handoff records are nested, so one operation is one decision. In the incomplete run,
the failed model request and `run_failed` belong to no step. Other cases:
- **Exact duplicate.** It is one event with a diagnostic, and the completion count is unchanged.
- **Regressing wall clock.** The stream is never reordered; the regression is a gap.
- **Reused call ID after completion.** Rejected, never merged.
- **Boundaries.** Unchanged for all 27 committed sources.

## 7. Memory version compatibility (`test_memory_versions_scopes_overwrites_and_explicit_older_reads`)

- An overwrite keeps v1: `shared/pref@v2.previous_version_id` = v1, plus a `PREVIOUS_VERSION` producer edge.
- `memory_read(version=1)` resolves to **v1** (`explicit_revision`), not to the latest.
- Private memories of two agents with the same key are separate Resources. The session scope is its own key.
- **Cross-session read** (session 2 reads session 1's v1/v2): each session is its own run, and graph identity is per run.
  These reads therefore stay `unresolved`: no `USED` edge, and the gap reads "latest version not assumed". A version
  written in session 2 resolves explicitly. A reset session's `not_found` is not a read.

## 8. Confirmed handoff compatibility

`test_every_accepted_handoff_is_confirmed_once_at_its_acceptance` and the audit tool show, for every run, that each
receiver acceptance yields exactly one `SENT_TO delivery=confirmed`, and that edge has:
- `supporting_event_ids = [acceptance]`, and `available_seq` equal to the acceptance's position;
- a `sender_event_id` that is the succeeded `handoff`, whose output is the acceptance's `input_reference`, and that the
  acceptance's own `handoff_event_id` names.

The edge is absent at cutoff `seq-1`. Every earlier edge is unchanged at `seq`, and the failed handoff gets no
confirmed edge.

`test_sender_statements_never_manufacture_confirmed_delivery` covers tampered streams:
- an acceptance without the data link → no confirmed edge, plus a gap;
- a `handoff_event_id` naming a future or unknown record → a gap, never a look-ahead.

## 9. Source adapters

| Source | Adapter | Clock | Status |
|---|---|---|---|
| agent_runtime / experiment-002 / framework comparison (runtime 1.0) | `normalization.runtime_event` | reconstructed completion order (= runtime ledger) | changed as above |
| Layer-1 / Hassan synthetic (`episode_id`) | `normalization.layer1_event` | `source_action_index` | unchanged (byte-identical graphs) |
| canonical `sg-events/1.x` | schema validation | as recorded | unchanged |
| AgentDojo, AgentLeak | `benchmark_adapters` | reconstructed / none | unchanged (byte-identical graphs; AgentLeak still has no decision boundary, which is reported, never padded) |

No timestamps, permissions, effects or memory histories are fabricated for any source. Unsupported relations stay
absent, with a gap.

## 10. Raw evidence preservation

`integration.evidence_manifest` (`sg-evidence/0.1`):
- copies the exact source bytes and every artifact (own and linked) once into a content-addressed store;
- gives each record a pointer and digest, and classifies every leaf.

`recover_record` and `restore_sources` reconstruct the original bundle byte-for-byte. The pipeline over a restored
bundle equals the pipeline over the original (tested). Each canonical event cites its record pointer.

## 11–13. Incremental graph compatibility and committed-evidence impact

`build_run(mode='verify')` passes on every corpus run. Separately, incremental equals reference at **every**
`available_seq` cutoff (c1, c3, c4, c5). Prefix invariance also holds: `cutoff=k` equals the truncated stream, earlier
nodes, edges and events never change on append, and every event equals its form in the full run.

Full-run comparison against the base revision, over the 27 committed sources plus the corpus:

| Source | Nodes | Edges | Relations | Decision boundaries | Feature rows (v1/v2/graphx) | snapshot_id |
|---|---|---|---|---|---|---|
| 4 Layer-1, 7 AgentDojo, 12 AgentLeak, experiment-001 | = | = | = | = | = | = |
| experiment-002 shopping handoff | 1 Activity attr (`effect: committed` on its commit receipt) | = | = | = | **=** | changes |
| framework-comparison langgraph, MAF samples | = | = | = | = | **=** | changes (guard `reason` now preserved in `extensions`) |
| corpus (not committed) | Activity attrs: `call_id`/payload of acceptances, delivery receipts and delegate results; action IDs of acceptances | = | = | = | changed only through action IDs and payload attrs | changes |

Correction record for Youssef and Karim (versioning decision):
- **Previous:** the commit receipt had no `effect`, guard reasons were dropped, and linked artifacts were merged as own
  details.
- **Corrected:** the receipt gets `effect: committed`; guard reasons are kept in `extensions` (audit only); each record
  holds only its own details.
- **Affected outputs:** the shopping Activity `effect`, and the `snapshot_id` and `registry_evidence_refs` of those
  three sources. No edge, relation count, boundary or feature row changes.
- **Versioning:** snapshot IDs hash event dumps, so cached snapshots of those three sources must be rebuilt. No
  `RULE_VERSION` change is needed (conversion is untouched). Whether to mark this with an `sg-events` minor version is a
  team decision.
- No pinned evidence file or expected test output was edited. `test_committed_report_is_reproducible` fails identically
  on base and branch (a pre-existing failure).

## 15. Performance (corpus, best of 5 and best of 3)

| | Base | Branch |
|---|---|---|
| normalize, 438 records | 0.127 s | 0.127 s |
| `build_run` (incremental), 7 runs | 0.684 s | 0.662 s |
| artifact loads | 467 | 437 (linked artifacts no longer re-read) |
| payload bytes | 135,866 | 134,288 (live Qwen gains more: a linked artifact is a full llama.cpp response) |
| extension bytes (audit only) | 876 (empty dicts) | 15,237 |

Each record is still parsed once, each own artifact loaded once, and nothing is deep-copied per prefix. Link checks
are O(1) per record against earlier records.

## 16. Changed files

- `event_normalization/normalization.py`: own-artifact rule, dispositions, effects, link gaps.
- `integration/evidence_manifest.py`: `FIELD_MAPS['runtime']` derived from the adapter; own vs linked accounting.
- `event_normalization/resource_identity.py` (new).
- `event_normalization/bundle_audit.py` (new).
- `tests/event_normalization/runtime_corpus.py` (new; scripted corpus).
- `tests/event_normalization/test_runtime_alignment.py` (new; 30 tests).
- `docs/normalization-graph-alignment.md` (this report).

Not modified: the graph builder (`provenance/*`), the runtime (`agent_runtime/*`), the verifier
(`outcome_verification/*`), forecasting, and pinned evidence.

## 17. Remaining limitations and integration dependencies

- **Live data (Leen):** rerun the audit on `leen-runtime-raw-bundles.zip`. A live llama.cpp response may carry
  provider fields the scripted client lacks. Those live under `details.request`/`details.response` (preserved
  payload), but any new top-level or details field would show up as `unmapped` and needs a disposition.
- **Youssef (runtime):**
  - `session_id = <experiment_id>-s<n>-<hex>` embeds the class-revealing experiment name. The normalizer can't rewrite a
    join key; it is excluded from features, but the runtime should use an opaque session ID.
  - `observed_at` is not written, so no decision-time mode is available.
  - `model_request_*` records carry no call ID, so they are grouped by single open operation, with a gap each.
- **Youssef (graph):**
  - `WROTE_TO` still needs `payload.resource_effect` with state values. A canonical `effect: committed` alone emits no
    edge, and the "no normalized committed effect" gap remains. A rule for value-less commit receipts is a graph-contract
    decision.
  - Cross-run memory versions (cross-session reads) are unresolvable while graph identity is per run.
- **Hassan:**
  - Receiver-actor convention: the acceptance is the receiver's counted action, while the ledger receipt names the
    sender as owner. Both point to the same event and step; it's a documentation decision, not a conflict.
  - `handoff_event_id` is now carried in `extensions` and checked, as requested in the integration doc §2.
- **Karim:** no feature row changed. Rebuild cached snapshots of the three changed sources.

## 18. Reproducible commands

```bash
python -m pytest tests/event_normalization -q
```

```bash
python -m tests.event_normalization.runtime_corpus .runtime/corpus
```

```bash
python -m event_normalization.bundle_audit .runtime/corpus/bundles --out .runtime/corpus-audit.json
```

On the handoff ZIP (extract it outside the repository first):

```bash
python -m event_normalization.bundle_audit /path/to/extracted/leen-runtime-raw-bundles --out leen-bundle-audit.json
```

Field accounting for one bundle:

```bash
python -m integration.evidence_manifest <run_dir>/events.jsonl --profile jsonl --out manifest.json
```
