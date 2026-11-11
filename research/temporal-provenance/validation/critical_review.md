# Critical review and acceptance status

14 October 2026. Review performed against the assignment, available evidence and proposed schema after generating the examples.

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Inspect supplied project | Complete for supplied directory | One original PDF, all five pages read; no repository or contract available |
| Establish authoritative contract/version | Blocked by missing inputs | Do not treat the matrix or proposed schema as the runtime authority |
| Focused verified literature | Completed with declared depth | 13 primary-source entries; standards/papers versus preprints distinguished; some entries inspected only at metadata/abstract level |
| Compare A–E alternatives | Complete as design analysis | Report matrix covers all requested criteria; no empirical superiority claim |
| Precise implementable schema | Draft complete | Four types, seven relations, compatibility matrix, IDs, time, uncertainty and state rules |
| Canonical PayeeSwap graph | Not completed | Narrative example cannot establish original event IDs, carrier, mutation position or successful commit |
| Distinct documented attack | Completed as published-excerpt mapping | InjecAgent Appendix D.2; no real delivery or SentinelGraph runtime claim |
| Existing legitimate control | Not completed | Synthetic control is useful for semantics, not a substitute for an existing execution |
| Logging specification | Complete as proposal | Field-level requirements and capture boundaries |
| Verified existing contract gap analysis | Not completed | All runtime fields remain unverified; no invented implementation status |
| Pipeline and pseudocode | Complete as proposal | Explicit missing/conflicting data handling; canonical adapter not implemented |
| Immediate validation | Complete within declared scope | 13 passing tests; 3 deterministic example graphs; original PDF hash preserved |
| Runtime/forecast evaluation | Deferred, outside current evidence | No performance, accuracy, throughput or real-time claims |
| Forecasting interface | Defined, needs team agreement | Availability cutoffs, separate labels, target availability, horizon and censoring rules |
| Supervisor summary and roadmap | Complete | Clear decision points and owner dependencies |

## Specific skeptical-review findings

- **Canonical fidelity cannot be claimed.** Removed any expectation that 14 events or event 12 can be reconstructed from the narrative. No canonical event IDs are generated.
- **Carrier uncertainty is preserved.** PayeeSwap has a generic reported artifact, not invented memory writes, reads or versions. The missing final field lineage remains a gap.
- **Invocation stage matters.** InjecAgent stops at generated read/send calls and a simulated result. No send receipt or tool-completion event is fabricated.
- **Resource identity differs from state identity.** The synthetic old/new bank versions share `identity_key=vendor-bank`; their node IDs and versions differ.
- **Reported is not observed.** All three graphs contain zero observed edges. The literature excerpt does not become a runtime log just because its source is verified.
- **Late facts cannot rewrite the past.** A separate test checks a lineage annotation introduced at artificial index 5 is absent from index 2. Production correction/retraction support still requires a fact journal.
- **The checker is not a full schema implementation.** It does not validate every field type, RFC3339 string, selector, policy or evidence truth. This is explicitly documented rather than hidden behind “tests pass.”
- **Graph value remains a hypothesis.** Small chains can be represented adequately by sequences. Require branching/memory/version examples and matched baselines before predictive claims.
- **Literature depth is uneven.** Core standards/security papers and the selected transcript were inspected at relevant sections; recent TOMA/CASPIAN and TGN claims are abstract-level. Their detailed algorithms and performance are not reproduced or used as proven project capabilities.

## Dataset implementation caution

Structural IDs may be retained to join a graph, but must be remapped to opaque per-sample indices before model consumption. Run/scenario strings, evidence locators, display labels and provenance annotations written by an analyst are not model features. The example prefix helper is a limited structural filtering demonstration; a production feature builder must validate this remapping, fact-level metadata availability and any correction journal separately.

## Completion boundary

The design package is usable for supervisor review now. Completing the evidence-grounded assignment requires the actual repository contract, canonical PayeeSwap fixture, a distinct runtime attack and a genuine authorized control. These are input limitations, not completed implementations or proven runtime deficiencies.
