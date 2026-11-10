# SentinelGraph temporal provenance package

**Module locations (repository reorganization):** the shared production code moved out of
`adapter/`, unchanged: schema, normalization, action history and benchmark adapters →
[`event_normalization/`](../event_normalization/README.md); memory versions →
[`memory/versioning/`](../memory/versioning/README.md); pipeline orchestration and CLI →
[`integration/normalization_pipeline.py`](../integration/normalization_pipeline.py); sidecar graph
projection → [`provenance/sidecar_projection.py`](../provenance/sidecar_projection.py).
`adapter/{event_schema,normalization,action_history,benchmark_adapters,memory_versions,pipeline}.py`
are compatibility wrappers re-exporting the same objects, so every import, command, test and the
viewer below work as before. `adapter/trace_to_graph.py`, `validate_canonical.py`,
`check_environment.py`, tests, viewer, evidence and documents are unchanged and stay here.

**Current pipeline (10 November 2026):** strict Pydantic v2 normalization, logical action histories, immutable observed memory versions, historical graph projection, and a published AgentDojo/AgentLeak compatibility pilot. Read [Pipeline implementation and testing](Pipeline_Implementation.md) and [Graph integration contract](Graph_Integration_Contract.md). Open **07 Pipeline & benchmarks** in the local viewer. Reproduce the saved evidence with `python3 benchmark_validation/run_validation.py` from this folder; install `requirements.txt` first. The older status and counts below describe the original prototype.

**Current status:** evidence-audited design and tested provenance sidecar for genuine project-defined mock executions. The original 14-event AV1 fixture, existing attack variants and legitimate CTL-1 are mapped completely. This does not validate real-LLM causality, independent attack-family execution, frozen fv1 tensor integration or predictive performance.

**Frontend:** open http://127.0.0.1:8765 while the server is running. Restart with `Start_SentinelGraph.command`. Read [System explanation and testing](System_Explanation_and_Testing.md) for access, walkthrough and reproduction commands. Final checks: **43 original + 18 adapter + 18 HTTP + 13 historical-example tests passed (92 total)**.

**New:** the website page *02 What goes in the graph* lists and explains every node type, edge, timestamp, attribute and piece of provenance needed to draw the nine documented attacks, with sketches, runtime-collection plan and sources. The same data is in [General_Graph_Inventory.md](General_Graph_Inventory.md). Regenerate both with `python3 research/build_inventory.py`; it fails if a sketch edge is not in the frozen contract or a listed proposal.

Start with [the supervisor brief](SentinelGraph_Graph_Research_One_Page.md) and [Canonical Validation Report](Canonical_Validation_Report.md).

- [Research report](SentinelGraph_Temporal_Provenance_Graph_Research.md): retained literature, corrected architecture and feasibility.
- [Schema v0.2 sidecar](SentinelGraph_Graph_Schema.md): four nodes/seven edges alongside the existing frozen nine/19 contract.
- [Canonical graph examples](canonical_validation/README.md): complete event maps, JSON, CSV and diagrams for four cases.
- [Logging gap analysis](SentinelGraph_Logging_Gap_Analysis.md): actual 31-field contract and missing evidence.
- [Implementation roadmap](SentinelGraph_Graph_Implementation_Roadmap.md): completed work, blockers and exact next steps.
- [Adapter](adapter/trace_to_graph.py) and [validation suite](adapter/validate_canonical.py).
- [Source integrity](source_assessment/source_integrity.json), [test results](canonical_validation/test_results.json) and [metrics](canonical_validation/metrics.json).

## Reproduce current results

From `implementation1/` using the existing project environment (no installation required):

```sh
PYTHONDONTWRITEBYTECODE=1 ../attackscenariotest/.venv/bin/python sentinelgraph_temporal_provenance/adapter/validate_canonical.py
```

The adapter itself uses only Python's standard library; the validation harness imports the original runner and its schema-validator dependencies. The command writes new outputs only inside this package and reads the original fixture in place. Full original-suite commands and failures are recorded in the validation report. Current results: 43 original tests passed and 18 adapter tests passed.

## Preserved history

`history/draft-0.1/` contains byte-preserved original top-level reports. `graph_examples/` and `validation/` retain the earlier narrative, documentary and synthetic examples and their 13 design checks; these are historical, not canonical runtime validation. Their relative links were authored from the original package root. The current canonical evidence and tests live in `canonical_validation/` and `adapter/`. No original source fixtures, authoritative contracts or unrelated code were modified.
