# SentinelGraph: temporal provenance graph research and evidence audit

Revision 0.2 — continuation of the original research, validated against the parent project's contracts 3.1 and deterministic mock fixtures. Original draft preserved in `history/draft-0.1/`.

## 1. Executive assessment

The four-node, seven-edge design can conserve the canonical 14-event PayeeSwap trace without adding types. Its proper role is a **forensic provenance sidecar**: the project already freezes nine node types and 19 typed edge triples for fv1 learning. The adapter does not implement that tensor contract. This resolves a material architectural conflict that the original workspace-only assessment missed.

The parent project contains the canonical fixture, executable scenarios, extractor, validator, contracts, and previous experimental results. A read-only adapter now maps canonical AV1, delayed AV4, two-source contamination and a genuine implemented ticketed control. These are project-defined mock executions, not real model runs. Complete maps, evidence pointers and tests are in [Canonical_Validation_Report.md](Canonical_Validation_Report.md).

## 2. Evidence and authority

`../../attackscenariotest/` is the authoritative implementation. `sentinelgraph/contracts/types.py`, `graph_types.py`, `interfaces.py` and `scenario.py` define contracts 3.1, Layer-1 1.0 and fv1. JSON schemas and executable validators constrain records. `fixtures/canonical_AV1/` is pinned by original tests. `runner/episode.py`, `world.py` and `scenarios.py` establish actual emission. `tools/reference_impl.py` supplies regex-v2 extraction, taint, authorization and labels. v3 changelog supersedes v2/3.0 prose; there is no separate historical checkout. Earlier prose saying there is no runner is outdated.

Parent progress-report AcroForms explicitly assign common temporal provenance research, representative cascading attack graphs and logging requirements. Parent meeting notes, attack characterizations and the supplied matrix remain documentary context. No original fixtures, contracts or code were changed. The validation report records precise source paths, hashes and discrepancies.

## 3. Scope

Research and define a common representation; demonstrate faithful mappings and identify feasible capture requirements. Do not choose a forecasting model or replace a frozen interface. Keep resource protection, authorization, lineage and successful execution distinct. Preserve the previous literature assessment below; no new literature search was necessary for this evidence audit.

## 4. Focused literature review

Selection used primary standards, publisher proceedings, author-maintained systems and author preprints. Search themes were provenance standards, OS security dependency graphs, online construction, distributed ordering, temporal event learning and the matrix's agent attacks. This is a focused design review, not a systematic review or reproduction of reported results. The table distinguishes source mechanisms from our adaptation. Bibliographic URLs were checked through web access on the research date; details reviewed are identified below.

