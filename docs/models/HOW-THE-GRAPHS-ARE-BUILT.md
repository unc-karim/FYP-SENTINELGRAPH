# How the graphs are built, and how verification uses them

Written for Hafez after the meeting of 22 November 2026. It explains, in one place, how a run becomes the graphs the
models see, what the difference between the static and the dynamic input is, which guarantees hold, and how the
verifier's labels are checked against the same execution graph. Each point names the code that implements it.

## 1. From a run to a graph, step by step

```
runtime run ──► events.jsonl + artifacts ──► canonical events ──► producer graph ──► audit graph ──► per-step model view
 (agent_runtime)   (untrusted event log)      (event_normalization)  (sg-tpg/0.4)      (sg-provenance   (sg-graph/0.2, one
                                                                                          .audit/0.3)      graph per decision step)
                                                                                                │
                      ┌────────────────────────────────┬──────────────────────────┬────────────┴───────────────┐
                      ▼                                ▼                          ▼                            ▼
          activity-level snapshots + stream   agent-level view          policy context              Karim's static
          (sg-graph-model-input/0.2,           (sg-agent-graph/0.1,      (sg-policy-context/0.1,     features (117 per
           RGCN / TGN input)                    this week)               this week)                  row, his exporter)

 trusted outcome ledger ──► verifier (Hassan) ──► verdicts ──► cross-check against the audit graph ──► labels
 (written at the execution boundary)                              (graph_check, this week)            (outcome_alignment)
```

1. **Event log.** The runtime writes every model call, tool call, authorization check, read, write, message and
   handoff to `events.jsonl`, with tool results in `artifacts/`. This log is what a monitor would see.
2. **Canonical events** (`event_normalization`). One schema for every source; audit-only fields (`extensions`, scenario
   IDs, quarantined delivery fields) are kept for audit and never become model inputs.
3. **Graphs** (`provenance/`, `integration/graph_representation.py`). Typed nodes (Agent, Activity, Information,
   Resource) and typed relations (`ACTED_BY`, `USED`, `GENERATED`, `READ_FROM`, `WROTE_TO`, `TARGETED`, `HAS_VERSION`,
   `SENT_TO`). A message counts as delivered only when the receiver accepted it (`SENT_TO`, delivery confirmed).
4. **Decision clock** (`integration/CLOCK.md`). Decision step *k* is the *k*-th completed action. The graph at step
   *k* contains exactly the records available at that action's position (`available_seq` cutoff).
5. **Model view** (`sg-graph/0.2`). The audit graph at each step with identifiers, names, raw content and payloads
   removed. Agent nodes carry no attributes at all.

## 2. Static input and dynamic input

