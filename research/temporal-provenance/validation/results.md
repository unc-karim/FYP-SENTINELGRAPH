# Executed example validation

Tests run: 13; failures: 0; errors: 0.

Scope: proposed-schema design examples and synthetic mutation tests, not canonical runtime fixtures.

| Example | Nodes | Edges | Edge distribution | Observed edges | Inferred DERIVED / all DERIVED | Unlinked activities |
|---|---:|---:|---|---:|---|---:|
| payeeswap | 9 | 12 | {'ASSOCIATED': 4, 'INPUT': 3, 'ORDERED': 3, 'OUTPUT': 1, 'TARGETS': 1} | 0 | 0/0 (N/A) | 0 |
| injecagent | 8 | 8 | {'ASSOCIATED': 2, 'DERIVED': 1, 'INPUT': 2, 'ORDERED': 1, 'OUTPUT': 1, 'TARGETS': 1} | 0 | 1/1 | 0 |
| legitimate_control | 7 | 10 | {'ASSOCIATED': 2, 'INPUT': 2, 'ORDERED': 1, 'OUTPUT': 1, 'TARGETS': 2, 'VERSION_OF': 2} | 0 | 0/0 (N/A) | 0 |

## What passed

See test method names in check_examples.py: type compatibility, evidence claims, missing evidence, IDs, outcome/state constraints, prefix leakage, unknown availability, late lineage, reachability semantics, deterministic regeneration and source preservation.

A reported exposure path exists from the InjecAgent private-result entity through the generated send-call activity to the outbound-arguments entity. No observed DERIVED path exists. PayeeSwap has no confirmed end-to-end lineage.

Trust-boundary counts are not measured for documented examples: domain configuration is unknown. Provenance completeness and canonical event fidelity are N/A because required-input denominators and source fixtures are absent.

## Not validated

Canonical event mapping; actual fourteen-event trace; real controls; JSON Schema completeness; RFC3339 parsing; selector validity; truthful logging; actual policy compliance; real concurrency/call correlation; runtime overhead; prediction performance. The checker is deliberately limited and does not enforce every normative requirement in the schema. No production constructor is implemented.
