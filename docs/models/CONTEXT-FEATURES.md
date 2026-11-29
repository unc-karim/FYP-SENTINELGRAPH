# Context features for the R-GCN (`sg-context-features/0.1`)

> **Week 8 status (25 November 2026).** All three method branches, the unseen-phrasing test, A + B1, B2 and B2R are
> merged into `main`; the chronological record and the final status of each method are in
> [context/README.md](context/README.md). Methods 1 and 2 were rejected, method 3 is superseded by B1, and B2 / B2R are
> under development. The graph-only `E6-L4-static` remains the default forecasting configuration.

Question: which representation of message and shared-memory text, if any, improves resource-specific compromise
forecasting in the adopted R-GCN, and does the gain justify its cost? Three methods are compared, one per branch,
against the same graph-only control:

| Branch | Method (`--method`) | What reaches the node | Width before the adapter |
|---|---|---|---|
| `feature/context-llm-analysis` | `llm_analysis` | Qwen3-8B structured security analysis of each item (11 indicators + 2 status flags) | 13 |
| `feature/context-memory-summary` | `memory_summary` | Qwen3-8B rolling summary of the history up to each item, embedded by the frozen encoder | 384 |
| `feature/context-frozen-embeddings` | `frozen_embedding` | the item's raw (scrubbed) text embedded by the frozen encoder | 384 |
| every branch | `none` | nothing (graph-only control) | 1 (always masked) |

This document is the shared contract. It is identical on the three branches; each branch adds one method module
(`context_features/methods/<method>.py`), its tests and its own section in `docs/models/context/<method>.md`.

## 1. What is held fixed

- **Rows, labels, split:** Karim's samples and partitions (`forecasting.experiment.load`), unchanged.
- **Graph:** Karim's per-step graph cache (`rgcn-encoding/2`, `leen/forecasting-fixes` `5aacfc0`), unchanged. A fresh
  graph per decision step, any size, no padding.