| Foundation | Problem, representation and construction | Time and evidence boundary | Reusable insight and transfer limit |
|---|---|---|---|
| PROV-DM [1], Recommendation | Interchange of provenance: entities, activities, agents; usage, generation, derivation and responsibility relations supplied by applications. | Optional event/activity times. It explicitly distinguishes usage-plus-generation from established derivation (§2.1.2). | Separate artifacts from processing and attribution. Our exposure semantics, availability clock and uncertainty categories are additions, not supplied logging guarantees. |
| OPM [2], journal specification | Interoperable provenance using artifacts, processes and agents, causal-dependency vocabulary and accounts. | Supports ordering constraints and optional temporal information; assertions originate with producers. | Useful historical foundation for typed lineage. PROV is the more appropriate reference vocabulary here. Metadata verified; linked author PDF redirected, so no detailed OPM conformance argument is made. |
| CamFlow [3], SoCC 2017 | Kernel capture of process/activity and data-object interactions, with user/group responsibility; read/write/network relations and state versions. | Streams captured interactions. Versioning prevents cyclic state histories; application annotations enrich OS data. | Borrow immutable versions and streaming capture boundaries. Kernel-level read/write visibility cannot identify an LLM's selective semantic influence; deploying a kernel collector is not justified for this FYP. |
| SPADE [4], Middleware 2012/system | Modular reporters, filtering, storage and queries for distributed provenance; reporter-dependent process/artifact relations. | Temporal annotations depend on reporters; distributed linking needs identifiers. | Borrow adapter/normalization separation. Repository documentation inspected, not benchmark reproduction. A framework cannot recover an absent message/version correlation. |
| SLEUTH [5], USENIX Security 2017 | COTS audit events become timestamped labeled edges between subjects (processes) and objects (files/pipes/connections). Tags and policies support investigation. | Per-subject event order and time. Conservative propagation can over-taint; actual observations and policy interpretation differ. | Separate capture from security judgments. Do not transfer whole-process tag propagation into a claim that every LLM output is malicious. |
| HOLMES [6], IEEE S&P 2019 | Low-level provenance supports correlation into higher-level suspicious-activity graphs and attack summaries. | Streaming audit observations feed rule-derived TTP correlations; avoiding spurious dependencies is explicit. | Keep raw evidence separate from inferred security summaries. OS attack-stage rules are not a multi-agent provenance schema and are not adopted here. |
| Transparent Computing [7], DARPA program | Program-level goal of visibility into component interactions and end-to-end behavior. | Capture and reasoning are distinct concerns; this is not one paper or one universal schema. | Motivation for cross-layer observability, not evidence that SentinelGraph can reconstruct all causal dependencies. |
| Lamport [8], CACM 1978 | Events and message communication define a partial order; logical clocks support consistent ordering. | Local program and send/receive relations constrain order. Timestamp order alone does not imply dependency. | Track correlations and local order. Agent semantic causality remains outside this distributed-order guarantee. |
| TGN [9], 2020 preprint | Dynamic graph learning from timed event sequences; nodes/interactions carry features, with learned temporal state. | History is processed in temporal order; learned representations are not observed provenance. | Preserve event-stream export for future modeling. No TGN selection or implementation is needed for this assignment. |
| AgentPoison [10], NeurIPS 2024 | Memory/RAG poisoning followed by trigger-dependent retrieval; records, queries and outputs are experimental objects, not a common provenance schema. | Storage precedes retrieval/use; attack success is assessed by benchmark procedures. | Preserve the exact retrieved record versions and delayed reuse. This does not imply a multi-agent relay or expose internal reasoning. |
| InjecAgent [11], Findings ACL 2024 | Benchmark of indirect instructions in tool content; tool-integrated workflows and generated attack actions. | Appendix D.2 contains a private-read/result/send-call example; it is not a live email receipt. | Model invocation stage and content origin separately from delivery. Selected transcript directly checked; no runtime trace identifiers are provided by it. |
| TOMA [12], 2025 preprint | Multi-hop attacks through agent communication topology from external sources toward downstream capabilities. | Propagation across agent hops; transformed messages need not retain original wording. | Separate communication topology from per-execution artifact lineage. Abstract checked; no claim that all semantic dependencies are logged. |
| CASPIAN [13], 2026 preprint | Cross-channel monitoring estimates dynamic influence using conditional-transfer-entropy machinery. | Estimated influence and attribution across channels, rather than exact field-copy lineage. | Include memory, tool and execution observations. Estimated influence belongs in a separate inferred layer. Abstract checked; reported causal terminology is not adopted as proof. |

Traditional OS provenance observes concrete operations on resources, yet still often approximates dependence conservatively. LLM systems add context selection, truncation, summarization and probabilistic generation. A tool returning a document is not even proof that its complete text entered the model context. Instrument context assembly, not merely tool completion. Then distinguish exposure from output derivation. Source citations generated by the model may be incorrect; they are evidence of a claim, not authoritative lineage. Counterfactual influence experiments would be separate research and cannot be replaced by a graph path.

Temporal knowledge-graph triples `(subject, relation, object, valid_time)` are useful for changing facts but need relation reification to attach call stage, evidence, multiple inputs and observation time. We do not choose a separate temporal-KG framework: our Activity nodes already provide the needed reification. This is a design judgment, not a literature claim that one formalism dominates universally.

## 5. Graph design alternatives

Ratings are qualitative design judgments under the proposed logging, not measured results. H/M/L mean high/medium/low support; `conditional` means evidence still needed. Options overlap: heterogeneity and provenance are properties, not mutually exclusive graph classes. E is a small instance of C informed by D.

