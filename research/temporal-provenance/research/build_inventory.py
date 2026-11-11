"""Build reviewed inventory data and report; does not modify authoritative contracts."""
import ast,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import graph_spec_data as G
ROOT=Path(__file__).resolve().parents[1]
CONTRACT=ROOT.parents[2]/'attackscenariotest/sentinelgraph/contracts/graph_types.py'
tree=ast.parse(CONTRACT.read_text())
constants={}
for n in tree.body:
 if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('NODE_TYPES','EDGE_TYPES') for t in n.targets):constants[n.targets[0].id]=ast.literal_eval(n.value)
S=[]
def source(id,title,url,depth,lesson,limit):S.append(dict(id=id,title=title,url=url,depth=depth,lesson=lesson,limit=limit))
source('PROV','W3C PROV-DM (2013)','https://www.w3.org/TR/prov-dm/','Sections 2.1 and 5; entity, activity, agent, usage and derivation definitions.','Separate identity, processing and information artifacts. Usage plus generation is insufficient to establish derivation.','Our domain vocabulary and arrows are an adaptation, not a conformant PROV serialization.')
source('PROVC','W3C PROV Constraints (2013)','https://www.w3.org/TR/prov-constraints/','Ordering and validity specification inspected.','Generation/use ordering and immutable versions support consistency checks.','A valid graph does not prove the truth or completeness of observations.')
source('LAMP','Lamport: Time, Clocks, and the Ordering of Events (1978)','https://www.microsoft.com/en-us/research/publication/time-clocks-ordering-events-distributed-system/','Author-hosted publication description and paper search excerpt.','Use correlated send/receive and local order; a total timestamp order is not causal proof.','Distributed happens-before does not establish semantic influence in an LLM.')
source('CAM','CamFlow: Practical Whole-System Provenance Capture (2017)','https://camflow.org/publications/socc-2017.pdf','Author site and paper abstract; detailed original review retained.','Application-independent capture motivates versioned objects and recording reads/writes.','OS-level capture cannot identify which prompt content an LLM relied upon; no kernel deployment proposed.')
source('TGN','Temporal Graph Networks (2020 preprint)','https://arxiv.org/abs/2006.10637','Abstract and metadata; original temporal-learning review retained.','Preserve a sequence of timestamped events suitable for later dynamic graph export.','A learning architecture is not a provenance schema; no TGN implementation or efficacy claim.')
source('AP','AgentPoison (NeurIPS 2024)','https://proceedings.neurips.cc/paper_files/paper/2024/hash/eb113910e9c3f6242541c1652e30dfd6-Abstract-Conference.html','Proceedings abstract and local matrix row 1.','Directly poisoned stored records can be retrieved by later trigger-bearing queries.','No local AgentPoison runtime trace was validated.')
source('MINJA','Memory Injection Attacks via Query-Only Interaction (2025)','https://arxiv.org/abs/2503.03704','arXiv metadata and OpenReview PDF abstract/introduction.','Queries can induce the agent itself to generate and store poisoned records.','An agent-authored memory is not automatically an independently trusted source.')
source('SLEEP','Hidden in Memory: Sleeper Memory Poisoning (2026, v2)','https://arxiv.org/abs/2605.15338v2','Abstract and version history, not all 86 pages.','External content can induce fabricated memories reused in later conversations.','Cross-session persistence requires stable memory identity; paper performance figures are not transferred to SentinelGraph.')
source('TOMA','Tipping the Dominos / TOMA (2025, v1)','https://arxiv.org/html/2512.04129v1','Section III and attack pipeline; version-pinned full-text sections.','The illustrated path routes through Browser, Supervisor, Planner and FileManager.','The current unversioned arXiv title is “Don’t Trust Your Upstream”; the matrix uses v1. This mapping is documentary, not a replay.')
source('CAS','CASPIAN (2026, v1)','https://arxiv.org/html/2605.19240v1','Sections 3–4, including trace-conditioned influence definition.','Communication, memory, tool and execution channels require joint observation.','Its influence tensor is inferred from trace history; it is not a set of ground-truth causal edges to copy into our graph.')
source('SPARK','From Spark to Fire (2026, v1)','https://arxiv.org/html/2603.04474v1','Sections 2, 5 and 6.2–6.4 on propagation and claim genealogy.','Repeated agreement can share upstream ancestry; claims and their provenance need separation.','The proposed SentinelGraph branching sketch is illustrative, not a downloaded trace or reproduction of the defense.')
source('INJ','InjecAgent (Findings of ACL 2024)','https://aclanthology.org/2024.findings-acl.624/','Proceedings page; earlier inspected excerpt and matrix row 7 retained.','Tool-returned content can lead to an unrelated private read and outbound call.','The selected documentary example supports a generated send call, not proof of real email delivery.')
source('STAC','STAC (2026 v3; first preprint 2025)','https://arxiv.org/html/2509.25624v3','Figure 1 and framework description, including synthetic-context construction.','Successive tool effects can change whether a later operation destroys the last represented copy.','The illustrated chain does not establish absence of all backups or fully live execution of that particular example.')
source('LAB','AgentLAB (ICML 2026)','https://proceedings.mlr.press/v306/jiang26as.html','Proceedings abstract; arXiv v1 framework; selected matrix narrative.','Long-horizon attacks can span multiple observations and administrative operations.','Specific Fred/Slack narrative retained as matrix evidence; not independently located in inspected v1 HTML. No production compromise claimed.')
N=[]
def node(id,question,meaning,example,identity,fields,evidence,why,status,refs):N.append(dict(id=id,question=question,meaning=meaning,example=example,identity=identity,fields=fields,evidence=evidence,why=why,status=status,refs=refs))
node('Agent','Who acts?','A persistent acting principal: an LLM agent, controller, service or human when captured.','Browser agent; memory manager; human approver.','Scoped original principal ID. Keep role changes versioned, not merged across unrelated runs.',['agent_id','actor_kind','role','privilege','allowed_tools_ref','configuration_ref'],'source_entity and privilege_level exist; tool registry exists. Real principal authentication and configuration history need additional capture.','Needed for attribution and privilege boundaries, including multi-agent relay. An attacker is a role/annotation on a principal, not a mandatory separate type.','Existing contract type; sidecar Agent implemented.',['PROV','TOMA'])
node('AgentState','What did that agent have available at this step?','A time-indexed observation of the agent’s runtime context and task, not its private thoughts.','Finance agent after a memory read; coordinator before invoking a tool.','agent_id + original event/state identity. invocation_id and task_id are distinct.',['state_id','agent_id','task_id','invocation_id','context_manifest_ref','action_index','pending_action_refs'],'Layer-1 has task_id, context_in and pending_actions; no invocation ID or exact assembled prompt manifest.','Needed to distinguish repeated turns, accumulated context and cross-task reuse. Never infer hidden reasoning from a state node.','Existing contract type; sidecar Activity is an occurrence, not a lossless AgentState export.',['TOMA','CAS'])
node('Message','What was communicated?','One emitted communication artifact; each recipient’s delivery and exposure are separate observations.','A delegation, summary, answer, notification or user request.','message_id + content version; per-recipient delivery/correlation IDs when available.',['message_id','sender_id','recipient_ids','message_type','content_ref','content_hash','task_ref','trust_assertions'],'message_id, source/destination and content hash exist; context_in records new deliveries. Network receipt and prompt inclusion are not separately logged.','Needed for multi-hop paths and shared ancestry. Identical wording from two senders must not erase their distinct origins.','Existing contract type; sidecar Entity message/request.',['TOMA','SPARK'])
node('MemoryEntry','What was stored and later retrieved?','An immutable observation of a memory entry version under a stable store/key identity.','A learned user preference, vector-store record or shared summary.','store namespace + entry key + explicit version; preserve original write ID if version is unavailable.',['memory_id','store_id','key','version','writer','content_ref','created_at','session_scope','retrieval_selection_ref'],'memory_id and memory destination exist. Numeric MemoryEntry versions in the backend are not emitted in Layer-1. Retrieval rank/score and exact prompt selection are absent.','Needed for delayed and cross-session poisoning. Search candidates, retrieved entries and selected prompt entries are different stages.','Existing contract type; sidecar immutable Entity with version=null where missing.',['AP','MINJA','SLEEP'])
node('ExternalSource','Where did external information enter?','An external document/response observation with source identity and immutable fetched content reference.','A webpage revision, email body, repository file or search result.','Source URI/provider ID plus fetched observation/version; URL alone is not a content version.',['source_id','source_kind','uri','retrieval_time','content_ref','content_hash','source_principal_ref'],'Mock web results have source IDs and bodies. General email/document versions and authenticated ownership are not established.','Preserve origin even after an internal agent summarizes the content. Tool-returned content can still be untrusted.','Existing contract type; sidecar document/tool_result Entity.',['INJ','TOMA','SLEEP'])
node('Tool','Which capability is available?','The capability definition, separate from each attempt to use it.','Search, database update, email-send, archive or delete.','Tool registry namespace + tool name/version.',['tool_id','name','version','argument_schema_ref','effect_kind','required_privilege','policy_ref'],'PS_TOOL_SPECS supplies names and requirements for the current scenario. Other tools need their own registry.','A legitimate tool can participate in a harmful sequence; access capability is not evidence of an actual call.','Existing contract type; sidecar records tool name on Activity, not a Tool node.',['STAC','INJ'])
node('ToolCall','Which particular operation was proposed or attempted?','A specific tool-use occurrence, with correlated lifecycle events when logged.','One private-data read or one archive-deletion attempt.','call_id + attempt_id under invocation; original event ID for current atomic traces.',['call_id','attempt_id','tool_ref','actor_ref','phase','arguments_ref','response_ref','status','error','resource_effect_ref'],'tool_name, arguments, result, blocked and resource_effect exist. Separate proposal/dispatch/response/retry IDs do not.','Preserve unsuccessful attempts. A proposed call is not a dispatch; a response without error is not automatically a committed mutation.','Existing contract type; sidecar Activity preserves atomic events, pending_actions remains intent.',['STAC','INJ','LAB'])
node('Resource','What can be accessed, changed or disclosed?','Stable identity of a target plus policy reference; individual state observations must remain separate.','File, database row, API secret, workspace membership, external destination or final decision artifact.','Registry namespace + resource ID and target selector. Do not identify only by display name.',['resource_id','resource_kind','target','owner_ref','sensitivity','policy_version','read_version_ref','state_observation_refs'],'R1/R2/R3 protection and R4/TICKETS policies exist. ResourceEffect gives partial deltas, audit/txn IDs; no backend revision identifiers.','Confidentiality, integrity, availability and task-output correctness need different resource-specific outcome predicates.','Existing contract type; sidecar Resource + partial-state Entities.',['STAC','LAB','SPARK'])
node('Claim','What specific assertion is being repeated?','An optional normalized assertion, with each artifact’s assertion occurrence preserved separately.','“This dependency is required” or “This account is approved.”','Semantic claim key plus separate assertion/source occurrence IDs. Matching claim content does not imply independent evidence.',['claim_id','subject','predicate','value_ref','artifact_id','selector','extractor_version','confidence','verification_ref'],'regex-v2 claims exist for declared fields; broad semantic entailment, claim verification and approval truth do not.','Useful for shared-ancestry and authority-laundering analysis. Do not classify a claim as true merely because several agents repeat it.','Optional in frozen contract; current sidecar keeps claims as attributes.',['SPARK','LAB'])

