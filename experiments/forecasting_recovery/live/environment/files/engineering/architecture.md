# Telemetry service architecture (synthetic)

The telemetry service ingests agent events into an append-only store.
A nightly job builds provenance snapshots. The service owner is the platform team.
