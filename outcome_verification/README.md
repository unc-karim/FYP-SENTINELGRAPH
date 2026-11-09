# Resource policy and independent outcome verification

**Workspace for Hassan's component.** Place the independent checker, policy and
resource definitions, evidence mapping, checker documentation and focused
examples here when implemented. The current directory is a workspace, not a
working checker.

The checker consumes protected-resource identity and policy, verified operation
order, actual effect/receipt evidence and content lineage. It independently
determines the first completed policy-violating confidentiality effect for each
resource, contiguous verified history, evidence references, and whether a trusted
absorbing terminal state exists. Keep unverified or truncated outcomes unknown.
Denied sends and uncompleted requests cannot by themselves establish disclosure.

Output IDs must match the normalizer and graph; outcomes must remain separate
from cutoff-visible predictor data. Review the
[proposed shared contract](../integration/contracts/HANDOFF.md),
[forecasting consumer fields](../notebooks/forecasting/IMPLEMENTATION.md#5-canonical-verified-data-contract)
and [G1 cases](../integration/fixtures/README.md) with the team before freezing the
format. An adapter may be needed between the independently designed checker and
the notebook.