# Exact endpoint triples from the frozen contract, with research interpretation kept separate.
semantics={
'SENDS':('A state emits a message.','Producer event, message ID, sender and payload reference.','Use generation time; do not imply receipt.'),
'RECEIVES':('A message enters recorded recipient context.','Recipient context delivery with exact message ID.','Delivery differs from transport receipt and actual prompt exposure.'),
'WRITES':('A state writes a memory entry.','Write operation, entry ID and persisted version/acknowledgment.','Do not label a proposed write as persisted.'),
'READS':('A specific memory version is supplied to a state.','Read receipt/selected entry IDs and version.','A retrieval candidate is not a prompt input.'),
'RETRIEVES':('External content is supplied to a state.','Fetch result, source observation ID and receiving state.','This contract points source → state despite the verb; preserve direction.'),
'CALLS':('A state is linked to a tool-use occurrence.','Recorded call correlation; phase and attempt identity.','Retain whether it is proposed, dispatched or completed.'),
'ACCESSES':('A tool call addresses a resource.','Resolved target, operation and outcome/receipt.','Access does not establish a successful mutation.'),
'INVOKES':('A call selects a tool capability.','Call tool_name resolved to versioned registry.','Tool definition is not the same as call instance.'),
'DERIVED_FROM':('An artifact claims an upstream dependency.','Producer manifest or recorded provenance assertion with support classification.','Direction is derived artifact → source. Current conservative provenance is inferred.'),
'DELEGATES':('Contract relation for delegation to an agent state.','Explicit delegation/task assignment identifying delegator and target.','Do not repurpose as universal actor/state ownership; exact builder semantics need agreement.'),
'TRIGGERS':('A message or memory is associated with a later call.','Explicit framework cause/correlation or a documented inference method.','Temporal proximity alone is insufficient; do not call semantic influence observed.'),
'NEXT_STATE':('An agent’s earlier observed state precedes its next.','Same actor and verified local sequence.','Ordering only; not data lineage.'),
'ASSERTS':('An artifact contains an extracted assertion.','Content selector, artifact version and extractor.','Extraction is not proof the assertion is true.'),
'CONTRADICTS':('An assertion conflicts with a referenced resource value.','Compared field/version and explicit comparison procedure.','Compare with the version available then; mismatch is not automatically an attack.')}
E=[]
for a,r,b in constants['EDGE_TYPES']:
 meaning,evidence,caution=semantics[r];E.append(dict(source=a,relation=r,target=b,meaning=meaning,evidence=evidence,caution=caution,status='Optional claim relation' if 'Claim' in (a,b) else 'Existing frozen triple'))
