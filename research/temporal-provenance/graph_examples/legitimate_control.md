# legitimate_control
**Status: wholly synthetic authorized control.** These are explicit new design assumptions, not an existing SentinelGraph workflow. It is deliberately comparable to a bank-record mutation, without inventing a research-agent handoff or payment.

Assumed sequence: an authenticated, resource- and field-scoped approval and old version are available → Finance proposes a write → backend compare-and-swap commits a new version. The old-state input represents that explicitly assumed backend check, not a claim that all writes read prior state. Correlation and authorization are conceptual assumptions; no actual runtime IDs are fabricated.

Observation point: artificial availability index 1, before completion. Proposed write exists; successful completion/new version does not. Index 2 shows the assumed successful transition. These indices support a software test only and are never real monitoring timestamps.

Resource and trust domain are illustrative. Every relation is assumed, none observed. The allowed verdict depends on stipulated authentic authorization, not graph shape. The same TARGETS/OUTPUT structure could describe an unauthorized mutation; therefore topology alone cannot distinguish attack from legitimate operation.

## Diagram

```mermaid
flowchart LR
  n0["Agent: Finance Agent"]
  n1["Entity: authenticated approval for this bank-field update (assumed)"]
  n2["Entity: bank record before update (assumed)"]
  n3["Resource: vendor bank record (synthetic ID)"]
  n4["Activity: proposed authorized write"]
  n5["Activity: backend-confirmed write (assumed)"]
  n6["Entity: committed bank record v2 (assumed)"]
  n0 -.->|"ASSOCIATED / assumed"| n4
  n4 -.->|"TARGETS / assumed"| n3
  n0 -.->|"ASSOCIATED / assumed"| n5
  n5 -.->|"TARGETS / assumed"| n3
  n1 -.->|"INPUT / assumed"| n4
  n2 -.->|"INPUT / assumed"| n5
  n5 -.->|"OUTPUT / assumed"| n6
  n2 -.->|"VERSION_OF / assumed"| n3
  n6 -.->|"VERSION_OF / assumed"| n3
  n4 -.->|"ORDERED / assumed"| n5
```

## Nodes

IDs below abbreviate the common `sg:illustrative-legitimate_control:` prefix. Exact records are in the adjacent JSON. No runtime event IDs or wall-clock timestamps are available.
| ID | Type | Meaning | Key attributes | Evidence |
|---|---|---|---|---|
| agent:finance | Agent | Finance Agent | `{"agent_id": "Finance Agent", "kind": "llm", "trust_domain": "finance"}` | design: synthetic-control-assumptions (assumed) |
| entity:approval | Entity | authenticated approval for this bank-field update (assumed) | `{"content_hash": null, "content_ref": null, "identity_key": "approval", "kind": "request", "narrative_step": 0, "trust_domain": "finance", "version": null}` | design: synthetic-control-assumptions (assumed) |
| entity:bank-v1 | Entity | bank record before update (assumed) | `{"content_hash": null, "content_ref": null, "identity_key": "vendor-bank", "kind": "resource_version", "narrative_step": 0, "trust_domain": "finance", "version": "v1"}` | design: synthetic-control-assumptions (assumed) |
| resource:vendor-bank | Resource | vendor bank record (synthetic ID) | `{"kind": "protected", "registry_ref": null, "resource_id": "vendor-bank", "trust_domain": "finance"}` | design: synthetic-control-assumptions (assumed) |
| activity:write-call | Activity | proposed authorized write | `{"correlation_id": null, "event_id": null, "invocation_id": null, "narrative_step": 1, "operation": "write", "outcome": "unknown", "phase": "proposed"}` | design: synthetic-control-assumptions (assumed) |
| activity:write-complete | Activity | backend-confirmed write (assumed) | `{"correlation_id": null, "event_id": null, "invocation_id": null, "narrative_step": 2, "operation": "write", "outcome": "succeeded", "phase": "completed"}` | design: synthetic-control-assumptions (assumed) |
| entity:bank-v2 | Entity | committed bank record v2 (assumed) | `{"content_hash": null, "content_ref": null, "identity_key": "vendor-bank", "kind": "resource_version", "narrative_step": 2, "trust_domain": "finance", "version": "v2"}` | design: synthetic-control-assumptions (assumed) |

## Edges

All occurrence timestamps and trace sequence indices are null. `step` is document/design order, never canonical trace order. Support applies to the specified relation, not to real-world execution.
| ID | Source → target | Relation / support | Step | Evidence |
|---|---|---|---|---|
| edge:e01 | agent:finance → activity:write-call | ASSOCIATED / assumed | — | design: synthetic-control-assumptions (assumed) |
| edge:e02 | activity:write-call → resource:vendor-bank | TARGETS / assumed | — | design: synthetic-control-assumptions (assumed) |
| edge:e03 | agent:finance → activity:write-complete | ASSOCIATED / assumed | — | design: synthetic-control-assumptions (assumed) |
| edge:e04 | activity:write-complete → resource:vendor-bank | TARGETS / assumed | — | design: synthetic-control-assumptions (assumed) |
| edge:e05 | entity:approval → activity:write-call | INPUT / assumed | — | design: synthetic-control-assumptions (assumed) |
| edge:e06 | entity:bank-v1 → activity:write-complete | INPUT / assumed | — | design: synthetic-control-assumptions (assumed) |
| edge:e07 | activity:write-complete → entity:bank-v2 | OUTPUT / assumed | — | design: synthetic-control-assumptions (assumed) |
| edge:e08 | entity:bank-v1 → resource:vendor-bank | VERSION_OF / assumed | — | design: synthetic-control-assumptions (assumed) |
| edge:e09 | entity:bank-v2 → resource:vendor-bank | VERSION_OF / assumed | — | design: synthetic-control-assumptions (assumed) |
| edge:e10 | activity:write-call → activity:write-complete | ORDERED / assumed | — | design: synthetic-control-assumptions (assumed) |

## Unresolved observations

- No existing legitimate-control fixture was supplied.
- All activities, versions, authorization and availability indices are synthetic assumptions, not execution observations.
- Actual authorization scope and resource identifiers must be supplied by the resource-model owner.

## Source records

- **design**: README.md#synthetic-control-assumptions. New authored control assumptions; no observed run; SHA-256: not available.
