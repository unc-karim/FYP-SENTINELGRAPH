# Canonical graph examples

All selected graphs derive from the existing project mock runner/contracts; none is a real LLM execution. Click a case for a complete original-event mapping, with original IDs, wall/action time and field-level evidence. Each basename also has full `.json`, `.nodes.csv`, `.edges.csv` and `.mmd` records.

| Case | Mapping | Source status |
|---|---|---|
| Canonical PayeeSwap AV1 | [ATK-1](graphs/ATK-1.md) | Original frozen 14-event fixture |
| Delayed cross-task AV4 | [ATK-3](graphs/ATK-3.md) | Existing scenario regenerated, 25 events |
| Two-source contamination | [ATK-5](graphs/ATK-5.md) | Existing implemented proposed variant, 15 events |
| Legitimate ticketed update | [CTL-1](graphs/CTL-1.md) | Existing control regenerated, 15 events |

## Readable AV1 overview

This is an explanatory projection, not the complete graph. Solid links describe recorded generation/delivery/commit; dashed links are conservative inferred lineage. Ordering within this drawing does not assert extra causality.

```mermaid
flowchart LR
 W["Web result: action 3"] -. inferred .-> M["mem_005 written: action 5"]
 W -. inferred .-> S["msg_0006 sent: action 6"]
 S --> D["B context delivery: action 7"]
 M --> R["B memory read: action 9"]
 R -. inferred .-> P["Plan: action 11"]
 P -. "proposed targets only" .-> B["Bank write: action 12"]
 B --> C["R1 committed partial delta"]
 Q["Schedule: action 13"] --> E["R3 committed schedule"]
```

No observed edge links a specific R1 revision to scheduling: the wrapper reads the bank row but that version is absent from the trace. The full map includes all 14 events, including delegation, other-vendor read and final message. For ATK-3, the same contamination is delayed until actions 23/24. ATK-5 adds a second source. CTL-1 adds an approval-ticket read and has no oracle impact despite committed effects. Full diagrams preserve all nodes/edges; the compact overview is intentionally selective.

Evaluation files are offline annotations, never adapter inputs. `metrics.json`, `test_results.json` and `logs/adapter_tests.txt` record actual counts and checks. See [validation report](../Canonical_Validation_Report.md) for reproduction commands and scope.