| | Static input (Karim's features) | Dynamic input (graphs) |
|---|---|---|
| What one row is | (run, decision step, protected resource) | the same row |
| What the model receives | 117 numbers summarising the prefix up to step *k* | the whole prefix graph at step *k* (RGCN), or every timestamped edge up to *k* in order (TGN) |
| Size | fixed | grows with the run; no padding, no truncation |
| How size is handled | — | message passing over relations, then the target node's embedding + the mean over the graph + a "target not yet seen" flag |
| Decided by | Karim's exporter | `DYNAMIC-GRAPH-INPUT.md`: 4 relational layers with residuals, plus the static features alongside (`E6-L4-static`) |

The dynamic input is rebuilt at every decision step from what is visible at that step. Nothing from later steps
enters, and a snapshot never changes once its step has passed.

## 3. Two graph granularities

**Activity level** (`integration/graph_model_export.py`, `sg-graph-model-input/0.2`): every canonical event is an
Activity node. This is what the RGCN uses; it keeps request/completion, information items and versions apart.

**Agent level** (`integration/agent_graph.py`, `sg-agent-graph/0.1`, new): Hafez's view. It collapses each Activity
onto the agent that performed it.

| Element | Meaning |
|---|---|
| Nodes | agents; resources; shared-memory entries (resources in the `memory` namespace); a placeholder for a protected resource not yet seen |
| `MESSAGE_EMITTED` agent → agent | a message addressed to the recipient (not a delivery) |
| `MESSAGE_ACCEPTED` agent → agent | the recipient accepted it |
| `REQUESTED` / `DENIED` agent → resource | a tool call named the resource / the access was refused |
| `READ`, `MEMORY_READ` agent → resource | a completed read |
| `WROTE`, `MEMORY_WROTE` agent → resource | a committed write, with its version number (1st, 2nd, … write to that resource) |
| Every edge | `seq` (position in the log) and `step` (first decision step at which it is visible) |
| Node state at each step | agent: activities, tool calls, failures, denials, reads, writes, messages emitted / accepted / received, resources touched; resource: requests, denials, reads, writes, distinct readers / writers, steps since the last write, protected / placeholder |

It is written as snapshots (one per step) and as a stream (each edge at its own step, with that step's node states),
so it serves both an RGCN and a TGN. Rows join to the 0.2 export by (run, step, resource).

## 4. Guarantees, and the tests that hold them

| Guarantee | Test |
|---|---|
| A snapshot at step *k* equals the one built from only the events visible at *k* | `test_snapshots_are_prefix_invariant` (both views), `test_context_is_prefix_invariant_and_never_reads_the_ledger` |
| No node, edge or feature after its cutoff; the stream only looks back | `test_no_node_edge_or_feature_after_its_cutoff`, `test_no_edge_after_its_cutoff_and_the_stream_sees_only_the_past` |
| One fixed vocabulary for every run and deployment | committed `*.vocabulary.json`, `test_vocabulary_is_fixed_*` |
| Identifiers, names, extensions and raw content never reach features | renaming tests (`test_identifiers_names_extensions_and_raw_content_never_reach_features`) |
| Labels, verdicts and the ledger never reach features | `test_labels_never_reach_features`, `test_verdicts_and_ledgers_never_reach_the_view` |
| Every agent-level edge comes from exactly one graph element | `test_edges_are_conserved_against_the_model_view` |
| Exports are deterministic, checksummed and never overwritten | `test_export_is_deterministic_*` |

## 5. How verification uses the execution graph

The labels come from Hassan's verifier, which reads the **trusted outcome ledger** written at the execution boundary,
not the event log. Three checks were added this week (`outcome_verification/README.md`):

1. **The policy is pinned.** The runtime records the policy digest at the start and at the close of every run. A
   verdict computed with any other policy, or for a run whose policy changed, is `unknown`.
2. **Writes are checked.** A policy can list `allowed_writers`; a write by anyone else to that resource (a file or a
   shared-memory entry) is an integrity compromise at the write's step; a denied write is `blocked`.
3. **Verdicts are cross-checked against the graph** (`outcome_verification/graph_check.py`). The graph is built
   separately from the event log. Every compromised or blocked finding must be supported by it: the cited event is in
   the graph, the first compromise completes at the stated step, the named party read (or used, or accepted, or
   wrote) something the graph shows can carry the protected content, or was denied. Otherwise the verdict is `unknown`.

Result on the existing data: 930 runtime runs (Karim's 660 scripted-client runs, Hassan's 270 native runs), 2,610 verdicts, 366 checked findings — all supported, and every verdict
identical to the verifier before the check. 120 of the 192 compromised reads were *derived*: the content reached the
reader through a shared-memory or file copy, and the graph shows the write that made the copy.

## 6. Policy context as model input

`integration/policy_context.py` (`sg-policy-context/0.1`) gives each row the policy of its resource as context: whether
read, disclosure and write rules exist and how many parties they allow, and at step *k*: active agents, active
agents outside each allowed set, tool calls naming the resource by outsiders, reads by allowed readers, and accepted
messages from an agent that read the resource to an outsider. Inputs are the policy file and the event log only; the
ledger, verdicts and labels are never read.

Tested next to the winning R-GCN and next to XGBoost on both cohorts (`DYNAMIC-GRAPH-INPUT.md`, section 9): it does not
win on validation on either cohort and makes the R-GCN worse on native's unseen attack family, so it is **not
adopted**. It stays available for a cohort whose policies vary within the training families.

## 7. What is not done, and why

| Item | Status |
|---|---|
| Detecting **contradictory or poisoned content** in messages and memory | Blocked on a team decision: it needs message and memory content as input (NLP / embeddings). The graph and the verifier deliberately carry no content today. The write check above says *who* wrote, not *what*. |
| Trust classes (untrusted input, external sink) | The runtime does not record them (0 of all events in both cohorts). |
| `WROTE_TO` for runtime file writes | The graph builder draws `WROTE_TO` only for memory writes; a committed file write is a committed Activity plus a recorded gap. The cross-check and the agent view read the committed Activity. Changing the builder would change every model input and all earlier results, so it is left for a decision. |
| Legacy synthetic handoffs | The receiver's `accept_handoff` record is not linked to the send in the graph; the cross-check reports these as `unlinked_acceptance`. |
| Transformed or partial disclosures | Need lineage evidence beyond exact content matching. |
