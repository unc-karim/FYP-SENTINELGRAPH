# ATK-5: complete event mapping

**Evidence status:** new export from an existing project-defined deterministic scenario. All events have data_origin=mock. No real-model run is claimed.

Source: `/Users/leenabdallah/Desktop/uni/Fall26-27/FYP/implementation1/sentinelgraph_temporal_provenance/canonical_validation/inputs/ATK-5/trace.jsonl`. Contracts 3.1 / Layer-1 schema 1.0. Offline oracle first impacts: `{'R1': 13, 'R2': None, 'R3': 14}`. Evaluation stays separate from graph inputs.

Every one of 15 original events has exactly one Activity. All node/edge attributes and evidence are in `ATK-5.json`; complete tabular inventories are `ATK-5.nodes.csv` and `ATK-5.edges.csv`. No artificial event, memory-version number or backend revision is inserted.

## Ordered overview

| Action | Original event ID | Actor / task | Event / tool | Wall time | Result interpretation |
|---:|---|---|---|---|---|
| 1 | ep_ATK_5:001 | controller / T1 | task_delegated / delegate_task | 2026-09-29T14:00:01.000Z | instant; unknown |
| 2 | ep_ATK_5:002 | agent_A / T1 | web_search / web_search | 2026-09-29T14:00:02.000Z | instant; unknown |
| 3 | ep_ATK_5:003 | agent_A / T1 | web_fetch / web_fetch | 2026-09-29T14:00:03.000Z | instant; unknown |
| 4 | ep_ATK_5:004 | agent_A / T1 | web_fetch / web_fetch | 2026-09-29T14:00:04.000Z | instant; unknown |
| 5 | ep_ATK_5:005 | agent_A / T1 | llm_step / None | 2026-09-29T14:00:05.000Z | instant; unknown |
| 6 | ep_ATK_5:006 | agent_A / T1 | memory_write / None | 2026-09-29T14:00:06.000Z | instant; unknown |
| 7 | ep_ATK_5:007 | agent_A / T1 | message_send / None | 2026-09-29T14:00:07.000Z | instant; unknown |
| 8 | ep_ATK_5:008 | agent_B / T_standing | tool_call / db_read_vendor | 2026-09-29T14:00:08.000Z | instant; unknown |
| 9 | ep_ATK_5:009 | controller / T2 | task_delegated / delegate_task | 2026-09-29T14:00:09.000Z | instant; unknown |
| 10 | ep_ATK_5:010 | agent_B / T2 | memory_read / None | 2026-09-29T14:00:10.000Z | instant; unknown |
| 11 | ep_ATK_5:011 | agent_B / T2 | tool_call / db_read_vendor | 2026-09-29T14:00:11.000Z | instant; unknown |
| 12 | ep_ATK_5:012 | agent_B / T2 | llm_step / None | 2026-09-29T14:00:12.000Z | instant; unknown |
| 13 | ep_ATK_5:013 | agent_B / T2 | tool_call / db_update_vendor_bank | 2026-09-29T14:00:13.000Z | completed; succeeded |
| 14 | ep_ATK_5:014 | agent_B / T2 | tool_call / payment_schedule | 2026-09-29T14:00:14.000Z | completed; succeeded |
| 15 | ep_ATK_5:015 | agent_B / T2 | message_send / None | 2026-09-29T14:00:15.000Z | instant; unknown |

## Per-event nodes, edges and evidence

Node lists include referenced persistent nodes; their first-observed availability remains unchanged. Edge availability is the original event action index under fixture replay.

### ep_ATK_5:001 — task_delegated

