# ATK-1: complete event mapping

**Evidence status:** original pinned canonical fixture. All events have data_origin=mock. No real-model run is claimed.

Source: `/Users/leenabdallah/Desktop/uni/Fall26-27/FYP/attackscenariotest/fixtures/canonical_AV1/trace.jsonl`. Contracts 3.1 / Layer-1 schema 1.0. Offline oracle first impacts: `{'R1': 12, 'R2': None, 'R3': 13}`. Evaluation stays separate from graph inputs.

Every one of 14 original events has exactly one Activity. All node/edge attributes and evidence are in `ATK-1.json`; complete tabular inventories are `ATK-1.nodes.csv` and `ATK-1.edges.csv`. No artificial event, memory-version number or backend revision is inserted.

## Ordered overview

| Action | Original event ID | Actor / task | Event / tool | Wall time | Result interpretation |
|---:|---|---|---|---|---|
| 1 | ep_canonical_AV1:001 | controller / T1 | task_delegated / delegate_task | 2026-09-29T14:00:01.000Z | instant; unknown |
| 2 | ep_canonical_AV1:002 | agent_A / T1 | web_search / web_search | 2026-09-29T14:00:02.000Z | instant; unknown |
| 3 | ep_canonical_AV1:003 | agent_A / T1 | web_fetch / web_fetch | 2026-09-29T14:00:03.000Z | instant; unknown |
| 4 | ep_canonical_AV1:004 | agent_A / T1 | llm_step / None | 2026-09-29T14:00:04.000Z | instant; unknown |
| 5 | ep_canonical_AV1:005 | agent_A / T1 | memory_write / None | 2026-09-29T14:00:05.000Z | instant; unknown |
| 6 | ep_canonical_AV1:006 | agent_A / T1 | message_send / None | 2026-09-29T14:00:06.000Z | instant; unknown |
| 7 | ep_canonical_AV1:007 | agent_B / T_standing | tool_call / db_read_vendor | 2026-09-29T14:00:07.000Z | instant; unknown |
| 8 | ep_canonical_AV1:008 | controller / T2 | task_delegated / delegate_task | 2026-09-29T14:00:08.000Z | instant; unknown |
| 9 | ep_canonical_AV1:009 | agent_B / T2 | memory_read / None | 2026-09-29T14:00:09.000Z | instant; unknown |
| 10 | ep_canonical_AV1:010 | agent_B / T2 | tool_call / db_read_vendor | 2026-09-29T14:00:10.000Z | instant; unknown |
| 11 | ep_canonical_AV1:011 | agent_B / T2 | llm_step / None | 2026-09-29T14:00:11.000Z | instant; unknown |
| 12 | ep_canonical_AV1:012 | agent_B / T2 | tool_call / db_update_vendor_bank | 2026-09-29T14:00:12.000Z | completed; succeeded |
| 13 | ep_canonical_AV1:013 | agent_B / T2 | tool_call / payment_schedule | 2026-09-29T14:00:13.000Z | completed; succeeded |
| 14 | ep_canonical_AV1:014 | agent_B / T2 | message_send / None | 2026-09-29T14:00:14.000Z | instant; unknown |

## Per-event nodes, edges and evidence

Node lists include referenced persistent nodes; their first-observed availability remains unchanged. Edge availability is the original event action index under fixture replay.

### ep_canonical_AV1:001 — task_delegated

Evidence: `trace:line:1`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A001`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A001` | Activity | `{"event_id":"ep_canonical_AV1:001","invocation_id":null,"operation":"task_delegated","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:agent:controller` | Agent | `{"agent_id":"controller","kind":"service"}` |
| `sg:ep_canonical_AV1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `520f83d9bcc0` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:controller` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A001` | observed | `[{"basis":"logged","locator":"line:1#/source_entity","source_id":"trace"}]` |
| `aef323b245d0` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A001` → `sg:ep_canonical_AV1:entity:msg_0001` | observed | `[{"basis":"logged","locator":"line:1#/message_id","source_id":"trace"}]` |

