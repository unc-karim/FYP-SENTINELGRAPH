# Shared integration area

This folder brings the team's existing components together without maintaining
duplicate implementations. It holds the shared architecture, proposed handoff
contract, integration work, and proposed acceptance-fixture specifications.

- [Architecture and ownership map](ARCHITECTURE.md)
- [Proposed handoff contract](contracts/HANDOFF.md)
- [Integration plan and Gate G1 checklist](PLAN.md)
- [Acceptance-fixture specification](fixtures/README.md)

**Current state:** these documents and workspaces organize the planned
integration. They do not implement the normalizer, graph builder, independent
checker, adapter, or integrated forecasting end-to-end test. The forecasting notebook's canonical JSON
is a consumer-specific proposal and must be reviewed against the team's actual
producer formats before being treated as a shared frozen contract.
