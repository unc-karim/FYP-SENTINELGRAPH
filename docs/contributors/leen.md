# Leen: event normalization and memory versions

Your Week 6 work sits in two connected parts:

- [Event normalization](../../event_normalization/README.md): action grouping,
  completion order, observation cutoffs and normalized records.
- [Memory versioning](../../memory/versioning/README.md): immutable shared-memory
  versions and explicit read/write references.

Use the shared [architecture](../../integration/ARCHITECTURE.md) and proposed
[handoff contract](../../integration/contracts/HANDOFF.md) to coordinate identifiers and
availability semantics with the runtime, graph and forecasting components.
These component folders link to the implemented code under `Leen/adapter/`.
Start with [Leen's handoff](../../Leen/TEAM_HANDOFF.md). The supplied local graph
projection and component tests do not establish acceptance by the separate
graph, checker, or forecasting consumers.