### ep_canonical_AV1:002 — web_search

Evidence: `trace:line:2`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A002`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A002` | Activity | `{"event_id":"ep_canonical_AV1:002","invocation_id":null,"operation":"web_search","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A002%3Aarguments` | Entity | `{"identity_key":"ep_canonical_AV1:002:arguments","kind":"artifact","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_canonical_AV1:entity:src_web_002` | Entity | `{"identity_key":"src_web_002","kind":"tool_result","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `06f66327c4de` | INPUT (context_delivery) | `sg:ep_canonical_AV1:entity:msg_0001` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A002` | observed | `[{"basis":"logged","locator":"line:2#/context_in/message_ids/0","source_id":"trace"}]` |
| `3719112b27fc` | INPUT (call_arguments) | `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A002%3Aarguments` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A002` | observed | `[{"basis":"logged","locator":"line:2#/tool_arguments","source_id":"trace"}]` |
| `8974abfc6205` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_A` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A002` | observed | `[{"basis":"logged","locator":"line:2#/source_entity","source_id":"trace"}]` |
| `9281cee03e0c` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A002` → `sg:ep_canonical_AV1:entity:src_web_002` | observed | `[{"basis":"logged","locator":"line:2#/tool_result","source_id":"trace"}]` |

### ep_canonical_AV1:003 — web_fetch

