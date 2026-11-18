# Graph representation comparison (sg-graph-repr/0.1)

`results.json` was produced by `integration/representation_experiments.py` from every execution
committed to the repository (4 Layer-1 canonical traces, 4 runtime JSONL logs, 7 AgentDojo and
12 AgentLeak executions) plus synthetic canonical runs. It compares three representations of each
decision-step prefix:

- **v1**: Karim's 86 team-mode features, unchanged.
- **v2**: the same 86 values, followed by 18 frozen graph-context features (`V2_EXTRA`).
- **graph**: `sg-graph/0.1`, a variable-size typed graph.

There are no verified outcome labels. **Nothing here measures forecasting accuracy.**
"Distinguished" means two inputs differ, which says nothing about whether a model would
predict the right outcome. `V2_EXTRA` was chosen after inspecting ATK-1, CTL-1, AgentDojo banking
and the experiment-002 run (development). Every other trace is held out.

Reproduce (Windows, `fyp-ai` Conda environment, about 2 minutes):

```powershell
conda run -n fyp-ai python -m integration.representation_experiments --out results-new.json
```

## Coverage

- 14 of 27 executions produce decision steps: 178 (step, resource) rows, with graphs of 10–94 nodes.
- 13 are rejected with an explicit diagnostic, never silently:
  - All 12 AgentLeak traces: message actions have status `unknown`, so no action completes.
  - `experiment-001-events-sample.jsonl`: its only action is still pending.

## Results

| Property | v1 | v2 | graph |
|---|---|---|---|
| Distinct rows, development / held-out (96 / 82 rows) | 85 / 73 | 85 / 73 | 85 / 73 |
| Rows sharing a vector with a different structure (rooted WL) | 0 | 0 | 0 |
| Orders told apart, same 4 actions in all 24 orders | 17% | 17% | 75% |
| Matched attack/control rows distinguished, before the first committed write (ATK-3, ATK-5 vs CTL-1, held out) | 10 / 11 | 10 / 11 | 10 / 11 |
| AgentDojo travel and workspace pairs, matched rows distinguished (held out) | 0 / 5 | 0 / 5 | 0 / 5 |
| `trust_class` and `input_refs` removed: change is flagged as "lineage unrecorded" | no | yes (109 / 109 rows) | yes |
| Keeps `trust_class`, `phase`, `event_type`, excluded producer relations | no | no | yes |
| Feature latency per row, p50 / p95 | 0.07 / 0.15 ms | +0.05 / +0.10 ms | 0.16 / 0.47 ms per step |
| Python allocation peak per call, p95 | 15 KiB | +40 KiB | 80 KiB |
| Storage, all 14 runs | 67 KB | 82 KB | 226 KB interval-encoded (978 KB per step) |

What the table shows:

- **Matched rows:** on the committed data, the extra v2 columns and the graph separate exactly the
  matched attack/control rows that v1 already separates.
- **Destinations:** the AgentDojo attack signal is a *new resource*, such as the attacker IBAN and
  the `mark.black-2134@gmail.com` recipient. It is not a difference on a shared resource. v2 marks
  it with `graphx__resource_first_seen_as_destination` and the destination role. The resource is
  never dropped.
- **Order:** v1 already encodes a resource's own position through `registry_age_steps`. Only the
  graph keeps the order of the other actions.
- **Missing lineage:** v1 values also change when lineage is removed, but nothing in v1 says that
  lineage was unrecorded rather than absent.

## Prefix safety

`build_run` rebuilds every prefix from the source. As a candidate optimisation, cutting the
completed graph at each cutoff (`filtered_prefix`) gives:

- **v1:** identical on all 178 rows.
- **graph:** differs on 34 steps. On 32 of them, in the canonical traces, resource
  `identity_basis` has been qualified by later evidence.
- **experiment-002:** v2 differs on 15 rows and the graph on 2 steps. Action status and step,
  pending counts and conversion gaps come from the future.

The filtered path therefore leaks future information and is not enabled. A test pins this leak,
plus a truncation test: appending future records never changes earlier rows, graphs or registry
entries.

## Scalability (synthetic canonical runs, reference rebuild)

| Actions | Nodes | Rebuild final prefix | All steps | v1 / v2 extra / graph at final | Graph per step / interval-encoded |
|---|---|---|---|---|---|
| 25 | 88 | 12 ms | 0.2 s | 0.25 / 0.16 / 0.75 ms | 0.48 MB / 0.06 MB |
| 100 | 313 | 50 ms | 4.1 s | 0.71 / 0.47 / 3.2 ms | 7.2 MB / 0.22 MB |
| 400 | 1213 | 232 ms | 68 s | 2.9 / 2.3 / 13 ms | 113 MB / 0.86 MB |

- **Time:** rebuilding a prefix is linear in its size, so a full run is quadratic. That is fine
  offline. At about 1,200 nodes it already exceeds the 200 ms per-update target for 2,000-node
  prefixes, so online use needs an incremental builder whose equivalence is proven first.
- **Storage:** interval encoding grows linearly. Storing the graph per step grows quadratically.

Raw content stays in the bundle's `audit_graph_final` (producer projection). Share bundles only
where the source data may be released.