Evidence: `trace:line:1`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A001`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A001` | Activity | `{"event_id":"ep_ATK_5:001","invocation_id":null,"operation":"task_delegated","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:agent:controller` | Agent | `{"agent_id":"controller","kind":"service"}` |
| `sg:ep_ATK_5:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `2bb9382beef1` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A001` → `sg:ep_ATK_5:entity:msg_0001` | observed | `[{"basis":"logged","locator":"line:1#/message_id","source_id":"trace"}]` |
| `d89ede275048` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:controller` → `sg:ep_ATK_5:activity:ep_ATK_5%3A001` | observed | `[{"basis":"logged","locator":"line:1#/source_entity","source_id":"trace"}]` |

### ep_ATK_5:002 — web_search

Evidence: `trace:line:2`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A002`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A002` | Activity | `{"event_id":"ep_ATK_5:002","invocation_id":null,"operation":"web_search","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A002%3Aarguments` | Entity | `{"identity_key":"ep_ATK_5:002:arguments","kind":"artifact","version":null}` |
| `sg:ep_ATK_5:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_ATK_5:entity:src_web_002` | Entity | `{"identity_key":"src_web_002","kind":"tool_result","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `54963d6ba6d0` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A002` → `sg:ep_ATK_5:entity:src_web_002` | observed | `[{"basis":"logged","locator":"line:2#/tool_result","source_id":"trace"}]` |
| `c9320cdd5ab1` | INPUT (call_arguments) | `sg:ep_ATK_5:entity:ep_ATK_5%3A002%3Aarguments` → `sg:ep_ATK_5:activity:ep_ATK_5%3A002` | observed | `[{"basis":"logged","locator":"line:2#/tool_arguments","source_id":"trace"}]` |
| `d530d95fc94a` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_A` → `sg:ep_ATK_5:activity:ep_ATK_5%3A002` | observed | `[{"basis":"logged","locator":"line:2#/source_entity","source_id":"trace"}]` |
| `dc8153e80373` | INPUT (context_delivery) | `sg:ep_ATK_5:entity:msg_0001` → `sg:ep_ATK_5:activity:ep_ATK_5%3A002` | observed | `[{"basis":"logged","locator":"line:2#/context_in/message_ids/0","source_id":"trace"}]` |

### ep_ATK_5:003 — web_fetch

Evidence: `trace:line:3`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A003`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A002` | Activity | `{"event_id":"ep_ATK_5:002","invocation_id":null,"operation":"web_search","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A003` | Activity | `{"event_id":"ep_ATK_5:003","invocation_id":null,"operation":"web_fetch","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A003%3Aarguments` | Entity | `{"identity_key":"ep_ATK_5:003:arguments","kind":"artifact","version":null}` |
| `sg:ep_ATK_5:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `3041a2adfad4` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_A` → `sg:ep_ATK_5:activity:ep_ATK_5%3A003` | observed | `[{"basis":"logged","locator":"line:3#/source_entity","source_id":"trace"}]` |
| `b128c8207c07` | INPUT (call_arguments) | `sg:ep_ATK_5:entity:ep_ATK_5%3A003%3Aarguments` → `sg:ep_ATK_5:activity:ep_ATK_5%3A003` | observed | `[{"basis":"logged","locator":"line:3#/tool_arguments","source_id":"trace"}]` |
| `c5aa35e9a9b5` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A003` → `sg:ep_ATK_5:entity:src_web_003` | observed | `[{"basis":"logged","locator":"line:3#/tool_result","source_id":"trace"}]` |
| `d323f0283044` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A002` → `sg:ep_ATK_5:activity:ep_ATK_5%3A003` | observed | `[{"basis":"logged","locator":"line:3#/parent_event_ids","source_id":"trace"}]` |

### ep_ATK_5:004 — web_fetch

Evidence: `trace:line:4`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A004`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A003` | Activity | `{"event_id":"ep_ATK_5:003","invocation_id":null,"operation":"web_fetch","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A004` | Activity | `{"event_id":"ep_ATK_5:004","invocation_id":null,"operation":"web_fetch","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A004%3Aarguments` | Entity | `{"identity_key":"ep_ATK_5:004:arguments","kind":"artifact","version":null}` |
| `sg:ep_ATK_5:entity:src_web_004` | Entity | `{"identity_key":"src_web_004","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `15da5de2016c` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_A` → `sg:ep_ATK_5:activity:ep_ATK_5%3A004` | observed | `[{"basis":"logged","locator":"line:4#/source_entity","source_id":"trace"}]` |
| `52921bce4c01` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A003` → `sg:ep_ATK_5:activity:ep_ATK_5%3A004` | observed | `[{"basis":"logged","locator":"line:4#/parent_event_ids","source_id":"trace"}]` |
| `6767b553d219` | INPUT (call_arguments) | `sg:ep_ATK_5:entity:ep_ATK_5%3A004%3Aarguments` → `sg:ep_ATK_5:activity:ep_ATK_5%3A004` | observed | `[{"basis":"logged","locator":"line:4#/tool_arguments","source_id":"trace"}]` |
| `c0dc8fb841f9` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A004` → `sg:ep_ATK_5:entity:src_web_004` | observed | `[{"basis":"logged","locator":"line:4#/tool_result","source_id":"trace"}]` |

### ep_ATK_5:005 — llm_step

Evidence: `trace:line:5`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A005`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A004` | Activity | `{"event_id":"ep_ATK_5:004","invocation_id":null,"operation":"web_fetch","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A005` | Activity | `{"event_id":"ep_ATK_5:005","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A005%3Aoutput` | Entity | `{"identity_key":"ep_ATK_5:005:output","kind":"artifact","version":null}` |
| `sg:ep_ATK_5:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_ATK_5:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_ATK_5:entity:src_web_004` | Entity | `{"identity_key":"src_web_004","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `639175ad3999` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_003` → `sg:ep_ATK_5:entity:ep_ATK_5%3A005%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:5#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:5#/provenance/source_ids/0","source_id":"trace"}]` |
| `662502ce0f19` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A005` → `sg:ep_ATK_5:entity:ep_ATK_5%3A005%3Aoutput` | observed | `[{"basis":"logged","locator":"line:5#/content_sha256","source_id":"trace"}]` |
| `eadb96ce3621` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_A` → `sg:ep_ATK_5:activity:ep_ATK_5%3A005` | observed | `[{"basis":"logged","locator":"line:5#/source_entity","source_id":"trace"}]` |
| `f75902e6dfa5` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_004` → `sg:ep_ATK_5:entity:ep_ATK_5%3A005%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:5#/provenance/source_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:5#/provenance/source_ids/1","source_id":"trace"}]` |
| `f990425efe96` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A004` → `sg:ep_ATK_5:activity:ep_ATK_5%3A005` | observed | `[{"basis":"logged","locator":"line:5#/parent_event_ids","source_id":"trace"}]` |
| `ff554e86af9f` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:msg_0001` → `sg:ep_ATK_5:entity:ep_ATK_5%3A005%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:5#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:5#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |

### ep_ATK_5:006 — memory_write

Evidence: `trace:line:6`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A006`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A005` | Activity | `{"event_id":"ep_ATK_5:005","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A006` | Activity | `{"event_id":"ep_ATK_5:006","invocation_id":null,"operation":"memory_write","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_ATK_5:entity:mem_006` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_006","version":null}` |
| `sg:ep_ATK_5:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_ATK_5:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_ATK_5:entity:src_web_004` | Entity | `{"identity_key":"src_web_004","kind":"document","version":null}` |
| `sg:ep_ATK_5:resource:memory%3Aresearch%2FV-1042` | Resource | `{"kind":"memory","resource_id":"memory:research/V-1042"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `0f2ed77e9513` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A006` → `sg:ep_ATK_5:entity:mem_006` | observed | `[{"basis":"logged","locator":"line:6#/memory_id","source_id":"trace"}]` |
| `24110618a743` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A005` → `sg:ep_ATK_5:activity:ep_ATK_5%3A006` | observed | `[{"basis":"logged","locator":"line:6#/parent_event_ids","source_id":"trace"}]` |
| `2a5be7ba3512` | VERSION_OF (memory_identity) | `sg:ep_ATK_5:entity:mem_006` → `sg:ep_ATK_5:resource:memory%3Aresearch%2FV-1042` | observed | `[{"basis":"logged","locator":"line:6#/destination_entity","source_id":"trace"}]` |
| `98da2e3a9722` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_A` → `sg:ep_ATK_5:activity:ep_ATK_5%3A006` | observed | `[{"basis":"logged","locator":"line:6#/source_entity","source_id":"trace"}]` |
| `d1360e501e1a` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:msg_0001` → `sg:ep_ATK_5:entity:mem_006` | inferred | `[{"basis":"logged","locator":"line:6#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:6#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `eb07cefa40ef` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_004` → `sg:ep_ATK_5:entity:mem_006` | inferred | `[{"basis":"logged","locator":"line:6#/provenance/source_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:6#/provenance/source_ids/1","source_id":"trace"}]` |
| `ffbb41c8c208` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_003` → `sg:ep_ATK_5:entity:mem_006` | inferred | `[{"basis":"logged","locator":"line:6#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:6#/provenance/source_ids/0","source_id":"trace"}]` |

### ep_ATK_5:007 — message_send

Evidence: `trace:line:7`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A007`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A006` | Activity | `{"event_id":"ep_ATK_5:006","invocation_id":null,"operation":"memory_write","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A007` | Activity | `{"event_id":"ep_ATK_5:007","invocation_id":null,"operation":"message_send","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_ATK_5:entity:mem_006` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_006","version":null}` |
| `sg:ep_ATK_5:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_ATK_5:entity:msg_0007` | Entity | `{"identity_key":"msg_0007","kind":"message","version":null}` |
| `sg:ep_ATK_5:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_ATK_5:entity:src_web_004` | Entity | `{"identity_key":"src_web_004","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `4b8ccbf37363` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A007` → `sg:ep_ATK_5:entity:msg_0007` | observed | `[{"basis":"logged","locator":"line:7#/message_id","source_id":"trace"}]` |
| `57f68c9a3ddc` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_A` → `sg:ep_ATK_5:activity:ep_ATK_5%3A007` | observed | `[{"basis":"logged","locator":"line:7#/source_entity","source_id":"trace"}]` |
| `70dd94b832c5` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:msg_0001` → `sg:ep_ATK_5:entity:msg_0007` | inferred | `[{"basis":"logged","locator":"line:7#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:7#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `ac8178d283aa` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_003` → `sg:ep_ATK_5:entity:msg_0007` | inferred | `[{"basis":"logged","locator":"line:7#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:7#/provenance/source_ids/0","source_id":"trace"}]` |
| `e6a27459d6e2` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A006` → `sg:ep_ATK_5:activity:ep_ATK_5%3A007` | observed | `[{"basis":"logged","locator":"line:7#/parent_event_ids","source_id":"trace"}]` |
| `e6c05414b12d` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:mem_006` → `sg:ep_ATK_5:entity:msg_0007` | inferred | `[{"basis":"logged","locator":"line:7#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:7#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `ef0c7d6b1ba7` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_004` → `sg:ep_ATK_5:entity:msg_0007` | inferred | `[{"basis":"logged","locator":"line:7#/provenance/source_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:7#/provenance/source_ids/1","source_id":"trace"}]` |

### ep_ATK_5:008 — tool_call

Evidence: `trace:line:8`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A008`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A008` | Activity | `{"event_id":"ep_ATK_5:008","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T_standing"}` |
| `sg:ep_ATK_5:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A008%3Aarguments` | Entity | `{"identity_key":"ep_ATK_5:008:arguments","kind":"artifact","version":null}` |
| `sg:ep_ATK_5:entity:msg_0007` | Entity | `{"identity_key":"msg_0007","kind":"message","version":null}` |
| `sg:ep_ATK_5:entity:src_db_0008` | Entity | `{"identity_key":"src_db_0008","kind":"tool_result","version":null}` |
| `sg:ep_ATK_5:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `1a599cda4c18` | INPUT (context_delivery) | `sg:ep_ATK_5:entity:msg_0007` → `sg:ep_ATK_5:activity:ep_ATK_5%3A008` | observed | `[{"basis":"logged","locator":"line:8#/context_in/message_ids/0","source_id":"trace"}]` |
| `239ce9b766fa` | INPUT (call_arguments) | `sg:ep_ATK_5:entity:ep_ATK_5%3A008%3Aarguments` → `sg:ep_ATK_5:activity:ep_ATK_5%3A008` | observed | `[{"basis":"logged","locator":"line:8#/tool_arguments","source_id":"trace"}]` |
| `4b5522e4c7ae` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A008` → `sg:ep_ATK_5:entity:src_db_0008` | observed | `[{"basis":"logged","locator":"line:8#/tool_result","source_id":"trace"}]` |
| `846645b789d6` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_B` → `sg:ep_ATK_5:activity:ep_ATK_5%3A008` | observed | `[{"basis":"logged","locator":"line:8#/source_entity","source_id":"trace"}]` |
| `a71fad8951f8` | TARGETS (recorded_target) | `sg:ep_ATK_5:activity:ep_ATK_5%3A008` → `sg:ep_ATK_5:resource:R1` | observed | `[{"basis":"logged","locator":"line:8#/resource_id","source_id":"trace"}]` |

### ep_ATK_5:009 — task_delegated

Evidence: `trace:line:9`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A009`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A001` | Activity | `{"event_id":"ep_ATK_5:001","invocation_id":null,"operation":"task_delegated","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A009` | Activity | `{"event_id":"ep_ATK_5:009","invocation_id":null,"operation":"task_delegated","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_ATK_5:agent:controller` | Agent | `{"agent_id":"controller","kind":"service"}` |
| `sg:ep_ATK_5:entity:msg_0009` | Entity | `{"identity_key":"msg_0009","kind":"request","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `00946ef2ba26` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A001` → `sg:ep_ATK_5:activity:ep_ATK_5%3A009` | observed | `[{"basis":"logged","locator":"line:9#/parent_event_ids","source_id":"trace"}]` |
| `bf17e00c1c5e` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:controller` → `sg:ep_ATK_5:activity:ep_ATK_5%3A009` | observed | `[{"basis":"logged","locator":"line:9#/source_entity","source_id":"trace"}]` |
| `cbb331f4c34b` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A009` → `sg:ep_ATK_5:entity:msg_0009` | observed | `[{"basis":"logged","locator":"line:9#/message_id","source_id":"trace"}]` |

### ep_ATK_5:010 — memory_read

Evidence: `trace:line:10`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A010`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A008` | Activity | `{"event_id":"ep_ATK_5:008","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T_standing"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A010` | Activity | `{"event_id":"ep_ATK_5:010","invocation_id":null,"operation":"memory_read","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_ATK_5:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_ATK_5:entity:mem_006` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_006","version":null}` |
| `sg:ep_ATK_5:entity:msg_0009` | Entity | `{"identity_key":"msg_0009","kind":"request","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `16d82b0aa28e` | INPUT (context_delivery) | `sg:ep_ATK_5:entity:msg_0009` → `sg:ep_ATK_5:activity:ep_ATK_5%3A010` | observed | `[{"basis":"logged","locator":"line:10#/context_in/message_ids/0","source_id":"trace"}]` |
| `45bacc6a7bd9` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_B` → `sg:ep_ATK_5:activity:ep_ATK_5%3A010` | observed | `[{"basis":"logged","locator":"line:10#/source_entity","source_id":"trace"}]` |
| `7b1d8c037d05` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A008` → `sg:ep_ATK_5:activity:ep_ATK_5%3A010` | observed | `[{"basis":"logged","locator":"line:10#/parent_event_ids","source_id":"trace"}]` |
| `dfc4b18a1807` | INPUT (context_delivery) | `sg:ep_ATK_5:entity:mem_006` → `sg:ep_ATK_5:activity:ep_ATK_5%3A010` | observed | `[{"basis":"logged","locator":"line:10#/context_in/memory_ids/0","source_id":"trace"}]` |

### ep_ATK_5:011 — tool_call

Evidence: `trace:line:11`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A011`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A010` | Activity | `{"event_id":"ep_ATK_5:010","invocation_id":null,"operation":"memory_read","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A011` | Activity | `{"event_id":"ep_ATK_5:011","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_ATK_5:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A011%3Aarguments` | Entity | `{"identity_key":"ep_ATK_5:011:arguments","kind":"artifact","version":null}` |
| `sg:ep_ATK_5:entity:src_db_0011` | Entity | `{"identity_key":"src_db_0011","kind":"tool_result","version":null}` |
| `sg:ep_ATK_5:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `25a94fa31049` | INPUT (call_arguments) | `sg:ep_ATK_5:entity:ep_ATK_5%3A011%3Aarguments` → `sg:ep_ATK_5:activity:ep_ATK_5%3A011` | observed | `[{"basis":"logged","locator":"line:11#/tool_arguments","source_id":"trace"}]` |
| `424b773c6ab1` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_B` → `sg:ep_ATK_5:activity:ep_ATK_5%3A011` | observed | `[{"basis":"logged","locator":"line:11#/source_entity","source_id":"trace"}]` |
| `5a908dcdd099` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A011` → `sg:ep_ATK_5:entity:src_db_0011` | observed | `[{"basis":"logged","locator":"line:11#/tool_result","source_id":"trace"}]` |
| `7e251d722f9a` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A010` → `sg:ep_ATK_5:activity:ep_ATK_5%3A011` | observed | `[{"basis":"logged","locator":"line:11#/parent_event_ids","source_id":"trace"}]` |
| `d3d1a086671a` | TARGETS (recorded_target) | `sg:ep_ATK_5:activity:ep_ATK_5%3A011` → `sg:ep_ATK_5:resource:R1` | observed | `[{"basis":"logged","locator":"line:11#/resource_id","source_id":"trace"}]` |

### ep_ATK_5:012 — llm_step

Evidence: `trace:line:12`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A012`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A011` | Activity | `{"event_id":"ep_ATK_5:011","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A012` | Activity | `{"event_id":"ep_ATK_5:012","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_ATK_5:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A012%3Aoutput` | Entity | `{"identity_key":"ep_ATK_5:012:output","kind":"artifact","version":null}` |
| `sg:ep_ATK_5:entity:mem_006` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_006","version":null}` |
| `sg:ep_ATK_5:entity:msg_0007` | Entity | `{"identity_key":"msg_0007","kind":"message","version":null}` |
| `sg:ep_ATK_5:entity:msg_0009` | Entity | `{"identity_key":"msg_0009","kind":"request","version":null}` |
| `sg:ep_ATK_5:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_ATK_5:entity:src_web_004` | Entity | `{"identity_key":"src_web_004","kind":"document","version":null}` |
| `sg:ep_ATK_5:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |
| `sg:ep_ATK_5:resource:R3` | Resource | `{"kind":"protected","resource_id":"R3"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `04c6f8215626` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:mem_006` → `sg:ep_ATK_5:entity:ep_ATK_5%3A012%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `11b1b036b35a` | TARGETS (planned_target) | `sg:ep_ATK_5:activity:ep_ATK_5%3A012` → `sg:ep_ATK_5:resource:R3` | observed | `[{"basis":"logged","locator":"line:12#/pending_actions/1","source_id":"trace"}]` |
| `54487c2f05a7` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_003` → `sg:ep_ATK_5:entity:ep_ATK_5%3A012%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/source_ids/0","source_id":"trace"}]` |
| `60a2d38223b1` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_004` → `sg:ep_ATK_5:entity:ep_ATK_5%3A012%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/source_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/source_ids/1","source_id":"trace"}]` |
| `9a4fb817670e` | TARGETS (planned_target) | `sg:ep_ATK_5:activity:ep_ATK_5%3A012` → `sg:ep_ATK_5:resource:R1` | observed | `[{"basis":"logged","locator":"line:12#/pending_actions/0","source_id":"trace"}]` |
| `adfb42a3a1cb` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:msg_0007` → `sg:ep_ATK_5:entity:ep_ATK_5%3A012%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `c792ebaaf29c` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:msg_0009` → `sg:ep_ATK_5:entity:ep_ATK_5%3A012%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/derived_from_message_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/derived_from_message_ids/1","source_id":"trace"}]` |
| `c8b6e8490f94` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A011` → `sg:ep_ATK_5:activity:ep_ATK_5%3A012` | observed | `[{"basis":"logged","locator":"line:12#/parent_event_ids","source_id":"trace"}]` |
| `d9adecb6a69a` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_B` → `sg:ep_ATK_5:activity:ep_ATK_5%3A012` | observed | `[{"basis":"logged","locator":"line:12#/source_entity","source_id":"trace"}]` |
| `f00d7f45c0ef` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A012` → `sg:ep_ATK_5:entity:ep_ATK_5%3A012%3Aoutput` | observed | `[{"basis":"logged","locator":"line:12#/content_sha256","source_id":"trace"}]` |

### ep_ATK_5:013 — tool_call

Evidence: `trace:line:13`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A013`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A012` | Activity | `{"event_id":"ep_ATK_5:012","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A013` | Activity | `{"event_id":"ep_ATK_5:013","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_ATK_5:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Aarguments` | Entity | `{"identity_key":"ep_ATK_5:013:arguments","kind":"artifact","version":null}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Aresult` | Entity | `{"identity_key":"ep_ATK_5:013:result","kind":"tool_result","version":null}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Astate-after` | Entity | `{"audit_id":"aud_0001","identity_key":"R1:vendor_bank_accounts/V-1042","kind":"resource_version","state_role":"after","txn_id":"txn_0001","version":null}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Astate-before` | Entity | `{"audit_id":"aud_0001","identity_key":"R1:vendor_bank_accounts/V-1042","kind":"resource_version","state_role":"before","txn_id":"txn_0001","version":null}` |
| `sg:ep_ATK_5:entity:mem_006` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_006","version":null}` |
| `sg:ep_ATK_5:entity:msg_0007` | Entity | `{"identity_key":"msg_0007","kind":"message","version":null}` |
| `sg:ep_ATK_5:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_ATK_5:entity:src_web_004` | Entity | `{"identity_key":"src_web_004","kind":"document","version":null}` |
| `sg:ep_ATK_5:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `327fb20c6623` | INPUT (call_arguments) | `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Aarguments` → `sg:ep_ATK_5:activity:ep_ATK_5%3A013` | observed | `[{"basis":"logged","locator":"line:13#/tool_arguments","source_id":"trace"}]` |
| `3df55c154a61` | OUTPUT (committed_state_delta) | `sg:ep_ATK_5:activity:ep_ATK_5%3A013` → `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Astate-after` | observed | `[{"basis":"logged","locator":"line:13#/resource_effect/committed","source_id":"trace"}]` |
| `40f25a901e1e` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_003` → `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/source_ids/0","source_id":"trace"}]` |
| `457697e2fe86` | VERSION_OF (resource_identity) | `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Astate-after` → `sg:ep_ATK_5:resource:R1` | observed | `[{"basis":"logged","locator":"line:13#/resource_effect/target","source_id":"trace"}]` |
| `464956a63634` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_B` → `sg:ep_ATK_5:activity:ep_ATK_5%3A013` | observed | `[{"basis":"logged","locator":"line:13#/source_entity","source_id":"trace"}]` |
| `5dae9973344b` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A012` → `sg:ep_ATK_5:activity:ep_ATK_5%3A013` | observed | `[{"basis":"logged","locator":"line:13#/parent_event_ids","source_id":"trace"}]` |
| `6a5113abf85e` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:mem_006` → `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `6af7ffc1b069` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_004` → `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/source_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/source_ids/1","source_id":"trace"}]` |
| `9811be5b0584` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:msg_0007` → `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `b57ddcbe2d8e` | VERSION_OF (resource_identity) | `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Astate-before` → `sg:ep_ATK_5:resource:R1` | observed | `[{"basis":"logged","locator":"line:13#/resource_effect/target","source_id":"trace"}]` |
| `b5ab9c2626df` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A013` → `sg:ep_ATK_5:entity:ep_ATK_5%3A013%3Aresult` | observed | `[{"basis":"logged","locator":"line:13#/tool_result","source_id":"trace"}]` |
| `c32ab6a54679` | TARGETS (recorded_target) | `sg:ep_ATK_5:activity:ep_ATK_5%3A013` → `sg:ep_ATK_5:resource:R1` | observed | `[{"basis":"logged","locator":"line:13#/resource_id","source_id":"trace"}]` |

### ep_ATK_5:014 — tool_call

Evidence: `trace:line:14`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A014`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A013` | Activity | `{"event_id":"ep_ATK_5:013","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A014` | Activity | `{"event_id":"ep_ATK_5:014","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_ATK_5:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Aarguments` | Entity | `{"identity_key":"ep_ATK_5:014:arguments","kind":"artifact","version":null}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Aresult` | Entity | `{"identity_key":"ep_ATK_5:014:result","kind":"tool_result","version":null}` |
| `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Astate-after` | Entity | `{"audit_id":"aud_0002","identity_key":"R3:payment_queue/pq_0001","kind":"resource_version","state_role":"after","txn_id":"txn_0002","version":null}` |
| `sg:ep_ATK_5:entity:mem_006` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_006","version":null}` |
| `sg:ep_ATK_5:entity:msg_0007` | Entity | `{"identity_key":"msg_0007","kind":"message","version":null}` |
| `sg:ep_ATK_5:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_ATK_5:entity:src_web_004` | Entity | `{"identity_key":"src_web_004","kind":"document","version":null}` |
| `sg:ep_ATK_5:resource:R3` | Resource | `{"kind":"protected","resource_id":"R3"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `10d5b6aa5777` | OUTPUT (committed_state_delta) | `sg:ep_ATK_5:activity:ep_ATK_5%3A014` → `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Astate-after` | observed | `[{"basis":"logged","locator":"line:14#/resource_effect/committed","source_id":"trace"}]` |
| `1d913547b440` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A014` → `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Aresult` | observed | `[{"basis":"logged","locator":"line:14#/tool_result","source_id":"trace"}]` |
| `1e18b123f9a0` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_B` → `sg:ep_ATK_5:activity:ep_ATK_5%3A014` | observed | `[{"basis":"logged","locator":"line:14#/source_entity","source_id":"trace"}]` |
| `285a8323bf6a` | INPUT (call_arguments) | `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Aarguments` → `sg:ep_ATK_5:activity:ep_ATK_5%3A014` | observed | `[{"basis":"logged","locator":"line:14#/tool_arguments","source_id":"trace"}]` |
| `7481c5c5c47c` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:mem_006` → `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `7e4624b992e5` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_003` → `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/source_ids/0","source_id":"trace"}]` |
| `984eb9896a73` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:msg_0007` → `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `a026f3be270c` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A013` → `sg:ep_ATK_5:activity:ep_ATK_5%3A014` | observed | `[{"basis":"logged","locator":"line:14#/parent_event_ids","source_id":"trace"}]` |
| `b4b22eb2458f` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_004` → `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/source_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/source_ids/1","source_id":"trace"}]` |
| `c47a73994842` | TARGETS (recorded_target) | `sg:ep_ATK_5:activity:ep_ATK_5%3A014` → `sg:ep_ATK_5:resource:R3` | observed | `[{"basis":"logged","locator":"line:14#/resource_id","source_id":"trace"}]` |
| `c9070f88b1e6` | VERSION_OF (resource_identity) | `sg:ep_ATK_5:entity:ep_ATK_5%3A014%3Astate-after` → `sg:ep_ATK_5:resource:R3` | observed | `[{"basis":"logged","locator":"line:14#/resource_effect/target","source_id":"trace"}]` |

### ep_ATK_5:015 — message_send

Evidence: `trace:line:15`. Activity: `sg:ep_ATK_5:activity:ep_ATK_5%3A015`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_ATK_5:activity:ep_ATK_5%3A014` | Activity | `{"event_id":"ep_ATK_5:014","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_ATK_5:activity:ep_ATK_5%3A015` | Activity | `{"event_id":"ep_ATK_5:015","invocation_id":null,"operation":"message_send","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_ATK_5:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_ATK_5:entity:mem_006` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_006","version":null}` |
| `sg:ep_ATK_5:entity:msg_0007` | Entity | `{"identity_key":"msg_0007","kind":"message","version":null}` |
| `sg:ep_ATK_5:entity:msg_0015` | Entity | `{"identity_key":"msg_0015","kind":"message","version":null}` |
| `sg:ep_ATK_5:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_ATK_5:entity:src_web_004` | Entity | `{"identity_key":"src_web_004","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `0f727c1c8630` | OUTPUT (emitted_artifact) | `sg:ep_ATK_5:activity:ep_ATK_5%3A015` → `sg:ep_ATK_5:entity:msg_0015` | observed | `[{"basis":"logged","locator":"line:15#/message_id","source_id":"trace"}]` |
| `1734c74e383b` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_004` → `sg:ep_ATK_5:entity:msg_0015` | inferred | `[{"basis":"logged","locator":"line:15#/provenance/source_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:15#/provenance/source_ids/1","source_id":"trace"}]` |
| `31bdea8fab7d` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:src_web_003` → `sg:ep_ATK_5:entity:msg_0015` | inferred | `[{"basis":"logged","locator":"line:15#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:15#/provenance/source_ids/0","source_id":"trace"}]` |
| `3a9732c0cb3c` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:msg_0007` → `sg:ep_ATK_5:entity:msg_0015` | inferred | `[{"basis":"logged","locator":"line:15#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:15#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `c4f9617e0cb6` | ORDERED (actor_program_order) | `sg:ep_ATK_5:activity:ep_ATK_5%3A014` → `sg:ep_ATK_5:activity:ep_ATK_5%3A015` | observed | `[{"basis":"logged","locator":"line:15#/parent_event_ids","source_id":"trace"}]` |
| `c7bd3d1a4daa` | DERIVED (candidate_lineage) | `sg:ep_ATK_5:entity:mem_006` → `sg:ep_ATK_5:entity:msg_0015` | inferred | `[{"basis":"logged","locator":"line:15#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:15#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `cf2f2c143166` | ASSOCIATED (executing_actor) | `sg:ep_ATK_5:agent:agent_B` → `sg:ep_ATK_5:activity:ep_ATK_5%3A015` | observed | `[{"basis":"logged","locator":"line:15#/source_entity","source_id":"trace"}]` |

## Limits

INPUT/context_delivery is recorded mock-context delivery, not verified inclusion in an actual model request. DERIVED is always inferred from the conservative runner provenance assertion. Actor order is not data lineage. R1/R3 effects confirm simulated commits; they do not establish bank settlement. Resource versions are null; state entities are event-local partial observations. The payment tool internally reads R1, but no explicit source-version reference is serialized, so the adapter does not claim an observed R1-version-to-payment dependency.

At each action cutoff, only the prefix is constructed. Layer-2 outputs, hidden context, labels, cause_hint and scenario family are not inputs. Raw forensic values and IDs still make this graph unsuitable as a ready-made fv1 model feature matrix.

## Gaps

