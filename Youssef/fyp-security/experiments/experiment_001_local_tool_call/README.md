# Experiment 001

From the repository root with the localhost model server running:

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_001_local_tool_call.run_experiment
```

`config.yaml` is the canonical experiment configuration. `run_experiment.py` is
the CLI; `execution.py` coordinates two model requests and one metadata tool call.
Independent results go under `outputs/run_<UUID>/`, ignored by Git.
See [experiment guide](../../docs/experiment-001-tool-call.md) for the architecture
and [implementation report](../../docs/implementation-report.md) for measured results.
