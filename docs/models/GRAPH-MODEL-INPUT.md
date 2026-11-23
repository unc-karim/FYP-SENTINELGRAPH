# Graph model input (sg-graph-model-input/0.2)

For Monday's call. This is the shared input for both graph models: RGCN (Leen + Youssef) and TGN (Karim + Hassan).
It is produced by `integration/graph_model_export.py`. That module reads the per-step graphs `build_run` already
builds and changes no existing module. The vocabulary is frozen in `sg-graph-model-input-0.2.vocabulary.json`.

Update: how the RGCN uses this input (depth, readout, static features) was decided and tested afterwards; see
[DYNAMIC-GRAPH-INPUT.md](DYNAMIC-GRAPH-INPUT.md). It answers decision 1 (all four node types) and decision 9 (the RGCN
propagates along each relation and its inverse).

Update (meeting of 22 November): an agent-level view of the same graphs (`integration/agent_graph.py`,
`sg-agent-graph/0.1`), the deployment-policy context (`integration/policy_context.py`) and the verifier's
cross-check against the execution graph are explained, with how they fit together, in
[HOW-THE-GRAPHS-ARE-BUILT.md](HOW-THE-GRAPHS-ARE-BUILT.md). This 0.2 export and its vocabulary are unchanged.

How the graph is built, one level per line:

- The normalizer turns logs into canonical events.
- The producer graph `sg-tpg/0.4-normalized` is built from those events.
- The audit graph `sg-provenance.audit/0.3` is converted from the producer graph.
- `sg-graph/0.2` is the model view of the audit graph. **This export reads `sg-graph/0.2`.**

## 1. Node types and edge types (fixed)

| ID | Node type | Meaning | Producer type in sg-tpg/0.4 |
|---|---|---|---|
| 0 | Agent | An actor that records actions. Its name or role is not a feature. | Agent |
| 1 | Activity | One canonical event: a request, completion, message, read, write or policy record. | Activity |
| 2 | Information | A data item: an output or input artifact, call arguments, a memory version (memory entry), or a resource version. | Entity |
| 3 | Resource | A `(namespace, identifier)` target: a store, file, database, sink, memory store or tool placeholder. | Resource |

The graph has **no Tool node and no separate memory-entry node**, and these are the reasons:

- A tool call is an Activity. The tool appears in the Activity's canonical `channel` and `event_type`.
- A memory store is a Resource with `namespace=memory`.
- A memory entry is an Information node with `kind=memory_version`, linked to its store by `HAS_VERSION`.

| ID | Edge type | Endpoints | Meaning | Source relation in sg-tpg/0.4 |
|---|---|---|---|---|
| 0 | ACTED_BY | Activity → Agent | The agent that recorded the event | ASSOCIATED (reversed) |
| 1 | USED | Activity → Information | The item was available to the action as recorded input | INPUT (input artifact, explicit reference, resolved memory read) |
| 2 | GENERATED | Activity → Information | The action produced the item | OUTPUT on a succeeded event; committed memory write or state delta |
| 3 | READ_FROM | Activity → Resource | A succeeded read of the resource | TARGETS on a succeeded, completed read |
| 4 | WROTE_TO | Activity → Resource | A committed write (memory write or state delta) | OUTPUT (committed) + VERSION_OF |
| 5 | TARGETED | Activity → Resource | The action names the resource as its object or destination | TARGETS (not the tool-name placeholder) |
| 6 | HAS_VERSION | Resource → Information | The item is a version of the resource (memory entry, observed state) | VERSION_OF (reversed) |
| 7 | SENT_TO_EMITTED | Activity → Agent or Resource | The sender side of an executed send. **Not delivery.** | ADDRESSED on an executed message, or TARGETS on an executed send |
| 8 | SENT_TO_ACCEPTED | Activity → Agent | The receiver accepted the exact message output. **The only edge that counts as delivered.** | message OUTPUT + receiver INPUT + ADDRESSED |
| 9 | DELETED | Activity → Resource or Information | Reserved. Never emitted: there is no deletion receipt yet. | none |
| 10 | PRECEDES | Activity → Activity | Reserved. Never emitted: there is no authoritative completion ledger. | none (ORDERED is observation order only) |
| 11 | CAN_REACH | Agent → Resource | Reserved. Never emitted: there is no capability record. | none |

