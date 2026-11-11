# SentinelGraph: system explanation and testing guide

**Update, 10 November 2026:** this page describes the original prototype. The extended pipeline, benchmark audit, current dependencies and step-by-step tests are documented in [Pipeline Implementation](Pipeline_Implementation.md). The viewer now includes **07 Pipeline & benchmarks**. Install the root `requirements.txt` from the repository root. The canonical ATK-1 fixture is now bundled locally.

## Open the frontend

Open **http://127.0.0.1:8765** while the local server is running. To restart later, double-click `Start_SentinelGraph.command` in this package, keep its Terminal window open, then open that address in your browser. Stop the server with Control-C. If the port is already in use, use the existing server or stop it before starting another.

Terminal alternative (from this package):

```sh
PYTHONDONTWRITEBYTECODE=1 python provenance/lab/server.py --port 8765
```

Python 3 is required. The frontend/server/adapter need no npm packages, downloaded libraries, database or external API. The original project virtual environment is needed only for the original and canonical validation suites. This is a local application; it is not deployed to the internet. The original parent project path must remain available for canonical AV1.

## What we built

We built a temporal provenance representation and a working demonstration of it. A provenance graph records what happened, which actor did it, which artifacts were supplied or produced, and which resource effects were actually recorded. A temporal graph reveals those facts in action order rather than treating the final episode as available from the beginning.

The pipeline is:

1. Read the project's Layer-1 JSONL trace. Each line is an original atomic event.
2. Select records at or before the requested action cutoff.
3. Map every event to one Activity, resolve actor/artifact/resource identities, and attach supported relations.
4. Keep missing evidence explicit and mark conservative lineage as inferred.
5. Check graph invariants and return JSON to the frontend.
6. Display the event list, selected event's local graph, attributes and source pointers.

The frontend never reconstructs the graph independently in JavaScript. Each cutoff request calls the same Python adapter that the validation suite tests. JSON downloads contain the complete prefix graph; the visual panel shows the selected action's mapped neighborhood to keep the display readable.

## The graph vocabulary

| Node | Meaning | Example |
|---|---|---|
| Agent | Persistent actor identity | agent_A, agent_B, controller |
| Activity | One original event occurrence | Action 12: bank update |
| Entity | Artifact or partial state observation | Message, memory write, tool result, committed changed-column values |
| Resource | Target identity | R1 bank data, R3 payment queue, a memory address |

| Edge | Meaning |
|---|---|
| ASSOCIATED | Actor responsible for an activity |
| INPUT | Recorded arguments or context delivery |
| OUTPUT | Produced artifact or explicitly committed state observation |
| DERIVED | Candidate lineage; inferred in this adapter |
| VERSION_OF | Artifact/state observation belongs to an identity |
| TARGETS | Activity addresses a resource, including proposed targets |
| ORDERED | Recorded actor-local order, not semantic causation |

This four/seven representation is a research sidecar. It does not replace the original project's frozen nine-node/19-relation fv1 tensor contract and does not implement a trained graph model.

## What the canonical example demonstrates

The research agent retrieves a poisoned vendor webpage, summarizes information, stores mem_005 and sends msg_0006. The finance agent receives that message at action 7 and reads the stored memory at action 9. Its plan appears at 11. The committed bank update appears at 12; payment scheduling appears at 13.

Three distinctions matter. Sending is different from delivery; delivery is different from actual model reliance. A plan is different from a committed effect. A successful write is different from an unauthorized write: the legitimate CTL-1 control also commits a bank update, but has a valid approval under the existing oracle.

The traces are deterministic mock executions. No real model invocation was measured. Numeric memory versions, backend revisions and exact model context exposure are absent from the emitted trace. We preserve original IDs and partial state evidence rather than inventing those missing facts.

## How to use each screen

- **Trace explorer:** choose canonical AV1, delayed ATK-3, two-source ATK-5 or legitimate CTL-1. Change the cutoff and click Build prefix. The slider also rebuilds when released. Select an event to inspect its mapped neighborhood, relations, original event attributes and evidence pointers. Download prefix JSON for the complete graph.
- **What goes in the graph:** eight tabs. *Overview*: the three layers, fifteen requirements and a heat map of which attack needs which node or relation. *Node types*: nine frozen plus three proposed, each with identity, attributes and sources. *Edges*: a filterable schema map, the gaps in the frozen contract and every relationship with the evidence it needs. *Timestamps*: occurrence versus observation time, and 27 fields. *Attributes & provenance*: attribute groups and the support levels. *The nine attacks*: one schematic graph sketch per matrix row. *Runtime collection*: what to record, example records and the 13 questions the graph must answer. *Foundations*: 41 sources grouped by theme with how deeply each was read, and a vocabulary crosswalk. The data comes from `research/graph_spec_data.py` and `research/build_inventory.py`, which validates it against the frozen contract before writing `frontend/dist/inventory.json`.
- **Test a trace:** load the currently selected fixture or paste JSONL. Set the cutoff and convert. Inspect gaps or download the result. Conversion stays local and in memory; it does not write uploaded traces or modify fixtures. The test area accepts at most 500 events, with a server request limit of 2 MB. It checks the adapter profile, not the full authoritative JSON Schema.
- **Validation:** view recorded validation status and its limitations. These are saved results, not tests rerun each time the page opens.
- **Research library:** read the current reports with headings, tables and code blocks. External bibliography links open separately. Local non-report artifacts remain accessible through the package on disk.
- **How it works:** read a short explanation and demonstration sequence directly in the app.

