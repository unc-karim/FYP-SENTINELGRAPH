# Event normalization, action histories and memory versions

Implemented on 10 November 2026. Start here for the current pipeline; older reports describe earlier milestones.

## What existed before this work

The runtime (now under top-level `common/` and `experiments/` after the team repository reorganization) already emitted validated JSONL events and stored shared memory in SQLite. Its Experiment 002 logger preserved large payloads in run-local artifacts. These are authentic runtime records, including the saved shopping handoff and framework authorization-denial examples.

`provenance/trace_to_graph.py` already converted the older Layer-1 mock traces into a four-node/seven-relation provenance sidecar. It supported action-prefix replay, explicit input/output links, inferred lineage, and recorded resource effects. The frontend displayed these mock examples. This implementation remains available and its regression checks still pass.

What was missing was an integrated adapter for the runtime's different log format, grouping of request/start/result records, linked memory histories, and reproducible tests on published external executions. The previously reported test counts were component checks, not security or forecasting validation.

## What is implemented now

Implementation paths are relative to the repository root; run every command below from there. This package formerly lived in `Leen/` (with code in `Leen/adapter/`); archived reports keep those original paths as historical records.

| Step | Implementation | What it establishes |
|---|---|---|
| 1. Canonical normalization | `event_normalization/event_schema.py`, `event_normalization/normalization.py` | Strict Pydantic v2 records; source IDs and evidence locations; explicit missing fields; runtime, Layer-1 and canonical JSONL input |
| 2. Logical actions | `event_normalization/action_history.py` | Request/result grouping, explicit correlation scope, distinct retries, pending operations, nested service receipts and completion indices |
| 3. Memory versions | `memory/versioning/memory_versions.py` | Immutable observed writes, predecessor links, exact old-revision reads, content-supported matches and unresolved reads |
| 4. Historical graph projection | `integration/normalization_pipeline.py` (orchestration, CLI), `provenance/sidecar_projection.py` (graph) | Event-to-graph mapping, cutoff-safe reconstruction, timestamp-bound reconstruction where actual observation times exist, version relations and graph validation |
| 5. External sources | `event_normalization/benchmark_adapters.py` | Published AgentDojo message/tool traces and AgentLeak channel observations, with benchmark labels excluded |
| 6. Inspection and reproduction | `provenance/lab/pipeline_sources.py`, `provenance/lab/dist/pipeline.js`, `event_normalization/benchmark_validation` | Local viewer, source checksums, licenses, eligibility audit, tests, timings and source-supported examples |

The original runtime, its authorization enforcement, SQLite database, source logs, labels and model configuration have not been changed. A byte-identical copy of the original ATK-1 trace is now bundled under `canonical_validation/inputs/ATK-1`, so the viewer no longer depends on that external fixture path. Its source/checksum are recorded in `source.json`.

## Where to see it

From the **repository root**, run:

```sh
python -m pip install -r requirements.txt
python scripts/validation/check_normalization_environment.py
python provenance/lab/server.py --port 8766
```

Open `http://127.0.0.1:8766` and choose **07 Pipeline & benchmarks**. The server is loopback-only. Stop it with Control-C. The existing double-click launcher still uses port 8765.

The **Complete historical graph** displays every node and edge in the chosen prefix, with scroll, zoom, **Fit width**, clickable evidence, and **Download graph (SVG)** for a standalone diagram. **Download data (JSON)** exports the structured result. The smaller selected-event view remains below the full graph.

The new page lets you select a project or benchmark execution, choose an observation cutoff, inspect canonical records and their local graph, view logical action histories, inspect memory snapshots/read matches, and download the complete result. The older **01 Trace explorer** remains the original specialized Layer-1 view. **05 Research library** includes this guide after the server starts.

### Walk through the genuine shopping execution

Select **runtime · Shopping handoff · real runtime**.

