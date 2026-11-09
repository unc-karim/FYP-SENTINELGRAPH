# Event normalization and logical action order

**Workspace for Leen's component.** Place the normalizer, format adapters,
component-specific examples and documentation here as they are implemented.
Do not overwrite the existing runtime logger or its historical evidence.

## Input

- The runtime's raw `events.jsonl`, run metadata and referenced artifacts;
  see the [existing schema](../docs/logging-schema.md).
- Authoritative operation correlation, completion order and monitor-visibility
  evidence, including unknown or missing fields.

## Output for graph and forecasting

Normalized records with stable run/event/action identities, completed logical
action order, each record's first visible cutoff, actors, operation/status,
resource and content-version references, and provenance to source evidence.
Multiple records for one operation share its action ID. Pending requests must
not expose a future completion index. Failed/denied completed operations still
advance the logical clock. If an input cannot establish a required ordering or
availability claim, make that limitation explicit; do not guess.

Coordinate actual serialization with [Youssef's graph workspace](../provenance/README.md),
[Hassan's checker](../outcome_verification/README.md) and
[Karim's notebook contract](../notebooks/forecasting/IMPLEMENTATION.md#5-canonical-verified-data-contract).
The [shared contract](../integration/contracts/HANDOFF.md) remains a proposal until
the team agrees on an adapter and format.

## Acceptance work to implement

Check request/result correlation, unique completed-action ordering, cutoff
visibility, missing evidence and source traceability using the shared
[G1 fixtures](../integration/fixtures/README.md). No such checks have been run here.