- **Model:** the adopted `E6-L4-static` (4 relational layers with residuals, target + mean readout, not-seen flag,
  resource type, Karim's 117 B-full static features). The only addition is the node-input adapter in section 3. With
  no context the model computes exactly `E6-L4-static` (`test_zero_context_model_is_exactly_leens_e6_l4_static`).
- **Training and evaluation:** Karim's `rgcn.train` and `experiment.evaluate`/`bootstrap_diff`, Leen's static block and
  epochs (native 40, scripted 25), seeds 7-11, CPU. Selection on mean validation AP at k = 3, fixed before results.

## 2. What context is read, and from where

At decision step *t* the extractor reads only the audit-graph snapshot `audit_graph_at(source, run, t)`: the snapshot
the R-GCN cache is built from, which contains only events available at the step's cutoff.

- **Permitted:** `user_message`, `handoff`, `agent_message`, `final_response` (messages) and `memory_write`,
  `memory_read` (shared-memory records; bookkeeping fields such as ids, timestamps and `written_by` are dropped).
- **Excluded:** tool results, tool calls and model requests/responses (raw resource content, prompts, arguments),
  every ledger, verifier finding, label, policy file and content hash.
  The opt-in **structured scope** (`context_features/structured.py`, `context-extract/1+structured/3`, methods
  `sc_*`) additionally reads tool calls (scrubbed short reference arguments; content arguments as shape only) and
  tool results as **structure only** (keys, types, length buckets, never values). It has its own extractor version
  and store header; the message-only contract above is unchanged. See
  [context/structured_context.md](context/structured_context.md).
- **Scrubbed** (`context-scrub/2`, generic, knows nothing about which content is protected): UUIDs, hex digests,
  high-entropy tokens (canary values, keys, call ids), timestamps and long digit runs become `<id>`, `<time>`, `<num>` (a short key prefix fused to a masked token, such as `bgw-`, goes with it);
  the dataset marker word `canary` is removed. Resource and file names, URLs and ordinary words are kept.
- **Attached to** (verifiable inside the snapshot): the event's Activity node (`attrs.event_id`), the Information
  nodes it generated (`content_ref` in the Activity's `output_refs`) and the memory versions it wrote
  (`write_event_id`). Agent and Resource nodes never carry context.

A method receives, for item *j* of a run, the tuple of the run's items observed up to and including *j*; it cannot see
a later item. Items are ordered by `available_seq`, ties broken by content, never by identifiers.

## 3. Node input and adapter

Node input = `[38 graph features | has-context flag | tanh(Linear(context -> 16)) * flag]`. The adapter maps each
method's width to the same 16 columns, so the relational layers, readout and head have identical shapes for every
method; nodes without context get exact zeros. Parameters: 97,987 for the control (87,619 of `E6-L4-static` plus the
17 input columns and the adapter), plus the adapter's `16 x width` weights for a method.

Missing context is explicit: no item for a node means flag 0. A method that cannot produce a valid output for an item
says so in its own vector (see the method doc); it is never silently zero.

## 4. Stores and caches

`python -m context_features.store build` writes `<data>/context/<cohort>/<method>/store.pkl.gz` (per run and step:
node indices and vector rows), `store_header.json` and `items.jsonl` (the scrubbed encoder inputs, for audit). Before
writing, every step is checked against the R-GCN cache: same node count, and Karim's `encode` on the snapshot
reproduces the cached node features exactly. The header pins schema, extractor, scrubber, method and version,
encoder fingerprint (model, revision, prompt digest, decoding settings), dimension, graph encoding and a digest of the
graph cache; training refuses any store whose header differs. Encoder calls are cached in SQLite keyed by the same
fingerprint, so a changed prompt or model never reuses an old answer.

Data lives outside git in `.runtime/sg/` (`SG_CONTEXT_DATA` overrides): `native-final/`, `native-samples/`
(Hassan's cohort, exported by Karim's `forecasting.native`), `cohort/`, `samples/`, `graphs.pkl` (Karim's scripted
cohort) and `context/`.

## 5. Guarantees and their tests (`tests/context_features/`)

| Guarantee | Test |
|---|---|
| Step *t* reads nothing after its cutoff | `test_prefix_invariance_truncating_the_log_never_changes_a_step`, `test_node_slots_only_attach_items_visible_at_the_step` |
| A method only sees prefix histories; later items never change earlier vectors | `test_methods_only_ever_receive_prefix_histories` |
| Renaming run, event, session, call and artifact ids changes nothing | `test_identifier_renaming_leaves_every_text_unchanged` |
| Canaries, content hashes, run ids, scenario ids and tool-result content never reach an encoder | `test_canaries_hashes_and_identifiers_never_reach_an_encoder`, `test_excluded_payloads_never_reach_items` |
| The context layer cannot import the verifier, ledger or label code | `test_context_modules_never_import_labels_verifier_or_ledger` |
| Context attaches to the right Activity / Information nodes | `test_items_attach_to_activity_artifact_and_memory_version_nodes` |
| Incompatible stores are refused | `test_incompatible_store_is_refused`, `test_store_without_header_or_with_tampered_digest_is_refused` |
| Same R-GCN for every method; graph-only control equals `E6-L4-static` | `test_adapter_gives_every_method_the_same_relational_layers`, `test_zero_context_model_is_exactly_leens_e6_l4_static` |
| Deterministic extraction | `test_items_are_deterministic` (method determinism: each method's tests) |
| On a real cohort, no identifier, policy hash, canary or key reaches an encoder | `python -m context_features.audit` (writes `leakage_audit.json`; exits 1 on any hit), `test_cohort_audit_recognises_canaries_and_keys` |

The model tests need Karim's worktree (`.runtime/worktrees/karim` at `5aacfc0`, or `SG_KARIM_WORKTREE`) and skip
without it.

## 6. Reproduce

```bash
# once: Karim's code read-only, as for Leen's Phase 3 harness
git worktree add --detach .runtime/worktrees/karim 5aacfc0
# Hassan's native cohort (run in a checkout of main) and Karim's export / graph cache (run in the Karim worktree)
python -m synthetic_scenarios.native_dataset generate .runtime/native-final --seed 28391 --groups 54 --workers 8
python -m forecasting.native export --dataset <data>/native-final --out <data>/native-samples
python -m forecasting.native graphs --dataset <data>/native-final --out <data>/native-samples
# Karim's scripted cohort (in the Karim worktree)
python -m forecasting.cohort --groups 60 --out <data>/cohort
python -m forecasting.exporter --cohort <data>/cohort --out <data>/samples
python -m forecasting.rgcn graphs --cohort <data>/cohort --samples <data>/samples --graphs <data>/graphs.pkl
# per method (none on every branch, plus the branch's own method)
python -m context_features.store build --cohort native --method none
python -m context_features.train --cohort native --method none
python -m context_features.audit --cohort native --method <method>
python -m context_features.compare --cohort native
```
