# Memory

Experiment 002 stores explicit shared records in
`experiment_002/shared_memory.db`, table `memory_records`. The service code is
`common/memory/shared_memory.py`; it is independent of framework checkpoints.
The UI and terminal inspector provide read-only administrative views.
Experiment 001 and the framework comparison keep their earlier memory behavior.
See [Experiment 002](../docs/experiment-002-stateful-multi-agent.md).