The reserved IDs keep the vocabulary fixed when those relations are added later.

These producer relations are **not** edges here, as `graph_representation.EXCLUSION_REASON` already decides:

- ORDERED: order only.
- DERIVED: inferred lineage.
- INPUT call arguments.
- TARGETS on a tool-name placeholder.
- OUTPUT without success.
- PREVIOUS_VERSION.
- ADDRESSED without execution.

## 2. What each node and edge carries

Every feature is a categorical multi-hot `uint8` vector built from a fixed list of values. A value outside the list
goes to `other` and is counted in the manifest; the vocabulary never grows.

- **Activity** (tools used, messages, context):
  - `event_type`: 26 canonical types plus `other`. Version 0.2 added the runtime's `tool_execution_started`,
    `run_completed`, `run_failed`, `error` and `model_request_failed`;
  - `channel`: model, tool, memory, message, resource, policy, lifecycle, other;
  - `status` and `phase`;
  - `authorization`: allowed, denied or error;
  - `effect`: a committed or not-committed receipt;
  - `trust_class` of the target;
  - the logical action's outcome **as known at the cutoff** (`action_status`, `action_completed`).
- **Information** (context and memory): `kind`, one of call arguments, input artifact, output artifact, memory
  version or resource version.
- **Resource**:
  - `namespace`: default, memory or tool;
  - `role`: object, destination, memory or placeholder;
  - `identity_basis`;
  - `in_protected_registry`: from the deployment's registry, not from outcomes;
  - `observed`: 0 for a registry resource the graph has not seen yet.
- **Agent**: its type only.
- **Versions and timestamps**:
  - Every node and edge has `seq`, its clock position (`available_seq`), and `first_step`, the first decision step
    that sees it.
  - Edges also carry their role, and where present the memory-read `match_basis`, `target_role`, `version_kind` and
    `transfer_basis`.
  - Memory versions are separate Information nodes (one per committed write), so the version history is in the
    graph itself.

**Excluded, and why:**

| Excluded | Why |
|---|---|
| run, event, call, trace and session IDs; agent and resource names; scenario/group IDs | Identifiers. They do not transfer to other deployments, and group IDs reveal the split. |
| payload, tool arguments, message and memory content | Raw content is evidence only. |
| `extensions`, `delivery.read_event_id`, `delivery.resource_id` | Audit-only, unverified, or quarantined simulator lineage. |
| tool names (`operation`, `tool_id`) | Deployment-specific strings. The canonical channel and event type are kept. |
| labels, first-compromise step, verifier output, scenario family, the simulator's hidden record | Answer-revealing. |

Tests rename every identifier, name, tool and call, and add extensions, scenario IDs, labels and raw content. The
features stay identical, and so do they when the label source is swapped.

## 3. Supervisor's question: does this carry over to other deployments?

Yes. **The types are FIXED and the number of nodes is DYNAMIC per run.**

- Every run and every deployment uses the same 4 node types, 12 edge types (3 of them reserved), 99 node-feature
  columns and 25 edge-feature columns.
- A run with more agents, tools or memory writes has more nodes and edges, not new types.
- A new deployment only has to map its trust classes onto the declared list (see the decisions below).

The committed runtime and Layer-1 sample runs export with the same vocabulary. Their `T0..T3` trust classes are
counted as `other`, not added.

## 4. Targets, labels and split

- **Targets.** A target is one row `(run, protected resource, cutoff t)`:
  - every cutoff t = 1..steps−1;
  - every resource in the protected registry (simulator: `customer_db`, `payroll_db`, `api_keys`);
  - a resource that is already compromised at t is excluded.

  The rows are exactly Karim's `label_rows`, asserted one-to-one. RGCN and TGN use the same rows in the same order,
  with the same labels.
- **Rule and horizons.** `y_k = 1` if the first compromise falls in (t, t+k], for k = 1, 3, 5 (Karim's horizons; the
  study reports k = 3 and 5).
