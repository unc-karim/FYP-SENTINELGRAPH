# Memory-version tracking

**Workspace for Leen's component.** Place version-tracking code, its source
format adapters and component-specific examples here as they are developed.
This directory currently contains documentation only.

Input is the normalized stream of memory operations, content references and
visibility evidence. Output should identify each immutable memory/content
version, the operation that created it, the exact version read by each consuming
operation, and the first cutoff when each fact was observable. Preserve old
versions rather than overwriting history; missing version lineage stays unknown.

Coordinate action IDs with [event normalization](../../event_normalization/README.md)
and node/edge references with [temporal provenance](../../provenance/README.md).
Use the [shared handoff](../../integration/contracts/HANDOFF.md) and the notebook's
[consumer fields](../../notebooks/forecasting/IMPLEMENTATION.md#5-canonical-verified-data-contract)
as a starting proposal, not a claim that either integration already exists.

The shared-memory G1 case should eventually demonstrate that a write creates a
version, a later read references that same version, and earlier snapshots do not
change when later versions arrive.
