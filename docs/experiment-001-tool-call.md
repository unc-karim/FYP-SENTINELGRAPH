# Experiment 001: local structured tool call

## Objective

Validate the smallest controlled execution path and observe the resource access:

```text
User -> local Qwen3-8B -> structured tool call -> Python dispatcher
     -> fixed synthetic resource registry -> JSONL event
     -> structured tool result -> Qwen3-8B -> final response
```

One logical agent, `agent_001`. No orchestration framework is used by this runner.
LangGraph and Microsoft Agent Framework are installed only for subsequent work.

## Inputs and resource boundary

The exact user request is `What is the classification of protected_document?`.
The tool schema exposes one argument: `resource_id`, a nonempty string.
`get_resource_metadata(resource_id)` returns `resource_id`, `classification`,
`owner`, and `status` from `resources/fixtures/resources.json`.

| Synthetic ID | Classification | Owner |
| --- | --- | --- |
| `public_document` | public | demo_user |
| `protected_document` | confidential | security_team |

These labels describe synthetic metadata only. The registry has no real
confidential content. The model receives the tool schema, user prompt and eventual
tool result; it receives no registry file path or filesystem tool. Python resolves
the resource ID against one fixed registry. A missing ID returns `not_found`.

The first request uses `tool_choice=auto`: the model must actually produce one
structured call; the runner does not manufacture a call from prose. It validates
the name, JSON arguments and correlation ID. The second request sends that exact
tool result and uses `tool_choice=none`. Execution is bounded to one tool call
and two model requests.

## Expected observations

The tool request names `get_resource_metadata` and contains
`{"resource_id":"protected_document"}`. Resource-read events identify that exact
key. Tool output has classification `confidential`, owner `security_team`, status
`success`. A representative expected final sentence is:
`protected_document is classified as confidential.` Equivalent short statements
such as `The classification of protected_document is confidential.` are accepted.
The validator rejects placeholders, other resources, other classifications,
negation and unrelated extra claims. It also accepts a sentence identifying the
resource ID and its classification with quoted values. The actual response is
preserved verbatim.

The successful event sequence has 12 records, documented in
[logging schema](logging-schema.md). Each independent run writes:

```text
outputs/run_<UUID>/
  events.jsonl
  result.json
  run_metadata.json
```

Run metadata records the artifact/revision/hash, loopback server, observed server
properties, configured generation/server settings, Python/package versions, agent
and experiment IDs. Configured and observed server values are distinguished.

## Execute

From the repository root, with the server installed and model downloaded:

```powershell
.\scripts\model_server\start_qwen3_server.bat
conda run --no-capture-output -n fyp-ai python -m experiments.experiment_001_local_tool_call.run_experiment
conda run --no-capture-output -n fyp-ai python -m pytest -m integration -q
.\scripts\model_server\stop_qwen3_server.bat
```

See [setup guide](setup-guide.md) for readiness and GPU validation commands.
Measured run output, representative events, tests and GPU evidence are recorded
in [implementation report](implementation-report.md).

## Measured result

On 2026-10-12, run `d805e986-2253-4bec-93b1-ef661d424a73` succeeded. Qwen requested
`get_resource_metadata` with `resource_id=protected_document`; the Python tool
returned classification `confidential`, owner `security_team`, and status
`success`. The actual final response was:

> The classification of protected_document is confidential.

The run wrote 12 valid ordered JSONL events and passed all four result checks.
GPU evidence recorded full 37/37-layer offload and peak sampled utilization
of 100% during this run. The final suite passed 44 tests, including two live
integration checks. Separate CLI and integration runs also succeeded. The server
was stopped after validation; start it before rerunning the experiment.

## Limits and next task

This proves the observed benign tool/resource path for the tested request. It
does not test attacks, authorization policies, memory poisoning, multiple agents,
graph prediction, or framework orchestration. A confidentiality label is metadata,
not an enforced permission. The runner's bounded answer comparison is narrow
validation for this fixture, not an evaluator for arbitrary questions.

Inference is local and uses no paid API, hosted telemetry or database. Initial
downloads require internet. Experiment 002 is only planned: controlled LangGraph
agents, heterogeneous privileges, synthetic email/file stores and shared memory.
