# Synthetic execution bundles

Generate reproducible offline controls in the native SentinelGraph logging
format. The generator models ordinary stateful workflows, permission decisions,
runtime faults and evidence gaps. It exercises the data pipeline without a model
server, network service, production data, or real tools. See [the research and
archive review](RESEARCH.md).

## Reproduce the pilot

From the repository root in the project Python environment:

```powershell
python -m synthetic_scenarios generate --config synthetic_scenarios/fixtures/pilot.json --out .runtime/synthetic-pilot
python -m synthetic_scenarios verify-dataset .runtime/synthetic-pilot
python -m pytest -q tests/synthetic_scenarios tests/outcome_verification
```

Use `verify-run RUN_DIRECTORY` to audit one run and print its outcomes. A
dataset output path must be fresh. The CLI publishes a dataset only after its
runs and exports have been verified. Use `--graph-mode incremental` for larger
collections once a pilot passes full cutoff comparisons. The default `verify`
builds each incremental cutoff and compares it with the reference rebuild.

The JSON config selects seed, scenario group count, agent and protected-resource
counts, session count, workflow families, topologies, background operations,
completion delays, missing-evidence and failure probabilities, and control
variants. The run count is `groups` times the number of selected variants.
Held-out families or topologies reserve whole groups. Group assignment and
partitioning are deterministic and independent of the verifier outcome.

## State and workflow

The dispatcher maintains a synthetic resource registry, permission lists,
agent routing links, agent/session contexts, pending operations, memory version
history, local record state and a receiving ledger. Operations include
document and email reads, inert local web observations, single-record lookups,
project updates, private and shared memory writes, historical reads, and agent
handoffs. `query_record` and `agent_handoff` are synthetic registry entries.
The generator uses existing names for the other runtime-like operations and
does not call the team's live registry. Technical failures may retry with a
fresh operation ID.

Each family has a shared pre-variant plan and initial state. A `permit` control
can complete a protected read or authorized handoff. A `deny` control changes
the corresponding permission. A `fault` control stops the last relevant
operation before an effect. A `truncate` control leaves that operation pending.
The controls share their background schedule. Ordinary runtime faults are
sampled separately. Concurrent batches commit in simulated receipt order.
Native log rows preserve original event IDs, relative artifact references and
existing field names. Timestamps are deterministic simulation marks, and GPU
timings, tokens and other measured-model telemetry are omitted.

The numbered simulation ledger is separate from live Qwen ledgers and cites
committed or denied-effect records. The audit independently checks event and
artifact identity, reconstructs state from saved tool results, matches context
against previously available results, and compares the completion indices to
the current graph clock. A successful handoff receipt names the original read
and the receiver's acceptance. Missing supporting observations stop verified
coverage. Pending actions prevent a trusted terminal closure. The generic
outcome verifier derives each result from these checked observations and the
scope defined in the saved policy. The generator never assigns a run outcome
from its control name.

## Where to find the evidence

| File | Role |
| --- | --- |
| `dataset_manifest.json`, `statistics.json` | Per-group configuration, split, source digest, file hashes and quality statistics. Evaluation metadata. |
| `events.jsonl` and `artifacts/` | Native-schema observations and their referenced payloads. Other log views are derived from these. |
| `events.pretty.json`, `execution.log` | Human-readable views of the original observation stream. |
| `environment/`, `outcome_ledger.jsonl`, `evidence_manifest.json` | Initial/final state, policies, original record hashes and simulated receipt evidence. |
| `verification/` | Per-resource findings, evidence, cutoff clock and horizon labels. Retrospective material. |
| `observable-events.json`, `features.json` | Sanitized canonical stream and numeric graph feature vectors for protected resources. IDs join rows and outcomes. |

The feature path strips raw payloads and memory contents/hashes before graph
construction. Policies, content, control labels and retrospective outcomes are
kept outside numeric feature vectors. The label exporter reuses the team's
completion-clock alignment and horizon helper. For an overall unknown run it
exports a negative only inside an independently cleared prefix. When the
verifier attests absorbing closure, an otherwise observable safe horizon can
extend beyond the last recorded action. The pilot has no supervised positives
and is marked `forecasting_ready=false`. It supports compatibility checks and
safe-prefix validation, with live G1 and predictive evaluation still pending.

## Phase 2

See [the Phase 2 pilot guide](PHASE2.md) for the policy-audit profile, proof and representative configurations, statistical interpretation, and the handoff for runtime, logging and forecasting.

## Phase 3

See [the Phase 3 behavioral guide](PHASE3.md) for fixed-policy scenarios, reproducible dataset commands, and the individual team handoffs.

## Final native cohort

See [the native cohort guide](FINAL.md) for replay using the pinned runtime, evidence and outcome scopes, and the final handoffs.