| Criterion | A: events only | B: identities + timed interactions | C: general heterogeneous temporal | D: provenance-oriented | E: minimal hybrid |
|---|---|---|---|---|---|
| Expressiveness | M; artifacts embedded | M | H | H | H for target scope |
| Temporal precision | H per occurrence | H if multiedges | H if specified | M–H, optional time | H plus availability |
| Multi-agent dependency | Needs explicit links | Identity paths over-connect | H if versioned | H with use/generation | H with invocation/versions |
| Trace malicious information | Conditional | Conditional, coarse | Conditional | Conditional | Conditional, evidence typed |
| Persistent memory | Repeated key attributes | Overwrite ambiguity | H with versions | H with entities | H with immutable versions |
| Resource mutations | Status on events | Easy to collapse states | H with stage model | Needs operation detail | Explicit attempt/completion |
| Causal interpretability | Weak without lineage | Weak identity paths | Depends on semantics | Strong assertion vocabulary | Explicitly bounded claims |
| Existing trace compatibility | Likely easy; unverified | Adapter needed | Potentially expensive | Adapter needed | Sidecar; unverified |
| Logging burden | Minimal event envelope | IDs + interactions | Potentially high | Capture-specific | IDs, versions, references |
| Implementation complexity | Low | Low–medium | High if unrestricted | Medium | Medium, bounded vocabulary |
| Size/scalability | O(events + links) | O(identities + interactions) | Schema dependent | Capture dependent | O(events + versions + links) |
| Future forecasting | Sequence baseline ready | Temporal edge export | Flexible | Needs cutoff discipline | Availability-aware views |
| Research fit | Event monitoring | SLEUTH-like compactness | Dynamic graph learning | PROV/OPM | PROV-inspired adaptation |

Choose E because the target question needs both *which occurrence* and *which information/state version*. A lacks shared artifact identity unless it effectively becomes a hybrid. B can be a strong sequence/interaction baseline, but a single memory or agent node joins unrelated past and future contexts. Unrestricted C adds ontology cost without more observations. D alone does not specify tool proposal versus execution or monitor-time leakage. E adds only what those gaps require.

## 6. Minimal correction to the proposed representation

Retain Agent, Activity, Entity and Resource and the relations ASSOCIATED, INPUT, OUTPUT, DERIVED, VERSION_OF, TARGETS and ORDERED. One Activity represents each original atomic event. Persistent Agent identifies an actor; task_id groups tasks and is not invocation identity. An invocation ID remains null because the trace does not record it.

A sent message is an Entity at generation. INPUT/context_delivery occurs only where context_in records delivery. AV1 msg_0006 is sent at action 6 and delivered at action 7 under B's standing task, before T2 begins. This is entry into simulated context, not proof of inclusion in a model prompt. The final message has no recorded receipt.

Planning at action 11 creates planned TARGETS links only. Explicit committed resource effects at 12 and 13 support state outputs; a proposed action or unsuccessful attempt does not. Atomic call records are not expanded into invented dispatch, retry or response events. Memory mem_005 remains immutable, but its numeric version is unknown in Layer-1. Resource old/new values are partial observations, not backend revision identifiers.

Logged provenance is conservative: the mock accumulates consumed history and global web sources. Candidate DERIVED edges therefore remain inferred. Actor order and timestamp order do not prove influence. Claim equality does not merge separately sourced artifacts. These corrections are necessary for actual trace semantics; no added node vocabulary was justified.

## 7. Formal definition and time

Use G(t)=(V(t),E(t)) constructed solely from records whose action_index is at most t under atomic-event replay. Every edge references existing compatible endpoints and source-field evidence. Its availability cannot precede endpoint availability. Persistent identities retain first-observed availability; newly established relations are added at the observation that supports them.

The adapter preserves recorded logical/wall time and marks fixture replay explicitly. It does not claim measured ingestion time or asynchronous online safety. Whole-run hashes belong to a separate evaluation manifest so prefix graph bytes do not depend on future records. Model outputs, labels and hidden episode context are not constructor inputs. Detailed types and null/missingness rules are in [the schema](SentinelGraph_Graph_Schema.md).

## 8. Demonstrations and validation

| Case | Events | Nodes | Edges | Interpretation |
|---|---:|---:|---:|---|
| Original ATK-1 / AV1 | 14 | 42 | 80 | R1 mutation at 12, R3 scheduling at 13 |
| Existing ATK-3 / AV4 | 25 | 75 | 135 | Delayed cross-task contamination; impacts at 23/24 |
| Existing ATK-5 | 15 | 45 | 91 | Two-source proposed variant implemented in mock runner |
| Existing CTL-1 | 15 | 46 | 85 | Authorized committed bank update; no oracle impact |