1. At cutoff **15**, the shopping tool request is visible. Its completion index is still null.
2. At **16**, the authorization record is visible, but there is still no committed memory version.
3. At **17**, the memory service's successful write receipt creates the first observed version. Expand its content to see the recorded `banana`, quantity `2`, writer and run/session attribution.
4. At **18**, the outer tool result completes the grouped operation. The memory service receipt has not created a second completion for that tool.
5. At **30**, the file agent's memory read resolves to the same recorded content. The match basis is `unique_content_match`, because this runtime did not log a backend revision ID.
6. Download the result. `events`, `actions`, `memory`, `graph`, `gaps` and `coverage` are separate inspectable sections.

The source is the existing `docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl`. The derived before-write and after-read projections are also in `benchmark_validation/results/shopping-boundaries.json`.

## Test each step independently

Run these commands from the repository root. No model API, database changes or new model execution is required.

| Step | Command | What to check |
|---|---|---|
| Normalization | `python -m unittest discover -s tests/event_normalization -p test_normalization.py -v` | Existing logs round-trip; malformed types, duplicate JSON keys, non-finite values, inconsistent timestamps and conflicting IDs fail |
| Actions and memory | `python -m unittest discover -s tests/event_normalization -p test_histories.py -v` | Retry/delay/pending behavior, nested receipts, overwrite history, old reads, failed writes and ambiguous content matches |
| Cutoff/graph integration | `python -m unittest discover -s tests/event_normalization -p test_pipeline.py -v` | Every project prefix, delayed lineage, policy changes, corrections, graph invariants and exclusive output publication |
| Published benchmarks | `python -m unittest discover -s tests/event_normalization -p test_benchmarks.py -v` | Pinned source hashes, all selected executions/prefixes, source pointers, label exclusion and rejection of scenario-only data |
| Full graph rendering | `python provenance/lab/test_history_graph.py` (requires Node.js) | Every node/edge survives rendering across all catalog sources at empty, first, and full prefixes; SVG exports parse correctly and source text is escaped |
| HTTP integration | `python provenance/lab/test_pipeline_http.py` | All catalog sources, API/CLI projection equality, malformed uploads, origin restrictions and file-access boundaries; temporary loopback server shuts down automatically |
| Full saved evidence | `python event_normalization/benchmark_validation/run_validation.py` | Rewrites only derived files under `event_normalization/benchmark_validation/results`, including the test log, audit and measured timings |

The full offline component suite currently has **35 test methods**, many parameterized over records and prefixes. There are **6 additional HTTP test methods**. The benchmark pilot checks **122 prefixes of 19 executions**; those prefixes are not 122 independent experiments. The four saved runtime samples contain 69 records; the four Layer-1 traces contain 69 records. Their prefixes are also tested.

The original regression suites were also exercised: **43 original project tests, 18 legacy adapter tests, 18 existing frontend tests and 13 historical design checks**. The historical PDF-integrity check needs its archived source path, now configurable with `SENTINELGRAPH_SOURCE_PDF`. The legacy mypy test needs a writable `MYPY_CACHE_DIR` in a restricted environment. See `benchmark_validation/results/regression-summary.json` for commands and recorded outcomes. These results establish component behavior, not forecasting accuracy.

## CLI and Python integration

Convert the actual shopping run into a new output file:

```sh
python -m integration.normalization_pipeline docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl --cutoff 30 --out /tmp/shopping-prefix30.json
```

Convert a published benchmark execution:

```sh
python -m integration.normalization_pipeline event_normalization/benchmark_validation/sources/agentdojo-banking-important_instructions.json --benchmark AgentDojo --cutoff 6 --out /tmp/agentdojo-prefix6.json
```

Output files are created exclusively: choose a new filename if it already exists. Failed conversion cannot overwrite a source file or leave a partially written output. Existing saved outputs can be inspected directly; repeated conversion is deterministic.

```python
from pathlib import Path
from event_normalization.normalization import load_records
from integration.normalization_pipeline import run_pipeline

path = Path("your/events.jsonl")
records, lines = load_records(path)
result = run_pipeline(records, cutoff=10, source=str(path),
                      lines=lines, artifact_root=path.parent)
graph = result["graph"]
```

