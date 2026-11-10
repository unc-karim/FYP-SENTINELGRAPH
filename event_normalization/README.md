# Event normalization and logical action order

**Entry point for Leen's component.** The canonical schema, normalizer, action
history and benchmark adapters live here: [event_schema.py](event_schema.py),
[normalization.py](normalization.py), [action_history.py](action_history.py) and
[benchmark_adapters.py](benchmark_adapters.py), moved unchanged from `Leen/adapter/`.
The pipeline orchestration and CLI are in
[integration/normalization_pipeline.py](../integration/normalization_pipeline.py) and the
sidecar graph projection in [provenance/sidecar_projection.py](../provenance/sidecar_projection.py).
The old `Leen/adapter/*.py` modules remain as compatibility wrappers, so
`from Leen.adapter.pipeline import run_pipeline`, flat imports and
`python Leen/adapter/pipeline.py ...` keep working. Read the
[implementation guide](../Leen/Pipeline_Implementation.md),
[team handoff](../Leen/TEAM_HANDOFF.md), and
[producer contract](../Leen/Graph_Integration_Contract.md).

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

## Component checks and remaining team acceptance

Component tests cover request/result correlation, reconstructed completion order,
cutoff visibility, missing evidence and source traceability on saved runtime logs
and a published benchmark pilot. Run `python3 -m unittest discover -s
Leen/adapter/tests -v` from the repository root. Sources lacking authoritative
clocks remain explicitly ineligible for primary forecasting evaluation.
The cross-component [G1 acceptance](../integration/fixtures/README.md) still needs
the graph consumer, independent checker and forecasting adapters; component tests
do not establish that end-to-end acceptance.