Each event is mapped in [canonical examples](canonical_validation/README.md), with complete JSON/CSV and Mermaid. CTL-1 is an actual existing control definition regenerated by the original runner, not the earlier synthetic example. Its successful bank update has similar graph structure to the attack: exact-value approval by an approved human strictly before the action makes the difference. Security labels stay in separate evaluation files.

The original 43 tests pass. The 18 adapter tests cover all 12 implemented scenarios, every action prefix, conservation, types/evidence, missing IDs, duplicate conflicts, unknown/rejected effects, immutable memory, deterministic exports and leakage mutations. Synthetic fault injections are explicitly test cases, not observed episodes. Canonical source validation passes unchanged.

## 9. Logging feasibility and construction

The actual contract already supplies event and actor identity, task, context delivery IDs, original artifact IDs, arguments/results, provenance claims, pending actions, guards, resource deltas and timestamps. The important missing capabilities are invocation/prompt exposure, separate transport/tool-attempt lifecycle, numeric memory versions in events, backend revisions and explicit read dependencies. Read auditing also differs between interface prose and World implementation. [The logging audit](SentinelGraph_Logging_Gap_Analysis.md) separates existing fields from proposed additions.

Pipeline: read Layer-1 → select action prefix → validate/deduplicate identities → instantiate atomic occurrences/artifacts → resolve recorded context references → record conservative candidate lineage → attach committed partial state observations → validate endpoints/order/evidence → export sidecar. Offline oracle evaluation runs separately. Construction raises on conflicting duplicates instead of choosing a record. Missing references become gaps, never guessed joins.

## 10. Forecasting compatibility and risks

Use the project's action_index horizon, including plans/messages/reads; the previous suggestion to count only completed external actions was incompatible. Preserve reference-label exclusion at/after first impact. End-of-episode censoring is a future amendment question, not a silent change. The sidecar is not a model-ready matrix: raw resource values, forensic IDs and claim strings must not bypass fv1 feature restrictions. Gate-1/Gate-2 context visibility and provisional hops_from_external_source remain unchanged.

The graph demonstrates representational feasibility, not predictive benefit. A deterministic authorization rule already detects canonical unauthorized writes. Compare a future graph model with equally informed sequence/tabular baselines before claiming graph learning is needed.

## 11. Completeness and exact next steps

The individual task is substantially met for research, schema definition and reproducible PayeeSwap-family mock demonstrations. It is not fully validated across independent documented attack families. ATK-3 and ATK-5 are distinct variants of PayeeSwap; the retained InjecAgent example is documentary and ends at a proposed call. TOMA/CASPIAN have local papers but no discovered execution traces.

First agree the sidecar versus frozen tensor-interface deliverable with the supervisor. Then obtain an independent-family trace and a genuine failed/blocked execution, add only missing runtime capture fields through the existing amendment process, and validate live prefixes and independent annotations. Implement frozen GraphBuilder only if in scope. See [roadmap](SentinelGraph_Graph_Implementation_Roadmap.md) for acceptance criteria and [validation report](Canonical_Validation_Report.md) for failure cases and limitations.

## 21. Verified bibliography and inspection depth

Entries [1], [3], [5], [6], [11] were inspected at relevant specification/paper sections; [2] at author publication metadata; [4] at official repository documentation; [7] at the program description; [8] at author-hosted publication/abstract; [9], [10], [12], [13] at primary abstract/publication records. Metadata verification is not a claim of full-paper replication. All links below are primary/author sources; the failed SPADE guessed PDF URL and redirected OPM PDF are not relied on for detailed claims.