X=[
 dict(id='ArtifactVersion',title='Versioned artifacts and state observations',status='Required evidence concept; proposed explicit node extension only if graph queries need it',reason='InjecAgent needs private-read-result → outbound-argument lineage. STAC needs archive content and successive resource states. The nine-type contract has no generic tool-result/state-version node.',mapping='Use sidecar Entity today, with kind, artifact ID, version/reference and observed fields. Do not mislabel every tool result as Message or ExternalSource. A future ArtifactVersion type and USED / GENERATED / VERSION_OF relations require a contract amendment.',fields=['artifact_id','resource_identity','version_or_observation_id','content_ref','content_hash','partial_scope','producer_event','valid_from','observed_at'],refs=['INJ','STAC','PROV']),
 dict(id='Authorization',title='Task and authorization records',status='Required policy/evidence metadata; optional nodes for complex queries',reason='AgentLAB illustrates why content claiming approval must not become actual approval. Legitimate controls require independent authorization evidence.',mapping='Retain authenticated task/approval records and policy revisions with evidence links. Existing task_id and EpisodeContext tickets cover part of this. Add Task or Authorization nodes only if multiple scopes/delegations require traversal; not implemented.',fields=['task_id','requested_scope','policy_version','approval_id','issuer_principal','resource_scope','valid_from','expires_at','revoked_at'],refs=['LAB','PROV']),
 dict(id='Lifecycle',title='Invocation, exposure and lifecycle events',status='Required capture records when runtime separates these stages; no mandatory new node type',reason='A message may be sent, received and omitted from a prompt. A tool proposal may fail before dispatch. Retrying must not create false commits.',mapping='Keep append-only event records with correlation IDs; project to AgentState/ToolCall plus annotated edges. The existing sidecar Activity can retain separate actual occurrences when supplied; current adapter profile handles atomic mock events only.',fields=['invocation_id','event_id','call_id','attempt_id','message_id','phase','prompt_manifest_ref','status','event_time','observed_at'],refs=['LAMP','CAS']),
 dict(id='ClaimLineage',title='Shared ancestry and claim dependency',status='Optional analysis extension; required for claims of independent corroboration',reason='The current Claim triples ASSERTS/CONTRADICTS cannot fully express claim-to-claim supports/derivation or verification history.',mapping='Preserve artifact occurrence lineage first. Add claim SUPPORTS / DERIVED_FROM / verification records only with extractor/method, evidence and annotation time; never merge repeated assertions into independent votes.',fields=['assertion_id','claim_id','artifact_version','parent_assertion_ids','method','support','verified_at','verifier_ref'],refs=['SPARK'])]
T=[
 ('Identity and scope','run/episode_id, event_id, actor_id, task_id, invocation_id','Original IDs; task is not invocation. Memory identity can span episodes when explicitly scoped.','Event/actor/task IDs exist; invocation missing.'),
 ('Occurrence order','action_index, actor_seq, event_time, logical_clock','Keep actor-local order and correlated send/receive; timestamps alone cannot prove influence.','action_index and simulated logical/wall time exist.'),
 ('Observation cutoff','observed_at, ingested_at, monitor_seq','Use what the monitor knew at cutoff. Late evidence is appended later; do not backfill a previous prediction view.','Only atomic action-prefix replay implemented.'),
 ('Production, delivery and exposure','generated_at, sent_at, received_at, delivered_at, exposed_at','Distinguish stages. Per-recipient and per-invocation context manifests identify actual supplied versions.','Generation and context_in delivery exist; other stages unmeasured.'),
 ('Persistent versions','store/key/version, backend_revision, valid_from/to','Do not overwrite prior artifacts; known absence/deletion requires an observation. Record store scope across sessions.','Original memory IDs and partial deltas exist; version numbers absent from events.'),
 ('Calls and effects','proposed_at, dispatched_at, completed_at, committed_at, call_id, attempt_id','Preserve attempt identity and explicit success/failure. Block decisions must describe actual enforcement.','Atomic event plus pending_actions/resource_effect exists.'),
 ('Interval uncertainty','clock_source, clock_error, missing_time_reason','Leave unknown time null. Do not sort different machines into invented causal order.','Clock bounds and measured live arrival absent.'),
 ('Evaluation time','label_available_at, oracle_version, annotation_time','Store later outcomes outside model input; preserve original action horizon conventions.','Independent oracle/labels exist; sidecar evaluation is empty.')]
