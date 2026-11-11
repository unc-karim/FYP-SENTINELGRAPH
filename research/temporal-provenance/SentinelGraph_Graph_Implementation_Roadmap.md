# Implementation roadmap — evidence-based continuation

## Completed

- Located and audited contracts 3.1, current/earlier design docs, extractor, validator, runner, original AV1 and all 12 scenario definitions.
- Preserved four/seven vocabulary as a sidecar alongside the existing nine/19 fv1 contract.
- Implemented read-only Layer-1 adapter with exact event mapping and action-prefix construction.
- Exported original AV1, delayed AV4, two-source ATK-5 and genuine CTL-1 with JSON, complete tables and diagrams.
- Passed 43 existing tests and 18 adapter tests; documented actual field presence, observed/inferred semantics and limits.

## Next steps in dependency order

| Order | Work / owner interface | Acceptance criterion |
|---|---|---|
| 1 | Student + supervisor: decide sidecar scope versus frozen GraphBuilder integration | Written scope decision; no silent replacement of graph_types.py |
| 2 | Scenario/runtime collaborator: provide one independent documented-family run and genuine failed/blocked run | Original trace, context/approval evidence, provenance of collection, schema version and declared capture limits |
| 3 | Student: map independent trace using existing vocabulary | Every original event accounted for; additions justified by actual unmappable evidence |
| 4 | Runtime owner + student: amend missing capture fields | Invocation/prompt manifest, versioned memory reads, resource read/write receipts and live observation timestamps; schema/changelog updated with regression tests |
| 5 | Student: live incremental adapter and independent annotation | Every prefix invariant checked against arrival logs; selective lineage never inferred as observed; annotator disagreement recorded |
| 6 | Student, only if requested: implement frozen GraphBuilder | Exact nine/19 tensor shapes, fv1 feature whitelist, Gate-1/Gate-2 visibility and provisional feature rules pass contract tests |
| 7 | Model owner + student: evaluate structural value | Blinded split, independent authorization oracle, equally informed sequence/tabular baselines, family-level generalization and leakage audit |

The current sidecar is a working implementation of the proposed representation, not a completed graph-learning pipeline. No database deployment, token-level graph, new attack generator or neural architecture is justified by current evidence. Keep the original fixtures pinned. Use `adapter/validate_canonical.py` to regenerate package outputs only. A successful graph export does not close the independent-family or real-runtime evidence gaps.

Supervisor decisions: Is a forensic sidecar sufficient for the individual assignment? Must the demonstration include executed TOMA/CASPIAN or is a clearly bounded documentary mapping acceptable? Who supplies real-runtime capture and approves frozen contract amendments? Is fv1 tensor integration assigned here or to the modeling teammate?