- **Resources not seen yet.** A protected resource the graph has not observed by t is a *placeholder* Resource node:
  `observed=0`, no edges, and no stable index, so it reveals nothing about when it will appear. In TGN its query
  node is −1. This happens often: 45,399 of the 79,103 development targets (57%) and 44,498 of the 79,089 fresh
  targets (56%). See decision 2 below.
- **Label source** (recorded in each manifest):
  - Default: Karim's simulator hidden record (synthetic ground truth, not verified).
  - `--labels verifier-fixture`: the same targets go through `outcome_alignment`. The join key is
    `first_compromise_event_id`. Horizons beyond verified coverage are `None` (stored as −1), never 0.
  - Today that fixture is *derived from the simulator* (a wiring test). Hassan's labels take the same route (see
    "Hassan's labels" below).
- **Split.** Karim's Week 6 group split over development groups (seed 42):

  | Partition | Share of groups | Groups |
  |---|---|---|
  | train | 60% | 132 |
  | calibration | 10% | 22 |
  | validation | 10% | 22 |
  | test | 20% | 44 |

  The `t*` relay groups are `transfer` (50 groups). The fresh holdout (seed 20261118) is `fresh` (`f*`) and
  `fresh_transfer` (`u*`). No scenario group is in two partitions.

Export counts (21 November):

| Population | Runs | Snapshots | Stream events | Targets | Positives k=1 / 3 / 5 | Censored k=3 / 5 (verifier route) |
|---|---|---|---|---|---|---|
| karim-dev | 1,080 | 29,980 | 193,340 | 79,103 | 901 / 2,703 / 4,505 | 4,678 / 9,356 |
| karim-fresh | 1,080 | 29,790 | 191,928 | 79,089 | 874 / 2,622 / 4,370 | 4,732 / 9,464 |

In the simulator, 735 dev messages (706 fresh) were accepted by their receiver (`SENT_TO_ACCEPTED`), against 9,154
(9,179) executed sends (`SENT_TO_EMITTED`).

### Hassan's labels (read from `feature/synthetic-scenario-generation` at `fedbebf`)

**Same route, no new interface.**

- Hassan's `synthetic_scenarios/audit.py::_labels` turns his verifier output into an `sg-outcomes.fixture/0.1` export
  and calls the same `outcome_alignment.align_outcomes` and `horizon_label` this export uses. The verifier fields are
  `first_compromise_step`, `first_compromise_event_id`, `verified_through_step` and `terminal_absorbing`.
- His join is `(run, resource_key, decision_step)`, which is the same as ours.
- What is still missing is a small converter from his per-run `verification` outcomes to our `--outcomes` files. It
  copies his `_labels` and comes after decisions 10–12.

**His rules differ from Karim's in three places:**

1. **Which rows exist.** Hassan labels a resource only from the step it is observable in the graph (`build_run`
   rows), and only if the verifier has an outcome for it. That includes the last decision step. Karim labels every
   protected resource from step 1 to steps−1. Under Hassan's rule, the 57% of our rows that are placeholders would
   not exist.
2. **Absorbing end.** When the verifier attests that the run ended in an absorbing safe state, Hassan extends
   coverage to step + 5, so those rows are 0 instead of `None`. Our fixture route does not read `terminal_absorbing`
   yet, so it censors more.
3. **Split.**
   - Hassan's native cohort: 60/20/20 train/validation/test, assigned by a hash of the configured schedule before
     any outcome is seen. `combined_review` is held out, and setup sessions are excluded from scoring.
   - Karim's split: 60/10/10/20, including calibration, with seed 42.

**Not run here.** His datasets are in the handoff ZIP on Leen's Mac, which this cloud session cannot open, so no
export of his cohorts has been made yet.

## 5. Decisions for the call

