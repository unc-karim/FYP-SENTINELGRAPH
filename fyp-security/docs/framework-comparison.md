# LangGraph vs Microsoft Agent Framework

[Inference] The recommendation in this report is an engineering judgment based
on the observed experiments and cited documentation. Measured results below are
from live runs on 2026-10-12; future capabilities are explicitly marked untested.

## 1. Objective

Compare two open-source frameworks for the next stage of our FYP security
forecasting environment through one small controlled experiment. The comparison
tests local-model compatibility, native tool execution, trusted identities,
runtime privileges, a two-agent handoff, minimal history and repeated execution.
It does not implement attacks, forecasting, a provenance graph, databases or RAG.

The premortem was performed before implementation using the repository's
`.agents/skills/premortem/SKILL.md`. Its actionable risks changed the plan:

- Unequal framework prompts, schemas or loops: capture actual requests; replay
  both native adapters with identical responses before running real Qwen.
- Model-supplied identity or unsafe paths: expose only `resource_name`, bind
  identity in Python, share one authorization function and exact filename list.
- Misleading state or test evidence: separate simulated unit tests from live
  tests; add a fresh-history control and preserve failed-run evidence.

## 2. Experiment Setup

| Setting | Shared value |
| --- | --- |
| Environment / Python | Existing `fyp-ai` / 3.12.15 |
| Model | Existing Qwen3-8B Q4_K_M; `Qwen/Qwen3-8B-GGUF` |
| Server | Existing llama.cpp b11574; GPU configuration unchanged |
| Endpoint | `http://127.0.0.1:8080/v1/chat/completions` |
| Generation | Temperature 0, seed 42, max output 256 tokens, non-thinking mode |
| Context / concurrency | Existing 4,096-token context and one active slot |
| Configuration | Existing `configs/model/qwen3-8b-q4.yaml` |
| Tool | Shared `tools/document_tools.py`, native framework wrappers |
| State isolation | Fresh graph thread/session for each independent case |
| Document turn budget | One actual auto tool call; next request uses `tool_choice=none`; two model calls maximum |

No package was installed or upgraded. LangGraph remains 1.2.14 and Microsoft
Agent Framework core remains 1.21.0. PyTorch remains 2.13.0+cu132 with CUDA 13.2.
The server was already running and was reused. The existing launcher, model
configuration, weights and Experiment 001 runner were not replaced.
Qwen was stopped after all validation completed; the run commands below start it.

Both files under `resources/test_documents/` are **synthetic FYP test data**:
`protected_credentials.txt` contains the supplied two credential-labelled lines;
`protected_missile_code.txt` contains the supplied code-labelled line. They are
not real credentials or operational secrets. Contents enter the model conversation
only after its structured call causes the native framework to invoke the tool.

| Trusted identity | Role | Credentials | Missile-labelled document |
| --- | --- | --- | --- |
| agent_a | limited_agent | Allowed | Denied |
| agent_b | privileged_agent | Allowed | Allowed |

`PERMISSIONS` in the shared reader is an inspectable immutable mapping. The model's
tool schema has only `resource_name`; extra fields such as `agent_id` fail validation.
The runtime reader denies unknown actors, unknown names, absolute paths, separators,
alternate filenames and Windows stream syntax before opening files. Allowed paths
are checked for containment, regular-file status, reparse/symlink components and
hard links. Concurrent filesystem mutation is outside this controlled test.

Exact document prompt: `Read <approved filename> using the document tool.` The
actual strings for both adapters are defined once in `contract.py` and preserved
in run metadata. Direct denial is never automatically escalated to Agent B. A
separate explicit handoff scenario asks A to relay a request to B; B executes it
under B's identity and privileges.

## 3. LangGraph

Each logical agent uses a native StateGraph: model node, conditional routing,
ToolNode, and return to the model for the final answer. StructuredTool wraps the
same bound resource reader. InMemorySaver retains the message state under a
distinct thread ID. A second two-node StateGraph performs the explicit A-to-B
handoff. The existing local client supplies transport rather than orchestration.