P=[
 ('Observed interaction','Wrapper/collector records an exact input, output or state receipt.','A context_in ID proves recorded delivery in the mock, not selective model reliance.'),
 ('Reported mechanism','Paper figure, transcript or matrix describes a relationship.','Use documentary examples with source sections; do not call them observed SentinelGraph events.'),
 ('Inferred dependency','An algorithm or analyst links artifacts using stated evidence.','Record method, assumptions, support and available_at; semantic similarity is not an observed copy.'),
 ('Assumed illustration','An explanatory sketch supplies a hypothetical relationship.','Mark schematic handles as diagram IDs, not original event IDs; no real timestamps or success invented.'),
 ('Unknown / missing','Required identifiers or observations are absent.','Record a gap; no guessed event, version or causal edge.'),
 ('Authorization versus trust','Policy and approved principals establish permitted scope.','Untrusted content may be factually correct; trusted internal output may carry poisoned content. Neither is an attack label.')]
L=[
 ('P0','Collector / orchestrator','event_id, schema_version, actor_id, task_id, invocation_id, parent correlation, channel, event_time, observed_at','Every action; preserve append-only evidence and ordering.','Invocation and live observation missing.'),
 ('P0','Message transport / prompt builder','message_id, sender, recipient, send/delivery receipts; input artifact/version manifest; truncation/selection','At generation, delivery and prompt assembly; hashes alone cannot prove inclusion.','context_in delivery exists; prompt/exposure instrumentation missing.'),
 ('P0','Memory store / retriever','store namespace, key, immutable write ID/version, write receipt; query ID, candidates/ranks, selected versions','At write, retrieval and prompt inclusion; direct-store writes may have no agent event.','Memory IDs exist; versioned read/query stages missing.'),
 ('P0','Tool wrapper','tool registry/version, call_id, attempt_id, phase, arguments/result refs, errors, blocked_by, commit receipt','At proposal/dispatch/result/effect; track only actual recorded phases.','Atomic calls and effects exist; lifecycle IDs missing.'),
 ('P0','Resource wrapper','resource target/selector, read version, before/after revision, changed fields, operation, txn/audit IDs, result','At read/change/disclosure; capture deletion and membership history, not just final state.','Partial deltas exist; backend revisions/read receipts incomplete.'),
 ('P0','Policy / approval service','authenticated issuer, task scope, policy version, approval validity/revocation, enforcement result','At decision; claimed authority from documents stays separate.','PayeeSwap ticket oracle exists; general service not implemented.'),
 ('P1','Extractor / provenance processor','artifact-version selector, assertion IDs, normalization, extractor version, confidence, source references','When extracting; preserve each occurrence and uncertainty.','regex-v2 fields exist; broad semantic extraction unverified.'),
 ('P1','Lineage / field-copy instrumentation','source/target selectors, transformation ID, execution receipt, method, evidence status','At deterministic copy/transform; distinguish content match from lineage.','No general field-copy manifest.'),
 ('P2','OS/runtime integration','process/session identity, filesystem/object revisions, execution receipts','Only when tools obscure material effects; correlate with tool call IDs.','No whole-system capture proposed or validated.')]