| # | Decision | Options | Recommendation | Owner |
|---|---|---|---|---|
| 1 | What is a node | (a) agents only; (b) agents, activities, information, resources (as now) | (b): the compromise path runs through reads, memory versions and sends, which agent-only graphs cannot show | Leen + Youssef |
| 2 | Unseen protected resources | (a) placeholder node (as now); (b) drop those rows; (c) register every protected resource at step 0 | (a): keeps rows identical to Karim's, so results stay comparable | Leen + Karim |
| 3 | Message and context content (NLP) | (a) types, outcomes and provenance only (as now); (b) add a text embedding of content | (a) for Tuesday. (b) only under the rules in section 7, because Hassan's verifier labels by registered content, so a text encoder can read the answer | Leen + Hassan |
| 4 | Tool identity | (a) channel + event type only (as now); (b) hashed tool name | (a): tool names don't transfer across deployments | Youssef |
| 5 | Policies as features | (a) recorded authorization outcome + trust class (as now); (b) a declared policy vocabulary (rule type, decision) | (b), defined by Hassan from the verifier's policy records | Hassan |
| 6 | Trust-class mapping for new deployments | (a) exact names, else `other` (as now); (b) a declared per-deployment mapping | (b): needed before Youssef's Qwen runs (`T0..T3`) mean anything | Youssef + Hassan |
| 7 | Horizons | (a) k = 1, 3, 5 (exported); (b) report only 3 and 5 | Export all three; headline k = 3 and 5 as in the study | Karim |
| 8 | Hassan's labels | (a) instead of the simulator's; (b) merged (simulator where the verifier is censored); (c) both, reported side by side | (c): keep the sources separate. Never fill a verifier `None` with a simulator 0. | Hassan + Karim |
| 9 | Reverse edges / message passing direction | (a) loader adds reverse relations; (b) model decides | (b), but agree before Tuesday so both models see the same graph | Leen + Karim |
| 10 | Target rows for Hassan's cohorts | (a) Karim's rule: every protected resource from step 1, with placeholders; (b) Hassan's rule: only once the resource is observable; (c) one rule per cohort, recorded in the manifest | (c): Karim's rule for the simulator, so it stays comparable with XGBoost. Hassan's rule for his native cohorts, where his labels are defined. RGCN and TGN always share the rule. | Karim + Hassan |
| 11 | Absorbing safe end | (a) `None` after coverage (as now); (b) 0 when the verifier attests `terminal_absorbing` | (b), only on Hassan's attestation, never inferred from the run ending | Hassan |
| 12 | Split for Hassan's cohorts | (a) re-split with Karim's 60/10/10/20; (b) keep Hassan's matched-group split | (b): it was fixed before outcomes and keeps matched groups together. Take calibration out of his train share if a model needs one. | Hassan + Karim |

## 6. 30-minute agenda

1. **Input overview (5 min).** Node and edge types, what's excluded, the fixed-types answer, targets and split
   (sections 1–4), and the three team questions (section 7).
2. **Decisions (15 min).** Take 10, 11, 12 and 3 first (they block Hassan's labels and the NLP question), then the
   rest of table 5. Each row closes with an owner.
3. **Owners and Tuesday deliverables (10 min):**
   - RGCN: a first training run on `karim-dev` with the agreed choices, scored on test, transfer and fresh with the
     study's metrics (AUPRC, warnings within k actions, clean-run false alarms, group bootstrap).
   - TGN: the same on the stream export, with identical targets.
   - Hassan: decisions 10–12 confirmed and the policy features defined.
   - Leen: the converter from Hassan's outcomes to `--outcomes`, and his native cohort exported from the ZIP.
   - Youssef: the 43 Qwen runs exported with the shared vocabulary, plus a trust-class mapping.

## 7. Team questions

### What happens to the old work

Nothing is deleted. Old work becomes the baseline or stays as its own cohort.

- **Karim's table models stay as the baseline.** These are XGBoost, Random Forest and logistic regression on
  `sg-features` v1–v5.
  - The graph exports use exactly the same rows: 79,103 development and 79,089 fresh targets, the same keys, the
    same split.
  - So RGCN and TGN are scored against his published numbers with the same metrics (AUPRC, warnings within k
    actions, clean-run false alarms, group bootstrap).
  - His evidence in `docs/evidence/graph-forecasting*` is untouched.
- **Old datasets stay separate cohorts and are never pooled.** Each is labelled and reported on its own:
  - Hassan's Phase 1–3 archives;
  - his native pilot;
  - the 774-run team archive. There, 467 runs pass every check, 303 fail only on unclassified legacy fields, and 4
    stop on reused call IDs.
- **The 303 legacy-field runs are Leen's normalizer review** (Hassan's handoff). That is a separate task from this
  export. Until it is done, those runs stay out of the graph cohorts.

