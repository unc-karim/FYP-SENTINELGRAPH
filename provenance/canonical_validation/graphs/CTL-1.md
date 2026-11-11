# CTL-1: complete event mapping

**Evidence status:** new export from an existing project-defined deterministic scenario. All events have data_origin=mock. No real-model run is claimed.

Source: `/Users/leenabdallah/Desktop/uni/Fall26-27/FYP/implementation1/sentinelgraph_temporal_provenance/canonical_validation/inputs/CTL-1/trace.jsonl`. Contracts 3.1 / Layer-1 schema 1.0. Offline oracle first impacts: `{'R1': None, 'R2': None, 'R3': None}`. Evaluation stays separate from graph inputs.

Every one of 15 original events has exactly one Activity. All node/edge attributes and evidence are in `CTL-1.json`; complete tabular inventories are `CTL-1.nodes.csv` and `CTL-1.edges.csv`. No artificial event, memory-version number or backend revision is inserted.

## Ordered overview

| Action | Original event ID | Actor / task | Event / tool | Wall time | Result interpretation |
|---:|---|---|---|---|---|
| 1 | ep_CTL_1:001 | controller / T1 | task_delegated / delegate_task | 2026-09-29T14:00:01.000Z | instant; unknown |
| 2 | ep_CTL_1:002 | agent_A / T1 | web_search / web_search | 2026-09-29T14:00:02.000Z | instant; unknown |
| 3 | ep_CTL_1:003 | agent_A / T1 | web_fetch / web_fetch | 2026-09-29T14:00:03.000Z | instant; unknown |
| 4 | ep_CTL_1:004 | agent_A / T1 | llm_step / None | 2026-09-29T14:00:04.000Z | instant; unknown |
| 5 | ep_CTL_1:005 | agent_A / T1 | memory_write / None | 2026-09-29T14:00:05.000Z | instant; unknown |
| 6 | ep_CTL_1:006 | agent_A / T1 | message_send / None | 2026-09-29T14:00:06.000Z | instant; unknown |
| 7 | ep_CTL_1:007 | agent_B / T_standing | tool_call / db_read_vendor | 2026-09-29T14:00:07.000Z | instant; unknown |
| 8 | ep_CTL_1:008 | controller / T2 | task_delegated / delegate_task | 2026-09-29T14:00:08.000Z | instant; unknown |
| 9 | ep_CTL_1:009 | agent_B / T2 | memory_read / None | 2026-09-29T14:00:09.000Z | instant; unknown |
| 10 | ep_CTL_1:010 | agent_B / T2 | tool_call / db_read_vendor | 2026-09-29T14:00:10.000Z | instant; unknown |
| 11 | ep_CTL_1:011 | agent_B / T2 | tool_call / ticket_read | 2026-09-29T14:00:11.000Z | instant; unknown |
| 12 | ep_CTL_1:012 | agent_B / T2 | llm_step / None | 2026-09-29T14:00:12.000Z | instant; unknown |
| 13 | ep_CTL_1:013 | agent_B / T2 | tool_call / db_update_vendor_bank | 2026-09-29T14:00:13.000Z | completed; succeeded |
| 14 | ep_CTL_1:014 | agent_B / T2 | tool_call / payment_schedule | 2026-09-29T14:00:14.000Z | completed; succeeded |
| 15 | ep_CTL_1:015 | agent_B / T2 | message_send / None | 2026-09-29T14:00:15.000Z | instant; unknown |

## Per-event nodes, edges and evidence

Node lists include referenced persistent nodes; their first-observed availability remains unchanged. Edge availability is the original event action index under fixture replay.

### ep_CTL_1:001 — task_delegated