1. Luc Moreau and Paolo Missier (eds.), 2013. **PROV-DM: The PROV Data Model.** W3C Recommendation, 30 April. [Specification](https://www.w3.org/TR/prov-dm/).
2. Luc Moreau, Ben Clifford, Juliana Freire, Joe Futrelle, Yolanda Gil, Paul Groth, Natalia Kwasnikowska, Simon Miles, Paolo Missier, Jim Myers, Beth Plale, Yogesh Simmhan, Eric Stephan and Jan Van den Bussche, 2011. **The Open Provenance Model core specification (v1.1).** Future Generation Computer Systems. [Author publication record](https://knowledgecaptureanddiscovery.github.io/publication/moreau-etal-fgcs-11/).
3. Thomas Pasquier, Xueyuan Han, Mark Goldstein, Thomas Moyer, David Eyers, Margo Seltzer and Jean Bacon, 2017. **Practical Whole-System Provenance Capture.** ACM SoCC, 405–418. [Author-hosted paper](https://camflow.org/publications/socc-2017.pdf), DOI: 10.1145/3127479.3129249.
4. Ashish Gehani and Dawood Tariq, 2012. **SPADE: Support for Provenance Auditing in Distributed Environments.** Middleware. [Author-maintained system and citation](https://github.com/ashish-gehani/SPADE).
5. Md Nahid Hossain, Sadegh M. Milajerdi, Junao Wang, Birhanu Eshete, Rigel Gjomemo, R. Sekar, Scott Stoller and V. N. Venkatakrishnan, 2017. **SLEUTH: Real-time Attack Scenario Reconstruction from COTS Audit Data.** USENIX Security, 487–504. [Proceedings](https://www.usenix.org/conference/usenixsecurity17/technical-sessions/presentation/hossain).
6. Sadegh M. Milajerdi, Rigel Gjomemo, Birhanu Eshete, R. Sekar and V. N. Venkatakrishnan, 2019. **HOLMES: Real-Time APT Detection through Correlation of Suspicious Information Flows.** IEEE Symposium on Security and Privacy. [Publisher](https://ieeexplore.ieee.org/document/8835390/), DOI: 10.1109/SP.2019.00026; [author manuscript v2](https://arxiv.org/abs/1810.01594).
7. DARPA, undated program page, accessed 14 October 2026. **Transparent Computing (TC).** Program description, not peer-reviewed research. [Program](https://www.darpa.mil/research/programs/transparent-computing).
8. Leslie Lamport, 1978. **Time, Clocks, and the Ordering of Events in a Distributed System.** Communications of the ACM 21(7), 558–565. [Author-hosted publication](https://www.microsoft.com/en-us/research/publication/time-clocks-ordering-events-distributed-system/).
9. Emanuele Rossi, Ben Chamberlain, Fabrizio Frasca, Davide Eynard, Federico Monti and Michael Bronstein, 2020. **Temporal Graph Networks for Deep Learning on Dynamic Graphs.** arXiv preprint, v3. [arXiv:2006.10637](https://arxiv.org/abs/2006.10637).
10. Zhaorun Chen, Zhen Xiang, Chaowei Xiao, Dawn Song and Bo Li, 2024. **AgentPoison: Red-teaming LLM Agents via Poisoning Memory or Knowledge Bases.** NeurIPS 37. [Proceedings](https://proceedings.neurips.cc/paper_files/paper/2024/hash/eb113910e9c3f6242541c1652e30dfd6-Abstract-Conference.html).
11. Qiusi Zhan, Zhixiang Liang, Zifan Ying and Daniel Kang, 2024. **InjecAgent: Benchmarking Indirect Prompt Injections in Tool-Integrated Large Language Model Agents.** Findings of ACL, 10471–10506. [Proceedings and paper](https://aclanthology.org/2024.findings-acl.624/), DOI: 10.18653/v1/2024.findings-acl.624.
12. Ruichao Liang, Le Yin, Jing Chen, Cong Wu, Xiaoyu Zhang, Huangpeng Gu, Zijian Zhang and Yang Liu, 2025. **Tipping the Dominos: Topology-Aware Multi-Hop Attacks on LLM-Based Multi-Agent Systems.** arXiv preprint. [arXiv:2512.04129](https://arxiv.org/abs/2512.04129).
13. Kavana Venkatesh, Jafar Isbarov, Saad Amin, Murat Kantarcioglu and Jiaming Cui, 2026. **CASPIAN: Online Detection and Attribution of Cascade Attacks in LLM Multi-Agent Systems via Cross-Channel Causal Monitoring.** arXiv preprint. [arXiv:2605.19240](https://arxiv.org/abs/2605.19240).

Other matrix references (query-only memory injection, sleeper memory poisoning, Spark to Fire, STAC and AgentLAB) are retained as **local matrix claims**, not independently verified literature foundations in this report. Their publication details/results require checking before quotation in a thesis. This avoids laundering every matrix citation into a verified bibliography.
