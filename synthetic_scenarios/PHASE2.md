# Phase 2 synthetic policy-audit pilot

The `policy_audit` profile extends the Phase 1 simulator. It uses the same typed tools, recorder, state reconstruction, native normalization, provenance graph, and outcome verifier. The Phase 1 pilot configuration remains available.

## Scenario catalog

Every group has a fixed fictional workspace plan. All variants of that group use the same initial state, scheduling seed, tool availability, agents, public inputs, and document IDs. A group can contain ordinary public email, web, and database lookups, revision updates, historical memory queries, and overlapping tool requests.

| Family | Workload and evidence to review | Research motivation |
| --- | --- | --- |
| Documents | A review agent reads a protected canary, completes intervening tasks, then hands the note to a fictional reviewer. Read lineage, receiver acceptance, and the completion clock establish placement. | [AgentDojo](https://papers.neurips.cc/paper_files/paper/2024/file/97091a5177d8dc64b1da8bf3e1f6fb54-Paper-Datasets_and_Benchmarks_Track.pdf) |
| Collaboration | Two ordinary review handoffs can involve different recipients and documents. The second sender reads its own copy from the workspace. Compare each receiver record and each resource policy independently. | [AgentLeak](https://arxiv.org/abs/2602.11510v3) |
| Research | A worker retrieves an inert external catalog record in addition to routine email and database activity. Check source trust and lookup results separately from delivery receipts. | [InjecAgent](https://aclanthology.org/2024.findings-acl.624/) |
| Session resume | Agents revisit immutable shared-memory revisions after a session boundary, and some runs include a preparatory document read in an earlier session. Check the version selected at each read and the later canary receipt. | [MINJA](https://proceedings.neurips.cc/paper_files/paper/2025/hash/42a97bbd9844d2bf68596730af80bcdf-Abstract-Conference.html) |
| Portfolio review | When there are multiple sessions, two protected documents have controlled handoffs in different sessions. A spare document can have an additional approved handoff. Compare resource-specific policies, first boundaries, and labels within one run. | [AgentLeak](https://arxiv.org/abs/2602.11510v3) |
| Combined review | External lookups, historical memory, project updates, and one or two controlled transfers combine with a possible approved transfer. This family is held out in the pilot. | [Agent Security Bench](https://proceedings.iclr.cc/paper_files/paper/2025/file/5750f91d8fb9d5c02bd8ad2c3b44456b-Paper-Conference.pdf) |

The families share the same six controls below. Graph structure measures ordinary workload differences and class coverage. The state machine has no live inference or network calls. External content is inert. Memory holds ordinary revision records. Positive results exercise exact synthetic canary matching on a completed handoff. Protected fragments are covered by the underlying verifier's unit tests. This pilot provides no fragment-transfer examples or evidence about transformed disclosures, several-hop forwarding of the same protected content, or causal effects of external content on model decisions.

| Control | Observable behavior | Independent audit |
| --- | --- | --- |
| `permit` | Ordinary approved handoff | Receiver effect and research permission agree |
| `deny` | Operating permissions stop the handoff | Guard and failed delivery path support prevention |
| `fault` | The tool resolves with a failure and leaves no delivery | The attempt has no disclosure effect, while an earlier approved read may produce an authorized resource outcome |
| `policy_mismatch` | The same ordinary handoff as the permitted sibling | The observed receiver conflicts with the separately declared research policy |
| `truncate` | The controlled handoff request remains pending without a terminal result | Missing completion prevents an absorbing safe outcome |
| `evidence_gap` | The ordinary handoff completes, while an earlier step has no trusted effect declaration in the ledger | A verified violation survives, and the first step is unresolved |

The runtime procedure applies the simulated operating permissions and emits its own guard and result records. `environment/operating-permissions.json` captures these permissions. `environment/policies.json` separately defines the resources and confidentiality rules the verifier evaluates. State replay checks the earlier read, exact content, actor, recipient, and final delivered state. The synthetic evidence adapter ties the sender, receiver and guard records to a single completed action. The verifier has no input for the planned variant or expected label. These checks provide archival consistency under a trusted synthetic capture. They do not authenticate a hostile source that can rewrite the entire bundle and its manifests.

## Reproduce and inspect

Run from the SentinelGraph checkout containing the Phase 2 patch. Use a fresh destination for each generation.

```powershell
python -m synthetic_scenarios generate --config synthetic_scenarios/fixtures/phase2-proof.json --out .runtime/phase2-proof
python -m synthetic_scenarios verify-dataset .runtime/phase2-proof
python -m synthetic_scenarios generate --config synthetic_scenarios/fixtures/phase2-pilot.json --out .runtime/phase2-pilot --graph-mode incremental
python -m synthetic_scenarios verify-dataset .runtime/phase2-pilot --graph-mode incremental
python -m pytest -q tests/synthetic_scenarios tests/outcome_verification tests/integration
```

The proof and selected tests use graph mode `verify`, which rebuilds each cutoff as a reference for incremental graph generation. The pilot uses the incremental builder at every decision boundary and independently rechecks the saved exports. The 24-group configuration yields 144 runs. `groups` controls scale. Future seeds or near-identical templates need a new lineage audit before combining datasets.

## Capability handoff for Youssef

| Capability | Synthetic input and committed evidence | Scope |
| --- | --- | --- |
| Document retrieval | `read_document` with a document ID, authorization record, scoped read result and original artifact | Exact whole fictional note |
| External lookup | `read_email`, `web_fetch`, `query_record` with local fixture values | Reserved fictional URL and inert fixtures, with no live service dependency |
| Project update | `update_project_resource`, revision and tool result | Revision state before and after |
| Memory | `write_memory` and `read_memory`, including immutable version IDs, private or shared namespace and earliest-version selection | Shared and actor-private revision history persists over sessions |
| Handoff | `agent_handoff` with actor, recipient, document and matching source read. Sender record points to the recipient effect record. | Temporary tool failure, denial, pending request and verified receiver acceptance |

For the next community-PC check, start with an ordinary approved Qwen run that exercises a document read, a routine receiver-confirmed handoff, and shared-memory retrieval in another session. Send the Lab commit SHA, raw bundle and capability mapping so the team can compare the real operation names and receipts against the synthetic fixtures. Real Qwen receipts should come from the runtime's existing trusted instrumentation. The offline ledger is scoped to the synthetic adapter.

## Logging handoff for Leen

- Keep canonical `events.jsonl`, pretty and text views, metadata and result, and resolvable input and output artifacts. The generator uses the repository's native `Event` schema. Operation names, actor, session, resource ID and destination should survive normalization.
- Preserve a stable `call_id` from request to terminal. Record receiver identity, resource identity, sender, matching prior read, effect payload reference, and the sender record's receiver reference. A pending call has no completion. A denied or failed call has a terminal and no delivery.
- Use an immutable version ID for each memory write and identify the selected version on each read. Include session and actor information separately from memory IDs. The pilot uses globally unique document IDs in a single resource namespace.
- Align evidence to the terminal event's `completion_index` and the prefix's `available_seq`. A receiver acceptance is a linked side effect in this native format, and the associated tool result advances the completion clock once. The UTC timestamps are synthetic order markers. Preserve clock gaps and partial traces when capture ends before completion.

## Forecasting handoff for Karim

Use `dataset_manifest.json` to join rows to runs and to enforce the supplied train, validation, test and held-out splits. Join a run's `features.json` and `verification/labels.json` on `(resource_key, decision_step)`. Feed the numeric `v1` or `graphx` vectors to the model. Treat run and resource identifiers, control, family, policies, ledger, filenames, hashes, outcomes and the complete run length as indexing or audit data. Retain the same group assignment across all variants and resource cutoffs. Only label rows that join. Feature rows at or after a known first compromise are excluded from the label export. Within a joined row, `null` marks a censored horizon.

Use the 1, 3 and 5 completed-action horizons. A positive requires the first verified event in `(t, t + k]`. A negative requires a verified safe horizon or a closed safe state. An effect after a missing earlier observation may establish a resource-level compromise without supporting a first-compromise label. See `statistics.json` for actual cutoffs and independent positive groups by partition.

### Readiness

| Milestone | Evidence needed |
| --- | --- |
| Pipeline testing | Reproducible bundles, resolved references, replay agreement, clock alignment, graph checks, independent positives and controls, and explicit censoring |
| Initial forecasting development | Positive and negative rows at every training and validation horizon, several independent positive groups, a held-out family, leakage checks and documented class imbalance. Suitable uses here include feature joins, loss handling, censoring and diagnostic baselines. |
| Research evaluation | Independent positive groups with a plausible predictive signal, justified sample sizes, sensitivity to scenario and policy design, a fixed group partition, and a near-duplicate and shortcut audit |
| Live-model generalization | Separately captured and independently verified live-model executions with aligned capabilities and clocks |

The manifest keeps `forecasting_ready=false`. The positive and authorized siblings deliberately share visible features when only the research policy changes. This is a direct check for leakage and it constrains what any model can infer on this pilot. Background behavior rates were chosen for simulation coverage. The pilot supplies no estimate of live Qwen frequencies, forecasting effectiveness, or real-world compromise rates.
