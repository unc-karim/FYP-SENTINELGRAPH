# SentinelGraph — supervisor meeting brief

**Assigned task:** Design a common temporal provenance graph for attack cascades and determine the logging needed to construct it. Forecasting models, protected-resource policy and runtime selection remain separate team tasks.

**Evidence reviewed:** The supplied five-page attack characterization matrix (nine populated attack patterns), the assignment, provenance/security literature and a published InjecAgent transcript. The workspace contains no canonical PayeeSwap trace, trace contract, code or legitimate-control fixture. Compatibility and canonical reconstruction therefore remain unverified.

**Recommendation:** A small hybrid graph with four node types—Agent, Activity, Entity and Resource—and seven relations: attribution, input, output, derivation, version membership, targeting and restricted ordering. Activities preserve individual occurrences; entities preserve message, memory and resource versions. JSON plus a lightweight Python adapter is enough initially.

**Alternatives considered:** Event-only graphs are simple but need extra artifact identity for reuse. Identity-only graphs risk joining unrelated invocations and overwritten memory. A general heterogeneous graph offers more flexibility than current evidence justifies. Provenance standards supply useful semantics but need application-specific execution and availability fields. The hybrid retains the required distinctions without a new database.

**Research basis:** PROV separates usage from derivation; CamFlow motivates version preservation; SLEUTH/HOLMES illustrate evidence-based investigation and over-connection risks; distributed ordering distinguishes happens-before from timestamps. Temporal event representations keep future modeling possible. Agent attack research motivates cross-agent, tool and memory capture without proving hidden semantic causality.

**Examples produced:** A partial PayeeSwap narrative graph; a documented InjecAgent private-read/send-proposal graph; and a clearly labeled synthetic authorized bank-update control. Each has JSON, a Mermaid diagram and node/edge evidence tables. These are not three verified SentinelGraph execution fixtures.

**Main limit:** An input delivered to an LLM establishes exposure, not actual influence. A generated write/send call does not establish execution, commitment or policy violation. Internal sender identity does not erase external origin. Legitimate writes may have the same graph shape as attacks.

**Logging priorities:** Obtain authoritative IDs and event phases/outcomes; capture exact context-input references, call/result/attempt correlation, memory versions, resource receipts and authentic authorization references. Record when facts become available to the monitor so future outcomes and retrospective lineage cannot leak into earlier prediction views.

**Next actions:** Inspect the actual contract and fixtures; map events without altering originals; validate one attack and one genuine control; then add missing capture at context, memory and resource boundaries. Compare graph features with equally informed sequence baselines before claiming graph superiority.

**Supervisor decisions:** Is exposure provenance an acceptable initial deliverable? Which contract and examples are authoritative? What counts as protected-resource impact and one forecasting action? Is invocation-level provenance sufficient initially, with field lineage restricted to sensitive arguments?