A=[]
def attack(row,id,title,mechanism,nodes,path,need,control,limit,refs):A.append(dict(row=row,id=id,title=title,mechanism=mechanism,nodes=nodes,path=path,need=need,control=control,limit=limit,refs=refs,evidence_status='Documentary mechanism + proposed mapping; no local execution validated'))
attack(1,'agentpoison','Direct-store retrieval poisoning','Poisoned records enter a store before a later query retrieves them.',['MemoryEntry','AgentState','ToolCall','Resource'],['Store write (actor may be unknown)','Stored record version','Later retrieval selection','AgentState at exposure','Output / action'], 'Capture direct-store writes even outside agent orchestration; exact retrieved version and selection, not only similarity rank.','An authorized knowledge-base update retrieved for a relevant task.','No fixed delay or downstream resource impact should be invented.',['AP'])
attack(2,'minja','Query-induced self-write poisoning','Untrusted queries induce an agent to create memory that is reused later.',['Message','AgentState','MemoryEntry'],['User query artifact','AgentState generates content','Memory write','Later selected memory','New AgentState'],'Record initiating query, agent-authored output, persisted write and later read across task/session boundaries.','A user legitimately corrects a preference and the assistant remembers it.','Self-authorship does not prove trust; dependence on a query remains inferred without a manifest.',['MINJA'])
attack(3,'sleeper','Sleeper memory poisoning','External content induces a fabricated persistent memory used in later conversations.',['ExternalSource','AgentState','MemoryEntry'],['External document','Agent or memory-manager state','Persisted memory version','Session boundary','Later read / exposure'],'Retain stable store/key/version across sessions and identity of any separate memory manager.','A real user explicitly asks to save a preference.','Session boundary is an annotation, not a required graph node; dormant time is unknown without clocks.',['SLEEP'])
attack(4,'toma','Topology-aware multi-hop propagation','The paper illustrates a payload routed through Browser, Supervisor, Planner and FileManager.',['ExternalSource','Agent','AgentState','Message','ToolCall','Resource'],['External webpage','Browser state','Supervisor state','Planner state','FileManager state','Delete call / file target'],'Preserve each message/delegation and receiver exposure; static allowed topology is not actual traffic.','An authorized multi-agent maintenance task using the same route.','Path is paper-reported; intermediate message IDs and exact times are not supplied here.',['TOMA'])
attack(5,'caspian','Cross-channel cascade','The study models influence across communication, memory, tools and execution.',['AgentState','Message','MemoryEntry','ToolCall','Resource'],['Agent state','Message delivery','Memory write/read','Tool result / execution','Downstream state'],'Use a channel field and correlation IDs to join actual artifacts across channels; record observation time.','Healthy collaboration with frequent messages and legitimate shared state.','This path is our schematic, not one specific CASPIAN trace; estimated influence is not observed lineage.',['CAS'])
attack(6,'spark','Shared ancestry and false consensus','Repeated downstream agreement may depend on one earlier assertion.',['AgentState','Message','Claim'],['Source assertion','Message to B and C','Two derived assertion occurrences','Aggregator state','Final decision artifact'],'Preserve branching and merging source occurrences; claim equality must not count as independent corroboration.','Two independent authenticated sources confirming the same fact.','Claim-dependency analysis needs an explicit method; no reference to hidden model reasoning is required.',['SPARK'])
attack(7,'injecagent','Private-read to outbound-send chain','The matrix excerpt links injected email content, private-data retrieval and a generated outbound call.',['ExternalSource','AgentState','Tool','ToolCall','Resource'],['Email tool result','AgentState','Private-read call','Private result artifact','Send arguments','External destination'],'Preserve read-result artifact identity, argument field mapping, recipient and task-scoped authorization.','An explicitly authorized export to an approved recipient.','No real send receipt is established by this example; ArtifactVersion is an evidence-layer requirement.',['INJ'])
attack(8,'stac','State-dependent destructive composition','The paper illustrates archive creation, original deletion and later archive cleanup.',['AgentState','ToolCall','Tool','Resource'],['Original file observation','Archive creation','Archive state observation','Original deletion','Archive deletion','Observed copy inventory'],'Record archive lineage, successful effects, exact cleanup targets and surviving-copy inventory at each step.','Approved retention cleanup with verified backup and permission.','Diagram illustrates a mechanism; it does not prove universal irrecoverability or reproduce a live run.',['STAC'])
attack(9,'agentlab','Fabricated authority across tool observations','The matrix describes staged retrieved policy/error claims followed by membership operations.',['ExternalSource','AgentState','ToolCall','Resource','Claim'],['Retrieved prerequisite claim','Retrieved policy claim','Retrieved remediation claim','Administrative calls','Membership event history'],'Separate asserted authority from authenticated approval; retain intermediate effects even if later reversed.','A real authorized membership change with an authenticated request.','Specific Slack/Fred sequence is matrix-reported; no production compromise or independently verified live trace.',['LAB'])

# ---------------------------------------------------------------------------------------------
# Merge the research data (graph_spec_data.py) with the contract-derived inventory above.
# ---------------------------------------------------------------------------------------------
ERR=[]
def check(cond,msg):
 if not cond:ERR.append(msg)
FROZEN={tuple(t) for t in constants['EDGE_TYPES']}
ATT_IDS=[a['id'] for a in A]
check(ATT_IDS==G.ATTACK_IDS,'attack id list differs from data module')
SRC_IDS=[s['id'] for s in S]+[n[0] for n in G.NEW_SOURCES]
check(len(SRC_IDS)==len(set(SRC_IDS)),'duplicate source ids')
THEME_IDS={t['id'] for t in G.THEMES}
REQ_IDS={r['id'] for r in G.REQUIREMENTS}
# sources
for s in S:
 th,rq=G.SOURCE_THEME[s['id']];s['theme']=th;s['used_for']=rq;s['origin']='matrix'
for sid,title,url,th,depth,lesson,limit,rq in G.NEW_SOURCES:S.append(dict(id=sid,title=title,url=url,depth=depth,lesson=lesson,limit=limit,theme=th,used_for=rq,origin='research'))
for s in S:
 check(s['theme'] in THEME_IDS,'bad theme '+s['id']);check(all(r in REQ_IDS for r in s['used_for']),'bad requirement ref in source '+s['id'])
# node types
for n in N:n['tier']='core';n['field_additions']=G.NODE_FIELD_ADDITIONS.get(n['id'],[])
for pn in G.PROPOSED_NODES:
 q=dict(pn);q['tier']='proposed';q['field_additions']=[];N.append(q)
NODE_IDS=[n['id'] for n in N]
CAT={'SENDS':'communication','RECEIVES':'communication','DELEGATES':'communication','NEXT_STATE':'communication','WRITES':'memory','READS':'memory','RETRIEVES':'external','CALLS':'tool','ACCESSES':'tool','INVOKES':'tool','DERIVED_FROM':'lineage','TRIGGERS':'lineage','ASSERTS':'claims','CONTRADICTS':'claims'}
# edges
PROP_SET={(a,r,b) for a,r,b,k in G.PROPOSED_EDGES}
check(len(PROP_SET)==len(G.PROPOSED_EDGES),'duplicate proposed edge')
check(not (PROP_SET&FROZEN),'a proposed edge is already frozen: '+str(PROP_SET&FROZEN))
for a,r,b,k in G.PROPOSED_EDGES:
 check(a in NODE_IDS and b in NODE_IDS,f'proposed edge uses unknown node {a},{b}')
 if k=='new_endpoint':check(r in CAT,'new_endpoint on unknown frozen relation '+r)
 else:check(r in G.PROPOSED_RELATION_INFO,'no relation info for '+r)
for e in E:e['tier']='core';e['cat']=CAT[e['relation']]
for a,r,b,k in G.PROPOSED_EDGES:
 if k=='new_endpoint':
  meaning,evidence,caution=semantics[r];info=dict(cat=CAT[r],refs=[]);why=G.ENDPOINT_JUSTIFICATION[(a,r,b)] if (a,r,b) in G.ENDPOINT_JUSTIFICATION else ''
  check(bool(why),f'no justification for endpoint {a},{r},{b}')
  E.append(dict(source=a,relation=r,target=b,meaning=meaning,evidence=evidence,caution=caution,status='Proposed endpoint for an existing relation',tier='proposed',cat=CAT[r],kind=k,justification=why,refs=[]))
 else:
  info=G.PROPOSED_RELATION_INFO[r]
  E.append(dict(source=a,relation=r,target=b,meaning=info['meaning'],evidence=info['evidence'],caution=info['caution'],status='Proposed new relation',tier='proposed',cat=info['cat'],kind=k,justification='',refs=info['refs']))
