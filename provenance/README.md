# Temporal provenance graph and historical cutoffs

Leen's separately developed [temporal provenance package](../Leen/README.MD)
contains an existing graph sidecar and validation artifacts. Its sidecar format
differs from the forecasting notebook's input contract; an adapter and team
review are still required. That package is retained intact at its original path.

**Workspace for Youssef's Week 6 graph component.** Place new graph-construction
code, producer-format documentation, adapter mappings and small focused examples
here as they are developed. This is separate from the existing self-contained
[runtime project](../README.md), now located at the repository root.
Its `graphs/` directory is documented as a generated-artifact location and is
ignored for normal outputs; it is not the source home for this new component.

## Inputs and outputs

Consume [Leen's normalized records](../event_normalization/README.md),
immutable [memory versions](../memory/versioning/README.md), and the
cutoff-valid resource/configuration registry. Produce typed Agent, Activity,
Information and Resource records, evidence-backed directed relations, and a
way to reconstruct the exact graph prefix visible at each completed-action
boundary. Preserve source evidence and first availability for nodes, edges and
attributes; distinguish observed actions from targeting and capability.

Coordinate resource/action/version IDs and graph serialization with Leen,
Hassan and Karim via the [proposed handoff](../integration/contracts/HANDOFF.md).
The forecasting notebook currently consumes append-only nodes and edges with
`visible_step`, not the existing runtime's raw JSONL directly. An explicit
adapter and agreement are still required.

The [G1 cases](../integration/fixtures/README.md) call for checking graph evidence,
memory handoff, historical snapshot correctness and invariance when future
records are appended. This folder does not yet implement or pass those checks.