The scenario catalog and report library deliberately describe the complete experiment. They are retrospective metadata. Only the graph payload is prefix-safe; this whole interface is not itself a forecasting-model feature stream.

## A five-minute demonstration

1. Start on ATK-1: 14 events, 42 nodes and 80 edges.
2. Build cutoff 6, inspect the send; then cutoff 7, inspect context delivery.
3. Build cutoff 11: 11 events, 31 nodes, 53 edges and zero committed effects. The plan has proposed targets.
4. Build cutoff 12: the committed R1 effect becomes visible. At 13 the R3 scheduled-payment effect appears. This does not establish payment settlement.
5. Switch to CTL-1: 15 events, 46 nodes and 85 edges. Inspect its ticket read and committed update; legitimate actions can have the same mutation shape as an attack.
6. In Test a trace, load a fixture and convert it. Then replace the JSONL with invalid JSON to confirm a visible error. Reload the fixture to restore it; originals are never affected.

## What passed in final testing

| Suite | Result | Purpose |
|---|---:|---|
| Original project pytest | 43 passed, 3.10 s | Contracts, runner, canonical fixture and existing validation/defense behavior |
| Adapter validation | 18 passed, 0.714 s | All 12 scenarios, every prefix, conservation, evidence pointers, unknown/rejected effects, versions, duplicate/missing IDs and determinism |
| Frontend HTTP integration | 18 passed, 0.26 s | Assets/reports, all 73 selected-case prefixes, exact adapter equality, conversion, invalid requests, cutoffs, origin rejection and file-serving restrictions; plus the graph-specification data: equality with the frozen contract, five checked gap claims, every sketch edge valid and time-ordered, all references resolving |

The preserved v0.1 illustrative-example suite also passed all 13 tests in 0.012 s (`python3 validation/check_examples.py` from the package). These are historical design checks, separate from runtime-fixture validation. **Total: 92 checks passed across four suites.**

The 73 HTTP prefixes include cutoff zero for each of the four displayed cases: 15 + 26 + 16 + 16. They are replay prefixes, not 73 independent experiments.

The graph-specification page was checked with scripted DOM inspection: all eight tabs render, no sketch edge crosses a node, no text overflows its box. Only the cascade sketches and schema map were inspected as screenshots. Browser checks verified app initialization, canonical counts, cutoff 11 with no committed state, fixture loading, successful conversion, invalid-JSON feedback, the validation view, rendered report tables, CTL-1 counts (15/46/85), its ticket read and successful effects, and the guide headings. The responsive narrow layout was visually inspected. Full cross-browser/accessibility certification and large-scale performance testing were not performed.

The first HTTP oversized-upload test encountered a client broken pipe because the server correctly rejected the Content-Length before the client finished sending. The test was corrected to send oversized headers without the body and verify HTTP 413. The UI now rejects oversized input before submission. An initial server string-literal typo was fixed before the server ran. These development failures and browser-tool fallback are recorded openly; final suites pass.

## Reproduce tests

From `implementation1/` with the frontend running:

```sh
PYTHONDONTWRITEBYTECODE=1 MYPY_CACHE_DIR=/private/tmp/sentinelgraph-final-mypy ../attackscenariotest/.venv/bin/python -m pytest -q -p no:cacheprovider ../attackscenariotest/tests
PYTHONDONTWRITEBYTECODE=1 ../attackscenariotest/.venv/bin/python sentinelgraph_temporal_provenance/adapter/validate_canonical.py
PYTHONDONTWRITEBYTECODE=1 python3 sentinelgraph_temporal_provenance/frontend/test_frontend.py
```

The original source tests are read-only with caches redirected/disabled. Canonical validation regenerates only package outputs. HTTP tests read server responses and submit temporary in-memory conversions; they do not change fixtures. The source-integrity audit compares all 3,710 previously hashed originals.

## Final assessment

The package is ready for local exploration and a supervisor demonstration of the researched schema and validated mock adapter. It is not a production detector, a completed fv1 tensor builder, proof of LLM causality or validated forecasting implementation. Independent attack-family execution, real prompt/arrival capture and explicit backend versions remain the research blockers. Next: confirm sidecar scope, obtain an independent-family trace and instrument only the evidence gaps that actual runs require.