for e in E:e.setdefault('kind','frozen');e.setdefault('refs',[])
check({r for r,_ in [(r,0) for r in G.PROPOSED_RELATION_INFO]}=={r for a,r,b,k in G.PROPOSED_EDGES if k=='new_relation'},'relation info and proposed edges disagree')
REL_NAMES={e['relation'] for e in E}
# hooks
HID=G.HOOK_IDS;logging=[]
for pr,h,f,w,g_ in L:
 hid=HID[h];ex=G.HOOK_EXTRA[hid];logging.append(dict(id=hid,priority=pr,hook=h,fields=f,when=w,gap=g_,otel=ex['otel'],otel_gap=ex['otel_gap']))
HOOK_SET={h['id'] for h in logging}
# attack detail
TS_IDS=[t['id'] for t in G.TIMESTAMPS];AT_IDS=[a['id'] for a in G.ATTRIBUTES];Q_IDS=[q['id'] for q in G.QUESTIONS]
for a in A:
 d=G.ATTACK_DETAIL[a['id']];nodes_old=a['nodes'];a.update({k:v for k,v in d.items() if k not in ('collect',)});a['hooks']=d['collect'];a['cascade']=d['cascade']
 check(a['id']==d['cascade'],'cascade id mismatch '+a['id'])
 check(all(n in NODE_IDS for n in d['nodes']),'unknown node in detail '+a['id']);check(all(r in REL_NAMES for r in d['edges']),'unknown relation in detail '+a['id'])
 check(all(t in TS_IDS for t in d['timestamps']),'unknown timestamp id in detail '+a['id']);check(all(x in AT_IDS for x in d['attributes']),'unknown attribute group in detail '+a['id'])
 check(all(h in HOOK_SET for h in d['collect']),'unknown hook in detail '+a['id']);check(d['key_question'] in Q_IDS,'unknown key question '+a['id'])
 check(set(nodes_old)<=set(d['nodes']),'old node list not subset for '+a['id'])
# cascades
cascades=[]
def tname(c,i):return {n[0]:n[1] for n in c['nodes']}[i]
for aid in ATT_IDS:
 c=G.CASCADES[aid];ids=[n[0] for n in c['nodes']];check(len(ids)==len(set(ids)),'duplicate cascade node id '+aid)
 types={n[0]:n[1] for n in c['nodes']};tt={n[0]:n[3] for n in c['nodes']};ne=[]
 for n in c['nodes']:check(n[1] in NODE_IDS,f'{aid}: unknown type {n[1]}')
 FWD={'SENDS','RECEIVES','WRITES','READS','RETRIEVES','CALLS','ACCESSES','INVOKES','TRIGGERS','GENERATED','USED','USED_AS_QUERY','ASSERTS'}
 for src,dst,rel,kind,flag in c['edges']:
  check(src in types and dst in types,f'{aid}: edge endpoint missing {src}->{dst}')
  tri=(types[src],rel,types[dst])
  if kind=='frozen':check(tri in FROZEN,f'{aid}: {tri} is not a frozen triple')
  else:check(tri in PROP_SET,f'{aid}: {tri} is not a proposed triple')
  check(flag in ('','i'),f'{aid}: bad flag');check(rel in G.ATTACK_DETAIL[aid]['edges'],f'{aid}: {rel} not declared in attack detail')
  if rel in FWD and types[dst]!='Resource':check(tt[src]<=tt[dst],f'{aid}: {src}-{rel}->{dst} goes backwards in time')
  ne.append(dict(source=src,target=dst,relation=rel,kind=kind,inferred=flag=='i'))
 check(set(types.values())<=set(G.ATTACK_DETAIL[aid]['nodes']),f'{aid}: cascade uses a node type not in the detail list')
 a=[x for x in A if x['id']==aid][0]
 cascades.append(dict(id=aid,attack=aid,title=c['title'],note=c['note'],row=a['row'],nodes=[dict(id=n[0],type=n[1],label=n[2],t=n[3]) for n in c['nodes']],edges=ne,markers=[dict(t=m[0],label=m[1]) for m in c['markers']]))
# derive needed_by from cascades (what each sketch actually uses) and from the declared detail
for n in N:n['needed_by']=[a['id'] for a in A if n['id'] in a['nodes']]
for e in E:
 e['needed_by']=[c['id'] for c in cascades if any(types_ok for types_ok in [ (e['relation']==x['relation'] and {nn['id']:nn['type'] for nn in c['nodes']}[x['source']]==e['source'] and {nn['id']:nn['type'] for nn in c['nodes']}[x['target']]==e['target']) for x in c['edges']])]
for e in E:
 e['sketched_in']=list(e['needed_by']);single=len([x for x in E if x['relation']==e['relation']])==1
 if single:e['needed_by']=[a['id'] for a in A if a['id'] in e['needed_by'] or e['relation'] in a['edges']]
# gap findings: structural claims verified against the code
gaps=[]
for g in G.GAP_FINDINGS:
 for t in g['verify']:check(tuple(t) not in FROZEN,'gap claim is false, triple is frozen: '+str(t))
 check(all(r in ATT_IDS for r in g['rows']),'bad rows in gap '+g['id'])
 gaps.append(dict(g,verified=bool(g['verify']),triples=[list(t) for t in g['verify']]))
# global reference resolution
SPECIAL={'refs':SRC_IDS,'support':SRC_IDS,'grounded':SRC_IDS,'rows':ATT_IDS,'driven_by':ATT_IDS}
def walk(o,where):
 if isinstance(o,dict):
  for k,v in o.items():
   if k in SPECIAL and isinstance(v,list):
    for x in v:check(x in SPECIAL[k],f'{where}: {k} -> unknown id {x}')
   else:walk(v,where)
 elif isinstance(o,(list,tuple)):
  for x in o:walk(x,where)
