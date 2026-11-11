# Architecture and responsibility map

## Pipeline

```mermaid
flowchart LR
  S[Hassan: scenario and policy] --> R[Youssef: runtime and raw events]
  R --> N[Leen: normalize events and action order]
  N --> M[Leen: immutable memory versions]
  M --> G[Youssef: provenance and cutoff prefixes]
  R --> O[Hassan: independent policy/effect checker]
  S --> O
  N --> I[Shared integration adapter]
  M --> I
  G --> I
  O --> I
  I --> F[Karim: forecasts and evaluation]
```

The arrows denote data dependencies, not current working integrations. Raw
events and evidence remain available to the independent checker; it must not
derive the truth of a compromise from the forecaster's score. Normalized event
history, registry information and graph evidence visible by a cutoff are model
inputs. First-impact outcomes and coverage attestations belong to the evaluation
path, not the feature path.

## Source of truth and location

| Component | Source home | Main input | Output / handoff |
|---|---|---|---|
| Runtime | `./` | Scenario, resources, policies, model/runtime configuration | Raw `events.jsonl`, referenced artifacts and run metadata |
| Normalization | `event_normalization/` | Raw events and trustworthy ordering evidence | Normalized action and availability records |
| Memory versions | `memory/versioning/` | Memory reads/writes and immutable content references | Version identities, write/read references, visibility |
| Graph | `provenance/` | Normalized events, version references and registry | Evidence-backed nodes/edges and cutoff-correct prefixes |
| Existing graph sidecar | `provenance/` (sidecar, legacy adapter, viewer), `research/temporal-provenance/` | Project-defined mock trace records | Provenance research, sidecar graph adapter and saved validation artifacts; forecasting format mapping pending |
| Scenarios | `scenarios/` | Runtime capabilities and project impact definition | Reproducible attack, authorized and blocked variants |
| Verification | `outcome_verification/` | Policy, actual effect receipts and lineage | Per-resource verified first compromise or unknown, plus coverage |
| Forecasting | `notebooks/forecasting/` | Cutoff-visible inputs and separately supplied outcomes | Resource-specific scores, warnings, metrics and cost reports |
| Integration | `integration/` | All component outputs and explicit adapter mappings | One joined, versioned run bundle and G1 acceptance evidence |

Keep integration code in the shared integration area once the team implements
it. The runtime remains a self-contained Python project, with its own working
directory, dependencies and local `AGENTS.md`; do not move or copy its modules
into `integration/`. Research and forecasting artifacts are organized by function; the existing runtime and evidence keep their internal layout. If a future package layout requires moves, update imports, paths,
setup instructions and evidence references together and validate the migration.

## Shared scientific rules

- A logical action is a completed top-level operation; several log records may
  describe it. Completion order determines future horizons; visibility at the
  actual decision boundary determines model input.
- Nodes, edges, registry data and memory versions must not become visible before
  their supporting evidence. An earlier prefix must not change when future
  evidence is appended.
- A confirmed confidentiality impact requires an independently checked,
  completed policy-violating effect. An attempt, denied send, suspicious text,
  or missing record is not automatically a compromise or a safe outcome.
- Forecast the first verified impact for each eligible protected resource within
  1, 3 or 5 completed actions. Unknown and truncated outcomes remain unknown.
  The primary horizon is 3.
- Split related scenarios and all their runs/prefixes as groups; use the same
  partitions for event and graph comparisons. Fit preprocessing on training
  data and select thresholds with validation data.
- Initial acceptance is the report's G1 case: trace → normalized events → graph
  prefix → independently checked outcome, across violating, authorized and
  blocked variants. G1 must precede claims of integrated forecasting.

These rules are derived from the midterm, especially §§3.2–3.5 and Table 3.2.
The specific serialized formats in [HANDOFF.md](contracts/HANDOFF.md) are
proposals until the team agrees and implements them.