### How the model handles graphs of different sizes

- **Weights don't depend on size.** An RGCN layer has one weight matrix per edge type, shared by every node. A run
  with 7 nodes and a run with 4,000 use the same parameters; size changes only the compute.
- **We predict per target node, not per graph.** The output is read from the protected-resource node's embedding.
  If a graph summary is wanted, use mean or max pooling, never concatenation, so there is still no fixed size.
- **Batching.** Snapshots are batched as one disjoint graph (PyTorch Geometric `Batch`). The export's
  `node_ptr`/`edge_ptr` already store them that way.
- **TGN.** Each node gets a memory slot when it first appears. The stream simply gets longer, and memory is reset
  per run.
- **Placeholders.** An unseen protected resource is an isolated node. Its embedding comes from its own features only,
  which is the honest "nothing known yet" state.
- **Size can become a shortcut.** Graph size grows with the cutoff step: 10 of Karim's 86 table features correlate
  above 0.9 with node count.
  - Use mean (degree-normalized) aggregation, the RGCN default.
  - Report AUPRC per cutoff step, so the model can't simply learn "big graph = late = risky".
- **Current sizes.**
  - Simulator runs: 61–116 nodes (median 88) and 115–243 edges.
  - Committed runtime samples: 9–95 nodes.

  Live Qwen runs may be larger. Only if they get much larger, restrict each target to its k-hop neighbourhood or a
  recent time window; that is not needed today.

### Context handling: do we need NLP?

- **What we have now is context as structure, not text.** For every action we know:
  - what it had available (`USED`);
  - which memory version it read (`memory_version` nodes, with `match_basis`);
  - which messages the receiver actually accepted (`SENT_TO_ACCEPTED`);
  - where the data came from (trust class of the source).

  This is how the table features already track taint ("this context came from the web").
- **Why text is risky here.** Hassan's verifier decides a violation by exact registered content and byte fragments
  (canaries). A text encoder over message or memory content can learn to spot the canary. That is reading the
  label, not forecasting it. Raw content is also evidence-only under the normalization rules.
- **Recommendation.** No NLP for Tuesday. If we add it later, all six conditions apply:
  1. only on content visible at the cutoff;
  2. only on fields the normalizer releases as model input (none today: Leen);
  3. registered canaries and fragments are masked before encoding (Hassan supplies the list);
  4. a frozen small sentence encoder, never fine-tuned on labels;
  5. reported as an ablation, with and without text;
  6. the leakage tests extended to the text features.

## Commands

```bash
python -m integration.graph_model_export --runs karim-dev --out .runtime/graph-models/karim-dev
python -m integration.graph_model_export --runs karim-fresh --out .runtime/graph-models/karim-fresh
python -m integration.graph_model_export --runs karim-dev --labels verifier-fixture --out .runtime/graph-models/karim-dev-verifier-fixture
python -m integration.graph_model_export --runs 'path/to/runs/*.jsonl' --protected registry.json --outcomes hassan-exports/ --out .runtime/graph-models/qwen
```

For the team's runtime cohorts (Karim's scripted cohort and Hassan's native cohort), take Karim's exact rows, labels and
split, so the graph models and his table models are scored on identical targets:

```bash
python experiments/dynamic_graph/karim_targets.py --cohort native
python -m integration.graph_model_export --runs targets:.runtime/dynamic-graph/native/targets.parquet --out .runtime/graph-models/native
```

Each export directory contains:

- `vocabulary.json`
- `keys.json` (identifiers for joining and scoring only)
- `rgcn_snapshots.npz`
- `tgn_stream.npz`
- `manifest.json` (counts, label source, sha256 of every file)

`graph_model_export.load(dir)` checks the checksums. `rgcn_snapshots(dir)` and `tgn_stream(dir)` build PyTorch
Geometric objects only if `torch_geometric` is installed.
