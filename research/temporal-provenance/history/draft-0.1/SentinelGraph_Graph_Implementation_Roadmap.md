# Implementation roadmap

14 October 2026. The draft design and example checks exist; a canonical-trace adapter and runtime integration do not. No effort estimate is asserted without inspecting the real codebase.

## A. Achievable after obtaining existing traces; no new runtime needed

| Order | Objective | Inputs | Expected output | Dependencies | Tests | Definition of done |
|---|---|---|---|---|---|---|
| 1 / P0 | Establish authority | Repository, contracts, supervisor notes, fixtures | Manifest of paths, revisions and SHA-256 hashes; resolved contradictions | Team provides path/access | Verify hashes before/after; identify actual field definitions | One agreed authoritative contract and fixture set, no originals changed |
| 2 / P0 | Reconcile draft schema | Step 1 + proposed schema | Adapter mapping table, explicit omissions | Graph owner + resource owner | Every original field accounted for or intentionally excluded | No guessed existing fields/IDs; unsupported requirements remain unknown |
| 3 / P0 | Implement read-only normalizer | Canonical attack and control | Proposed normalized event stream + evidence pointers | Step 2 | Exact duplicate/conflict, missing ID, unknown operation tests | Every raw event preserved exactly once; errors diagnostic |
| 4 / P0 | Construct graphs | Normalized events | JSON graphs and diagrams | Step 3 | Pair matrix, evidence, state/outcome, version and time tests | Independent expected mapping agrees with constructor |
| 5 / P0 | Complete examples | PayeeSwap, distinct attack, genuine control | Three canonical examples with source version links | Step 4 | Check real event count/mutation location; no invented dependencies | Narrative/synthetic placeholders replaced or retained separately with clear status |
| 6 / P1 | Prefix and replay validation | Graph facts and fixture prefixes | Deterministic prefix views and completeness report | Steps 3–5 | No future outcome/late lineage; repeated parse equality; retry/version tests | Every tested prefix equals construction from information revealed by that prefix |

For fixtures lacking monitor times, step 6 establishes only declared fixture-prefix replay semantics, not real online leakage resistance.

## B. Requires additional instrumentation if fields are missing

| Order | Objective | Inputs | Expected output | Dependencies | Tests | Definition of done |
|---|---|---|---|---|---|---|
| 7 / P1 | Capture exact model exposure | Context assembly code and IDs | Included entity versions/selectors per invocation | Runtime owner; gap analysis | Retrieval ignored/truncated; multiple inputs; unrelated invocations | Recorded inputs match actual submitted context, with omissions explicit |
| 8 / P1 | Capture transport/tool lifecycle | Wrapper/transport hooks | Message delivery and call/result/attempt correlations | Runtime owner | Async completion, retries, duplicate delivery, timeout | Proposals, dispatches and completions distinguishable |
| 9 / P1 | Preserve memory/resource versions | Memory service/backend | Returned read version, write version, commit/reconciliation receipts | Service owners | Overwrite, stale read, concurrent write, rejection, partial failure | Earlier reads resolve original versions; uncertain outcomes remain uncertain |
| 10 / P2 | Add limited field lineage | Deterministic wrappers and payload store | Source/output selector manifests | Steps 7–9 | Invalid selectors, mixed sources, redaction, hash mismatch | Only verified deterministic transformations promoted to observed DERIVED |

Do not attempt to log hidden reasoning as a substitute for evidence. Self-reported model lineage stays a claim.

## C. Requires integration with the actual multi-agent runtime

| Order | Objective | Inputs | Expected output | Dependencies | Tests | Definition of done |
|---|---|---|---|---|---|---|
| 11 / P1 | Stream facts safely | Instrumented runtime + monitor | Append-only fact journal, pending-reference queue | Steps 7–9 | Out-of-order arrival, restart/replay, dropped log, late annotation | Historical views immutable; missingness measured |
| 12 / P1 | Demonstrate resource path | Real controlled attack/control executions | Evidence-backed exposure path and outcome references | Resource policy + runtime | Backend receipt versus text claim; allowed/rejected/unknown | Each displayed edge traceable; no inferred edge shown as confirmed |
| 13 / P2 | Measure practicality | Representative runs | Graph sizes, parsing cost, missingness and log overhead | Step 11 | Increasing trace length, branching, concurrency | Results reported with method/hardware; database decision based on measured need |

## D. Interfaces owned by other team members

| Owner / objective | Inputs | Output requested from owner | Dependencies | Interface test | Definition of done |
|---|---|---|---|---|---|
| Resource-model owner | Resource registry and policy | Stable IDs, policy revision, authorization scope and impact predicate | Supervisor scope decision | Same successful write allowed in control and violating in attack only with supporting policy evidence | Constructor consumes references without duplicating policy logic |
| Runtime/environment owner | Execution framework | Supported hooks, actual input/output semantics, timing guarantees | Environment feasibility | Logged model inputs equal submitted inputs | Limits documented; capture boundaries agreed |
| Forecasting owner | PrefixSample + separate labels | Horizon/action convention, dataset split and censoring policy | Valid prefixes and resource labels | No future metadata or same-run prefix leakage | Model-neutral dataset interface accepted; architecture remains their choice |
| Evaluation/defense owner | Genuine controls and attack variants | Outcome annotations, unsuccessful attacks, diverse authorized workflows | Runtime + policy | Independent label review | Representation evaluation not confused with defense effectiveness |

## Gate to canonical prototype

Proceed when actual contracts and fixtures are available. Until then, the accompanying generator/checker is an **example consistency harness**, not a production prototype. Canonical conversion, runtime observability and forecast performance are explicitly deferred, not marked complete.
