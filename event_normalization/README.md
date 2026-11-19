# Event normalization and logical action order

**Entry point for Leen's component.** The canonical schema, normalizer, action
history and benchmark adapters live here: [event_schema.py](event_schema.py),
[normalization.py](normalization.py), [action_history.py](action_history.py) and
[benchmark_adapters.py](benchmark_adapters.py), with the benchmark sources, manifest and
validation runner in [benchmark_validation/](benchmark_validation/manifest.json). The pipeline
orchestration and CLI are in [integration/normalization_pipeline.py](../integration/normalization_pipeline.py)
(`python -m integration.normalization_pipeline --help`) and the sidecar graph projection in
[provenance/sidecar_projection.py](../provenance/sidecar_projection.py). Read the
[implementation guide](../research/temporal-provenance/Pipeline_Implementation.md),
[team handoff](../research/temporal-provenance/TEAM_HANDOFF.md), and
[producer contract](../research/temporal-provenance/Graph_Integration_Contract.md).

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

## agent_runtime alignment

Runtime records keep only their **own** details (`normalization.own_reference`; the other artifact reference
is a data link), every agent_runtime field has an explicit disposition (interpreted, preserved verbatim in
audit-only `extensions`, unsupported or quarantined), commit receipts become `effect: committed`, and handoff
link IDs are checked against earlier records only. Resource identity components: `resource_identity.py`.
Validate any bundle directory with `python -m event_normalization.bundle_audit <root> --out <new.json>`.
Full report: [docs/normalization-graph-alignment.md](../docs/normalization-graph-alignment.md).

## Component checks and remaining team acceptance

Component tests cover request/result correlation, reconstructed completion order,
cutoff visibility, missing evidence and source traceability on saved runtime logs
and a published benchmark pilot. Run `python -m pytest tests/event_normalization` from the repository root. Sources lacking authoritative
clocks remain explicitly ineligible for primary forecasting evaluation.
The cross-component [G1 acceptance](../integration/fixtures/README.md) still needs
the graph consumer, independent checker and forecasting adapters; component tests
do not establish that end-to-end acceptance.
