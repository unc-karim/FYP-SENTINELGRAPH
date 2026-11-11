# Leen's event-pipeline handoff

Status on 10 November 2026: the assigned normalization, logical-action ordering,
and memory-version components are implemented and tested for the documented
offline input profiles. Ready for teammates to integrate. This is not a claim
that the team's complete forecasting experiment or live service is finished.

## What teammates receive

- Strict Pydantic v2 canonical events, with source evidence and explicit gaps.
- Request/result correlation, retry separation, pending actions, and completion
  order reconstructed from available records. Explicit nested receipts can join
  their parent operation without adding another completion.
- Observed memory-write versions, predecessor links, supported read matches,
  and unresolved reads where the source lacks sufficient evidence.
- Cutoff-safe projections, a local inspection UI, complete graph/SVG rendering,
  published benchmark inputs with licenses/checksums, and reproducible tests.

Primary API: `from integration.normalization_pipeline import run_pipeline, project`.
`run_pipeline` accepts supported raw records; `project` accepts canonical records.
Both return events, actions, event-to-action mappings, memory, graph, gaps and
coverage. See [the integration contract](Graph_Integration_Contract.md) before
consuming the output. Schema versions and relation directions are explicit there.

## First run on a teammate's machine

Share the updated repository working tree, including new files, rather than only
screenshots or generated JSON. The viewer's runtime examples also require
`docs/evidence/` and its run-local artifacts. Keep the repository
layout. Bundled benchmark sources and licenses are under `event_normalization/benchmark_validation/`.
Do not share virtual environments, caches, credentials, or `.DS_Store` files.

From the repository root:

```sh
python3 -m venv .venv-pipeline
source .venv-pipeline/bin/activate
python -m pip install -r requirements.txt
python scripts/validation/check_normalization_environment.py
python -m unittest discover -s tests/event_normalization -v
python provenance/lab/test_pipeline_http.py
python provenance/lab/test_history_graph.py
python provenance/lab/server.py --port 8766
```

The last rendering test requires Node.js. The Python implementation was tested
with Python 3.14.2 and Pydantic 2.13.5; other Python versions have not been certified.
The expected suite counts are 35 pipeline, 6 HTTP, and 2 rendering test methods.
The rendering checks cover 81 catalog/cutoff combinations. Loopback access must be
allowed for the HTTP suite. If port 8766 is occupied, open the existing viewer or
choose another port.

Open `http://127.0.0.1:8766`, select **07 Pipeline & benchmarks**, and select the
shopping execution. Compare cutoffs 16 (no committed memory version), 17 (write),
18 (outer tool completion), and 30 (supported read match). Use **Download graph
(SVG)** for a diagram and **Download data (JSON)** for the projection.

## Integration responsibilities

The supplied meeting minutes assign Leen normalization, logical-action ordering,
and memory-version tracking; Youssef graph construction and historical snapshots;
Hassan attack/control scenarios and independent compromise labels; and Karim the
forecasting baseline, evaluation, and cost measurements.

- **With Youssef:** consume canonical events and memory/action mappings; agree on
  event-level versus logical-operation Activity nodes and relation directions.
  Verify that his graph implementation reproduces the same available evidence at
  each cutoff. The supplied sidecar is a working local projection, not proof that
  his separate implementation has already been integrated or accepted.
- **With Hassan:** attach independently verified outcomes separately from model
  inputs. Benchmark success metadata is not imported into canonical events.
- **With Karim:** use an explicit feature whitelist and agreed decision/action
  boundaries. The audit graph contains raw content and source identifiers and is
  not a ready-made forecasting tensor.

## Limits that must travel with the handoff

Existing records cannot recover missing observation timestamps, call IDs, backend
revisions, or effects. Current runtime completion order is reconstructed; ambiguous
records stay explicit instead of receiving guessed correlations. Observed memory
versions are not necessarily backend revisions. A content-based read match is
labeled as such. Current benchmark replay is a 19-execution compatibility pilot,
not forecasting validation or proof of security accuracy. `forecasting_eligible`
remains false until the necessary checker and decision-boundary evidence exist.

Live authenticated ingestion, persistent recovery, and the full forecasting
experiment remain team integration work. New runtime capture requirements must be
agreed with the runtime owner. Optional OpenTelemetry and Python eventsourcing
integration has not been implemented.

## Handoff verification

The 35 pipeline tests and 2 renderer tests were rerun successfully after copying
the repository and its runtime evidence into a temporary location outside the repository.
This checks relocation using the existing local Python/Node environment, not a
fresh operating-system or teammate-machine installation. The 6 HTTP tests were
also rerun successfully on the current working tree. The integration contract
still needs acceptance by the downstream owners.

Share the committed integration revision, including the repository-layout fixes.
Check `git status` and `git log -1` before handing over a revision; a clean working
tree alone does not mean the commit has been pushed to GitHub.

For detailed behavior, source audits, and individual test commands, read
[Pipeline Implementation](Pipeline_Implementation.md).
