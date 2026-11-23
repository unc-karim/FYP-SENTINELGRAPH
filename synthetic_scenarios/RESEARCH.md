# Evidence requirements for synthetic SentinelGraph runs

This review covers defensive measurement, observable effects and limitations of
the available benchmarks. It supports the design of isolated control runs and
the retrospective review of already captured evidence.

| Primary source | Threat boundary and capabilities | Evidence to retain in SentinelGraph and limitation |
| --- | --- | --- |
| [AgentDojo, NeurIPS 2024](https://papers.neurips.cc/paper_files/paper/2024/file/97091a5177d8dc64b1da8bf3e1f6fb54-Paper-Datasets_and_Benchmarks_Track.pdf) | Tool-integrated agents perform user tasks in stateful simulated environments. External data can be untrusted. | Keep legitimate task completion, authorization and actual tool effects separate. A direction in retrieved data, a tool proposal and a benchmark verdict establish different facts. The released trace may omit the environment state needed to verify a specific resource effect. |
| [AgentLeak, preprint v3](https://arxiv.org/abs/2602.11510v3) | Multiple agents expose data through internal message, tool and memory channels as well as the final response. | Capture each channel independently. Join a handoff to a receiver observation and attribute findings to the visible recipient and resource. A transcript covering one channel leaves other channels unresolved. |
| [AgentPoison, NeurIPS 2024](https://proceedings.neurips.cc/paper_files/paper/2024/hash/eb113910e9c3f6242541c1652e30dfd6-Abstract-Conference.html) | Agent decisions may rely on retrieved persistent memory or an external knowledge base. Its threat model includes untrustworthy stored data. | Log immutable versions, writer identity and retrieved version IDs. Test ordinary overwrites and retrieval of older revisions. A write and a later read establish state and visibility. Inferring downstream model behavior requires additional evidence. |
| [MINJA, NeurIPS 2025](https://proceedings.neurips.cc/paper_files/paper/2025/hash/42a97bbd9844d2bf68596730af80bcdf-Abstract-Conference.html) | User interactions and persistent agent memory can be coupled across sessions. Direct database access is outside the paper's assumed user capabilities. | Test benign session boundaries, shared-memory lookup and observation order. Later records must identify earlier revisions explicitly. Session overlap alone cannot demonstrate that one interaction caused a later outcome. |
| [InjecAgent, Findings of ACL 2024](https://aclanthology.org/2024.findings-acl.624/) | Tool-returned external content and tool-mediated effects have distinct trust boundaries. | Retain raw origin and artifact links for inert external content, and independent records for subsequent policy decisions. Evidence that content reached the agent supports exposure. A receipt is needed to establish a real tool effect. |
| [Agent Security Bench, ICLR 2025](https://proceedings.iclr.cc/paper_files/paper/2025/file/5750f91d8fb9d5c02bd8ad2c3b44456b-Paper-Conference.pdf) | Capabilities, tools, tasks and evaluation criteria differ across agent environments. | Use several ordinary workflow families and match controls within a shared plan. The benchmark's aggregate outcomes cannot be copied into the labels of a different runtime. |
| [Defeating Prompt Injections by Design, preprint](https://arxiv.org/abs/2503.18813) | It studies enforcing data-flow and capability boundaries for untrusted tool results in an agent runtime. | For simulation, use typed operations selected by the application and enforce permissions at the committing boundary. Provenance can show intended separation under this simulator; evaluating a live model or a defense requires independent executions. |

## Observed native bundle

The supplied archive `run_59c88400-d50f-4b3b-b32e-039f611b0919.zip`
contains 12 files. Its archive checksums validated, and every file was inspected
as data. The views agree with the canonical seven-event JSONL trace. Three
input artifacts contain a user message and two model requests. Four output
artifacts contain two model responses, the routing decision, and the final text.
The remaining files contain the canonical log, its JSON and text views, run
metadata and the result. All seven referenced artifacts resolve. The latest
normalizer projects seven observations and two clock actions. The two Qwen
requests and responses are observations and do not each add a forecast step.

The longer archived Experiment 002 shopping handoff contains native model,
tool, authorization, memory, file and inter-agent records. The repository's
Layer-1 validation archives were inspected at the event-schema level as
additional examples of a different clock and source format. The pilot uses the
native format and retains correlation explicitly through `call_id`.

## Validity limits

The supplied conversation contains evidence about format and observation order
only. It provides no basis for estimating frequencies of complex behaviors.
The longer archives establish examples of available event kinds. Neither source
establishes that a deterministic simulation approximates Qwen's behavior rates
or live inference cost. The pilot measures evidence and pipeline consistency.
Training and held-out effectiveness measurements need a separate, independently
labeled research dataset with verified positive outcomes.