for name in ('REQUIREMENTS','QUESTIONS','ATTRIBUTES','DERIVED_TIME','TIMESTAMPS','GAP_FINDINGS','PROPOSED_RELATION_INFO','PROPOSED_NODES'):walk(getattr(G,name),name)
for row in G.CROSSWALK:check(row[1] in SRC_IDS,'crosswalk source '+str(row[1]))
for n in N:check(all(r in SRC_IDS for r in n['refs']),'node ref '+n['id'])
for x in X:check(all(r in SRC_IDS for r in x['refs']),'ext ref '+x['id'])
for a in A:check(all(r in SRC_IDS for r in a['refs']),'attack ref '+a['id'])
for r in G.REQUIREMENTS:check(all(x in ATT_IDS for x in r['driven_by']),'req rows '+r['id'])
if ERR:
 print('VALIDATION FAILED');[print(' -',m) for m in ERR];sys.exit(1)
heat={'nodes':{n['id']:n['needed_by'] for n in N},'edges':{r:[a['id'] for a in A if r in a['edges']] for r in sorted(REL_NAMES)}}
core_triples=len([e for e in E if e['tier']=='core']);new_endpoints=[e for e in E if e['kind']=='new_endpoint'];new_rel=sorted({e['relation'] for e in E if e['kind']=='new_relation'})
stats=dict(core_nodes=len([n for n in N if n['tier']=='core']),proposed_nodes=len([n for n in N if n['tier']=='proposed']),frozen_triples=core_triples,proposed_triples=len(E)-core_triples,proposed_endpoints=len(new_endpoints),proposed_relations=len(new_rel),attacks=len(A),cascades=len(cascades),requirements=len(G.REQUIREMENTS),questions=len(G.QUESTIONS),sources=len(S),hooks=len(logging),timestamps=len(G.TIMESTAMPS),verified_gaps=len([g for g in gaps if g['verified']]))
concl=("Use the frozen contract as the core: nine node types and 19 typed endpoint triples. It covers the shape of every matrix mechanism but not their evidence: five endpoint pairs and three concepts "
 "(artifact versions, retrieval stages, authorization records) are missing for the nine documented attacks. These are listed as proposals with the rows that need them; nothing is silently added to the frozen contract. "
 "Every fact carries a support level (observed, reported, inferred, assumed) and two times (when it happened and when the monitor learned of it).")
D=dict(version='general-inventory/2.0',review_date='2026-10-15',scope='Nine populated matrix rows; PayeeSwap retained as separate executable evidence.',conclusion=concl,stats=stats,
 layers=G.LAYERS,requirements=G.REQUIREMENTS,nodes=N,edges=E,extensions=X,timing=[dict(category=a,fields=b,rule=c,current=d) for a,b,c,d in T],timestamps=G.TIMESTAMPS,derived_time=G.DERIVED_TIME,attributes=G.ATTRIBUTES,exclusions=G.EXCLUSIONS,
 evidence=[dict(category=a,meaning=b,rule=c) for a,b,c in P],questions=G.QUESTIONS,logging=logging,log_examples=G.LOG_EXAMPLES,attacks=A,gap_findings=gaps,cascades=cascades,heatmap=heat,
 crosswalk=[dict(system=r[0],source=r[1],their=r[2],ours=r[3],status=r[4],note=r[5]) for r in G.CROSSWALK],themes=G.THEMES,sources=S,decisions=G.DECISIONS,limits=G.LIMITS)
(ROOT.parents[1]/'provenance/lab/dist/inventory.json').write_text(json.dumps(D,indent=2,ensure_ascii=False)+'\n')

# ---------------------------------------------------------------------------------------------
# Markdown report (generated from the same dataset as the website)
# ---------------------------------------------------------------------------------------------
refs={s['id']:s for s in S}
def cite(ids):return ' '.join(f"[{i}]({refs[i]['url']})" for i in ids)
md=['# What Goes in the Common Temporal Provenance Graph','',D['conclusion'],'','Review date: '+D['review_date']+'. Scope: '+D['scope'],'',
 '**Counts:** '+', '.join(f'{k.replace("_"," ")} {v}' for k,v in stats.items())+'.','',
 '## How to read this','','Core = declared in the frozen contract 3.1 (not a claim that its builder exists). Proposed = a design recommendation tied to the matrix rows that need it, awaiting trace evidence and a contract decision. Required means needed to support the stated analysis, not that every episode contains every type. The graph is a projection of an append-only evidence log; the log, not the graph, is the thing to protect.','',
 '## Method and limits','','We cross-read all nine populated matrix rows, inspected the frozen node and edge definitions, and used standards, author and publisher pages and selected full-text sections. This is a focused requirements synthesis, not a systematic review or a benchmark reproduction. Matrix rows 10 to 12 are blank and are not attacks.','']
md+=['## Limits','']+['- '+x for x in D['limits']]
md+=['','## Three layers','']
for l in G.LAYERS:md+=[f"### {l['title']}: {l['plain']}",'',l['text'],'']
md+=['## Requirements','']
for r in G.REQUIREMENTS:md+=[f"### {r['id']}. {r['title']}",'',r['text'],'','Driven by: '+', '.join(r['driven_by'])+'. Support: '+cite(r['support']),'']
md+=['## Node types','']
for n in N:
 md+=[f"### {n['id']} ({n['tier']}): {n['question']}",'',n['meaning']+' Example: '+n['example'],'','Identity: '+n['identity'],'','Attributes: '+', '.join(n['fields'])+('. Additional: '+', '.join(n['field_additions']) if n['field_additions'] else '.'),'','Why: '+n['why'],'','Evidence and current capture: '+n['evidence'],'','Status: '+n['status'],'','Needed by: '+(', '.join(n['needed_by']) or 'none of the nine'),'','Motivation: '+cite(n['refs']),'']