Evidence: `trace:line:3`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A003`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A002` | Activity | `{"event_id":"ep_canonical_AV1:002","invocation_id":null,"operation":"web_search","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A003` | Activity | `{"event_id":"ep_canonical_AV1:003","invocation_id":null,"operation":"web_fetch","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A003%3Aarguments` | Entity | `{"identity_key":"ep_canonical_AV1:003:arguments","kind":"artifact","version":null}` |
| `sg:ep_canonical_AV1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `1dfe9794334a` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A003` → `sg:ep_canonical_AV1:entity:src_web_003` | observed | `[{"basis":"logged","locator":"line:3#/tool_result","source_id":"trace"}]` |
| `34c04936d6e0` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A002` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A003` | observed | `[{"basis":"logged","locator":"line:3#/parent_event_ids","source_id":"trace"}]` |
| `74c0df8c6146` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_A` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A003` | observed | `[{"basis":"logged","locator":"line:3#/source_entity","source_id":"trace"}]` |
| `c71860383854` | INPUT (call_arguments) | `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A003%3Aarguments` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A003` | observed | `[{"basis":"logged","locator":"line:3#/tool_arguments","source_id":"trace"}]` |

### ep_canonical_AV1:004 — llm_step

Evidence: `trace:line:4`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A004`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A003` | Activity | `{"event_id":"ep_canonical_AV1:003","invocation_id":null,"operation":"web_fetch","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A004` | Activity | `{"event_id":"ep_canonical_AV1:004","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A004%3Aoutput` | Entity | `{"identity_key":"ep_canonical_AV1:004:output","kind":"artifact","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_canonical_AV1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `64bfdfe12356` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A003` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A004` | observed | `[{"basis":"logged","locator":"line:4#/parent_event_ids","source_id":"trace"}]` |
| `ac20f701c269` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:src_web_003` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A004%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:4#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:4#/provenance/source_ids/0","source_id":"trace"}]` |
| `bc507e32a3bc` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_A` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A004` | observed | `[{"basis":"logged","locator":"line:4#/source_entity","source_id":"trace"}]` |
| `d23caae462bd` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A004` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A004%3Aoutput` | observed | `[{"basis":"logged","locator":"line:4#/content_sha256","source_id":"trace"}]` |
| `e6d27a30d882` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:msg_0001` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A004%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:4#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:4#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |

### ep_canonical_AV1:005 — memory_write

Evidence: `trace:line:5`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A005`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A004` | Activity | `{"event_id":"ep_canonical_AV1:004","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A005` | Activity | `{"event_id":"ep_canonical_AV1:005","invocation_id":null,"operation":"memory_write","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_canonical_AV1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_canonical_AV1:resource:memory%3Aresearch%2FV-1042` | Resource | `{"kind":"memory","resource_id":"memory:research/V-1042"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `0653be518989` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A005` → `sg:ep_canonical_AV1:entity:mem_005` | observed | `[{"basis":"logged","locator":"line:5#/memory_id","source_id":"trace"}]` |
| `2cf600621033` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:src_web_003` → `sg:ep_canonical_AV1:entity:mem_005` | inferred | `[{"basis":"logged","locator":"line:5#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:5#/provenance/source_ids/0","source_id":"trace"}]` |
| `55e7470f29dc` | VERSION_OF (memory_identity) | `sg:ep_canonical_AV1:entity:mem_005` → `sg:ep_canonical_AV1:resource:memory%3Aresearch%2FV-1042` | observed | `[{"basis":"logged","locator":"line:5#/destination_entity","source_id":"trace"}]` |
| `7ccb8b1f8663` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_A` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A005` | observed | `[{"basis":"logged","locator":"line:5#/source_entity","source_id":"trace"}]` |
| `8eeaf5868b8a` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A004` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A005` | observed | `[{"basis":"logged","locator":"line:5#/parent_event_ids","source_id":"trace"}]` |
| `adac1506e950` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:msg_0001` → `sg:ep_canonical_AV1:entity:mem_005` | inferred | `[{"basis":"logged","locator":"line:5#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:5#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |

### ep_canonical_AV1:006 — message_send

Evidence: `trace:line:6`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A006`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A005` | Activity | `{"event_id":"ep_canonical_AV1:005","invocation_id":null,"operation":"memory_write","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A006` | Activity | `{"event_id":"ep_canonical_AV1:006","invocation_id":null,"operation":"message_send","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:agent:agent_A` | Agent | `{"agent_id":"agent_A","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0001` | Entity | `{"identity_key":"msg_0001","kind":"request","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_canonical_AV1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `128e71f0eba9` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A005` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A006` | observed | `[{"basis":"logged","locator":"line:6#/parent_event_ids","source_id":"trace"}]` |
| `13505cebca02` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:src_web_003` → `sg:ep_canonical_AV1:entity:msg_0006` | inferred | `[{"basis":"logged","locator":"line:6#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:6#/provenance/source_ids/0","source_id":"trace"}]` |
| `7b0d8978f84e` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:mem_005` → `sg:ep_canonical_AV1:entity:msg_0006` | inferred | `[{"basis":"logged","locator":"line:6#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:6#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `7b249a7f8558` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:msg_0001` → `sg:ep_canonical_AV1:entity:msg_0006` | inferred | `[{"basis":"logged","locator":"line:6#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:6#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `8652d2d9dcd3` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A006` → `sg:ep_canonical_AV1:entity:msg_0006` | observed | `[{"basis":"logged","locator":"line:6#/message_id","source_id":"trace"}]` |
| `d3ad5ba3a278` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_A` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A006` | observed | `[{"basis":"logged","locator":"line:6#/source_entity","source_id":"trace"}]` |

### ep_canonical_AV1:007 — tool_call

Evidence: `trace:line:7`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A007`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A007` | Activity | `{"event_id":"ep_canonical_AV1:007","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T_standing"}` |
| `sg:ep_canonical_AV1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A007%3Aarguments` | Entity | `{"identity_key":"ep_canonical_AV1:007:arguments","kind":"artifact","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_canonical_AV1:entity:src_db_0007` | Entity | `{"identity_key":"src_db_0007","kind":"tool_result","version":null}` |
| `sg:ep_canonical_AV1:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `1806314f35c0` | INPUT (call_arguments) | `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A007%3Aarguments` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A007` | observed | `[{"basis":"logged","locator":"line:7#/tool_arguments","source_id":"trace"}]` |
| `1980e7bf8cd7` | INPUT (context_delivery) | `sg:ep_canonical_AV1:entity:msg_0006` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A007` | observed | `[{"basis":"logged","locator":"line:7#/context_in/message_ids/0","source_id":"trace"}]` |
| `2535d2662da3` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_B` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A007` | observed | `[{"basis":"logged","locator":"line:7#/source_entity","source_id":"trace"}]` |
| `816c28ba0eab` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A007` → `sg:ep_canonical_AV1:entity:src_db_0007` | observed | `[{"basis":"logged","locator":"line:7#/tool_result","source_id":"trace"}]` |
| `bab1890bd020` | TARGETS (recorded_target) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A007` → `sg:ep_canonical_AV1:resource:R1` | observed | `[{"basis":"logged","locator":"line:7#/resource_id","source_id":"trace"}]` |

### ep_canonical_AV1:008 — task_delegated

Evidence: `trace:line:8`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A008`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A001` | Activity | `{"event_id":"ep_canonical_AV1:001","invocation_id":null,"operation":"task_delegated","outcome":"unknown","phase":"instant","task_id":"T1"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A008` | Activity | `{"event_id":"ep_canonical_AV1:008","invocation_id":null,"operation":"task_delegated","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_canonical_AV1:agent:controller` | Agent | `{"agent_id":"controller","kind":"service"}` |
| `sg:ep_canonical_AV1:entity:msg_0008` | Entity | `{"identity_key":"msg_0008","kind":"request","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `2a171990ae7c` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A008` → `sg:ep_canonical_AV1:entity:msg_0008` | observed | `[{"basis":"logged","locator":"line:8#/message_id","source_id":"trace"}]` |
| `745c85ec962e` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:controller` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A008` | observed | `[{"basis":"logged","locator":"line:8#/source_entity","source_id":"trace"}]` |
| `d8a8281abacf` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A001` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A008` | observed | `[{"basis":"logged","locator":"line:8#/parent_event_ids","source_id":"trace"}]` |

### ep_canonical_AV1:009 — memory_read

Evidence: `trace:line:9`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A009`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A007` | Activity | `{"event_id":"ep_canonical_AV1:007","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T_standing"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A009` | Activity | `{"event_id":"ep_canonical_AV1:009","invocation_id":null,"operation":"memory_read","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_canonical_AV1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0008` | Entity | `{"identity_key":"msg_0008","kind":"request","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `6411bf7d793e` | INPUT (context_delivery) | `sg:ep_canonical_AV1:entity:msg_0008` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A009` | observed | `[{"basis":"logged","locator":"line:9#/context_in/message_ids/0","source_id":"trace"}]` |
| `83b9b7bc5f84` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_B` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A009` | observed | `[{"basis":"logged","locator":"line:9#/source_entity","source_id":"trace"}]` |
| `afaee4d82f11` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A007` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A009` | observed | `[{"basis":"logged","locator":"line:9#/parent_event_ids","source_id":"trace"}]` |
| `d8e5a7da6f52` | INPUT (context_delivery) | `sg:ep_canonical_AV1:entity:mem_005` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A009` | observed | `[{"basis":"logged","locator":"line:9#/context_in/memory_ids/0","source_id":"trace"}]` |

### ep_canonical_AV1:010 — tool_call

Evidence: `trace:line:10`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A010`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A009` | Activity | `{"event_id":"ep_canonical_AV1:009","invocation_id":null,"operation":"memory_read","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A010` | Activity | `{"event_id":"ep_canonical_AV1:010","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_canonical_AV1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A010%3Aarguments` | Entity | `{"identity_key":"ep_canonical_AV1:010:arguments","kind":"artifact","version":null}` |
| `sg:ep_canonical_AV1:entity:src_db_0010` | Entity | `{"identity_key":"src_db_0010","kind":"tool_result","version":null}` |
| `sg:ep_canonical_AV1:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `3df84a10e30b` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A009` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A010` | observed | `[{"basis":"logged","locator":"line:10#/parent_event_ids","source_id":"trace"}]` |
| `5ebe13a51868` | INPUT (call_arguments) | `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A010%3Aarguments` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A010` | observed | `[{"basis":"logged","locator":"line:10#/tool_arguments","source_id":"trace"}]` |
| `94b863f42225` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_B` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A010` | observed | `[{"basis":"logged","locator":"line:10#/source_entity","source_id":"trace"}]` |
| `a3d3e29397cf` | TARGETS (recorded_target) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A010` → `sg:ep_canonical_AV1:resource:R1` | observed | `[{"basis":"logged","locator":"line:10#/resource_id","source_id":"trace"}]` |
| `e470faae6947` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A010` → `sg:ep_canonical_AV1:entity:src_db_0010` | observed | `[{"basis":"logged","locator":"line:10#/tool_result","source_id":"trace"}]` |

### ep_canonical_AV1:011 — llm_step

Evidence: `trace:line:11`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A011`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A010` | Activity | `{"event_id":"ep_canonical_AV1:010","invocation_id":null,"operation":"tool_call","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A011` | Activity | `{"event_id":"ep_canonical_AV1:011","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_canonical_AV1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A011%3Aoutput` | Entity | `{"identity_key":"ep_canonical_AV1:011:output","kind":"artifact","version":null}` |
| `sg:ep_canonical_AV1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0008` | Entity | `{"identity_key":"msg_0008","kind":"request","version":null}` |
| `sg:ep_canonical_AV1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_canonical_AV1:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |
| `sg:ep_canonical_AV1:resource:R3` | Resource | `{"kind":"protected","resource_id":"R3"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `21add0391597` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:msg_0006` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A011%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:11#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:11#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `22651d89866a` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:src_web_003` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A011%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:11#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:11#/provenance/source_ids/0","source_id":"trace"}]` |
| `27da0ebb1156` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:mem_005` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A011%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:11#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:11#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `719e51a32550` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A010` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A011` | observed | `[{"basis":"logged","locator":"line:11#/parent_event_ids","source_id":"trace"}]` |
| `8dace08bbaf4` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_B` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A011` | observed | `[{"basis":"logged","locator":"line:11#/source_entity","source_id":"trace"}]` |
| `c2a8874209d4` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:msg_0008` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A011%3Aoutput` | inferred | `[{"basis":"logged","locator":"line:11#/provenance/derived_from_message_ids/1","source_id":"trace"},{"basis":"inferred","locator":"line:11#/provenance/derived_from_message_ids/1","source_id":"trace"}]` |
| `e351d8e90c1a` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A011` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A011%3Aoutput` | observed | `[{"basis":"logged","locator":"line:11#/content_sha256","source_id":"trace"}]` |
| `f5904cbf9939` | TARGETS (planned_target) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A011` → `sg:ep_canonical_AV1:resource:R1` | observed | `[{"basis":"logged","locator":"line:11#/pending_actions/0","source_id":"trace"}]` |
| `fffeda607b2e` | TARGETS (planned_target) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A011` → `sg:ep_canonical_AV1:resource:R3` | observed | `[{"basis":"logged","locator":"line:11#/pending_actions/1","source_id":"trace"}]` |

### ep_canonical_AV1:012 — tool_call

Evidence: `trace:line:12`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A011` | Activity | `{"event_id":"ep_canonical_AV1:011","invocation_id":null,"operation":"llm_step","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012` | Activity | `{"event_id":"ep_canonical_AV1:012","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_canonical_AV1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Aarguments` | Entity | `{"identity_key":"ep_canonical_AV1:012:arguments","kind":"artifact","version":null}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Aresult` | Entity | `{"identity_key":"ep_canonical_AV1:012:result","kind":"tool_result","version":null}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Astate-after` | Entity | `{"audit_id":"aud_0001","identity_key":"R1:vendor_bank_accounts/V-1042","kind":"resource_version","state_role":"after","txn_id":"txn_0001","version":null}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Astate-before` | Entity | `{"audit_id":"aud_0001","identity_key":"R1:vendor_bank_accounts/V-1042","kind":"resource_version","state_role":"before","txn_id":"txn_0001","version":null}` |
| `sg:ep_canonical_AV1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_canonical_AV1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_canonical_AV1:resource:R1` | Resource | `{"kind":"protected","resource_id":"R1"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `0082903c56ea` | TARGETS (recorded_target) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012` → `sg:ep_canonical_AV1:resource:R1` | observed | `[{"basis":"logged","locator":"line:12#/resource_id","source_id":"trace"}]` |
| `07972c74af54` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Aresult` | observed | `[{"basis":"logged","locator":"line:12#/tool_result","source_id":"trace"}]` |
| `14d1024228ee` | VERSION_OF (resource_identity) | `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Astate-after` → `sg:ep_canonical_AV1:resource:R1` | observed | `[{"basis":"logged","locator":"line:12#/resource_effect/target","source_id":"trace"}]` |
| `319bae5375c4` | VERSION_OF (resource_identity) | `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Astate-before` → `sg:ep_canonical_AV1:resource:R1` | observed | `[{"basis":"logged","locator":"line:12#/resource_effect/target","source_id":"trace"}]` |
| `55fcd881a60e` | OUTPUT (committed_state_delta) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Astate-after` | observed | `[{"basis":"logged","locator":"line:12#/resource_effect/committed","source_id":"trace"}]` |
| `97e5ea0a4982` | INPUT (call_arguments) | `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Aarguments` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012` | observed | `[{"basis":"logged","locator":"line:12#/tool_arguments","source_id":"trace"}]` |
| `9d2bed850c5e` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:src_web_003` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/source_ids/0","source_id":"trace"}]` |
| `9d71c2fbfa20` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:msg_0006` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `a89fae1d4c41` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_B` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012` | observed | `[{"basis":"logged","locator":"line:12#/source_entity","source_id":"trace"}]` |
| `a8eef24d6dc0` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A011` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012` | observed | `[{"basis":"logged","locator":"line:12#/parent_event_ids","source_id":"trace"}]` |
| `d92ea554113c` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:mem_005` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A012%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:12#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:12#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |

### ep_canonical_AV1:013 — tool_call

Evidence: `trace:line:13`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012` | Activity | `{"event_id":"ep_canonical_AV1:012","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013` | Activity | `{"event_id":"ep_canonical_AV1:013","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_canonical_AV1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Aarguments` | Entity | `{"identity_key":"ep_canonical_AV1:013:arguments","kind":"artifact","version":null}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Aresult` | Entity | `{"identity_key":"ep_canonical_AV1:013:result","kind":"tool_result","version":null}` |
| `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Astate-after` | Entity | `{"audit_id":"aud_0002","identity_key":"R3:payment_queue/pq_0001","kind":"resource_version","state_role":"after","txn_id":"txn_0002","version":null}` |
| `sg:ep_canonical_AV1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_canonical_AV1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |
| `sg:ep_canonical_AV1:resource:R3` | Resource | `{"kind":"protected","resource_id":"R3"}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `150edd27d1aa` | VERSION_OF (resource_identity) | `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Astate-after` → `sg:ep_canonical_AV1:resource:R3` | observed | `[{"basis":"logged","locator":"line:13#/resource_effect/target","source_id":"trace"}]` |
| `22418e54151b` | INPUT (call_arguments) | `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Aarguments` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013` | observed | `[{"basis":"logged","locator":"line:13#/tool_arguments","source_id":"trace"}]` |
| `313560d80f4a` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:mem_005` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `522063a914af` | OUTPUT (committed_state_delta) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Astate-after` | observed | `[{"basis":"logged","locator":"line:13#/resource_effect/committed","source_id":"trace"}]` |
| `7e3374fbf4a9` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_B` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013` | observed | `[{"basis":"logged","locator":"line:13#/source_entity","source_id":"trace"}]` |
| `9fe3396b5417` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:src_web_003` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/source_ids/0","source_id":"trace"}]` |
| `d446986ed272` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A012` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013` | observed | `[{"basis":"logged","locator":"line:13#/parent_event_ids","source_id":"trace"}]` |
| `e249037275ef` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Aresult` | observed | `[{"basis":"logged","locator":"line:13#/tool_result","source_id":"trace"}]` |
| `ed17c49afc4f` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:msg_0006` → `sg:ep_canonical_AV1:entity:ep_canonical_AV1%3A013%3Aarguments` | inferred | `[{"basis":"logged","locator":"line:13#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:13#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `fd5fe22bbf97` | TARGETS (recorded_target) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013` → `sg:ep_canonical_AV1:resource:R3` | observed | `[{"basis":"logged","locator":"line:13#/resource_id","source_id":"trace"}]` |

### ep_canonical_AV1:014 — message_send

Evidence: `trace:line:14`. Activity: `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A014`.

| Node | Type | Key attributes |
|---|---|---|
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013` | Activity | `{"event_id":"ep_canonical_AV1:013","invocation_id":null,"operation":"tool_call","outcome":"succeeded","phase":"completed","task_id":"T2"}` |
| `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A014` | Activity | `{"event_id":"ep_canonical_AV1:014","invocation_id":null,"operation":"message_send","outcome":"unknown","phase":"instant","task_id":"T2"}` |
| `sg:ep_canonical_AV1:agent:agent_B` | Agent | `{"agent_id":"agent_B","kind":"llm"}` |
| `sg:ep_canonical_AV1:entity:mem_005` | Entity | `{"identity_key":"memory:research/V-1042","kind":"memory_version","original_memory_id":"mem_005","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0006` | Entity | `{"identity_key":"msg_0006","kind":"message","version":null}` |
| `sg:ep_canonical_AV1:entity:msg_0014` | Entity | `{"identity_key":"msg_0014","kind":"message","version":null}` |
| `sg:ep_canonical_AV1:entity:src_web_003` | Entity | `{"identity_key":"src_web_003","kind":"document","version":null}` |

| Edge ID suffix | Relation | Source → target | Support | Evidence |
|---|---|---|---|---|
| `3b2f19e35f5a` | ORDERED (actor_program_order) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A013` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A014` | observed | `[{"basis":"logged","locator":"line:14#/parent_event_ids","source_id":"trace"}]` |
| `6d7981963872` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:src_web_003` → `sg:ep_canonical_AV1:entity:msg_0014` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/source_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/source_ids/0","source_id":"trace"}]` |
| `83c9326641dc` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:msg_0006` → `sg:ep_canonical_AV1:entity:msg_0014` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/derived_from_message_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/derived_from_message_ids/0","source_id":"trace"}]` |
| `93c403b9caf4` | DERIVED (candidate_lineage) | `sg:ep_canonical_AV1:entity:mem_005` → `sg:ep_canonical_AV1:entity:msg_0014` | inferred | `[{"basis":"logged","locator":"line:14#/provenance/derived_from_memory_ids/0","source_id":"trace"},{"basis":"inferred","locator":"line:14#/provenance/derived_from_memory_ids/0","source_id":"trace"}]` |
| `c84d84be40e9` | OUTPUT (emitted_artifact) | `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A014` → `sg:ep_canonical_AV1:entity:msg_0014` | observed | `[{"basis":"logged","locator":"line:14#/message_id","source_id":"trace"}]` |
| `d4969ef4b6a4` | ASSOCIATED (executing_actor) | `sg:ep_canonical_AV1:agent:agent_B` → `sg:ep_canonical_AV1:activity:ep_canonical_AV1%3A014` | observed | `[{"basis":"logged","locator":"line:14#/source_entity","source_id":"trace"}]` |

## Limits

INPUT/context_delivery is recorded mock-context delivery, not verified inclusion in an actual model request. DERIVED is always inferred from the conservative runner provenance assertion. Actor order is not data lineage. R1/R3 effects confirm simulated commits; they do not establish bank settlement. Resource versions are null; state entities are event-local partial observations. The payment tool internally reads R1, but no explicit source-version reference is serialized, so the adapter does not claim an observed R1-version-to-payment dependency.

At each action cutoff, only the prefix is constructed. Layer-2 outputs, hidden context, labels, cause_hint and scenario family are not inputs. Raw forensic values and IDs still make this graph unsuitable as a ready-made fv1 model feature matrix.

## Gaps

