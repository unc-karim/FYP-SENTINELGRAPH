# Memory-version tracking

**Entry point for Leen's component.** Version tracking is implemented in
[Leen/adapter/memory_versions.py](../../Leen/adapter/memory_versions.py), with
tests in [test_histories.py](../../Leen/adapter/tests/test_histories.py).
Read the [producer contract](../../Leen/Graph_Integration_Contract.md) and
[team handoff](../../Leen/TEAM_HANDOFF.md). This directory links to the existing
implementation rather than duplicating it during the repository reorganization.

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