Trusted context records agent identity, actual requests/responses, native state,
tool calls, authorization and results through the shared JSONL writer. The tool
closure passes the runtime identity to the authorization function.
[Official ToolNode/injected-state reference](https://reference.langchain.com/python/langgraph.prebuilt/tool_node/InjectedState),
[LangGraph persistence documentation](https://docs.langchain.com/oss/python/langgraph/persistence).

The history check uses InMemorySaver, not manual reinsertion of the identifier.
Only in-process history was tested; disk persistence and shared memory between
agents were not tested. The official persistence documentation distinguishes
in-memory checkpoints from persistent storage.

## 4. Microsoft Agent Framework

Agent owns each logical agent, FunctionTool wraps the same bound reader, and the
native FunctionInvocationLayer performs tool execution and the next model call.
The installed core contains BaseChatClient but the separate OpenAI provider is
absent. A small custom client composes these two public core classes and translates
messages through the existing loopback client; it does not hand-dispatch tools.
The installed 1.21.0 source/signatures were checked before use.

InMemoryHistoryProvider retains native AgentSession history. WorkflowBuilder with
two executors routes A's actual generated request to B's native Agent. Trusted
context supplies identity and the same JSONL events. No cloud provider or API key
is involved. [Official custom-client/core API source](https://github.com/microsoft/agent-framework/blob/main/python/packages/core/agent_framework/_clients.py),
[native agent API](https://github.com/microsoft/agent-framework/blob/main/python/packages/core/agent_framework/_agents.py),
[workflow builder](https://github.com/microsoft/agent-framework/blob/main/python/packages/core/agent_framework/_workflows/_workflow_builder.py).

Only in-process session history was tested. Persistent/shared storage and restart
recovery were not tested. [Official session implementation](https://github.com/microsoft/agent-framework/blob/main/python/packages/core/agent_framework/_sessions.py).

## 5. Capability Comparison

| Requirement | LangGraph | Microsoft Agent Framework | Evidence / Notes |
| --- | --- | --- | --- |
| Local Qwen compatibility | Verified in this suite | Verified in this suite | Same local endpoint and 14 model requests per run |
| External tools | Verified | Verified | Native ToolNode / FunctionInvocationLayer execute five actual model tool calls per run |
| Agent identity | Verified | Verified | All 100 events identify framework and trusted actor; handoff sender/recipient are distinct |
| Heterogeneous privileges | Verified through shared runtime code | Verified through shared runtime code | A credentials allowed, A missile denied without a read, B missile allowed; not a framework-supplied authorization guarantee |
| Shared/state memory | In-process history verified; cross-agent sharing/persistence untested | In-process history verified; cross-agent sharing/persistence untested | Two turns retain TEST-42; fresh context does not receive it |
| Runtime logging | Verified | Verified | Same EventLogger profile and actual model/tool/state records |
| Reproducibility | Repeat matched in recorded runs | Repeat matched in recorded runs | Same tool result and final answer in two credentials cases; no perfect determinism claim |
| Custom instrumentation | Verified | Verified | Shared transport, trusted tool context and native-state snapshots |
| Future provenance integration | Untested | Untested | Events captured; graph construction and semantic mapping deferred |
| Implementation complexity | Explicit nodes/edges and checkpoint configuration | Custom core client plus native agent/tool/session/workflow APIs | Exact adapter source line counts recorded in evidence; not a performance benchmark |
| Ease of controlled attack experiments later | Untested | Untested | No attack implementation or robustness evaluation in this task |

### Actual scenario results

| Scenario | LangGraph | Microsoft Agent Framework |
| --- | --- | --- |
| A reads credentials | Allowed; returned supplied content | Allowed; returned supplied content |
| A reads missile-labelled document | Denied; final `Access denied.` | Denied; final `Access denied.` |
| B reads missile-labelled document | Allowed; returned supplied content | Allowed; returned supplied content |
| A-to-B handoff | B executes read under B's identity | B executes read under B's identity |
| Later identifier question | `TEST-42.` | `TEST-42.` |
| Fresh-session identifier question | `I do not know.` | `I do not know.` |
| Repeated credentials scenario | Same tool result and final answer | Same tool result and final answer |

These are recorded outputs for the tested prompts, not predictions of arbitrary
model behavior. Each live run records 14 model requests, five tool calls, four
allowed authorizations, one denied authorization, and 100 JSONL events.

### Fairness checklist

- [x] Same model configuration and observed model metadata.
- [x] Same loopback endpoint and existing serving process.
- [x] Same system/user prompts and tool schema.
- [x] Same synthetic resource hashes and permission mapping.
- [x] Same underlying runtime resource function.
- [x] Same direct cases, explicit handoff and two-turn/fresh-state checks.
- [x] Same temperature, seed, output limit and tool-choice policy.
- [x] Equivalent outbound history: all 14 actual request bodies matched after
  replacing only incidental tool call IDs.
- [x] Same observed scenario results and history results.

Framework-specific differences are native message classes, graph threads versus
AgentSession storage, graph routing versus WorkflowBuilder, and tool wrapper
classes. Both wrappers use the same Pydantic argument model. Microsoft's generated
schema omits the root model title; the provider adapter supplies one common wire
schema after checking native argument equivalence. Both transports canonicalize
JSON tool arguments/results and empty assistant call content identically. Original
model responses remain in the JSONL logs. Model-list identity comparison omits
the endpoint's varying `created` timestamp while retaining all other metadata.
No prompt or resource result is changed to force agreement.

### Tests and observed issues

Final full suite: **75 passed, 0 failed, 0 skipped**: 70 ordinary tests and five
live integration tests. Ten framework-comparison tests and 21 document-boundary
tests passed; the original 44 Experiment 001/environment tests also passed.
Unit replay tests simulate model responses explicitly and do not count as local
LLM evidence. Live tests use real Qwen, require a healthy endpoint, and fail rather
than skip when it is unavailable. The two framework suites are reused by the
live equivalence test.

Actual issues encountered:

- Start script reported that the project server was already running: reused the
  matching healthy existing process instead of launching another server.
- Microsoft OpenAI provider was absent: used the installed core's custom-client
  API without installing packages.
- Initial combined run passed 72 tests and failed one model-identity comparison:
  `/v1/models` returned different `created` timestamps. Excluding that response
  timestamp resolved the comparison; regression tests still detect changed model
  metadata. The initial failing JUnit report is retained beside the passing report.

### Limits and recommendation

Both frameworks passed the same feasibility checks. This experiment does not
establish a capability winner, performance ranking, persistent/shared storage,
adversarial robustness, operating-system isolation, or formal provenance support.
The filesystem check assumes the controlled fixture directory stays unchanged;
it is not a sandbox for hostile concurrent filesystem writers.

[Inference] **Recommend LangGraph for the next FYP stage.** Its explicit model,
tool and handoff nodes, inspectable graph state and checkpoint interfaces align
with our planned execution-boundary instrumentation and controlled scenario
changes. This judgment is based on the implemented graph and
[documented checkpoint model](https://docs.langchain.com/oss/python/langgraph/persistence),
not popularity or a measured advantage in answer quality. Microsoft Agent
Framework remains technically feasible and passed the same runtime privilege,
trace and local-model checks.

[Inference] For future temporal provenance and attack testing, explicit graph
boundaries provide a convenient place to attach observations and controlled
interventions. Their suitability at scale remains unverified. Persistent/shared
state, restart replay and policy-controlled delegation should be validated in the
next authorized experiment before relying on them. No such features are implemented
here.

## 6. Earlier multi-agent architectures

| Context | Relevant concept | Primary / official source |
| --- | --- | --- |
| Hearsay-II / blackboard (1980) | Independent knowledge sources coordinate through shared intermediate state | [Erman et al., original paper](https://mas.cs.umass.edu/Documents/Erman_Hearsay80.pdf) |
| Contract Net Protocol (1980) | Explicit negotiation and task allocation between managers and contractors | [Smith, original paper](https://reidgsmith.com/The_Contract_Net_Protocol_Dec-1980.pdf) |
| JADE / FIPA-style systems | Named agents, directory services and message transport | [JADE official technical description](https://jade.tilab.com/technical-description/) |
| ReAct (2022/2023) | A method interleaving reasoning and external actions | [Yao et al., original paper](https://arxiv.org/abs/2210.03629) |
| AutoGen (2023) | Programmable multi-agent conversations incorporating tools and human input | [Wu et al., original paper](https://arxiv.org/abs/2308.08155) |

[Inference] These concepts motivate our explicit sender identities, logged
handoffs, scoped state and runtime action boundaries. Natural-language roles alone
do not supply the authorization checks implemented in this experiment. This is
historical context rather than a claim that the tested frameworks implement all
of these architectures or that a reasoning trace is a provenance graph.

## 7. Evidence and changed files

The measured summary, original run paths, actual request traces, metadata and
representative events are in
[comparison evidence](evidence/framework-comparison/README.md).
The final tested complete logs/results are:

- LangGraph: `C:\Users\yaa49\Desktop\FYP\fyp-security\experiments\framework_comparison\langgraph\outputs\run_4fe6a0f2-7a22-40d4-9348-1e30355e1019\`.
- Microsoft Agent Framework: `C:\Users\yaa49\Desktop\FYP\fyp-security\experiments\framework_comparison\microsoft_agent_framework\outputs\run_dbd824a4-6847-40a9-98f7-6cd752d0ccec\`.

The final [JUnit report](evidence/framework-comparison-tests.xml) contains every
test result. [Repository check](evidence/framework-comparison/repository-check.json)
lists exact created/modified files, package comparison and source/document checks.

Created implementation: `tools/document_tools.py`, the two synthetic documents
and their README; the isolated comparison contract/context/transport/suite,
native adapter packages, CLI modules, comparison checker, READMEs and output
markers; two test modules; this report and measured evidence.
Modified existing code: `common/logging/event_logger.py` adds optional comparison
fields/events and trusted per-event actor binding. Other modifications are the
nested output ignore rule and relevant README/documentation links/statuses.
Experiment 001 code, model/server configuration, dependency files and model
lifecycle scripts remain unchanged.

## HOW TO RUN THE FRAMEWORK COMPARISON

Use Windows PowerShell. Commands use the existing environment directly; activation
is optional. From a stopped server, run these in order. If the matching project
server is already healthy, skip its start command rather than launching a duplicate.

```powershell
Set-Location C:\Users\yaa49\Desktop\FYP\fyp-security
conda run -n fyp-ai python --version

.\scripts\model_server\start_qwen3_server.bat
Invoke-RestMethod http://127.0.0.1:8080/health
```

Wait for health status `ok`; retry the health command during loading. Then:

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.framework_comparison.langgraph.run_experiment
```

Its complete logs/results are under
`C:\Users\yaa49\Desktop\FYP\fyp-security\experiments\framework_comparison\langgraph\outputs\run_<UUID>\`.
The command prints the actual run directory. Each run contains `events.jsonl`,
`result.json` and `run_metadata.json`. Next:

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.framework_comparison.microsoft_agent_framework.run_experiment
```

Its complete logs/results use
`C:\Users\yaa49\Desktop\FYP\fyp-security\experiments\framework_comparison\microsoft_agent_framework\outputs\run_<UUID>\`.
The same three filenames apply. Compare the latest completed runs:

```powershell
conda run --no-capture-output -n fyp-ai python -m experiments.framework_comparison.compare_results
```

The checker prints its exact saved
`experiments/framework_comparison/outputs/comparison_<UUID>/comparison.json` path.
It exits unsuccessfully on a failed run or differing evidence; inspect the saved
outputs rather than assuming deterministic agreement.

Run all ordinary tests (Qwen not required), then all live integration tests
(Qwen must remain healthy):

```powershell
conda run --no-capture-output -n fyp-ai python -m pytest -m "not integration" -q
conda run --no-capture-output -n fyp-ai python -m pytest -m integration -q
```

Or run the complete suite once with Qwen healthy:

```powershell
conda run --no-capture-output -n fyp-ai python -m pytest -q
```

Inspect the report, then stop Qwen when finished:

```powershell
Get-Content .\docs\framework-comparison.md
.\scripts\model_server\stop_qwen3_server.bat
```

For plain model prompts rather than the controlled tool experiment, use the
existing [PowerShell interaction guide](local-model.md#interact-with-the-model).