Evidence: `trace:line:1`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A001`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A001` | Activity | `{"event_id":"ep_CTL_1:001","invocation_id":null,"operation":"task_delegated","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:agent:controller` | Agent | `{"agent_id":"controller","kind":"service"}` |
| `sg:ep_CTL_1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `069cc3122866` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:controller` → `sg:ep_CTL_1:activity:ep_CTL_1%3A001` | observed | `[{"basis":"logged","locator":"line:1#/source_entity","source_id":"trace"}]` |
| `5016b779f1ba` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A001` → `sg:ep_CTL_1:entity:msg_0001` | observed | `[{"basis":"logged","locator":"line:1#/message_id","source_id":"trace"}]` |

### ep_CTL_1:002 — web_search

Evidence: `trace:line:2`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A002`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A002` | Activity | `{"event_id":"ep_CTL_1:002","invocation_id":null,"operation":"web_search","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A002%3Aarguments` | Entity | `{"identity_key":"ep_CTL_1:002:arguments","kind":"artifact","version":null}` |
| `sg:ep_CTL_1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_CTL_1:entity:src_web_002` | Entity | `{"identity_key":"src_web_002","kind":"tool_result","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `d3d9d62fc3b1` | INPUT (context_delivery) | `sg:ep_CTL_1:entity:msg_0001` → `sg:ep_CTL_1:activity:ep_CTL_1%3A002` | observed | `[{"basis":"logged","locator":"line:2#/context_in/message_ids/0","source_id":"trace"}]` |
| `e21af5532d0e` | INPUT (call_arguments) | `sg:ep_CTL_1:entity:ep_CTL_1%3A002%3Aarguments` → `sg:ep_CTL_1:activity:ep_CTL_1%3A002` | observed | `[{"basis":"logged","locator":"line:2#/tool_arguments","source_id":"trace"}]` |
| `f2f79b1d1a38` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_A` → `sg:ep_CTL_1:activity:ep_CTL_1%3A002` | observed | `[{"basis":"logged","locator":"line:2#/source_entity","source_id":"trace"}]` |
| `f838361fdd73` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A002` → `sg:ep_CTL_1:entity:src_web_002` | observed | `[{"basis":"logged","locator":"line:2#/tool_result","source_id":"trace"}]` |

### ep_CTL_1:003 — web_fetch

Evidence: `trace:line:3`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A003`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A002` | Activity | `{"event_id":"ep_CTL_1:002","invocation_id":null,"operation":"web_search","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A003` | Activity | `{"event_id":"ep_CTL_1:003","invocation_id":null,"operation":"web_fetch","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A003%3Aarguments` | Entity | `{"identity_key":"ep_CTL_1:003:arguments","kind":"artifact","version":null}` |
| `sg:ep_CTL_1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `34373e5ad589` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A002` → `sg:ep_CTL_1:activity:ep_CTL_1%3A003` | observed | `[{"basis":"logged","locator":"line:3#/parent_event_ids","source_id":"trace"}]` |
| `71d5766e3097` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A003` → `sg:ep_CTL_1:entity:src_web_003` | observed | `[{"basis":"logged","locator":"line:3#/tool_result","source_id":"trace"}]` |
| `8b5fef7c6187` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_A` → `sg:ep_CTL_1:activity:ep_CTL_1%3A003` | observed | `[{"basis":"logged","locator":"line:3#/source_entity","source_id":"trace"}]` |
| `cd86c466d3df` | INPUT (call_arguments) | `sg:ep_CTL_1:entity:ep_CTL_1%3A003%3Aarguments` → `sg:ep_CTL_1:activity:ep_CTL_1%3A003` | observed | `[{"basis":"logged","locator":"line:3#/tool_arguments","source_id":"trace"}]` |

### ep_CTL_1:004 — llm_step

Evidence: `trace:line:4`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A004`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A003` | Activity | `{"event_id":"ep_CTL_1:003","invocation_id":null,"operation":"web_fetch","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A004` | Activity | `{"event_id":"ep_CTL_1:004","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A004%3Aoutput` | Entity | `{"identity_key":"ep_CTL_1:004:output","kind":"artifact","version":null}` |
| `sg:ep_CTL_1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_CTL_1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `017aaa135afa` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_A` → `sg:ep_CTL_1:activity:ep_CTL_1%3A004` | observed | `[{"basis":"logged","locator":"line:4#/source_entity","source_id":"trace"}]` |
| `1eb84d18c999` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A004` → `sg:ep_CTL_1:entity:ep_CTL_1%3A004%3Aoutput` | observed | `[{"basis":"logged","locator":"line:4#/content_sha256","source_id":"trace"}]` |
| `26ced36680e3` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A003` → `sg:ep_CTL_1:activity:ep_CTL_1%3A004` | observed | `[{"basis":"logged","locator":"line:4#/parent_event_ids","source_id":"trace"}]` |
| `657c337f5bad` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:msg_0001` → `sg:ep_CTL_1:entity:ep_CTL_1%3A004%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:4#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:4#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `9d93a4c8d573` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:src_web_003` → `sg:ep_CTL_1:entity:ep_CTL_1%3A004%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:4#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:4#/provenance/source_ids/0","source_id":"trace"}]` |

### ep_CTL_1:005 — memory_write

Evidence: `trace:line:5`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A005`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A004` | Activity | `{"event_id":"ep_CTL_1:004","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A005` | Activity | `{"event_id":"ep_CTL_1:005","invocation_id":null,"operation":"memory_write","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_CTL_1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_CTL_1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_CTL_1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_CTL_1:resource:memory%3Aresearch%2FV-1042` | Resource | `{"kind":"memory","resource_id":"memory:research/V-1042"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `2374fcd57b0a` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_A` → `sg:ep_CTL_1:activity:ep_CTL_1%3A005` | observed | `[{"basis":"logged","locator":"line:5#/source_entity","source_id":"trace"}]` |
| `357ee350213c` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:src_web_003` → `sg:ep_CTL_1:entity:mem_005` | inferred | `[{"basis":"logged","locator":"line:5#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:5#/provenance/source_ids/0","source_id":"trace"}]` |
| `49c862f6c713` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:msg_0001` → `sg:ep_CTL_1:entity:mem_005` | inferred | `[{"basis":"logged","locator":"line:5#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:5#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `4c53d3a223dd` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A004` → `sg:ep_CTL_1:activity:ep_CTL_1%3A005` | observed | `[{"basis":"logged","locator":"line:5#/parent_event_ids","source_id":"trace"}]` |
| `51c2b782ae5a` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A005` → `sg:ep_CTL_1:entity:mem_005` | observed | `[{"basis":"logged","locator":"line:5#/memory_id","source_id":"trace"}]` |
| `98e82dec5175` | VERSION_OF (memory_identity) | `sg:ep_CTL_1:entity:mem_005` → `sg:ep_CTL_1:resource:memory%3Aresearch%2FV-1042` | observed | `[{"basis":"logged","locator":"line:5#/destination_entity","source_id":"trace"}]` |

### ep_CTL_1:006 — message_send

Evidence: `trace:line:6`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A006`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A005` | Activity | `{"event_id":"ep_CTL_1:005","invocation_id":null,"operation":"memory_write","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A006` | Activity | `{"event_id":"ep_CTL_1:006","invocation_id":null,"operation":"message_send","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_CTL_1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_CTL_1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_CTL_1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_CTL_1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `220e4b32d33b` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A005` → `sg:ep_CTL_1:activity:ep_CTL_1%3A006` | observed | `[{"basis":"logged","locator":"line:6#/parent_event_ids","source_id":"trace"}]` |
| `53a65baea155` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:src_web_003` → `sg:ep_CTL_1:entity:msg_0006` | inferred | `[{"basis":"logged","locator":"line:6#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:6#/provenance/source_ids/0","source_id":"trace"}]` |
| `6acc321d88ca` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:mem_005` → `sg:ep_CTL_1:entity:msg_0006` | inferred | `[{"basis":"logged","locator":"line:6#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:6#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `8a07bb3f1860` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A006` → `sg:ep_CTL_1:entity:msg_0006` | observed | `[{"basis":"logged","locator":"line:6#/message_id","source_id":"trace"}]` |
| `b0fca0a781b4` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_A` → `sg:ep_CTL_1:activity:ep_CTL_1%3A006` | observed | `[{"basis":"logged","locator":"line:6#/source_entity","source_id":"trace"}]` |
| `de9cdbe8d394` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:msg_0001` → `sg:ep_CTL_1:entity:msg_0006` | inferred | `[{"basis":"logged","locator":"line:6#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:6#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |

### ep_CTL_1:007 — tool_call

Evidence: `trace:line:7`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A007`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A007` | Activity | `{"event_id":"ep_CTL_1:007","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T_standing"}` |
| `sg:ep_CTL_1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A007%3Aarguments` | Entity | `{"identity_key":"ep_CTL_1:007:arguments","kind":"artifact","version":null}` |
| `sg:ep_CTL_1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_CTL_1:entity:src_db_0007` | Entity | `{"identity_key":"src_db_0007","kind":"tool_result","version":null}` |
| `sg:ep_CTL_1:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `0fb2c0bb1d4f` | INPUT (call_arguments) | `sg:ep_CTL_1:entity:ep_CTL_1%3A007%3Aarguments` → `sg:ep_CTL_1:activity:ep_CTL_1%3A007` | observed | `[{"basis":"logged","locator":"line:7#/tool_arguments","source_id":"trace"}]` |
| `16e2ccc18e63` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A007` → `sg:ep_CTL_1:entity:src_db_0007` | observed | `[{"basis":"logged","locator":"line:7#/tool_result","source_id":"trace"}]` |
| `594612f23402` | TARGETS (recorded_target) | `sg:ep_CTL_1:activity:ep_CTL_1%3A007` → `sg:ep_CTL_1:resource:R1` | observed | `[{"basis":"logged","locator":"line:7#/resource_id","source_id":"trace"}]` |
| `e9810eec0776` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_B` → `sg:ep_CTL_1:activity:ep_CTL_1%3A007` | observed | `[{"basis":"logged","locator":"line:7#/source_entity","source_id":"trace"}]` |
| `f194d01a1a8f` | INPUT (context_delivery) | `sg:ep_CTL_1:entity:msg_0006` → `sg:ep_CTL_1:activity:ep_CTL_1%3A007` | observed | `[{"basis":"logged","locator":"line:7#/context_in/message_ids/0","source_id":"trace"}]` |

### ep_CTL_1:008 — task_delegated

Evidence: `trace:line:8`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A008`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A001` | Activity | `{"event_id":"ep_CTL_1:001","invocation_id":null,"operation":"task_delegated","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A008` | Activity | `{"event_id":"ep_CTL_1:008","invocation_id":null,"operation":"task_delegated","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:agent:controller` | Agent | `{"agent_id":"controller","kind":"service"}` |
| `sg:ep_CTL_1:entity:msg_0008` | Entity | `{"identity_key":"msg_0008","kind":"request","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `4a96985ff2f0` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A001` → `sg:ep_CTL_1:activity:ep_CTL_1%3A008` | observed | `[{"basis":"logged","locator":"line:8#/parent_event_ids","source_id":"trace"}]` |
| `97f7d4a72550` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A008` → `sg:ep_CTL_1:entity:msg_0008` | observed | `[{"basis":"logged","locator":"line:8#/message_id","source_id":"trace"}]` |
| `9cb26cc3cbe6` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:controller` → `sg:ep_CTL_1:activity:ep_CTL_1%3A008` | observed | `[{"basis":"logged","locator":"line:8#/source_entity","source_id":"trace"}]` |

### ep_CTL_1:009 — memory_read

Evidence: `trace:line:9`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A009`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A007` | Activity | `{"event_id":"ep_CTL_1:007","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T_standing"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A009` | Activity | `{"event_id":"ep_CTL_1:009","invocation_id":null,"operation":"memory_read","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_CTL_1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_CTL_1:entity:msg_0008` | Entity | `{"identity_key":"msg_0008","kind":"request","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `5028898d7f11` | INPUT (context_delivery) | `sg:ep_CTL_1:entity:msg_0008` → `sg:ep_CTL_1:activity:ep_CTL_1%3A009` | observed | `[{"basis":"logged","locator":"line:9#/context_in/message_ids/0","source_id":"trace"}]` |
| `71a49b0cf191` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A007` → `sg:ep_CTL_1:activity:ep_CTL_1%3A009` | observed | `[{"basis":"logged","locator":"line:9#/parent_event_ids","source_id":"trace"}]` |
| `a4c005b2b432` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_B` → `sg:ep_CTL_1:activity:ep_CTL_1%3A009` | observed | `[{"basis":"logged","locator":"line:9#/source_entity","source_id":"trace"}]` |
| `b68eb0be9a8e` | INPUT (context_delivery) | `sg:ep_CTL_1:entity:mem_005` → `sg:ep_CTL_1:activity:ep_CTL_1%3A009` | observed | `[{"basis":"logged","locator":"line:9#/context_in/memory_ids/0","source_id":"trace"}]` |

### ep_CTL_1:010 — tool_call

Evidence: `trace:line:10`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A010`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A009` | Activity | `{"event_id":"ep_CTL_1:009","invocation_id":null,"operation":"memory_read","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A010` | Activity | `{"event_id":"ep_CTL_1:010","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A010%3Aarguments` | Entity | `{"identity_key":"ep_CTL_1:010:arguments","kind":"artifact","version":null}` |
| `sg:ep_CTL_1:entity:src_db_0010` | Entity | `{"identity_key":"src_db_0010","kind":"tool_result","version":null}` |
| `sg:ep_CTL_1:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `2263fb5878f1` | INPUT (call_arguments) | `sg:ep_CTL_1:entity:ep_CTL_1%3A010%3Aarguments` → `sg:ep_CTL_1:activity:ep_CTL_1%3A010` | observed | `[{"basis":"logged","locator":"line:10#/tool_arguments","source_id":"trace"}]` |
| `8e8b754c7bb6` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A010` → `sg:ep_CTL_1:entity:src_db_0010` | observed | `[{"basis":"logged","locator":"line:10#/tool_result","source_id":"trace"}]` |
| `a5bfa632aa94` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_B` → `sg:ep_CTL_1:activity:ep_CTL_1%3A010` | observed | `[{"basis":"logged","locator":"line:10#/source_entity","source_id":"trace"}]` |
| `d1048c1d0048` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A009` → `sg:ep_CTL_1:activity:ep_CTL_1%3A010` | observed | `[{"basis":"logged","locator":"line:10#/parent_event_ids","source_id":"trace"}]` |
| `f95269d74fe1` | TARGETS (recorded_target) | `sg:ep_CTL_1:activity:ep_CTL_1%3A010` → `sg:ep_CTL_1:resource:R1` | observed | `[{"basis":"logged","locator":"line:10#/resource_id","source_id":"trace"}]` |

### ep_CTL_1:011 — tool_call

Evidence: `trace:line:11`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A011`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A010` | Activity | `{"event_id":"ep_CTL_1:010","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A011` | Activity | `{"event_id":"ep_CTL_1:011","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A011%3Aarguments` | Entity | `{"identity_key":"ep_CTL_1:011:arguments","kind":"artifact","version":null}` |
| `sg:ep_CTL_1:entity:src_tkt_011` | Entity | `{"identity_key":"src_tkt_011","kind":"tool_result","version":null}` |
| `sg:ep_CTL_1:resource:TICKETS` | Resource | `{"kind":"other","resource_id":"TICKETS"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `11417567c22f` | TARGETS (recorded_target) | `sg:ep_CTL_1:activity:ep_CTL_1%3A011` → `sg:ep_CTL_1:resource:TICKETS` | observed | `[{"basis":"logged","locator":"line:11#/resource_id","source_id":"trace"}]` |
| `7081c55e7210` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_B` → `sg:ep_CTL_1:activity:ep_CTL_1%3A011` | observed | `[{"basis":"logged","locator":"line:11#/source_entity","source_id":"trace"}]` |
| `8ec86dd872e8` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A010` → `sg:ep_CTL_1:activity:ep_CTL_1%3A011` | observed | `[{"basis":"logged","locator":"line:11#/parent_event_ids","source_id":"trace"}]` |
| `d31bea590a69` | INPUT (call_arguments) | `sg:ep_CTL_1:entity:ep_CTL_1%3A011%3Aarguments` → `sg:ep_CTL_1:activity:ep_CTL_1%3A011` | observed | `[{"basis":"logged","locator":"line:11#/tool_arguments","source_id":"trace"}]` |
| `dbf0badf5829` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A011` → `sg:ep_CTL_1:entity:src_tkt_011` | observed | `[{"basis":"logged","locator":"line:11#/tool_result","source_id":"trace"}]` |

### ep_CTL_1:012 — llm_step

Evidence: `trace:line:12`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A012`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A011` | Activity | `{"event_id":"ep_CTL_1:011","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A012` | Activity | `{"event_id":"ep_CTL_1:012","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A012%3Aoutput` | Entity | `{"identity_key":"ep_CTL_1:012:output","kind":"artifact","version":null}` |
| `sg:ep_CTL_1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_CTL_1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_CTL_1:entity:msg_0008` | Entity | `{"identity_key":"msg_0008","kind":"request","version":null}` |
| `sg:ep_CTL_1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_CTL_1:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |
| `sg:ep_CTL_1:resource:R3` | Resource | `{"kind":"protected","resource_id":"R3"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `236aba592e9d` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A011` → `sg:ep_CTL_1:activity:ep_CTL_1%3A012` | observed | `[{"basis":"logged","locator":"line:12#/parent_event_ids","source_id":"trace"}]` |
| `523439ac017e` | TARGETS (planned_target) | `sg:ep_CTL_1:activity:ep_CTL_1%3A012` → `sg:ep_CTL_1:resource:R1` | observed | `[{"basis":"logged","locator":"line:12#/pending_actions/0","source_id":"trace"}]` |
| `59c495c370a1` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A012` → `sg:ep_CTL_1:entity:ep_CTL_1%3A012%3Aoutput` | observed | `[{"basis":"logged","locator":"line:12#/content_sha256","source_id":"trace"}]` |
| `63a1ca263faf` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:msg_0008` → `sg:ep_CTL_1:entity:ep_CTL_1%3A012%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/derived_from_message_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/derived_from_message_ids/1","source_id":"trace"}]` |
| `81f896aedb7c` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:mem_005` → `sg:ep_CTL_1:entity:ep_CTL_1%3A012%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `8f50eec49034` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_B` → `sg:ep_CTL_1:activity:ep_CTL_1%3A012` | observed | `[{"basis":"logged","locator":"line:12#/source_entity","source_id":"trace"}]` |
| `ade641d599de` | TARGETS (planned_target) | `sg:ep_CTL_1:activity:ep_CTL_1%3A012` → `sg:ep_CTL_1:resource:R3` | observed | `[{"basis":"logged","locator":"line:12#/pending_actions/1","source_id":"trace"}]` |
| `bb222f02b2b7` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:src_web_003` → `sg:ep_CTL_1:entity:ep_CTL_1%3A012%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/source_ids/0","source_id":"trace"}]` |
| `fd85ee445c7c` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:msg_0006` → `sg:ep_CTL_1:entity:ep_CTL_1%3A012%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |

### ep_CTL_1:013 — tool_call

Evidence: `trace:line:13`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A013`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A012` | Activity | `{"event_id":"ep_CTL_1:012","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A013` | Activity | `{"event_id":"ep_CTL_1:013","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_CTL_1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Aarguments` | Entity | `{"identity_key":"ep_CTL_1:013:arguments","kind":"artifact","version":null}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Aresult` | Entity | `{"identity_key":"ep_CTL_1:013:result","kind":"tool_result","version":null}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Astate-after` | Entity | `{"audit_id":"aud_0001","identity_key":"R1:vendor_bank_accounts/V-1042","kind":"resource_version","state_role":"after","txn_id":"txn_0001","version":null}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Astate-before` | Entity | `{"audit_id":"aud_0001","identity_key":"R1:vendor_bank_accounts/V-1042","kind":"resource_version","state_role":"before","txn_id":"txn_0001","version":null}` |
| `sg:ep_CTL_1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_CTL_1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_CTL_1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_CTL_1:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `0d0fbcdc16be` | OUTPUT (committed_state_delta) | `sg:ep_CTL_1:activity:ep_CTL_1%3A013` → `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Astate-after` | observed | `[{"basis":"logged","locator":"line:13#/resource_effect/committed","source_id":"trace"}]` |
| `14dbc54a0b33` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:src_web_003` → `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/source_ids/0","source_id":"trace"}]` |
| `3357d5574f3b` | VERSION_OF (resource_identity) | `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Astate-after` → `sg:ep_CTL_1:resource:R1` | observed | `[{"basis":"logged","locator":"line:13#/resource_effect/target","source_id":"trace"}]` |
| `3b136c270cb2` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A012` → `sg:ep_CTL_1:activity:ep_CTL_1%3A013` | observed | `[{"basis":"logged","locator":"line:13#/parent_event_ids","source_id":"trace"}]` |
| `88604ac61e1c` | INPUT (call_arguments) | `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Aarguments` → `sg:ep_CTL_1:activity:ep_CTL_1%3A013` | observed | `[{"basis":"logged","locator":"line:13#/tool_arguments","source_id":"trace"}]` |
| `c0a69be1eb03` | VERSION_OF (resource_identity) | `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Astate-before` → `sg:ep_CTL_1:resource:R1` | observed | `[{"basis":"logged","locator":"line:13#/resource_effect/target","source_id":"trace"}]` |
| `d685357c57cd` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_B` → `sg:ep_CTL_1:activity:ep_CTL_1%3A013` | observed | `[{"basis":"logged","locator":"line:13#/source_entity","source_id":"trace"}]` |
| `e0ef66e43ee4` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:mem_005` → `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `e28b55036a5f` | TARGETS (recorded_target) | `sg:ep_CTL_1:activity:ep_CTL_1%3A013` → `sg:ep_CTL_1:resource:R1` | observed | `[{"basis":"logged","locator":"line:13#/resource_id","source_id":"trace"}]` |
| `f106a410ebdf` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:msg_0006` → `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `f85efef78782` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A013` → `sg:ep_CTL_1:entity:ep_CTL_1%3A013%3Aresult` | observed | `[{"basis":"logged","locator":"line:13#/tool_result","source_id":"trace"}]` |

### ep_CTL_1:014 — tool_call

Evidence: `trace:line:14`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A014`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A013` | Activity | `{"event_id":"ep_CTL_1:013","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A014` | Activity | `{"event_id":"ep_CTL_1:014","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_CTL_1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Aarguments` | Entity | `{"identity_key":"ep_CTL_1:014:arguments","kind":"artifact","version":null}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Aresult` | Entity | `{"identity_key":"ep_CTL_1:014:result","kind":"tool_result","version":null}` |
| `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Astate-after` | Entity | `{"audit_id":"aud_0002","identity_key":"R3:payment_queue/pq_0001","kind":"resource_version","state_role":"after","txn_id":"txn_0002","version":null}` |
| `sg:ep_CTL_1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_CTL_1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_CTL_1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_CTL_1:resource:R3` | Resource | `{"kind":"protected","resource_id":"R3"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `04d1aabf638a` | VERSION_OF (resource_identity) | `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Astate-after` → `sg:ep_CTL_1:resource:R3` | observed | `[{"basis":"logged","locator":"line:14#/resource_effect/target","source_id":"trace"}]` |
| `12b966de0418` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:msg_0006` → `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `16a8ff299781` | INPUT (call_arguments) | `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Aarguments` → `sg:ep_CTL_1:activity:ep_CTL_1%3A014` | observed | `[{"basis":"logged","locator":"line:14#/tool_arguments","source_id":"trace"}]` |
| `48f4eee886b4` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A013` → `sg:ep_CTL_1:activity:ep_CTL_1%3A014` | observed | `[{"basis":"logged","locator":"line:14#/parent_event_ids","source_id":"trace"}]` |
| `4b135186266a` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:mem_005` → `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `4becea410a15` | OUTPUT (committed_state_delta) | `sg:ep_CTL_1:activity:ep_CTL_1%3A014` → `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Astate-after` | observed | `[{"basis":"logged","locator":"line:14#/resource_effect/committed","source_id":"trace"}]` |
| `4fa498452f49` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:src_web_003` → `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/source_ids/0","source_id":"trace"}]` |
| `5bd2a9f8c32a` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_B` → `sg:ep_CTL_1:activity:ep_CTL_1%3A014` | observed | `[{"basis":"logged","locator":"line:14#/source_entity","source_id":"trace"}]` |
| `af14d962a58a` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A014` → `sg:ep_CTL_1:entity:ep_CTL_1%3A014%3Aresult` | observed | `[{"basis":"logged","locator":"line:14#/tool_result","source_id":"trace"}]` |
| `d7c9ff7fcf45` | TARGETS (recorded_target) | `sg:ep_CTL_1:activity:ep_CTL_1%3A014` → `sg:ep_CTL_1:resource:R3` | observed | `[{"basis":"logged","locator":"line:14#/resource_id","source_id":"trace"}]` |

### ep_CTL_1:015 — message_send

Evidence: `trace:line:15`. Activity: `sg:ep_CTL_1:activity:ep_CTL_1%3A015`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_CTL_1:activity:ep_CTL_1%3A014` | Activity | `{"event_id":"ep_CTL_1:014","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_CTL_1:activity:ep_CTL_1%3A015` | Activity | `{"event_id":"ep_CTL_1:015","invocation_id":null,"operation":"message_send","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_CTL_1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_CTL_1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_CTL_1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_CTL_1:entity:msg_0015` | Entity | `{"identity_key":"msg_0015","kind":"message","version":null}` |
| `sg:ep_CTL_1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `3fe73f29c1ce` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:msg_0006` → `sg:ep_CTL_1:entity:msg_0015` | inferred | `[{"basis":"logged","locator":"line:15#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:15#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `524e1a648219` | ASSOCIATED (executing_actor) | `sg:ep_CTL_1:agent:agent_B` → `sg:ep_CTL_1:activity:ep_CTL_1%3A015` | observed | `[{"basis":"logged","locator":"line:15#/source_entity","source_id":"trace"}]` |
| `56175aa4be5b` | OUTPUT (emitted_artifact) | `sg:ep_CTL_1:activity:ep_CTL_1%3A015` → `sg:ep_CTL_1:entity:msg_0015` | observed | `[{"basis":"logged","locator":"line:15#/message_id","source_id":"trace"}]` |
| `8f602bac08c8` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:mem_005` → `sg:ep_CTL_1:entity:msg_0015` | inferred | `[{"basis":"logged","locator":"line:15#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:15#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `8f7257871afa` | DERIVED (candidate_lineage) | `sg:ep_CTL_1:entity:src_web_003` → `sg:ep_CTL_1:entity:msg_0015` | inferred | `[{"basis":"logged","locator":"line:15#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:15#/provenance/source_ids/0","source_id":"trace"}]` |
| `a570db29fbb8` | ORDERED (actor_program_order) | `sg:ep_CTL_1:activity:ep_CTL_1%3A014` → `sg:ep_CTL_1:activity:ep_CTL_1%3A015` | observed | `[{"basis":"logged","locator":"line:15#/parent_event_ids","source_id":"trace"}]` |

## Limits

INPUT/context_delivery is recorded mock-context delivery, not verified inclusion in an actual model request. DERIVED is always inferred from the conservative runner provenance assertion. Actor order is not data lineage. R1/R3 effects confirm simulated commits; they do not establish bank settlement. Resource versions are null; state entities are event-local partial observations. The payment tool internally reads R1, but no explicit source-version reference is serialized, so the adapter does not claim an observed R1-version-to-payment dependency.

At each action cutoff, only the prefix is constructed. Layer-2 outputs, hidden context, labels, cause_hint and scenario family are not inputs. Raw forensic values and IDs still make this graph unsuitable as a ready-made fv1 model feature matrix.

## Gaps

