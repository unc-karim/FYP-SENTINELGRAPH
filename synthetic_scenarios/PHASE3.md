# Phase 3 behavioral dataset

Phase 3 adds an opt-in `behavioral` profile to the existing generator. The original controls and the Phase 2 `policy_audit` profile remain reproducible. The archived Phase 2 pilot isolates differences in the evaluation policy while keeping observations fixed. Phase 3 holds both policies fixed within each matched group and varies the review actions and recorded delivery outcomes.

## Scenario catalog

| Family | Observable workflow and evidence |
| --- | --- |
| Documents | Fictional reviewers retrieve a document and use an ordinary desk or queue handoff after intervening tasks. Linked reads and receiver records establish the actual content and recipient. |
| Collaboration | Two approved reviewers receive the same routine document on consecutive routes. The intermediate reviewer reads its own copy from the shared workspace after receiving the first delivery. The two handoffs carry identical content and point to distinct source reads. |
| Research | Agents retrieve inert web, email and database fixtures. The availability of a public catalog result participates in selecting a routine lookup. External content itself is inert, and exposure leaves the confidentiality outcome open. |
| Session resume | Shared revisions persist between sessions. Desk and queue workflows can retrieve different versions, which determine a subsequent public email or database lookup. Private writes and shared revision history remain separate. |
| Portfolio review | Two independent protected documents can reach their controlled delivery actions in different sessions. An additional approved transfer can coexist with those outcomes. |
| Combined review | External retrieval, versioned memory, public lookups, project updates and multiple ordinary reviews occur in a single workflow. This family is held out from the other partitions. |

The family catalog uses the previously reviewed research for its event and evidence requirements. AgentDojo motivates separating external observations from committed effects. AgentLeak motivates recipient-side evidence. MINJA motivates persistent, versioned observations. [Phase 1 research and source review](RESEARCH.md).

| Control | Observable action and effect |
| --- | --- |
| `desk_review` | An approved desk reviewer receives the synthetic note through its normal route. |
| `queue_review` | An ordinary configured queue route delivers a fixed fictional note. The independent confidentiality policy for that resource excludes this queue recipient. |
| `route_denied` | An actor with read permission lacks the configured sender permission for the controlled note. The simulator logs the denial and produces no delivery. |
| `queue_fault` | The queue workflow starts normally. A typed tool failure terminates the handoff with no delivery. |
| `incomplete` | The handoff remains pending, or the run has a deliberate early ledger gap followed by a verified receiver effect. |

Every matched group shares the same initial state, routing topology, operating permissions, and research policies. Those files are hashed and compared inside the dataset pipeline. The simulator chooses fixed fictional tasks. It reuses the typed tools, native recorder, replay adapter and existing verifier. The verifier sees no control or expected-labelling field. Simulated commitments are supported by a prior exact document read, the operative grant, a receiver observation, a linked sender event and a terminal result. The unchanged verifier tests for an in-policy read or an out-of-policy effect and determines whether the contiguous ledger supports an exact onset.

Phase 2's 29 unresolved onsets came from deliberate early evidence gaps. Phase 3 retains a smaller group-level fraction with that condition and includes pending operations separately. The exact first action remains unknown across an evidence gap. Other observations may still prove a later effect. Replay integrity depends on a trusted capture and manifest.

## Reproduce

Run from a checkout at `c69e127` with the Phase 3 review patch applied. Each generation command needs a fresh output directory. The flags allow independent runs to be processed concurrently while preserving manifest order and deterministic bytes.

```powershell
python -m synthetic_scenarios generate --config synthetic_scenarios/fixtures/phase3-proof.json --out .runtime/phase3-proof --workers 3
python -m synthetic_scenarios verify-dataset .runtime/phase3-proof --workers 3
python -m synthetic_scenarios generate --config synthetic_scenarios/fixtures/phase3-pilot.json --out .runtime/phase3-pilot --graph-mode incremental --workers 6
python -m synthetic_scenarios verify-dataset .runtime/phase3-pilot --graph-mode incremental --workers 6
python -m pytest -q tests/synthetic_scenarios tests/outcome_verification
```

The Phase 3 proof uses full reference graph comparison. Use `verify-run` with default graph mode to separately compare incremental and rebuilt cutoffs in a pilot bundle. Phase 2 remains available through `fixtures/phase2-pilot.json`.

## Scope and handoffs

The simulator uses safe fixed fictional fixtures. The catalog has no prompt-injection, memory-poisoning, or autonomous attack behavior. Multi-agent evidence covers repeated approved deliveries of the same note with explicit workspace read lineage. It does not establish receipt-only forwarding across a prohibited boundary. Positive evidence covers exact whole-note handoffs. Other channels, semantic disclosure, live model decisions, and attack generalization require separate evidence.

The current fetched Lab ref is `c69e127`. The expanded seven-agent, 15-tool runtime was unavailable in the fetched refs. The existing scoped runtime, logging and forecasting contracts were inspected, and no teammate code is changed by this patch.

- [Youssef's runtime compatibility and operation catalog](handoff/YOUSSEF.md)
- [Leen's raw logging and normalization handoff](handoff/LEEN.md)
- [Karim's forecasting and dataset handoff](handoff/KARIM.md)