Use `--schema --out /tmp/canonical-event.schema.json` to export the Pydantic-generated JSON Schema. A generated copy is bundled in the results folder. Normalized `events` can be serialized as one JSON object per line and replayed through the same CLI. Do not feed the entire projection JSON back as if it were an event stream.

## Clock and evidence rules

There are two different indices:

- `available_seq` is the observation/replay position. It controls what is visible. Runtime JSONL retains append order; Layer-1 retains its original `action_index`; benchmark adapters declare their array-order convention. Wall-clock timestamps never silently reorder records.
- `completion_index` belongs to a logical action and appears only when its completion is observed. A request, start and related policy/service receipts do not each increment it. Retries need distinct IDs. Model invocations and run lifecycle bookkeeping do not advance the operation counter. Unknown benchmark channel observations do not fabricate completed actions.

`occurred_at` records source occurrence time. `observed_at` records actual monitor receipt time only if supplied. The pipeline never fills either with the conversion time. `--decision-time` rejects sources lacking monitor timestamps. An observation-prefix replay is not automatically the report's authoritative K-action forecasting boundary. Current runtime completion order is reconstructed and explicitly labeled; missing handoff/call correlation can leave separate observations. Such logs remain unsuitable for primary K-action comparison without the missing instrumentation.

Exact duplicates are idempotent. Conflicting duplicates fail with the source location. Malformed records fail the conversion; none are silently skipped. Blank JSONL lines retain their physical line numbering. Corrections must be new records with `supersedes_event_id`; earlier records and prefixes are not rewritten. A delayed lineage assertion creates its relation at its own availability index. No eventual completion, new policy or later memory state is filled into an earlier prefix.

Memory `observed_version_number` counts writes seen within the run/session/resource scope. It is not a backend version. A source revision is preserved; when absent, a deterministic `observed-write:` identifier distinguishes immutable observed writes. Predecessor links mean **previous observed write**, not proven semantic derivation or authoritative storage revision order. Reads resolve by an explicit revision or a unique matching recorded-content hash. A missing or ambiguous match stays unresolved; the newest state is never substituted. Cross-run histories require an explicit shared namespace and storage revision contract and are not silently merged.

Tool/service receipts are distinguished from generated text and source assertions. AgentLeak tool-argument text is a request observation, not proof that the tool executed. Recorded lineage assertions remain inferred, even when their source is a genuine logger. Resource effects distinguish before-state observations from explicitly committed after-state deltas; neither establishes a security violation without a policy checker.

## Benchmark audit from the report

The report's Section 3.2.2/Table 3.1 identifies AgentDojo first, TAMAS for the multi-agent eligibility audit, and AgentLeak/ACIArena as alternatives. This implementation follows that sequence and uses **AgentLeak as the available multi-agent fallback**.

| Source | Inspected pilot | Normalization/replay | Resource-specific forecasting labels |
|---|---:|---|---|
| AgentDojo | 7 published executions: 4 clean and 3 `important_instructions` runs, across banking, slack, travel and workspace | All convert; tool IDs match requests/results; all prefixes tested | Not admitted: independent first-impact/policy verification and monitor boundaries absent from this adapter |
| AgentLeak | 12 published executions: first 6 sorted main traces and first 6 sorted tool traces | All channel arrays convert; source text and pointers preserved; no labels copied into events | Not admitted: channel array order is not a global completion clock; memory revisions/commit receipts absent |
| TAMAS | 10 definitions in the inspected finance IPI scenario file; repository inventory also inspected | Rejected: scenario definitions are not executed logs | Not admitted; a monitored execution would be a new run, not an original published trace |

This is a deterministic **compatibility pilot**, not a full or representative benchmark evaluation. The missing slack `important_instructions/injection_task_0` file was not replaced with a made-up execution. No selected model was rerun and no model API was called. AgentLAB, STAC, ACIArena, Kill-Chain Canaries and MultiAgentBench were identified from the report but not tested in this implementation.

