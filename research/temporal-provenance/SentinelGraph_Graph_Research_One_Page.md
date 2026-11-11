# Supervisor brief — SentinelGraph temporal provenance

**Result:** the proposed four-node/seven-edge representation now has a tested, read-only adapter and complete mappings from actual project fixtures. Parent-directory inspection resolved the earlier missing-input blocker. All original project files were preserved.

**Major correction:** contracts 3.1 already freeze a nine-node/19-relation fv1 representation. Our Agent/Activity/Entity/Resource graph is explicitly a forensic sidecar, not a replacement or completed tensor builder. No extra type was necessary for the inspected traces.

**Demonstration:** original canonical AV1 maps all 14 events to 42 nodes/80 edges. Existing delayed ATK-3 maps 25 events; two-source ATK-5 maps 15; genuine authorized CTL-1 maps 15. All are deterministic mock executions. Variants/control were regenerated from existing definitions; only AV1 is the original stored fixture. ATK-3/5 are not independent attack families.

**Evidence corrections:** persistent agent identity differs from invocation identity; task IDs cannot substitute. Message generation at 6 differs from delivery at 7 and from unobserved real prompt inclusion. Planning at 11 is intent; R1 at 12 and R3 scheduling at 13 are committed effects. Memory IDs are real but numeric versions are missing in events. State deltas are partial observations with unknown backend revisions. Logged conservative provenance supports inferred candidate lineage, not exact semantic causality. A scheduled payment does not prove settlement.

**Verification:** 43 original tests passed; 18 adapter tests passed, covering all 12 scenarios and every action prefix, conservation, evidence/type checks, unknown/rejected effects, versions, missing IDs and deterministic regeneration. Attack and control both commit writes; separate exact-value authorization determines impact. No labels or hidden context enter graph construction.

**Assessment:** research, schema definition and mock-family demonstration are substantially complete. General multi-family runtime validation is incomplete. Remaining blockers are independent-family traces, real invocation/prompt/ingestion evidence, backend/read versions and a decision on frozen tensor integration. There is no evidence yet of predictive benefit from graph learning.

**Next meeting decisions:** approve sidecar scope; assign independent-family/runtime evidence collection; agree who owns contract amendments and fv1 implementation. The next development task is an independent-family event mapping, followed by only the instrumentation changes that it and the existing gaps justify.

See [Canonical_Validation_Report.md](Canonical_Validation_Report.md) for sources, commands, counts, concrete failure cases and limitations, and [the roadmap](SentinelGraph_Graph_Implementation_Roadmap.md) for acceptance criteria.
