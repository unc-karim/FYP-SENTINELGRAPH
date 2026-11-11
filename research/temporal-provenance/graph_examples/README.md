# Historical v0.1 examples

These original narrative/documentary/synthetic examples are preserved for comparison and use the archived v0.1 schema. The historical unavailability statements below describe the original workspace-only inspection and are superseded by [canonical validation](../Canonical_Validation_Report.md) and [current examples](../canonical_validation/README.md). They are not the current canonical validation evidence.

# Graph examples and evidence status

These are proposed-schema examples, **not three canonical SentinelGraph execution graphs**. No canonical fixture was available. Full IDs, attributes, times and evidence appear in JSON; each Markdown companion provides node/edge tables and an embedded Mermaid diagram. `.mmd` files are standalone diagram sources.

| Case | Evidence | JSON | Tables and diagram | Standalone diagram |
|---|---|---|---|---|
| PayeeSwap | User's simplified narrative; partial mapping | [JSON](payeeswap.json) | [Read](payeeswap.md) | [Mermaid](payeeswap.mmd) |
| InjecAgent | Matrix row 7 and verified published excerpt | [JSON](injecagent.json) | [Read](injecagent.md) | [Mermaid](injecagent.mmd) |
| Legitimate bank update | Synthetic control, no observed run | [JSON](legitimate_control.json) | [Read](legitimate_control.md) | [Mermaid](legitimate_control.mmd) |

## Synthetic control assumptions

A genuine authenticated approval permits exactly the vendor bank-field update. The approval and old state are available before the proposal. The backend checks the old version and commits a new version, returning a trustworthy receipt. All of this is **stipulated**, not established by an existing fixture. Availability indices 0, 1 and 2 are artificial test indices. The resource-model owner must provide real policy and identity semantics before this can be an evaluation control.

## Reading the graphs

Solid arrows are relations reported by the document/narrative, not observed runtime facts. Dashed arrows are assumptions or inferences. Every arrow is labeled with its support category. ORDERED means order only. ASSOCIATED and VERSION_OF are structural. None can substitute for a missing information-flow dependency.

The PayeeSwap graph intentionally has no confirmed end-to-end provenance path: its transfer carrier, write arguments and commit evidence are unavailable. InjecAgent ends at a proposed send call, not delivery. The legitimate control is a schema test, not a false-positive measurement.

Regenerate with `python3 validation/build_examples.py` from the deliverable directory. This only writes these example artifacts. It does not modify the source PDF or parse an unknown canonical format. Validate with `python3 validation/check_examples.py`.