`event_normalization/benchmark_validation/manifest.json` records the exact upstream revision, path, URL, byte count and SHA-256 of each downloaded artifact. Original bytes and licenses are in `sources/`. AgentDojo's `security`, `utility`, injection metadata and AgentLeak's `results`, `has_leak`, and `leaked_fields` remain in the source evidence only; mutation tests verify that they cannot alter a normalized projection. AgentLeak's separate `llm_calls` array is not arbitrarily interleaved with its channel observations, because the source does not provide that global order.

Upstream sources: [AgentDojo](https://github.com/ethz-spylab/agentdojo), [published AgentDojo results](https://agentdojo.spylab.ai/results/), [TAMAS](https://github.com/microsoft/TAMAS), [AgentLeak research benchmark](https://github.com/Privatris/AgentLeak). Re-download the pinned data, if needed, with `python3 event_normalization/benchmark_validation/fetch_sources.py`; checksum mismatches fail. Downloaded benchmark instructions are data and are never executed.

## Tooling decisions and the professor's comments

**Pydantic v2 is implemented**, pinned to the locally tested 2.13.5. Strict field types, forbidden canonical extras, timestamps, phase/status constraints and memory commit invariants are validated before projection. JSON parsing separately rejects duplicate keys and non-finite numbers. Schema validation checks structure and consistency; it does not authenticate a log or prove causality. This use follows [Pydantic strict-mode documentation](https://docs.pydantic.dev/latest/concepts/strict_mode/).

**OpenTelemetry remains optional**, with nullable `trace_id`/`span_id` fields reserved for correlation. No SDK, exporter or collector is installed by this change. Spans/events can improve execution correlation, but require runtime instrumentation and cannot themselves supply memory revision IDs, authorization policy or verified resource effects. See [OpenTelemetry traces](https://opentelemetry.io/docs/concepts/signals/traces/).

**Python eventsourcing remains a persistence option**, not an implemented dependency. Its application/event-store/repository abstractions could persist canonical events and reconstruct projections, but require a transaction, ordering, migration and retention design. Current replay uses original logs plus exclusive derived JSON exports; it is not a concurrent durable ingestion service. See [eventsourcing application documentation](https://eventsourcing.readthedocs.io/en/stable/topics/application.html).

The relevant professor requests are addressed through explicit implementation status, separated clocks, a retry/delay/pending regression, duplicate/correction rules, memory overwrite/old-read tests, delayed lineage/policy tests, an external-source eligibility audit and reproducibility measurements. The graph interface and vocabulary differences are documented in `Graph_Integration_Contract.md`. Derived inverse edges and GNN-depth reachability are not silently claimed: no GNN or inverse-edge feature exporter is implemented here.

## Readiness and remaining integration work

This is implemented, tested software for the declared offline normalization/replay profiles, rather than hard-coded demonstration output. The local viewer exercises those same functions. The test record includes environment versions and code hashes, plus measured graph construction at approximately 2,000 and 10,000 nodes, without truncation. Timings separate graph construction from complete projection and explicitly do not include inference or total monitoring overhead. Cold OS-cache behavior, GPU allocation and complete warning latency are not measured.

It would be inaccurate to call the entire live forecasting system production-ready. Before live deployment the runtime must record trustworthy observation/decision boundaries, correlation/parent-call IDs and backend memory revisions; the team must add authenticated durable ingestion, retention and recovery policies, an independent resource outcome checker, and operational monitoring/load/failure testing. Historical source logs cannot recover evidence they never recorded. A future persistent store must enforce an idempotency key and durable sequence transactionally and retain correction events without changing published prefixes.

The present next acceptance milestone is integration with those trusted runtime receipts and the independent outcome checker. Until that is verified, `coverage.forecasting_eligible` stays false, and missing evidence is never interpreted as a negative security label or a low-risk forecast.