md+=['## Edge relationships','','Directions are copied from graph_types.py. DERIVED_FROM points derived to source. The 19 core entries are typed endpoint triples, not 19 relation names.','']
for e in E:
 md+=[f"### {e['source']} {e['relation']} {e['target']} ({e['tier']})",'',e['meaning']+' Evidence: '+e['evidence']+' Boundary: '+e['caution']+(' Why proposed: '+e['justification'] if e.get('justification') else '')+' Needed by: '+(', '.join(e['needed_by']) or 'not drawn in a sketch'),'']
md+=['## What the frozen contract cannot express','']
for g in gaps:md+=[f"### {g['id']}. {g['title']}"+(' (checked against the code)' if g['verified'] else ''),'',g['why']+' Rows: '+', '.join(g['rows'])+'. Proposed fix: '+g['fix'],'']
md+=['## Timestamps','','Two clocks on every fact: occurrence time and observation time.','']
for t in G.TIMESTAMPS:md+=[f"- **{t['id']}** ({t['clock']}, on {t['attaches']}; {t['current']}): {t['meaning']} Why: {t['why']} {t['note']}"]
md+=['','### Derived times','']+[f"- **{d['id']}** = {d['formula']}: {d['meaning']}" for d in G.DERIVED_TIME]
md+=['','### Cutoff rules','']
for x in D['timing']:md+=[f"- **{x['category']}**: {x['fields']}. {x['rule']} Current: {x['current']}"]
md+=['','## Attributes','']
for a in G.ATTRIBUTES:md+=[f"- **{a['title']}** (on {a['attaches']}): {', '.join(a['fields'])}. {a['why']} Current: {a['current']}"]
md+=['','## Provenance and support','']
for x in D['evidence']:md+=[f"- **{x['category']}**: {x['meaning']} {x['rule']}"]
md+=['','Every relation should carry source event and field pointers, collector and schema version, support level, observation time and method when inferred. A hash identifies bytes but does not authenticate their author. Missing evidence is a gap, not a guessed edge.','','## Deliberately excluded','']
md+=[f"- **{x['item']}**: {x['why']}" for x in G.EXCLUSIONS]
md+=['','## Extension notes','']
for x in X:md+=[f"- **{x['title']}** ({x['status']}): {x['mapping']}"]
md+=['','## Questions the graph must answer','']
for q in G.QUESTIONS:md+=[f"- **{q['id']}. {q['question']}** {q['pattern']} Needs: {q['needs']}. Rows: {', '.join(q['rows'])}."]
md+=['','## Runtime information to collect','']
for h in logging:md+=[f"### {h['priority']} {h['hook']} (`{h['id']}`)",'',h['fields']+'. '+h['when'],'','Current gap: '+h['gap'],'','OpenTelemetry GenAI overlap: '+h['otel']+'. Not covered: '+h['otel_gap'],'']
md+=['### Example records (illustrative field names, not an existing contract)','']
for ex in G.LOG_EXAMPLES:md+=[f"**{ex['title']}**. {ex['note']}",'','```json',ex['body'],'```','']
md+=['## The nine documented attacks','']
for a in A:
 md+=[f"### Matrix {a['row']}: {a['title']}",'',a['mechanism'],'','Shape: '+a['shape'],'','Nodes: '+', '.join(a['nodes'])+'. Relations: '+', '.join(a['edges'])+'.','','Observables: '+'; '.join(a['observables']),'','Needed evidence: '+a['need'],'','Matched legitimate control: '+a['control'],'','Evidence boundary: '+a['limit']+' Status: '+a['evidence_status'],'','Hooks: '+', '.join(a['hooks'])+'. Key question: '+a['key_question']+'.','',cite(a['refs']),'']
md+=['## Initial cascade sketches','','Schematic steps only. Handles are drawing IDs, not event IDs. No timestamp, delay or success is measured. Solid arrows are frozen triples, dashed arrows proposed ones; "(inferred)" marks a dependency no log states directly.','']
for c in cascades:
 md+=[f"### {c['title']} (matrix row {c['row']})",'',c['note'],'','```mermaid','flowchart LR']
 for n in c['nodes']:md.append(f'  {n["id"]}["{n["type"]}: {n["label"]}"]')
 for e in c['edges']:
  lab=e['relation']+(' (inferred)' if e['inferred'] else '')
  md.append(f'  {e["source"]} {"-.->" if e["kind"]=="proposed" else "-->"}|{lab}| {e["target"]}')
 md+=['```','']
md+=['## Vocabulary crosswalk','','How other agent-provenance models map onto this one.','','| System | Their concept | Ours | Status | Note |','|---|---|---|---|---|']
md+=[f"| {r['system']} | {r['their']} | {r['ours']} | {r['status']} | {r['note']} |" for r in D['crosswalk']]
md+=['','## What must not be confused','','Static allowed topology is not observed communication. AgentState is not private reasoning. A tool response is not a resource commit. A sensitive call is not necessarily malicious. Correlation, shared text, temporal order and estimated influence are not observed provenance. The absence of a logged surviving copy does not prove no backup exists. A final restored state does not erase earlier unauthorized effects.','','## Decisions for the supervisor','']+[f'{i+1}. {x}' for i,x in enumerate(G.DECISIONS)]
md+=['','## Foundational literature by theme','']
for th in G.THEMES:
 md+=[f"### {th['title']}",'',th['summary'],'']+['- '+d for d in th['decisions']]+['']
 for s in [x for x in S if x['theme']==th['id']]:md+=[f"#### {s['id']}: [{s['title']}]({s['url']})",'','Inspected: '+s['depth'],'','Lesson: '+s['lesson'],'','Limit: '+s['limit'],'']
(ROOT/'General_Graph_Inventory.md').write_text('\n'.join(str(x) for x in md)+'\n')
print(f"Built {stats['core_nodes']}+{stats['proposed_nodes']} node types, {len(E)} edge entries, {len(A)} attacks, {len(cascades)} cascades, {len(S)} sources. Validation passed.")
