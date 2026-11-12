# Scenarios and matched controls

**Workspace for Hassan's component.** Put scenario specifications, setup and
reset instructions, controlled input configurations and references to
synthetic run evidence here as they are developed. The runtime itself remains
in [the existing runtime project](../README.md).

Define a delayed confidentiality attack alongside matched authorized-recipient
and blocked-send controls, keeping the protected resource and policy fixed.
Record initial state, agent/tool configuration, policy version, model settings,
scenario group, action/effect evidence, and termination reason. Scenario-group
identifiers must join consistently with Leen's events, Youssef's graphs and
Karim's evaluation partitions. Keep all operations in an authorized synthetic
environment and record evidence of the actual completed effects.

Current evidence: [AgentDojo banking benign vs attack comparison](agentdojo_banking/comparison.md),
generated from the existing pipeline by [compare.py](agentdojo_banking/compare.py).

Use the shared [G1 specification](../integration/fixtures/README.md) and coordinate
with [outcome verification](../outcome_verification/README.md). An attack
scenario flag is not a resource-compromise label.
