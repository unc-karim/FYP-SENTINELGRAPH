# SentinelGraph

The project is organized by function directly in the repository root, following the structure of the reference repository. See the [runtime guide](RUNTIME.md) for the existing application and setup.

| Folder | Contents |
|---|---|
| [common/](common/) | Shared runtime configuration, logging, memory, models and security |
| [experiments/](experiments/) | Existing multi-agent experiments and framework comparison |
| [agent_runtime/](docs/runtime-environment.md) | Configurable local multi-agent runtime over one Qwen server and an isolated synthetic environment |
| [event_normalization/](event_normalization/README.md) | Workspace for normalized events and logical action ordering |
| [memory/versioning/](memory/versioning/README.md) | Workspace for immutable memory-version tracking |
| [provenance/](provenance/README.md) | Workspace for temporal provenance graph construction |
| [research/temporal-provenance/](research/temporal-provenance/README.md) | Temporal provenance research, graph examples and source assessments (formerly `Leen/`) |
| [scenarios/](scenarios/README.md) | Workspace for attack and control scenarios |
| [outcome_verification/](outcome_verification/README.md) | Workspace for independent policy and effect verification |
| [notebooks/forecasting/](notebooks/forecasting/IMPLEMENTATION.md) | Forecasting notebook and detailed implementation documentation |
| [integration/](integration/README.MD) | Shared architecture, proposed contracts, G1 fixture specification and integration plan |
| [research/](research/README.md) | Existing research packages and tooling review |
| [configs/](configs/) · [resources/](resources/) · [tests/](tests/) | Existing configuration, synthetic resources and runtime tests |
| [docs/](docs/README.md) · [scripts/](scripts/) | Existing project documentation and operational scripts |

The existing runtime is now rooted directly in the repository. Run its commands from the repository root. The notebook remains unexecuted. New component folders currently contain handoff documentation; their implementations and the end-to-end integration still need to be built and verified together.

Start with the [project architecture](integration/ARCHITECTURE.md) and [proposed data handoff](integration/contracts/HANDOFF.md). The contract is a starting point for team agreement, not proof that the current components already interoperate.
