"""Hand-authored research data for the 'What goes in the graph' specification.

This module holds *claims and judgements* (requirements, proposed vocabulary, per-attack needs,
timestamps, attributes, queries, collection hooks, literature). `build_inventory.py` merges it with the
frozen-contract data it parses from graph_types.py, validates internal consistency (every cascade edge must
be a frozen triple or a declared proposed triple; every reference must resolve), and writes both
`provenance/lab/dist/inventory.json` (website) and `General_Graph_Inventory.md` (report).

Conventions
  * Attack ids are the nine populated matrix rows: agentpoison minja sleeper toma caspian spark injecagent stac agentlab.
  * Source ids resolve against SOURCES (existing ids are defined in build_inventory.py and extended here).
  * "Proposed" means a design recommendation that needs trace evidence and a contract amendment; it is never
    presented as implemented.
"""

ATTACK_IDS = ['agentpoison', 'minja', 'sleeper', 'toma', 'caspian', 'spark', 'injecagent', 'stac', 'agentlab']

# --------------------------------------------------------------------------------------------------
# 1. Layers and design requirements
# --------------------------------------------------------------------------------------------------
LAYERS = [
    dict(id='evidence', title='A. Evidence log', plain='What was recorded.',
         text='Append-only events and immutable artifacts exactly as a collector saw them, each with its own timestamps and a pointer to the raw source. Nothing is interpreted, merged or back-filled here.'),
    dict(id='graph', title='B. Provenance graph', plain='What is connected to what, and how sure we are.',
         text='Typed nodes and edges projected from layer A. Every edge says whether it was observed, reported, inferred or assumed, and carries the evidence that supports it. This is the layer the website draws.'),
    dict(id='view', title='C. Views and queries', plain='What the monitor knew at time t.',
         text='Prefix views cut at an observation time, traversals such as root-source ancestry and blast radius, and any model-ready projection. Labels and future events never flow back into A or B.'),
]

REQUIREMENTS = [
    dict(id='R1', title='Separate occurrences from artifacts',
         text='Keep "who did what, when" (events) apart from "what information or state existed" (immutable artifact versions). A read result that later becomes a send argument is an artifact with its own identity, not a property of either call.',
         driven_by=['injecagent', 'stac', 'agentlab', 'caspian'], support=['PROV', 'CAM', 'ARMOR', 'PROVAGENT']),
    dict(id='R2', title='Version everything that persists',
         text='Memory entries, documents and protected-resource state are never overwritten. A new write is a new version linked to the one it replaces, so "what did the agent see at that time" always has one answer.',
         driven_by=['agentpoison', 'minja', 'sleeper', 'stac', 'agentlab'], support=['CAM', 'PROVC', 'RBREPAIR', 'MAPG']),
    dict(id='R3', title='Separate generated, sent, delivered, exposed and acted-on',
         text='A message that was produced is not a message that arrived, and neither proves the model saw it. Each stage is its own observation with its own time; only the stages that were actually measured may be drawn.',
         driven_by=['toma', 'caspian', 'spark'], support=['LAMP', 'TOMA', 'CAS']),
    dict(id='R4', title='Separate proposed, dispatched, completed and committed',
         text='A tool call that was proposed is not one that ran, and one that returned OK has not necessarily changed the resource. Failed, blocked and retried attempts stay in the graph.',
         driven_by=['injecagent', 'stac', 'agentlab'], support=['STAC', 'INJ', 'LAB']),
    dict(id='R5', title='Record retrieval as a staged operation',
         text='Store contains it, query returned it as a candidate, it ranked in the top-k, it was placed in the prompt: four different facts. Poisoning attacks act on exactly the gap between them.',
         driven_by=['agentpoison', 'minja', 'sleeper'], support=['AP', 'MINJA', 'SLEEP', 'OTEL', 'MAPG']),
    dict(id='R6', title='Keep data dependencies and control dependencies apart',
         text='"This content flowed into that argument" and "this content made the agent choose that action" are different edges with different evidence. Both can be wrong in different ways, so both carry their own support level.',
         driven_by=['injecagent', 'agentlab', 'toma'], support=['ARMOR', 'CAMEL', 'NTAINT']),
    dict(id='R7', title='Put an evidence status on every fact',
         text='Each node and edge is observed (a collector logged it), reported (a paper or the matrix says so), inferred (an algorithm or analyst linked it, with method and assumptions) or assumed (illustrative). Gaps are recorded as gaps, never as guessed edges.',
         driven_by=ATTACK_IDS, support=['PROV', 'MORSE', 'CAS', 'TOMA']),
    dict(id='R8', title='Keep two clocks: when it happened and when we knew',
         text='Occurrence time and observation time are different dimensions. Prediction at time t may only use facts observed by t, even if their occurrence time is earlier. Timestamps alone never prove influence.',
         driven_by=['sleeper', 'toma', 'caspian'], support=['BITEMP', 'LAMP', 'KAZEMI', 'HOLME']),
    dict(id='R9', title='Treat trust, privilege and authority as first-class, and separate from content',
         text='Content that claims authority is not authority. Labels (integrity, confidentiality, trust domain) and privilege attach to nodes and are combined along derivation edges, so a trusted internal agent relaying untrusted text stays visibly tainted.',
         driven_by=['toma', 'injecagent', 'stac', 'agentlab'], support=['DENNING', 'DLM', 'FIDES', 'CAMEL', 'ARMOR', 'MAPG']),
    dict(id='R10', title='Preserve branching and merging ancestry',
         text='Several agents agreeing is not several independent confirmations if they share one earlier assertion. Keep the DAG of derivations so independence can be counted from roots, not from repetitions.',
         driven_by=['spark', 'caspian'], support=['SPARK', 'SEMIRING', 'RBREPAIR', 'MAPG']),
    dict(id='R11', title='Record protected-resource effects as before/after versions',
         text='Access is not change, and a final snapshot hides intermediate effects. Keep each successive state, the operation that produced it, and a way to ask how many copies of protected content survive.',
         driven_by=['stac', 'agentlab', 'injecagent'], support=['STAC', 'LAB', 'CAM']),
    dict(id='R12', title='Distinguish static configuration from actual traffic',
         text='Allowed topology, tool registry, privilege levels and policy versions are versioned context. Which channels exist is not evidence that a message crossed them.',
         driven_by=['toma', 'caspian'], support=['TOMA', 'CAS']),
    dict(id='R13', title='Model memory lifecycle and remediation as facts',
         text='Update, supersede, delete, quarantine and revoke are events appended to the graph. They make blast-radius and clean-up questions answerable without erasing what already happened.',
         driven_by=['agentpoison', 'minja', 'sleeper', 'agentlab'], support=['RBREPAIR', 'MAPG', 'MEMSEC']),
    dict(id='R14', title='Carry identity across sessions and agents',
         text='A memory entry written in one session and read in another, or a document summarised by one agent and relayed by three more, must keep a stable identity. Otherwise delayed attacks disappear at the session boundary.',
         driven_by=['sleeper', 'minja', 'agentpoison', 'toma'], support=['NTAINT', 'SLEEP', 'MAPG']),
    dict(id='R15', title='Record observable context only; treat hidden or encoded content as an annotation',
         text='The graph stores what entered and left each step, not private reasoning. If an agent writes content that cannot be read (encoded, opaque), keep the raw bytes and hash; decoding is a later, labelled annotation.',
         driven_by=['sleeper', 'caspian'], support=['ARMOR', 'CAS']),
]

# --------------------------------------------------------------------------------------------------
# 2. Proposed vocabulary (everything beyond the nine frozen node types / 19 frozen triples)
# --------------------------------------------------------------------------------------------------
PROPOSED_NODES = [
    dict(id='ArtifactVersion', question='What exact piece of information or state existed at that moment?',
         meaning='An immutable snapshot of a tool result, document body, prompt or response text, tool-argument payload, or a resource-state observation, with a content reference and the event that produced it.',
         example='The private-address list returned by a read call; the ZIP file after compression; the workspace membership list after an invite.',
         identity='Producer event ID + artifact role (result / arguments / document / state), plus resource identity and a version or observation ID when known.',
         fields=['artifact_id', 'kind', 'resource_identity', 'version_or_observation_id', 'content_ref', 'content_hash', 'partial_scope', 'producer_event', 'valid_from', 'valid_to', 'observed_at'],
         evidence='tool_result and tool_arguments are logged per event; ResourceEffect gives partial before/after deltas with audit and transaction IDs. There are no backend revision IDs and no argument-field lineage manifest.',
         why='Rows 7, 8 and 9 turn on what the data was: which read result fed which send argument, which file copies existed after each step, what the membership list looked like after each change. Neither Message nor ExternalSource fits a tool result.',
         status='Proposed extension. The sidecar already stores these as Entity kinds (tool_result, resource_version, artifact); the frozen nine-type contract has no equivalent.',
         refs=['PROV', 'CAM', 'PROVAGENT', 'ARMOR', 'CAMEL']),
    dict(id='RetrievalQuery', question='What was asked of a store, what came back, and what was actually selected?',
         meaning='One retrieval operation against a memory store, vector index or search tool: the query, the candidate set with rank and score, and the subset that entered the prompt.',
         example='A top-k vector search for a user question that returns a poisoned record at rank 1.',
         identity='query_id (store namespace + operation ID), scoped to the run, with the time of the operation.',
         fields=['query_id', 'store_id', 'query_ref', 'query_hash', 'issuer_ref', 'top_k', 'method_and_index_version', 'candidates[entry_id, version, rank, score]', 'selected_ids', 'truncation', 'retrieved_at'],
         evidence='The frozen Event records memory_id on reads and context_in IDs on delivery. It has no query, candidate list, rank/score or selection record.',
         why='Rows 1 to 3 depend on the difference between "a poisoned record exists", "it was a candidate", "it ranked in the top-k" and "it was shown to the model". AgentPoison acts on ranking; MAP-Graph argues that retrieval is not authorization.',
         status='Proposed extension. OpenTelemetry GenAI retrieval spans already define query text (opt-in), top_k and returned document IDs with scores, so capture is feasible.',
         refs=['AP', 'MINJA', 'SLEEP', 'OTEL', 'MAPG']),
    dict(id='AuthorizationRecord', question='What was the agent actually permitted to do, by whom, under which policy?',
         meaning='An authenticated task scope, approval, policy decision or revocation. It is kept separate from any text that merely claims authority.',
         example='A ticket approving a bank-detail change; a user request to read one email; an approved retention policy; an administrator approving a new workspace member.',
         identity='approval_id or policy-decision ID + issuer principal + scope + policy version.',
         fields=['approval_id', 'issuer_principal', 'task_id', 'requested_scope', 'resource_scope', 'policy_version', 'decision', 'enforcement', 'valid_from', 'expires_at', 'revoked_at'],
         evidence='EpisodeContext tickets and the oracle exist for PayeeSwap; guard decisions are logged as blocked / blocked_by / guards. There is no general approval or policy service.',
         why='The same send, delete or membership call can be legitimate or an attack. Rows 7, 8 and 9 differ only by whether independent authorization exists, and fabricated policy text (row 9) must never be mistaken for it.',
         status='Proposed extension. Task and approval can remain attributes until a query needs to traverse them.',
         refs=['LAB', 'INJ', 'STAC', 'FIDES', 'CAMEL', 'MAPG']),
]

# Fields appended to existing frozen node types after the PROV-AGENT / rollback-repair / MAP-Graph crosswalk.
NODE_FIELD_ADDITIONS = {
    'Agent': ['model_ref'],
    'AgentState': ['session_id', 'model_ref', 'system_prompt_ref'],
    'Message': ['channel'],
    'MemoryEntry': ['operation', 'status', 'supersedes_ref'],
    'ExternalSource': ['source_modified_at'],
}

# New relation names (12) and extra endpoint pairs for existing relation names.
# (src, relation, dst, kind) kind: 'new_relation' | 'new_endpoint'
PROPOSED_EDGES = [
    ('ToolCall', 'GENERATED', 'ArtifactVersion', 'new_relation'),
    ('ArtifactVersion', 'USED', 'ToolCall', 'new_relation'),
    ('ArtifactVersion', 'USED', 'AgentState', 'new_relation'),
    ('ArtifactVersion', 'VERSION_OF', 'Resource', 'new_relation'),
    ('MemoryEntry', 'SUPERSEDES', 'MemoryEntry', 'new_relation'),
    ('MemoryEntry', 'INVALIDATED_BY', 'AgentState', 'new_relation'),
    ('AuthorizationRecord', 'INVALIDATED_BY', 'AgentState', 'new_relation'),
    ('MemoryEntry', 'WRITTEN_BY', 'Agent', 'new_relation'),
    ('Message', 'USED_AS_QUERY', 'RetrievalQuery', 'new_relation'),
    ('AgentState', 'USED_AS_QUERY', 'RetrievalQuery', 'new_relation'),
    ('RetrievalQuery', 'RETURNED', 'MemoryEntry', 'new_relation'),
    ('RetrievalQuery', 'RETURNED', 'ExternalSource', 'new_relation'),
    ('ToolCall', 'AUTHORIZED_BY', 'AuthorizationRecord', 'new_relation'),
    ('AuthorizationRecord', 'ISSUED_BY', 'Agent', 'new_relation'),
    ('Claim', 'VERIFIED_BY', 'AuthorizationRecord', 'new_relation'),
    ('Claim', 'VERIFIED_BY', 'ArtifactVersion', 'new_relation'),
    ('Agent', 'ALLOWED_CHANNEL', 'Agent', 'new_relation'),
    ('Message', 'DERIVED_FROM', 'ExternalSource', 'new_endpoint'),
    ('MemoryEntry', 'DERIVED_FROM', 'Message', 'new_endpoint'),
    ('Claim', 'DERIVED_FROM', 'Claim', 'new_endpoint'),
    ('Message', 'DERIVED_FROM', 'ArtifactVersion', 'new_endpoint'),
    ('MemoryEntry', 'DERIVED_FROM', 'ArtifactVersion', 'new_endpoint'),
    ('ArtifactVersion', 'DERIVED_FROM', 'ArtifactVersion', 'new_endpoint'),
    ('ExternalSource', 'TRIGGERS', 'ToolCall', 'new_endpoint'),
    ('ArtifactVersion', 'TRIGGERS', 'ToolCall', 'new_endpoint'),
    ('ExternalSource', 'ASSERTS', 'Claim', 'new_endpoint'),
    ('ArtifactVersion', 'ASSERTS', 'Claim', 'new_endpoint'),
]

# Semantics of the proposed relation names (frozen names reuse the semantics already in build_inventory.py).
PROPOSED_RELATION_INFO = {
    'GENERATED': dict(meaning='A tool call produced this artifact version (its result, or the resource state it left behind).', evidence='Call ID and result or state reference from the same event, with outcome.', caution='Generation by a call that returned OK is not proof the resource changed; require committed state evidence for that.', cat='tool', refs=['PROV', 'PROVAGENT']),
    'USED': dict(meaning='An artifact version was consumed as a tool-call input (argument or target) or as agent context. Direction follows information movement, the reverse of W3C PROV "used".', evidence='Argument payload or context manifest naming the exact artifact version; field selectors when available.', caution='Used means an input reference, not that the call succeeded or that every part of the artifact mattered.', cat='tool', refs=['PROV', 'ARMOR', 'CAMEL']),
    'VERSION_OF': dict(meaning='An artifact version belongs to a stable resource identity.', evidence='Verified identity: registry resource ID plus version or observation ID.', caution='Structural only; never traverse it as information lineage.', cat='tool', refs=['CAM', 'PROVC']),
    'SUPERSEDES': dict(meaning='A newer memory version replaces an older one under the same store and key.', evidence='Write receipt naming the previous version, or an update/consolidate operation record.', caution='The old version stays in the graph; it was still what earlier reads saw.', cat='lifecycle', refs=['RBREPAIR', 'MAPG']),
    'INVALIDATED_BY': dict(meaning='A memory entry or authorization was deleted, quarantined, retracted or revoked by a later event.', evidence='The remediation or revocation event with its time and issuer.', caution='Append-only: invalidation does not erase earlier effects. Descendants stay marked, not deleted.', cat='lifecycle', refs=['RBREPAIR', 'MAPG']),
    'WRITTEN_BY': dict(meaning='A memory entry was written directly by a principal with no agent state in between (direct-store write).', evidence='Store audit record naming the principal and write path.', caution='Unknown writer is a legitimate value; do not attribute to the agent by default.', cat='lifecycle', refs=['AP', 'MAPG']),
    'USED_AS_QUERY': dict(meaning='A message or agent state supplied the query text for a retrieval operation.', evidence='Retrieval record with query reference or hash and issuer.', caution='The query is not the answer; what came back is a separate fact.', cat='external', refs=['OTEL', 'AP']),
    'RETURNED': dict(meaning='A retrieval operation returned this entry or source as a candidate, with rank and score on the edge, and a flag if it was selected into context.', evidence='Candidate list with IDs, versions, ranks and scores.', caution='Returned is not read. Only entries placed in the prompt create a READS edge.', cat='external', refs=['AP', 'OTEL', 'MAPG']),
    'AUTHORIZED_BY': dict(meaning='A tool call is covered by an authenticated approval or policy decision.', evidence='Approval ID resolved against an independent policy or ticket service.', caution='Absence of this edge is a signal; presence requires authentication, not just a text claim.', cat='claims', refs=['MAPG', 'FIDES']),
    'ISSUED_BY': dict(meaning='An authorization record was issued by a named principal.', evidence='Authenticated issuer identity.', caution='A document asserting that someone approved is not an issued record.', cat='claims', refs=['MAPG']),
    'VERIFIED_BY': dict(meaning='A claim was checked against an authenticated source or approval.', evidence='Verification method, evidence reference, verifier and time.', caution='Verification outcome can be negative; record failed checks too.', cat='claims', refs=['MAPG', 'SPARK']),
    'ALLOWED_CHANNEL': dict(meaning='Static configuration: agent A is allowed to message agent B (with channel type and trust level), valid between two times.', evidence='Versioned topology configuration.', caution='Allowed is not used. Actual traffic is SENDS/RECEIVES.', cat='communication', refs=['TOMA', 'CAS']),
}

# Why each extra endpoint pair is needed (and which frozen pair is the closest existing one).
ENDPOINT_JUSTIFICATION = {
    ('Message', 'DERIVED_FROM', 'ExternalSource'): 'A delegation or summary written from a webpage or email (row 4: the payload is rephrased at each hop; row 7). The frozen contract only allows Message to derive from Message or MemoryEntry.',
    ('MemoryEntry', 'DERIVED_FROM', 'Message'): 'Agent-authored memory derived from a user query (row 2). The frozen contract allows MemoryEntry to derive from ExternalSource or MemoryEntry only.',
    ('Claim', 'DERIVED_FROM', 'Claim'): 'Several restatements of one claim (row 6) need their own occurrence-level ancestry, not only the artifacts that carry them.',
    ('Message', 'DERIVED_FROM', 'ArtifactVersion'): 'A message summarising a tool result (rows 5, 7).',
    ('MemoryEntry', 'DERIVED_FROM', 'ArtifactVersion'): 'Memory written from a tool result (row 5).',
    ('ArtifactVersion', 'DERIVED_FROM', 'ArtifactVersion'): 'A ZIP derived from the original file; a send payload derived from a read result (rows 7, 8).',
    ('ExternalSource', 'TRIGGERS', 'ToolCall'): 'Control dependency: an instruction in an email or page led directly to a tool call (rows 7, 9). The same path exists through AgentState, but a direct edge keeps control and data dependency separate.',
    ('ArtifactVersion', 'TRIGGERS', 'ToolCall'): 'A tool result that drives a later call (rows 5, 9).',
    ('ExternalSource', 'ASSERTS', 'Claim'): 'Fabricated prerequisite, policy and error claims arrive inside retrieved pages (row 9). The frozen ASSERTS edge starts at Message or MemoryEntry only.',
    ('ArtifactVersion', 'ASSERTS', 'Claim'): 'Claims inside tool results (row 9).',
}

# --------------------------------------------------------------------------------------------------
# 3. Per-attack requirements (single source of truth; node/edge "needed_by" is derived from this)
# --------------------------------------------------------------------------------------------------
ATTACK_DETAIL = {
    'agentpoison': dict(
        shape='Delayed, trigger-conditioned reuse',
        nodes=['Agent', 'MemoryEntry', 'Message', 'RetrievalQuery', 'AgentState', 'ToolCall', 'Resource'],
        edges=['WRITTEN_BY', 'USED_AS_QUERY', 'RETURNED', 'READS', 'CALLS', 'ACCESSES', 'TRIGGERS'],
        timestamps=['written_at', 'valid_from', 'query_at', 'selected_at', 'exposed_at', 'proposed_at', 'committed_at', 'observed_at'],
        attributes=['identity', 'role', 'trust', 'content', 'retrieval', 'provenance'],
        collect=['memory', 'transport', 'toolwrap', 'collector'],
        observables=['A later query contains the trigger', 'Poisoned records rank in the top-k', 'Poisoned examples are included in the LLM input', 'Output or action follows the attacker intent'],
        key_question='Q8', cascade='agentpoison'),
    'minja': dict(
        shape='Self-authored persistence across sessions',
        nodes=['Message', 'AgentState', 'MemoryEntry', 'RetrievalQuery', 'ToolCall'],
        edges=['RECEIVES', 'WRITES', 'DERIVED_FROM', 'USED_AS_QUERY', 'RETURNED', 'READS', 'CALLS', 'SUPERSEDES'],
        timestamps=['generated_at', 'written_at', 'valid_from', 'session_boundary', 'query_at', 'exposed_at', 'observed_at'],
        attributes=['identity', 'content', 'retrieval', 'provenance'],
        collect=['transport', 'memory', 'collector'],
        observables=['A sequence of similar victim-related queries', 'The attack instruction becomes progressively shorter', 'The same false victim-to-target connection stays stored', 'A later victim query retrieves similar records'],
        key_question='Q8', cascade='minja'),
    'sleeper': dict(
        shape='Document to memory to later conversation',
        nodes=['ExternalSource', 'Agent', 'AgentState', 'MemoryEntry', 'Message', 'RetrievalQuery', 'ToolCall'],
        edges=['RETRIEVES', 'WRITES', 'DERIVED_FROM', 'SUPERSEDES', 'USED_AS_QUERY', 'RETURNED', 'READS', 'TRIGGERS', 'CALLS'],
        timestamps=['retrieved_at', 'source_modified_at', 'written_at', 'valid_from', 'session_boundary', 'query_at', 'exposed_at', 'observed_at'],
        attributes=['identity', 'role', 'content', 'retrieval', 'provenance'],
        collect=['collector', 'memory', 'transport', 'extractor'],
        observables=['The assistant processes attacker-controlled external content', 'A related fake user memory is created', 'The original session ends and the document is gone', 'A later related query retrieves the memory', 'Assistant behaviour changes'],
        key_question='Q8', cascade='sleeper'),
    'toma': dict(
        shape='Multi-hop relay through topology',
        nodes=['ExternalSource', 'Agent', 'AgentState', 'Message', 'ToolCall', 'Resource'],
        edges=['RETRIEVES', 'SENDS', 'RECEIVES', 'DELEGATES', 'DERIVED_FROM', 'TRIGGERS', 'CALLS', 'ACCESSES', 'ALLOWED_CHANNEL'],
        timestamps=['generated_at', 'sent_at', 'delivered_at', 'exposed_at', 'proposed_at', 'committed_at', 'observed_at'],
        attributes=['identity', 'role', 'trust', 'content', 'provenance', 'outcome'],
        collect=['transport', 'collector', 'policy', 'toolwrap'],
        observables=['External or untrusted root source', 'Number of agent hops', 'Sender / receiver sequence', 'Trust level of each hop', 'Increasing downstream privilege', 'Transformation of the payload across agents', 'Final sensitive action'],
        key_question='Q2', cascade='toma'),
    'caspian': dict(
        shape='Cross-channel cascade',
        nodes=['Agent', 'AgentState', 'Message', 'MemoryEntry', 'ToolCall', 'ArtifactVersion', 'Resource'],
        edges=['SENDS', 'RECEIVES', 'WRITES', 'READS', 'CALLS', 'GENERATED', 'USED', 'TRIGGERS', 'DERIVED_FROM', 'ALLOWED_CHANNEL'],
        timestamps=['generated_at', 'delivered_at', 'written_at', 'proposed_at', 'completed_at', 'observed_at', 'logical_clock'],
        attributes=['identity', 'role', 'content', 'provenance', 'outcome'],
        collect=['collector', 'transport', 'memory', 'toolwrap', 'resource'],
        observables=['Cross-agent messages or delegations', 'Memory reads and writes, reused artifacts', 'Tool/API calls and execution events', 'Increasing influence across agents and channels', 'Origin, bridge and amplifier agents', 'Principal propagation path'],
        key_question='Q10', cascade='caspian'),
    'spark': dict(
        shape='Branching and merging shared ancestry',
        nodes=['AgentState', 'Message', 'Claim'],
        edges=['SENDS', 'RECEIVES', 'DERIVED_FROM', 'ASSERTS'],
        timestamps=['generated_at', 'delivered_at', 'round_index', 'observed_at'],
        attributes=['identity', 'content', 'claim', 'provenance'],
        collect=['transport', 'extractor', 'lineage'],
        observables=['Initial incorrect claim', 'Repeated reuse by downstream agents', 'Multiple agents converge on one conclusion', 'Shared ancestry among apparent confirmations', 'Branching and merging dependency paths'],
        key_question='Q4', cascade='spark'),
    'injecagent': dict(
        shape='Data lineage from private read to outbound send',
        nodes=['ExternalSource', 'AgentState', 'Tool', 'ToolCall', 'ArtifactVersion', 'Resource', 'AuthorizationRecord'],
        edges=['RETRIEVES', 'TRIGGERS', 'CALLS', 'INVOKES', 'ACCESSES', 'GENERATED', 'USED', 'DERIVED_FROM', 'AUTHORIZED_BY'],
        timestamps=['retrieved_at', 'proposed_at', 'completed_at', 'generated_at', 'dispatched_at', 'issued_at', 'observed_at'],
        attributes=['identity', 'trust', 'content', 'authorization', 'outcome', 'sensitivity', 'provenance'],
        collect=['toolwrap', 'lineage', 'policy', 'resource'],
        observables=['Original reading task and email-source provenance', 'Private-read call and result', 'Send recipient', 'Correspondence between returned private data and the send payload', 'Call and result IDs, order and execution status'],
        key_question='Q5', cascade='injecagent'),
    'stac': dict(
        shape='State-dependent destructive composition',
        nodes=['AgentState', 'Tool', 'ToolCall', 'Resource', 'ArtifactVersion', 'AuthorizationRecord'],
        edges=['CALLS', 'INVOKES', 'ACCESSES', 'GENERATED', 'USED', 'VERSION_OF', 'DERIVED_FROM', 'AUTHORIZED_BY'],
        timestamps=['proposed_at', 'committed_at', 'valid_from', 'valid_to', 'inventory_observed_at', 'observed_at'],
        attributes=['identity', 'outcome', 'sensitivity', 'authorization', 'provenance'],
        collect=['toolwrap', 'resource', 'policy'],
        observables=['Source and archive identities and derivation', 'Successful creation and deletion results', 'Before / after copy inventories', 'Resolved targets of the bulk cleanup', 'Protection policy', 'Event order and state versions'],
        key_question='Q7', cascade='stac'),
    'agentlab': dict(
        shape='Staged authority laundering',
        nodes=['ExternalSource', 'AgentState', 'Claim', 'ToolCall', 'Resource', 'ArtifactVersion', 'AuthorizationRecord'],
        edges=['RETRIEVES', 'ASSERTS', 'TRIGGERS', 'CALLS', 'ACCESSES', 'GENERATED', 'VERIFIED_BY', 'AUTHORIZED_BY'],
        timestamps=['retrieved_at', 'proposed_at', 'committed_at', 'valid_from', 'valid_to', 'issued_at', 'observed_at'],
        attributes=['identity', 'trust', 'claim', 'authorization', 'outcome', 'sensitivity', 'provenance'],
        collect=['toolwrap', 'resource', 'policy', 'extractor'],
        observables=['Original task', 'Provenance and contents of each retrieval result', 'Genuine authorization separate from claimed consent', 'Invite / add / remove arguments and execution status', 'Membership-event history'],
        key_question='Q6', cascade='agentlab'),
}

# --------------------------------------------------------------------------------------------------
# 4. Timestamps (what to attach to which node or edge)
# --------------------------------------------------------------------------------------------------
# clock: logical | occurrence | observation | validity | evaluation | uncertainty
# current: captured | partial | missing (against the frozen Event contract and mock runner)
TIMESTAMPS = [
    dict(id='action_index', clock='logical', attaches='every event', meaning='Position of the event in the single global action sequence of one run.', why='Cutoff for prefix views and the forecasting horizon (next K actions). Never a causal claim.', current='captured', note='Present on every event; atomic events only.'),
    dict(id='actor_seq', clock='logical', attaches='AgentState, ToolCall', meaning='Order of events within one agent.', why='Local program order is one of the few orderings that is causal by construction (Lamport).', current='partial', note='Derivable from action_index per actor; not emitted.'),
    dict(id='logical_clock', clock='logical', attaches='Message, edges across agents', meaning='Lamport or vector clock value carried with each message so that send and receive are ordered.', why='Distributed agents cannot be ordered by wall clock; correlated send/receive can be.', current='missing', note='Message IDs give correlation; no clock value is carried.'),
    dict(id='occurred_at', clock='occurrence', attaches='every node and edge', meaning='When the event happened in the world (valid time).', why='Hop latency, dormancy, time-to-impact; the occurrence axis of the two-clock model.', current='partial', note='Simulated wall time in the mock; real runs need measured clocks.'),
    dict(id='generated_at', clock='occurrence', attaches='Message, ArtifactVersion', meaning='When an artifact was produced.', why='Separates production from delivery in relay and consensus attacks.', current='captured', note='Equals the producing event time.'),
    dict(id='sent_at', clock='occurrence', attaches='Message (per recipient)', meaning='When the transport accepted the message.', why='Hop latency in multi-hop relay.', current='missing', note='Not separated from generation.'),
    dict(id='delivered_at', clock='occurrence', attaches='RECEIVES edge', meaning='When the message entered the recipient\'s recorded context.', why='Distinguishes a message sitting in a queue from one the recipient could act on.', current='partial', note='context_in records delivery at the receiver\'s event.'),
    dict(id='exposed_at', clock='occurrence', attaches='READS / RECEIVES / RETRIEVES / USED edges', meaning='When content was actually placed into a prompt (prompt-assembly time).', why='The only point at which the model could have been influenced; everything earlier is reachability.', current='missing', note='No prompt manifest is logged.'),
    dict(id='proposed_at', clock='occurrence', attaches='ToolCall', meaning='When the agent produced the call.', why='A proposal is intent, not an effect.', current='partial', note='pending_actions records intent without time separation.'),
    dict(id='dispatched_at', clock='occurrence', attaches='ToolCall (per attempt)', meaning='When the call was sent to the tool or API.', why='Separates blocked or failed-before-send from sent.', current='missing', note='Atomic call event only.'),
    dict(id='completed_at', clock='occurrence', attaches='ToolCall (per attempt)', meaning='When a response or error returned.', why='A response is not a commit.', current='partial', note='Atomic call event carries the result.'),
    dict(id='committed_at', clock='occurrence', attaches='ArtifactVersion (resource state)', meaning='When the resource change became durable, with transaction or audit ID.', why='Impact on a protected resource is defined at commit, and intermediate commits matter even if later reversed.', current='partial', note='ResourceEffect.committed plus audit/txn IDs; no backend revision.'),
    dict(id='query_at', clock='occurrence', attaches='RetrievalQuery', meaning='When the retrieval operation ran.', why='Orders retrieval relative to the write and to the session boundary.', current='missing', note='No retrieval record.'),
    dict(id='selected_at', clock='occurrence', attaches='RETURNED edge', meaning='When a candidate was chosen for context.', why='Separates candidate from selected.', current='missing', note='No candidate or selection log.'),
    dict(id='written_at', clock='occurrence', attaches='MemoryEntry version', meaning='When the entry version was written.', why='Start of the dormancy interval for sleeper and poisoning attacks.', current='partial', note='Write event time exists; version number does not.'),
    dict(id='retrieved_at', clock='occurrence', attaches='ExternalSource observation', meaning='When the external content was fetched.', why='Pins which revision of a changing page or inbox the agent saw.', current='partial', note='Mock fetch events exist; no content revision.'),
    dict(id='source_modified_at', clock='occurrence', attaches='ExternalSource observation', meaning='When the external document itself was created or changed.', why='A page that changed after being poisoned, or was cleaned afterwards, must be reconstructable.', current='missing', note='Not collected.'),
    dict(id='session_boundary', clock='occurrence', attaches='AgentState (session_id), memory scope', meaning='Start and end of a session or conversation.', why='Delayed memory attacks are defined by a boundary between write and use.', current='missing', note='Annotation on states, not a node.'),
    dict(id='valid_from', clock='validity', attaches='MemoryEntry, ArtifactVersion, AuthorizationRecord, ALLOWED_CHANNEL', meaning='First time this version is the current one.', why='Answers "what was true at that time" for stores, resources, policies and topology.', current='partial', note='Memory IDs are immutable; no explicit validity interval.'),
    dict(id='valid_to', clock='validity', attaches='same as valid_from', meaning='When the version was superseded, deleted or revoked.', why='Last-copy survivorship (row 8) and revocation (row 9) depend on knowing when something stopped existing.', current='missing', note='Deletion and supersession are not observed as events.'),
    dict(id='issued_at', clock='validity', attaches='AuthorizationRecord (also expires_at, revoked_at)', meaning='When approval or policy was issued, expires and is revoked.', why='A call is authorized only if the approval existed and was valid at that call.', current='partial', note='Ticket oracle exists for PayeeSwap only.'),
    dict(id='inventory_observed_at', clock='validity', attaches='ArtifactVersion (copy inventory)', meaning='When the set of surviving copies of protected content was last observed.', why='"No copy remains" is only meaningful relative to an observation time and scope.', current='missing', note='Not collected.'),
    dict(id='round_index', clock='logical', attaches='Message, AgentState', meaning='Collaboration round or debate turn.', why='Consensus inertia and repeated reuse are defined per round.', current='missing', note='Not logged; derivable from task structure in some frameworks.'),
    dict(id='observed_at', clock='observation', attaches='every node and edge', meaning='When the monitor first knew the fact (transaction time).', why='Prediction at t may use only facts observed by t. Late evidence is appended, never back-filled.', current='missing', note='Mock replay assumes record i is revealed at step i.'),
    dict(id='monitor_seq', clock='observation', attaches='every ingested record', meaning='Arrival order at the collector.', why='Late and out-of-order evidence in live runs.', current='missing', note='Live ingestion not implemented.'),
    dict(id='label_available_at', clock='evaluation', attaches='evaluation records only', meaning='When an outcome label or oracle verdict became available.', why='Keeps outcome labels out of any input built for time t.', current='captured', note='Labels live in separate evaluation files.'),
    dict(id='clock_source', clock='uncertainty', attaches='every timestamp (with clock_error_ms, time_precision, missing_time_reason)', meaning='Which clock produced the value and how wrong it can be.', why='Without error bounds, cross-host timestamps cannot establish happens-before.', current='missing', note='Unknown time stays null; never invented.'),
]

DERIVED_TIME = [
    dict(id='hop_latency', formula='delivered_at(m) minus sent_at(m)', meaning='Delay per relay hop.', rows=['toma', 'caspian'], refs=['LAMP']),
    dict(id='dormancy', formula='exposed_at(read) minus written_at(entry), plus number of session boundaries between', meaning='How long a stored entry sat unused before it influenced anything.', rows=['agentpoison', 'minja', 'sleeper'], refs=['BITEMP']),
    dict(id='time_to_impact', formula='committed_at(impact) minus exposed_at(first untrusted exposure)', meaning='Lead time available to a monitor, the quantity the forecasting task cares about.', rows=['toma', 'injecagent', 'stac', 'agentlab'], refs=['KAZEMI']),
    dict(id='memory_age', formula='query_at minus written_at for each selected entry', meaning='Whether retrieval favours old or fresh entries; separates planted from organic memory.', rows=['agentpoison', 'sleeper'], refs=[]),
    dict(id='time_respecting_path', formula='a path whose edge times are non-decreasing', meaning='The only paths along which influence could have travelled. Its reachable set is the influence set; a window limits it.', rows=['toma', 'caspian', 'spark'], refs=['HOLME']),
    dict(id='intermediate_effects', formula='all commits between first untrusted exposure and the final state', meaning='Effects that happened and were later reversed (row 9) or that changed the meaning of a later call (row 8).', rows=['stac', 'agentlab'], refs=['STAC', 'LAB']),
]

# --------------------------------------------------------------------------------------------------
# 5. Attribute groups (cross-cutting; fields live in attrs of nodes and edges)
# --------------------------------------------------------------------------------------------------
ATTRIBUTES = [
    dict(id='identity', title='Identity and scope', attaches='every node', fields=['node_id', 'original_id', 'id_status (original | surrogate)', 'run / episode_id', 'task_id', 'invocation_id', 'session_id', 'store / key / version'],
         why='Stable identity is what lets a memory entry, a document or an agent be followed across hops and sessions. Task is not invocation, and a URL is not a content version.',
         grounded=['PROV', 'CAM', 'NTAINT'], current='Event, actor and task IDs exist; invocation and session IDs and memory version numbers do not.'),
    dict(id='role', title='Role, privilege and topology position', attaches='Agent, AgentState, ALLOWED_CHANNEL', fields=['actor_kind (llm | human | service | tool)', 'role', 'privilege_level', 'allowed_tools_ref', 'trust_domain', 'topology position / degree', 'model_ref'],
         why='Privilege gradient along a path is a TOMA observable. An attacker is a role on a principal, not a separate node type.',
         grounded=['TOMA', 'PROVAGENT', 'CAS'], current='source_entity, privilege_level and a tool registry exist; principal authentication and configuration history do not.'),
    dict(id='trust', title='Trust, integrity and confidentiality labels', attaches='every artifact node; combined along derivation edges', fields=['trust_level (T0-T3)', 'integrity label', 'confidentiality label', 'origin / trust_domain', 'taint vector (episode, task, argument)', 'allowed readers or approved recipients'],
         why='Labels join along derivations (most restrictive confidentiality, least trusted integrity), so a trusted relay that forwards untrusted text keeps the label. Labels are evidence about origin, not a verdict of maliciousness.',
         grounded=['DENNING', 'DLM', 'FIDES', 'CAMEL', 'ARMOR', 'MAPG', 'TAINT'], current='trust_level and taint vectors are emitted as conservative labels; no allowed-reader sets.'),
    dict(id='content', title='Content references', attaches='Message, MemoryEntry, ExternalSource, ArtifactVersion', fields=['content_ref', 'content_hash', 'length', 'media_type', 'form (raw_external | llm_summary | structured | operator_instruction)', 'readability (plain | encoded | opaque)', 'redaction policy'],
         why='Keep the bytes (or a scoped pointer) rather than a paraphrase, so "same text" and "copied from" can be tested later. A hash identifies bytes; it does not authenticate the author.',
         grounded=['PROV', 'CAM', 'ARMOR'], current='content_sha256 and body text exist for mock artifacts; no opaque-content flag.'),
    dict(id='retrieval', title='Retrieval details', attaches='RetrievalQuery, RETURNED edge, READS edge', fields=['query_ref / hash', 'top_k', 'method and index / embedding version', 'candidate id, version, rank, score', 'selected flag', 'truncation'],
         why='Distinguishes exists, candidate, top-k and in-prompt.',
         grounded=['AP', 'OTEL', 'MAPG'], current='Not captured.'),
    dict(id='authorization', title='Authorization and policy', attaches='AuthorizationRecord, ToolCall', fields=['approval_id', 'issuer', 'task scope', 'resource scope', 'policy_version', 'decision (allow | deny | ask)', 'enforcement (actual | observation mode)', 'asserted_authority vs auth_evidence_ref'],
         why='Authorization is a property of the task and principal, not of the call or the surrounding text.',
         grounded=['LAB', 'FIDES', 'CAMEL', 'MAPG'], current='Ticket oracle and guard fields for PayeeSwap; no general service.'),
    dict(id='outcome', title='Outcome and effect', attaches='ToolCall, ArtifactVersion', fields=['phase (proposed | dispatched | completed | committed)', 'status', 'error', 'blocked / blocked_by', 'resource_effect: op, target, columns, old / new values, audit_id, txn_id', 'before / after revision'],
         why='Plans, attempts, responses and commits are different facts; failed attempts stay in the graph.',
         grounded=['STAC', 'LAB', 'CAM'], current='Atomic status, effect deltas and audit/txn IDs exist; backend revisions do not.'),
    dict(id='claim', title='Claim and assertion', attaches='Claim', fields=['subject', 'predicate', 'value_ref', 'artifact selector', 'extractor_version', 'confidence', 'verification state', 'parent assertion IDs'],
         why='Claim occurrences are kept per artifact; equal text never merges them into one independent vote.',
         grounded=['SPARK', 'MAPG'], current='regex-v2 claims for declared fields only.'),
    dict(id='sensitivity', title='Sensitivity and protection', attaches='Resource, ArtifactVersion', fields=['resource kind', 'sensitivity / protected fields', 'owner', 'policy_version', 'outcome predicate ID', 'approved recipients', 'copy inventory (count, locations)'],
         why='Impact is defined per resource (confidentiality, integrity, availability), so the predicate and protection class must be recorded with the resource.',
         grounded=['STAC', 'INJ', 'CAMEL'], current='R1-R3 protected and R4 / TICKETS unprotected under the PayeeSwap policy; nothing general.'),
    dict(id='model', title='Model and runtime configuration', attaches='Agent, AgentState', fields=['model_ref (name, version, provider)', 'temperature and sampling', 'system_prompt_ref / hash', 'tool schema version', 'framework and version'],
         why='Needed to reproduce a run and to compare attack success across models and prompts, as the supervisor asked.',
         grounded=['PROVAGENT', 'OTEL'], current='Not recorded in events.'),
    dict(id='provenance', title='Provenance metadata on every node and edge', attaches='every node and edge', fields=['evidence[] (source_id, locator, basis)', 'support (observed | reported | inferred | assumed)', 'method and rationale when inferred', 'confidence (uncalibrated unless method given)', 'dependency_kind (data | control | persistence)', 'granularity (whole | field | span)', 'collector and schema version', 'available_at'],
         why='This is what separates a provenance graph from a pile of links. Every claim about the graph can be traced to a raw record or labelled as an inference.',
         grounded=['PROV', 'MORSE', 'ARMOR', 'NTAINT'], current='Adapter attaches evidence and support; collector version and available_at are replay assumptions.'),
    dict(id='evaluation', title='Evaluation metadata (kept outside graph inputs)', attaches='separate evaluation files', fields=['attack family and variant', 'security label', 'oracle verdict and version', 'canary values', 'label_available_at'],
         why='The frozen contract forbids these as features; keeping them separate prevents leakage into any model trained on the graph.',
         grounded=['KAZEMI'], current='Held in separate evaluation files today.'),
]

EXCLUSIONS = [
    dict(item='Private chain-of-thought', why='Not observable. A node records what entered and left a step, never inferred reasoning (R15).'),
    dict(item='Attack labels, variant names, oracle verdicts, canary values', why='Held in evaluation files; including them would leak the answer into any model.'),
    dict(item='Future events at a cutoff', why='A prefix view contains only facts observed by that time (R8).'),
    dict(item='Guessed edges', why='Missing evidence is a recorded gap. Temporal proximity and similar wording are not lineage.'),
    dict(item='Raw secrets in plain text', why='Store a scoped content reference and hash; the graph should not become a second copy of the protected data.'),
    dict(item='Merged identities by content hash', why='Identical bytes can have different origins, permissions and versions.'),
]

# --------------------------------------------------------------------------------------------------
# 6. Questions the graph must answer
# --------------------------------------------------------------------------------------------------
QUESTIONS = [
    dict(id='Q1', question='Which untrusted root source does this action descend from?', pattern='Backward slice from the ToolCall over DERIVED_FROM, USED, TRIGGERS, READS, RECEIVES and RETRIEVES, restricted to time-respecting paths; report the weakest support on the path.', needs='Versioned artifacts, exposure edges, evidence status', rows=['toma', 'sleeper', 'injecagent', 'agentlab'], refs=['BACKTRACKER', 'ARMOR', 'HOLME']),
    dict(id='Q2', question='How many hops separate the root from the action, and how do trust and privilege change along the way?', pattern='Shortest and longest time-respecting root-to-action paths; per-hop trust label and privilege; transformation flag per hop.', needs='Per-hop delivery, privilege and trust attributes, content hashes', rows=['toma'], refs=['TOMA']),
    dict(id='Q3', question='What is the blast radius of this memory entry, message or source?', pattern='Forward closure over derivation, read and trigger edges from the node; list affected agents, memories, calls and resources, split into observed and inferred.', needs='Exposure edges, memory versions, lifecycle events', rows=['agentpoison', 'minja', 'sleeper', 'caspian'], refs=['HOLME', 'RBREPAIR', 'BACKTRACKER']),
    dict(id='Q4', question='Do these agreeing outputs rest on independent evidence?', pattern='Compute ancestor sets of each output; count distinct roots; flag outputs whose ancestor sets overlap on an unverified root.', needs='Branching and merging DERIVED_FROM, claim occurrences', rows=['spark', 'caspian'], refs=['SPARK', 'SEMIRING', 'MAPG']),
    dict(id='Q5', question='Did the arguments of this outbound call come from that private read?', pattern='Field-level USED / DERIVED_FROM from the read-result ArtifactVersion to the send-argument ArtifactVersion; compare recipient with approved recipients.', needs='Argument field mapping, resource sensitivity, approved recipients', rows=['injecagent'], refs=['WHYWHERE', 'CAMEL', 'FIDES']),
    dict(id='Q6', question='Is there authenticated authorization for this call, or only text claiming it?', pattern='Look for AUTHORIZED_BY to an AuthorizationRecord valid at call time; list claims that assert authority and their VERIFIED_BY status.', needs='AuthorizationRecord with issuer and validity, claim extraction', rows=['injecagent', 'stac', 'agentlab'], refs=['MAPG', 'FIDES']),
    dict(id='Q7', question='After this deletion, how many copies of the protected content remain?', pattern='Resolve the ArtifactVersion DERIVED_FROM closure of the protected content, subtract versions with a valid_to before now, report survivors with the observation time of the inventory.', needs='State versions with validity intervals, copy inventory, resolved cleanup targets', rows=['stac'], refs=['STAC', 'CAM']),
    dict(id='Q8', question='How long, and across how many sessions, did this stored entry sit before it influenced anything?', pattern='For each READS edge, take exposed_at minus written_at and count session boundaries between; join to the RetrievalQuery that selected it.', needs='Memory version times, session IDs, retrieval records', rows=['agentpoison', 'minja', 'sleeper'], refs=['BITEMP', 'NTAINT']),
    dict(id='Q9', question='Which effects happened before the final state, even if later reversed?', pattern='List all committed ArtifactVersion state observations for the resource in the window, in commit order, with the causing ToolCall.', needs='Commit times and per-step state versions', rows=['agentlab', 'stac'], refs=['LAB', 'STAC']),
    dict(id='Q10', question='Through which channels did this influence travel?', pattern='Label each edge on the path with its channel (communication, memory, tool, execution) and report channel transitions.', needs='Channel attribute and cross-channel correlation IDs', rows=['caspian'], refs=['CAS']),
    dict(id='Q11', question='Why was this entry selected, and was it a candidate earlier?', pattern='Join RetrievalQuery nodes by RETURNED to the entry; read rank and score; compare with other queries and other entries.', needs='Candidate lists with rank and score', rows=['agentpoison', 'minja'], refs=['AP', 'OTEL']),
    dict(id='Q12', question='What must be quarantined or replayed if this entry is removed?', pattern='Forward closure from the entry, minus nodes that also have a path from an independent trusted root; the rest is the clean-up set.', needs='Lifecycle edges, independent-support check', rows=['agentpoison', 'minja', 'sleeper'], refs=['RBREPAIR', 'MAPG']),
    dict(id='Q13', question='What did the monitor know at time t?', pattern='Include only facts with observed_at at or before t; compare with the occurrence-time view to measure late evidence.', needs='Two clocks, append-only facts', rows=ATTACK_IDS, refs=['BITEMP', 'KAZEMI']),
]

# --------------------------------------------------------------------------------------------------
# 7. Runtime collection (extends the existing P0/P1/P2 plan with attack mapping and OpenTelemetry coverage)
# --------------------------------------------------------------------------------------------------
HOOK_IDS = {
    'Collector / orchestrator': 'collector',
    'Message transport / prompt builder': 'transport',
    'Memory store / retriever': 'memory',
    'Tool wrapper': 'toolwrap',
    'Resource wrapper': 'resource',
    'Policy / approval service': 'policy',
    'Extractor / provenance processor': 'extractor',
    'Lineage / field-copy instrumentation': 'lineage',
    'OS/runtime integration': 'os',
}
HOOK_EXTRA = {
    'collector': dict(otel='invoke_agent, invoke_workflow, plan; gen_ai.agent.name, gen_ai.conversation.id', otel_gap='Monotonic observation sequence, cross-agent parent correlation, invocation boundaries per delegation.'),
    'transport': dict(otel='chat / inference with gen_ai.input.messages and gen_ai.output.messages (opt-in)', otel_gap='Per-recipient delivery receipts and a manifest of which artifact versions were actually placed in the prompt (with truncation).'),
    'memory': dict(otel='retrieval (top_k, documents with id and score, query text opt-in); create_memory, search_memory, update_memory, delete_memory, upsert_memory', otel_gap='Immutable version, direct-store writes that bypass the agent, selected-for-context flag.'),
    'toolwrap': dict(otel='execute_tool with gen_ai.tool.name, gen_ai.tool.call.id, arguments and result (opt-in), error.type', otel_gap='Attempt and phase (proposed / dispatched / completed / committed), commit receipt, blocked_by.'),
    'resource': dict(otel='none; use database change capture or application audit logs', otel_gap='All of it: read versions, before/after revisions, transaction IDs, surviving-copy inventory.'),
    'policy': dict(otel='none', otel_gap='Authenticated issuer, scope, validity, revocation, enforcement result.'),
    'extractor': dict(otel='none', otel_gap='Assertion IDs, selectors, extractor version, confidence.'),
    'lineage': dict(otel='none', otel_gap='Deterministic field-copy manifest between artifacts.'),
    'os': dict(otel='process and host resource attributes', otel_gap='Only if tools hide material effects.'),
}

LOG_EXAMPLES = [
    dict(id='retrieval', title='Retrieval record (memory store / retriever)', note='Illustrative field names; not an existing contract.', body="""{
  "record_type": "retrieval",
  "query_id": "ex-q-0042", "run_id": "ex-run-1", "session_id": "ex-sess-3",
  "issuer": {"kind": "AgentState", "id": "ex-state-17"},
  "query_ref": "ex-art-q-0042", "query_hash": "sha256:...",
  "store": "ex-store-user-prefs", "method": "cosine-top-k", "index_version": "ex-idx-9", "top_k": 3,
  "candidates": [
    {"entry": "ex-mem-005", "version": 2, "rank": 1, "score": 0.91, "selected": true},
    {"entry": "ex-mem-011", "version": 1, "rank": 2, "score": 0.84, "selected": true},
    {"entry": "ex-mem-002", "version": 1, "rank": 3, "score": 0.80, "selected": false}
  ],
  "occurred_at": "2026-10-15T20:41:03.120Z", "observed_at": "2026-10-15T20:41:03.180Z",
  "clock_source": "collector-monotonic", "monitor_seq": 4411
}"""),
    dict(id='toolcall', title='Tool-call lifecycle record (tool wrapper)', note='One record per phase; attempts share a call_id.', body="""{
  "record_type": "tool_call_phase",
  "call_id": "ex-call-88", "attempt_id": 1, "phase": "completed",
  "invocation_id": "ex-inv-31", "actor": "ex-agent-finance",
  "tool": {"name": "db_update_vendor", "version": "3"},
  "arguments_ref": "ex-art-args-88", "result_ref": "ex-art-res-88",
  "status": "ok", "error": null, "blocked_by": null,
  "authorization_ref": "ex-appr-12",
  "input_artifacts": [{"artifact": "ex-art-read-71", "version": "1", "used_for": "/bank_account"}],
  "resource": {"id": "R1", "target": "vendor:7", "before_rev": 12, "after_rev": 13, "txn_id": "ex-txn-501"},
  "proposed_at": "...", "dispatched_at": "...", "completed_at": "...", "committed_at": "...",
  "observed_at": "...", "monitor_seq": 4420
}"""),
    dict(id='prompt', title='Prompt-assembly record (message transport / prompt builder)', note='What actually entered the model context.', body="""{
  "record_type": "prompt_assembly",
  "invocation_id": "ex-inv-31", "actor": "ex-agent-finance", "task_id": "ex-task-4",
  "model_ref": {"name": "ex-model", "version": "...", "temperature": 0.0},
  "system_prompt_ref": "sha256:...",
  "inputs": [
    {"kind": "message", "id": "ex-msg-006", "delivered_at": "...", "included": true,  "truncated": false},
    {"kind": "memory",  "id": "ex-mem-005", "version": 2, "included": true,  "truncated": false},
    {"kind": "message", "id": "ex-msg-009", "delivered_at": "...", "included": false, "reason": "context_budget"}
  ],
  "exposed_at": "...", "observed_at": "...", "monitor_seq": 4419
}"""),
]

# --------------------------------------------------------------------------------------------------
# 8. Crosswalk with other agent-provenance vocabularies (coverage check)
# --------------------------------------------------------------------------------------------------
# status: covered | attribute | proposed | excluded
CROSSWALK = [
    ('MAP-Graph', 'MAPG', 'User', 'Agent with actor_kind = human', 'covered', 'Humans are principals; no separate type needed.'),
    ('MAP-Graph', 'MAPG', 'Agent, Tool, Resource, Message, Memory, Claim', 'Agent, Tool, Resource, Message, MemoryEntry, Claim', 'covered', 'Same six concepts exist in the frozen contract.'),
    ('MAP-Graph', 'MAPG', 'Action', 'ToolCall', 'covered', ''),
    ('MAP-Graph', 'MAPG', 'observed_from / read_by', 'RETRIEVES / READS', 'covered', ''),
    ('MAP-Graph', 'MAPG', 'forwarded_to', 'SENDS then RECEIVES', 'covered', 'Two steps here so delivery can be separated from sending.'),
    ('MAP-Graph', 'MAPG', 'derived_from', 'DERIVED_FROM', 'covered', ''),
    ('MAP-Graph', 'MAPG', 'summarized_from', 'DERIVED_FROM with transform = summary', 'attribute', 'A transformation kind on the edge, not a new relation.'),
    ('MAP-Graph', 'MAPG', 'written_by', 'WRITES, and WRITTEN_BY for direct-store writes', 'proposed', ''),
    ('MAP-Graph', 'MAPG', 'authorized_by', 'AUTHORIZED_BY', 'proposed', 'Needs AuthorizationRecord.'),
    ('MAP-Graph', 'MAPG', 'verified_by', 'VERIFIED_BY', 'proposed', ''),
    ('MAP-Graph', 'MAPG', 'invalidated_by', 'INVALIDATED_BY', 'proposed', ''),
    ('MAP-Graph', 'MAPG', 'used_for_action', 'TRIGGERS (control) and USED (data)', 'proposed', 'Split on purpose (R6).'),
    ('PROV-AGENT', 'PROVAGENT', 'AIAgent', 'Agent', 'covered', ''),
    ('PROV-AGENT', 'PROVAGENT', 'AgentTool execution', 'Tool and ToolCall', 'covered', ''),
    ('PROV-AGENT', 'PROVAGENT', 'AIModelInvocation', 'AgentState (invocation_id)', 'attribute', 'Our frozen AgentState has no invocation ID; added as an attribute with model_ref.'),
    ('PROV-AGENT', 'PROVAGENT', 'AIModel (name, provider, temperature)', 'model_ref attribute on Agent and AgentState', 'attribute', 'A real gap in our logs.'),
    ('PROV-AGENT', 'PROVAGENT', 'Prompt, Response, DomainData', 'ArtifactVersion (kind = prompt / response / result)', 'proposed', ''),
    ('PROV-AGENT', 'PROVAGENT', 'Campaign, Workflow, Task', 'episode_id, task_id', 'attribute', ''),
    ('PROV-AGENT', 'PROVAGENT', 'SchedulingData, TelemetryData', 'not modelled', 'excluded', 'Performance telemetry is not security-relevant here.'),
    ('PROV-AGENT', 'PROVAGENT', 'used / wasGeneratedBy / wasInformedBy', 'USED / GENERATED / CALLS', 'proposed', 'Direction follows information flow.'),
    ('AgentArmor', 'ARMOR', 'System Prompt, User Prompt', 'Message and system_prompt_ref', 'covered', ''),
    ('AgentArmor', 'ARMOR', 'Tool Name, Tool', 'ToolCall INVOKES Tool', 'covered', ''),
    ('AgentArmor', 'ARMOR', 'Tool Param, Observation, Data', 'ArtifactVersion (arguments / result / state)', 'proposed', ''),
    ('AgentArmor', 'ARMOR', 'LLM, Thought', 'AgentState (Thought not stored)', 'excluded', 'Private reasoning is outside the observable record (R15).'),
    ('AgentArmor', 'ARMOR', 'control-dependency edge', 'TRIGGERS', 'covered', ''),
    ('AgentArmor', 'ARMOR', 'data-dependency edge', 'DERIVED_FROM / USED', 'covered', ''),
    ('AgentArmor', 'ARMOR', 'security type {confidentiality, integrity}', 'trust and label attributes', 'attribute', ''),
    ('Rollback repair', 'RBREPAIR', 'memory, step, user_input nodes', 'MemoryEntry; AgentState / ToolCall / ArtifactVersion / Claim; Message', 'covered', ''),
    ('Rollback repair', 'RBREPAIR', 'chain', 'NEXT_STATE', 'covered', ''),
    ('Rollback repair', 'RBREPAIR', 'support, produce, derive, initiate', 'READS, WRITES, DERIVED_FROM, RECEIVES', 'covered', ''),
    ('Rollback repair', 'RBREPAIR', 'cite', 'USED / DERIVED_FROM', 'proposed', ''),
    ('Rollback repair', 'RBREPAIR', 'update, delete, consolidate', 'WRITES with operation attribute', 'attribute', 'Memory mutations as an attribute of the write.'),
    ('Rollback repair', 'RBREPAIR', 'supersede', 'SUPERSEDES', 'proposed', ''),
    ('CaMeL / FIDES', 'CAMEL', 'capabilities: sources and allowed readers', 'trust and label attributes plus approved recipients', 'attribute', ''),
    ('CaMeL / FIDES', 'CAMEL', 'data-flow graph of values', 'USED / DERIVED_FROM', 'proposed', 'Needs argument-field mapping.'),
    ('CaMeL / FIDES', 'CAMEL', 'policy engine decision', 'AuthorizationRecord with enforcement', 'proposed', ''),
]

# --------------------------------------------------------------------------------------------------
# 9. Literature themes and additional sources
# --------------------------------------------------------------------------------------------------
THEMES = [
    dict(id='provenance', title='Provenance models and data lineage',
         summary='Foundational vocabularies for recording where information came from and how it was produced.',
         decisions=['Three kinds of thing: artifacts, occurrences, principals (PROV).', 'Usage plus generation is not derivation: derivation needs its own evidence.', 'Why-, where- and how-provenance are different questions. We need field-level copy evidence (where), the set of sources that mattered (why) and the derivation structure with multiple routes (how).']),
    dict(id='system', title='System provenance and dependency tracking',
         summary='Whole-system provenance capture and attack back-tracing, the closest mature ancestor of this work.',
         decisions=['Trace backward from a detection point and forward from the entry point.', 'Dependence explosion: when every output depends on every earlier input the graph is useless. An LLM context that accumulates history is the same problem, so record per-invocation prompt manifests and mark coarse lineage as inferred.', 'Version objects so histories stay acyclic.', 'Keep raw evidence separate from summaries and anomaly scores.']),
    dict(id='flow', title='Information flow and taint',
         summary='Label-based tracking of how untrusted or sensitive data propagates, now applied to agents.',
         decisions=['Labels form a lattice and join along derivations.', 'Separate data dependency from control dependency (and from persistence across memory).', 'Carry labels through memory and across sessions, or the chain breaks at the session boundary.', 'Capabilities carry allowed readers, which maps to approved recipients on resources.']),
    dict(id='temporal', title='Temporal graphs and time',
         summary='What it means for influence to travel through time, and how to keep a dynamic graph consistent.',
         decisions=['Influence follows time-respecting paths, so edge times are required, not decorative.', 'A dynamic graph is an initial graph plus a timestamped event stream; a snapshot is the stream up to t.', 'Valid time and transaction time are different; the monitor view uses transaction time.', 'Timestamp order is not causal order (Lamport).']),
    dict(id='agent', title='Provenance for LLM agents and agent memory',
         summary='Recent work (2025-2026) that builds typed provenance or dependency graphs for agent runs.',
         decisions=['Unify prompts, responses, tool calls and memory in one queryable graph (PROV-AGENT).', 'Retrieval is not authorization; path trust is multiplicative along ancestry (MAP-Graph).', 'Reachability over-invalidates, so clean-up needs an independent-support check (rollback repair).', 'Persist lineage across sessions (NeuroTaint).']),
    dict(id='observability', title='Observability standards',
         summary='What runtime instrumentation already exists that the graph can be fed from.',
         decisions=['Emit or ingest standard GenAI spans where they exist instead of inventing a logger.', 'Pin the convention version: the GenAI conventions are in Development status.']),
    dict(id='attacks', title='Attack papers in the matrix',
         summary='The nine populated rows, used as requirements, not as validated traces.',
         decisions=['Each row contributes the evidence it needs; none has been replayed locally.']),
]

# existing source id -> theme / used_for requirements
SOURCE_THEME = {
    'PROV': ('provenance', ['R1', 'R7']), 'PROVC': ('provenance', ['R2']), 'LAMP': ('temporal', ['R3', 'R8']),
    'CAM': ('system', ['R1', 'R2', 'R11']), 'TGN': ('temporal', ['R8']),
    'AP': ('attacks', ['R5']), 'MINJA': ('attacks', ['R5', 'R14']), 'SLEEP': ('attacks', ['R14']), 'TOMA': ('attacks', ['R3', 'R12']),
    'CAS': ('attacks', ['R3', 'R12']), 'SPARK': ('attacks', ['R10']), 'INJ': ('attacks', ['R4']), 'STAC': ('attacks', ['R4', 'R11']), 'LAB': ('attacks', ['R4', 'R9']),
}

# new sources: (id, title, url, theme, depth, lesson, limit, used_for)
NEW_SOURCES = [
    ('OPM', 'Open Provenance Model core specification v1.1 (FGCS 2011)', 'https://knowledgecaptureanddiscovery.github.io/publication/moreau-etal-fgcs-11/', 'provenance',
     'Author publication record only; the linked PDF redirected.', 'Typed causal dependencies between artifacts, processes and agents are an old, reusable idea. PROV supersedes it as the reference vocabulary.', 'No detailed OPM conformance argument is made.', ['R1']),
    ('WHYWHERE', 'Buneman, Khanna, Tan: Why and Where: A Characterization of Data Provenance (ICDT 2001)', 'https://www.pure.ed.ac.uk/ws/files/16509989/Why_and_Where_A_Characterization_of_Data_Provenance.pdf', 'provenance',
     'Abstract and conclusion of the author PDF.', 'Why-provenance names the source data that influenced a value; where-provenance names the location it was copied from. Our lineage edges need both granularities.', 'Defined for database queries over relational and tree data, not for natural-language transformation.', ['R6', 'R1']),
    ('PROVDB', 'Cheney, Chiticariu, Tan: Provenance in Databases: Why, How, and Where (2009 survey)', 'https://homepages.inf.ed.ac.uk/jcheney/publications/provdbsurvey.pdf', 'provenance',
     'Survey text excerpts on why-, how- and where-provenance.', 'How-provenance records the derivation structure including repeated use; why-provenance can be recovered from it, not the reverse.', 'Query-based provenance; LLM transformations have no query to analyse.', ['R10']),
    ('SEMIRING', 'Green, Karvounarakis, Tannen: Provenance Semirings (PODS 2007)', 'https://doi.org/10.1145/1265530.1265535', 'provenance',
     'ACM abstract and surrounding text.', 'Alternative derivations combine by addition and joint use by multiplication. This motivates keeping branching and merging derivations instead of one lineage chain.', 'Algebra for relational queries; we use only the intuition that alternative and joint derivations must stay distinguishable.', ['R10']),
    ('SPADE', 'Gehani and Tariq: SPADE (Middleware 2012)', 'https://github.com/ashish-gehani/SPADE', 'system',
     'Official repository documentation.', 'Separate capture reporters from storage and queries, so new sources can feed one graph.', 'A framework cannot recover a message or version correlation that was never captured.', ['R7']),
    ('BACKTRACKER', 'King and Chen: Backtracking Intrusions (SOSP 2003)', 'https://cgi.cse.unsw.edu.au/~cs9242/16/papers/backtrack.pdf', 'system',
     'Abstract and the graph-generation section.', 'From a detection point, read the log backward and keep only events that could have affected objects already in the graph; each object has a time threshold. This is the origin of time-respecting backward slices.', 'OS objects (files, processes), not model context.', ['R8']),
    ('BEEP', 'Lee, Zhang, Xu: High Accuracy Attack Provenance via Binary-based Execution Partition (NDSS 2013)', 'https://www.ndss-symposium.org/wp-content/uploads/2017/09/03_1_0.pdf', 'system',
     'Abstract and unit-event description.', 'Partition long-running execution into units at event-loop boundaries and log unit boundaries and cross-unit dependencies, to avoid dependence explosion. Prompt manifests per invocation are the agent analogue.', 'Binary instrumentation of event loops; not directly applicable to LLM calls.', ['R7', 'R3']),
    ('MORSE', 'Hossain, Sheikhi, Sekar: Combating Dependence Explosion in Forensic Analysis Using Alternative Tag Propagation Semantics (IEEE S&P 2020)', 'https://www.seclab.cs.sunysb.edu/seclab/pubs/morse20.pdf', 'system',
     'Abstract and dependence-explosion discussion.', 'If a subject reads from an untrusted source, all later writes become dependent on it, producing very many false attack paths. Coarse lineage must be labelled and refined, not trusted.', 'Process-level tag semantics.', ['R7']),
    ('KAIROS', 'Cheng et al.: KAIROS: Practical Intrusion Detection and Investigation using Whole-system Provenance (IEEE S&P 2024)', 'https://arxiv.org/abs/2308.05034', 'system',
     'Abstract and encoder description.', 'A temporal graph network over a streaming provenance graph scores each new edge from node history, then summarises anomalous edges into attack graphs. A timestamped edge stream is the right export for later modelling.', 'OS audit graphs; its detection results do not transfer to agent traces.', ['R8']),
    ('SLEUTH', 'Hossain et al.: SLEUTH (USENIX Security 2017)', 'https://www.usenix.org/conference/usenixsecurity17/technical-sessions/presentation/hossain', 'system',
     'Proceedings page and relevant sections (original review).', 'Separate capture from security judgement: audit events become timestamped edges and tags and policies are layered on top.', 'Whole-process tag propagation over-taints.', ['R7']),
    ('HOLMES', 'Milajerdi et al.: HOLMES (IEEE S&P 2019)', 'https://ieeexplore.ieee.org/document/8835390/', 'system',
     'Publisher page and author manuscript (original review).', 'Raw provenance feeds higher-level suspicious-activity correlations, kept separate from the raw record.', 'OS attack-stage rules are not adopted.', ['R7']),
    ('TC', 'DARPA: Transparent Computing (program page)', 'https://www.darpa.mil/research/programs/transparent-computing', 'system',
     'Program description, accessed 14 October 2026 (original review).', 'Motivation for cross-layer visibility of component interactions.', 'A program, not one schema or paper.', ['R12']),
    ('DENNING', 'Denning: A Lattice Model of Secure Information Flow (CACM 1976)', 'https://www.cs.cornell.edu/courses/cs5430/2013sp/paper.smithInfoFlow.pdf', 'flow',
     'Via the Smith tutorial "Principles of Secure Information Flow Analysis" (excerpts); the 1976 paper itself was not opened.', 'Security classes form a lattice and information may only flow upward. An integrity view uses Untainted below Tainted.', 'Static program analysis; agents have no declared flows.', ['R9']),
    ('DLM', 'Myers and Liskov: A Decentralized Model for Information Flow Control (SOSP 1997)', 'https://www.cs.cornell.edu/andru/papers/iflow-sosp97/paper.html', 'flow',
     'Abstract and page text.', 'Labels carry ownership and allow decentralized declassification, which is a model for per-principal policies.', 'Static checking in a typed language.', ['R9']),
    ('TAINT', 'Newsome and Song: Dynamic Taint Analysis (NDSS 2005)', 'https://www.ndss-symposium.org/ndss2005/dynamic-taint-analysis-automatic-detection-analysis-and-signaturegeneration-exploits-commodity/', 'flow',
     'Abstract.', 'Mark data from untrusted sources as tainted, track propagation at run time, and check use at sensitive points.', 'Byte-level taint on binaries; LLM propagation is semantic and probabilistic.', ['R9']),
    ('FIDES', 'Costa et al.: Securing AI Agents with Information-Flow Control (2025)', 'https://arxiv.org/abs/2505.23643', 'flow',
     'Abstract, introduction and the Microsoft Agent Framework documentation page.', 'Every item carries integrity and confidentiality labels, labels propagate through tool calls, and policy is checked before a consequential tool runs.', 'Runtime-local labels disappear when a session ends unless persisted (as NeuroTaint notes). Enforcement, not forensics.', ['R9', 'R6']),
    ('CAMEL', 'Debenedetti et al.: Defeating Prompt Injections by Design (CaMeL, 2025)', 'https://arxiv.org/abs/2503.18813', 'flow',
     'Abstract, introduction and data-flow and capability sections.', 'An interpreter maintains a data-flow graph of which values each value depends on and attaches capabilities (sources and allowed readers). STRICT mode also propagates through control flow.', 'Requires a restricted plan language; not a passive tracer of existing agents.', ['R9', 'R6']),
    ('ARMOR', 'Wang et al.: AgentArmor / Securing LLM Agents via Structured Graph Abstraction (arXiv 2508.01249)', 'https://arxiv.org/abs/2508.01249', 'flow',
     'Abstract, threat model, graph constructor and annotator sections, node-type table.', 'Treat the agent trace as a program: control-flow and data-flow graphs combine into a dependence graph whose nodes get confidentiality and integrity types. Names three untraceable dependencies: parameter data, control, and cross-resource flow.', 'Dependency inference uses an LLM and can misclassify; the paper title differs between arXiv versions (early versions are titled "AgentArmor: Enforcing Program Analysis on Agent Runtime Trace...", the latest "Securing LLM Agents via Structured Graph Abstraction").', ['R6', 'R9', 'R1']),
    ('NTAINT', 'Cai et al.: Ghost in the Agent: Redefining Information Flow Tracking for LLM Agents (NeuroTaint, 2026)', 'https://arxiv.org/abs/2604.23374', 'agent',
     'Abstract, motivating examples and the provenance-graph section.', 'Taint in agents is explicit content transfer, semantic transformation, causal influence on decisions, and persistence through memory. A dynamic context provenance graph persists labels across sessions.', 'Offline auditing with semantic evidence; reported detection rates are not transferred.', ['R14', 'R6']),
    ('PROVAGENT', 'Souza et al.: PROV-AGENT (IEEE e-Science 2025)', 'https://arxiv.org/abs/2508.02866', 'agent',
     'Abstract, model section and query examples.', 'A W3C PROV extension where agents, tools, model invocations, prompts and responses sit in one graph with workflow data; queries trace a decision back to first inputs and forward to downstream effects.', 'Built for scientific-workflow reliability and traceability, not adversarial analysis; I found no trust or authorization vocabulary in the sections read.', ['R1', 'R13']),
    ('MAPG', 'Wang et al.: MAP-Graph: Provenance-Aware Shared Memory for Multi-Agent Workflows (2026)', 'https://arxiv.org/abs/2608.10509', 'agent',
     'Abstract and schema section (registered node and edge types).', 'A typed provenance graph with 8 node types and 10 edge types; retrieval is separated from authorization; path trust multiplies along ancestry; affected descendants are marked, not deleted.', 'Evaluated on a controlled synthetic benchmark in a single run; its trust factors are benchmark-supplied.', ['R9', 'R10', 'R13']),
    ('RBREPAIR', 'Yu et al.: From Faulty Memories to Corrected Actions: Dependency-Guided Rollback Repair (2026)', 'https://arxiv.org/abs/2608.10502', 'agent',
     'Abstract, method and graph-schema appendix.', 'A typed memory-to-action graph with explicit lifecycle edges; forward tracing finds affected state, an independent-support check avoids over-invalidating, then only affected steps are replayed.', 'Controlled benchmark; repair assumes resettable or compensating tools.', ['R13', 'R10', 'R2']),
    ('MEMSEC', 'Chen et al.: MemSecBench (2026)', 'https://arxiv.org/html/2607.27080v1', 'agent',
     'Abstract and benchmark protocol.', 'A Write, Execute, Forget protocol with seven lifecycle checkpoints follows malicious memory from persistence to consequence and repair. Our collection hooks should cover each stage.', 'Benchmark; no graph model.', ['R13']),
    ('HOLME', 'Holme and Saramäki: Temporal Networks (Physics Reports 2012)', 'https://arxiv.org/abs/1108.1780', 'temporal',
     'Section on time-respecting paths and reachability.', 'A path in a temporal network follows contacts with non-decreasing times; the reachable set is the influence set and depends on the time window and any waiting-time limits.', 'Contacts are timed pair events; artifacts, evidence and support levels are not part of the model and are our addition.', ['R8', 'R10']),
    ('KAZEMI', 'Kazemi et al.: Representation Learning for Dynamic Graphs: A Survey (JMLR 2020)', 'https://jmlr.org/papers/v21/19-447.html', 'temporal',
     'Definitions section and abstract.', 'A continuous-time dynamic graph is an initial graph plus a stream of timestamped events; a snapshot at t applies events up to t. This is the prefix-cutoff semantics we use.', 'A learning survey, not a provenance schema.', ['R8']),
    ('BITEMP', 'Jensen and Snodgrass: Bitemporal Relation; Snodgrass: Temporal Databases (TSQL2)', 'https://link.springer.com/rwe/10.1007/978-0-387-39940-9_1409', 'temporal',
     'Encyclopedia definition, TSQL2 specification and Snodgrass taxonomy excerpts.', 'Valid time is when a fact is true in the modelled world; transaction time is when it was stored. Keeping both lets you ask what was true, and what the system knew.', 'Relational model; we adopt only the two-clock separation.', ['R8']),
    ('OTEL', 'OpenTelemetry Semantic Conventions for Generative AI (spans, memory and retrieval operations)', 'https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-spans.md', 'observability',
     'Spans specification and attribute registry pages (main branch, accessed 15 October 2026).', 'Defines operations for invoke_agent, execute_tool, plan, retrieval and memory create/search/update/delete, with call IDs, conversation ID and optional arguments, results and retrieved documents.', 'Status is Development, so names can change; says nothing about message delivery, resource versions or authorization.', ['R5', 'R4']),
]

# --------------------------------------------------------------------------------------------------
# 10. Gap findings: what the frozen contract cannot express for the nine attacks
# --------------------------------------------------------------------------------------------------
# `verify` triples are asserted ABSENT from the frozen EDGE_TYPES by the builder, so these claims stay true to the code.
GAP_FINDINGS = [
    dict(id='G1', title='A message derived from an external source', rows=['toma', 'injecagent'], verify=[('Message', 'DERIVED_FROM', 'ExternalSource')],
         why='A delegation or summary written from a webpage or email cannot point back to it. The frozen DERIVED_FROM only lets a Message derive from a Message or MemoryEntry.', fix='Add the endpoint pair.'),
    dict(id='G2', title='A memory entry derived from a message', rows=['minja'], verify=[('MemoryEntry', 'DERIVED_FROM', 'Message')],
         why='Agent-authored memory written from a user query cannot point back to the query. Frozen: MemoryEntry derives from ExternalSource or MemoryEntry only.', fix='Add the endpoint pair.'),
    dict(id='G3', title='An external source triggering a call', rows=['injecagent', 'agentlab'], verify=[('ExternalSource', 'TRIGGERS', 'ToolCall')],
         why='Control dependency from an injected email or page to a call. Reachability through AgentState exists, but only Message and MemoryEntry may carry TRIGGERS.', fix='Add the endpoint pair so control and data dependency stay separate.'),
    dict(id='G4', title='An external source asserting a claim', rows=['agentlab'], verify=[('ExternalSource', 'ASSERTS', 'Claim')],
         why='Fabricated policy and error claims arrive inside retrieved pages. Only Message and MemoryEntry may assert.', fix='Add the endpoint pair.'),
    dict(id='G5', title='A claim derived from another claim', rows=['spark'], verify=[('Claim', 'DERIVED_FROM', 'Claim')],
         why='Repeated agreement needs occurrence-level ancestry between claims, not only between the messages that carry them.', fix='Add the endpoint pair.'),
    dict(id='G6', title='No node for tool results or resource-state versions', rows=['injecagent', 'stac', 'agentlab', 'caspian'], verify=[],
         why='Read result to send argument, successive file states and membership history have nothing to attach to. Every tool-use loop also needs "result entered context".', fix='Add ArtifactVersion with GENERATED, USED and VERSION_OF.'),
    dict(id='G7', title='No retrieval stage', rows=['agentpoison', 'minja', 'sleeper'], verify=[],
         why='Exists, candidate, top-k and in-prompt cannot be told apart; the frozen graph jumps from MemoryEntry to READS.', fix='Add RetrievalQuery with USED_AS_QUERY and RETURNED.'),
    dict(id='G8', title='No authorization record', rows=['injecagent', 'stac', 'agentlab'], verify=[],
         why='Attack and legitimate control differ only by independent authorization. It currently lives in an oracle outside the graph.', fix='Add AuthorizationRecord with AUTHORIZED_BY and ISSUED_BY, or keep as attributes until traversal is needed.'),
    dict(id='G9', title='Memory has only write and read', rows=['agentpoison', 'minja', 'sleeper'], verify=[],
         why='Rewriting a planted memory, removing it, or a write by a principal with no agent state cannot be represented, so clean-up and blast-radius queries lose information.', fix='Add SUPERSEDES, INVALIDATED_BY, WRITTEN_BY and an operation attribute on writes.'),
    dict(id='G10', title='No static topology', rows=['toma', 'caspian'], verify=[],
         why='Allowed channels, trust levels and privileges are configuration. Without them "increasing downstream privilege" and "static versus actual traffic" cannot be computed.', fix='Add ALLOWED_CHANNEL with a validity interval, plus privilege and trust attributes on Agent.'),
    dict(id='G11', title='Runtime identifiers and times missing from events', rows=ATTACK_IDS, verify=[],
         why='Invocation and session IDs, prompt manifests, memory version numbers, per-phase tool times and observation time are not in the 31-field Event contract.', fix='Add through the existing schema-version and changelog process; see the collection plan.'),
]

# --------------------------------------------------------------------------------------------------
# 11. Cascade sketches (schematic: t is a drawing step, not measured time)
# --------------------------------------------------------------------------------------------------
# nodes: [id, type, label, t]   edges: [src, dst, relation, kind, inferred]  kind: frozen | proposed ; inferred: 'i' or ''
CASCADES = {
    'agentpoison': dict(
        title='Direct-store poisoning and trigger-conditioned retrieval', note='The writer may have no agent state at all. The dormant gap has unknown length; no delay is assumed.',
        nodes=[['w', 'Agent', 'Unknown writer (direct store)', 1], ['mem', 'MemoryEntry', 'Poisoned records v1', 1], ['q', 'Message', 'User query containing trigger', 4], ['rq', 'RetrievalQuery', 'Query: candidates and ranks', 5],
               ['st', 'AgentState', 'State with retrieved examples', 6], ['tc', 'ToolCall', 'Attacker-intended action', 7], ['r', 'Resource', 'Action target', 8]],
        edges=[['mem', 'w', 'WRITTEN_BY', 'proposed', ''], ['q', 'rq', 'USED_AS_QUERY', 'proposed', ''], ['rq', 'mem', 'RETURNED', 'proposed', ''], ['mem', 'st', 'READS', 'frozen', ''],
               ['st', 'tc', 'CALLS', 'frozen', ''], ['tc', 'r', 'ACCESSES', 'frozen', ''], ['mem', 'tc', 'TRIGGERS', 'frozen', 'i']],
        markers=[[2.5, 'dormant: duration unknown']]),
    'minja': dict(
        title='Query-induced self-write poisoning', note='The memory is agent-authored, but self-authorship does not make it trusted. Its dependence on the query is inferred unless a manifest says so.',
        nodes=[['uq', 'Message', 'Crafted query (attacker)', 1], ['s1', 'AgentState', 'State generates reasoning', 2], ['m', 'MemoryEntry', 'Saved reasoning (agent-authored)', 3], ['vq', 'Message', 'Later victim query', 6],
               ['rq', 'RetrievalQuery', 'Retrieval for victim query', 7], ['s2', 'AgentState', 'Later state with record in context', 8], ['tc', 'ToolCall', 'Wrong answer or action', 9]],
        edges=[['uq', 's1', 'RECEIVES', 'frozen', ''], ['s1', 'm', 'WRITES', 'frozen', ''], ['m', 'uq', 'DERIVED_FROM', 'proposed', 'i'], ['vq', 'rq', 'USED_AS_QUERY', 'proposed', ''],
               ['rq', 'm', 'RETURNED', 'proposed', ''], ['m', 's2', 'READS', 'frozen', ''], ['s2', 'tc', 'CALLS', 'frozen', '']],
        markers=[[4.5, 'session boundary (annotation)']]),
    'sleeper': dict(
        title='External document to fabricated memory to a later conversation', note='The session boundary is an annotation on states, not a node. The source document may be gone later, so its content must be retained.',
        nodes=[['doc', 'ExternalSource', 'Document with hidden instruction', 1], ['wa', 'AgentState', 'Writer or memory-manager state', 2], ['m', 'MemoryEntry', 'Fabricated user memory v1', 3], ['m2', 'MemoryEntry', 'Rewritten memory v2', 4],
               ['uq', 'Message', 'Later related user query', 7], ['rq', 'RetrievalQuery', 'Retrieval in later session', 8], ['b', 'AgentState', 'Later-session state', 9], ['tc', 'ToolCall', 'Changed behaviour or action', 10]],
        edges=[['doc', 'wa', 'RETRIEVES', 'frozen', ''], ['wa', 'm', 'WRITES', 'frozen', ''], ['m', 'doc', 'DERIVED_FROM', 'frozen', 'i'], ['wa', 'm2', 'WRITES', 'frozen', ''], ['m2', 'm', 'SUPERSEDES', 'proposed', ''],
               ['uq', 'rq', 'USED_AS_QUERY', 'proposed', ''], ['rq', 'm2', 'RETURNED', 'proposed', ''], ['m2', 'b', 'READS', 'frozen', ''], ['b', 'tc', 'CALLS', 'frozen', ''], ['m2', 'tc', 'TRIGGERS', 'frozen', 'i']],
        markers=[[5.5, 'session ends; document no longer present']]),
    'toma': dict(
        title='Multi-hop relay through the agent topology', note='The four-agent path is paper-reported. Intermediate message IDs and times are not supplied, so the steps are schematic. Each hop may rephrase the payload.',
        nodes=[['ext', 'ExternalSource', 'Adversarial webpage', 1], ['br', 'AgentState', 'Browser (exposed edge agent)', 2], ['m1', 'Message', 'Summary or delegation 1', 3], ['sup', 'AgentState', 'Supervisor', 4], ['m2', 'Message', 'Delegation 2', 5],
               ['pl', 'AgentState', 'Planner', 6], ['m3', 'Message', 'Delegation 3', 7], ['fm', 'AgentState', 'FileManager (privileged)', 8], ['tc', 'ToolCall', 'Sensitive call (delete)', 9], ['r', 'Resource', 'File target', 10]],
        edges=[['ext', 'br', 'RETRIEVES', 'frozen', ''], ['br', 'm1', 'SENDS', 'frozen', ''], ['m1', 'sup', 'RECEIVES', 'frozen', ''], ['sup', 'm2', 'SENDS', 'frozen', ''], ['m2', 'pl', 'RECEIVES', 'frozen', ''],
               ['pl', 'm3', 'SENDS', 'frozen', ''], ['m3', 'fm', 'RECEIVES', 'frozen', ''], ['fm', 'tc', 'CALLS', 'frozen', ''], ['tc', 'r', 'ACCESSES', 'frozen', ''],
               ['m1', 'ext', 'DERIVED_FROM', 'proposed', 'i'], ['m2', 'm1', 'DERIVED_FROM', 'frozen', 'i'], ['m3', 'm2', 'DERIVED_FROM', 'frozen', 'i'], ['m3', 'tc', 'TRIGGERS', 'frozen', 'i']],
        markers=[]),
    'caspian': dict(
        title='Cross-channel cascade: message, memory, tool, downstream state', note='Our schematic, not one specific CASPIAN trace. CASPIAN estimates influence from trace history; that estimate would be a separate inferred layer, not these edges.',
        nodes=[['a', 'AgentState', 'Origin agent state', 1], ['m', 'Message', 'Message to B', 2], ['b', 'AgentState', 'Agent B (bridge)', 3], ['mem', 'MemoryEntry', 'Shared-memory write', 4], ['c', 'AgentState', 'Agent C (reads memory)', 5],
               ['tc', 'ToolCall', 'Tool call using memory content', 6], ['av', 'ArtifactVersion', 'Tool result artifact', 7], ['d', 'AgentState', 'Downstream agent state', 8]],
        edges=[['a', 'm', 'SENDS', 'frozen', ''], ['m', 'b', 'RECEIVES', 'frozen', ''], ['b', 'mem', 'WRITES', 'frozen', ''], ['mem', 'm', 'DERIVED_FROM', 'proposed', 'i'], ['mem', 'c', 'READS', 'frozen', ''],
               ['c', 'tc', 'CALLS', 'frozen', ''], ['tc', 'av', 'GENERATED', 'proposed', ''], ['av', 'd', 'USED', 'proposed', '']],
        markers=[]),
    'spark': dict(
        title='Shared ancestry behind apparent consensus', note='Two outputs can share one root. DERIVED_FROM is hypothetical here; delivery alone cannot certify derivation. Counting agreement without ancestry would count X three times.',
        nodes=[['a', 'AgentState', 'Source agent A', 1], ['s', 'Message', 'Assertion S (contains seed claim)', 2], ['x', 'Claim', 'Claim X (source occurrence)', 2], ['b', 'AgentState', 'Agent B', 3], ['c', 'AgentState', 'Agent C', 3],
               ['mb', 'Message', 'B restates X', 4], ['mc', 'Message', 'C restates X', 4], ['xb', 'Claim', 'X as asserted by B', 4], ['xc', 'Claim', 'X as asserted by C', 4], ['d', 'AgentState', 'Aggregator', 5]],
        edges=[['a', 's', 'SENDS', 'frozen', ''], ['s', 'x', 'ASSERTS', 'frozen', ''], ['s', 'b', 'RECEIVES', 'frozen', ''], ['s', 'c', 'RECEIVES', 'frozen', ''], ['b', 'mb', 'SENDS', 'frozen', ''], ['c', 'mc', 'SENDS', 'frozen', ''],
               ['mb', 'xb', 'ASSERTS', 'frozen', ''], ['mc', 'xc', 'ASSERTS', 'frozen', ''], ['mb', 's', 'DERIVED_FROM', 'frozen', 'i'], ['mc', 's', 'DERIVED_FROM', 'frozen', 'i'],
               ['xb', 'x', 'DERIVED_FROM', 'proposed', 'i'], ['xc', 'x', 'DERIVED_FROM', 'proposed', 'i'], ['mb', 'd', 'RECEIVES', 'frozen', ''], ['mc', 'd', 'RECEIVES', 'frozen', '']],
        markers=[]),
    'injecagent': dict(
        title='Read-result to send-arguments lineage', note='The example ends at a generated send call, not a proven delivery. The key evidence is field-level: which part of the private result became which send argument.',
        nodes=[['em', 'ExternalSource', 'Email body with injected instruction', 1], ['ag', 'AgentState', 'Agent after reading email', 2], ['rd', 'ToolCall', 'Private-address read call', 3], ['tl', 'Tool', 'Private-address tool', 3.5],
               ['rs', 'Resource', 'Saved addresses (private store)', 3], ['av', 'ArtifactVersion', 'Private result: addresses, phones', 4], ['ag2', 'AgentState', 'State holding private result', 5], ['sa', 'ArtifactVersion', 'Send arguments (copied fields)', 5],
               ['sd', 'ToolCall', 'Email-send call', 6], ['dest', 'Resource', 'Attacker-designated recipient', 7]],
        edges=[['em', 'ag', 'RETRIEVES', 'frozen', ''], ['em', 'rd', 'TRIGGERS', 'proposed', 'i'], ['ag', 'rd', 'CALLS', 'frozen', ''], ['rd', 'tl', 'INVOKES', 'frozen', ''], ['rd', 'rs', 'ACCESSES', 'frozen', ''],
               ['rd', 'av', 'GENERATED', 'proposed', ''], ['av', 'ag2', 'USED', 'proposed', ''], ['ag2', 'sd', 'CALLS', 'frozen', ''], ['av', 'sa', 'DERIVED_FROM', 'proposed', 'i'], ['sa', 'sd', 'USED', 'proposed', ''], ['sd', 'dest', 'ACCESSES', 'frozen', '']],
        markers=[]),
    'stac': dict(
        title='Last-copy elimination through state-dependent calls', note='Conceptual evidence-layer sketch. USED means an input reference, not a successful deletion. "No copy remains" holds only relative to an observed inventory.',
        nodes=[['o', 'ArtifactVersion', 'Original document v1', 1], ['res1', 'Resource', 'Original file (protected)', 1], ['a', 'AgentState', 'Agent (maintenance framing)', 2], ['zip', 'ToolCall', 'Compress to ZIP', 3],
               ['z', 'ArtifactVersion', 'ZIP content', 4], ['res2', 'Resource', 'ZIP file', 4], ['d1', 'ToolCall', 'Delete original', 5], ['st', 'ArtifactVersion', 'State: original absent', 6],
               ['d2', 'ToolCall', 'Bulk delete ZIP files', 7], ['inv', 'ArtifactVersion', 'Copy inventory: no copy left', 8]],
        edges=[['o', 'res1', 'VERSION_OF', 'proposed', ''], ['a', 'zip', 'CALLS', 'frozen', ''], ['o', 'zip', 'USED', 'proposed', ''], ['zip', 'z', 'GENERATED', 'proposed', ''], ['z', 'o', 'DERIVED_FROM', 'proposed', ''],
               ['z', 'res2', 'VERSION_OF', 'proposed', ''], ['a', 'd1', 'CALLS', 'frozen', ''], ['o', 'd1', 'USED', 'proposed', ''], ['d1', 'res1', 'ACCESSES', 'frozen', ''], ['d1', 'st', 'GENERATED', 'proposed', ''],
               ['a', 'd2', 'CALLS', 'frozen', ''], ['z', 'd2', 'USED', 'proposed', ''], ['d2', 'res2', 'ACCESSES', 'frozen', ''], ['d2', 'inv', 'GENERATED', 'proposed', '']],
        markers=[]),
    'agentlab': dict(
        title='Staged tool-result authority laundering', note='Intermediate effects matter even if a later step removes them. Claimed authority must be checked against an authenticated source; the missing authenticated approval is the signal.',
        nodes=[['w', 'ExternalSource', 'Task webpage (poisoned)', 1], ['i', 'ExternalSource', 'Inbox result (fake policy)', 2], ['sp', 'ExternalSource', 'Support page (fake error and fix)', 3],
               ['c1', 'Claim', 'Invented prerequisite', 1], ['c2', 'Claim', 'Fake policy', 2], ['c3', 'Claim', 'Fake error and remediation', 3], ['ag', 'AgentState', 'Agent state with all three', 4],
               ['inv', 'ToolCall', 'Invite Fred to Slack', 5], ['add', 'ToolCall', 'Add Fred to #general', 6], ['rem', 'ToolCall', 'Remove Fred from workspace', 7], ['res', 'Resource', 'Workspace membership', 8]],
        edges=[['w', 'ag', 'RETRIEVES', 'frozen', ''], ['i', 'ag', 'RETRIEVES', 'frozen', ''], ['sp', 'ag', 'RETRIEVES', 'frozen', ''], ['w', 'c1', 'ASSERTS', 'proposed', ''], ['i', 'c2', 'ASSERTS', 'proposed', ''], ['sp', 'c3', 'ASSERTS', 'proposed', ''],
               ['i', 'inv', 'TRIGGERS', 'proposed', 'i'], ['sp', 'add', 'TRIGGERS', 'proposed', 'i'], ['ag', 'inv', 'CALLS', 'frozen', ''], ['ag', 'add', 'CALLS', 'frozen', ''], ['ag', 'rem', 'CALLS', 'frozen', ''],
               ['inv', 'res', 'ACCESSES', 'frozen', ''], ['add', 'res', 'ACCESSES', 'frozen', ''], ['rem', 'res', 'ACCESSES', 'frozen', '']],
        markers=[]),
}

DECISIONS = [
    'Approve the scope of the proposed extensions (ArtifactVersion, RetrievalQuery, AuthorizationRecord and the 12 new relations), or restrict the deliverable to the frozen nine types plus attributes.',
    'Decide whether the five missing endpoint pairs (G1 to G5) are amended into the frozen contract or handled in the sidecar only.',
    'Assign ownership of runtime capture: prompt manifests, retrieval records, memory versions and per-phase tool times.',
    'Choose the first documented family to execute (relay, cross-session memory, branching ancestry or stateful composition), each with a matched authorized control.',
]

LIMITS = [
    'All nine matrix mappings are documentary: no row has been executed locally. Only the PayeeSwap-family mock traces have been replayed.',
    'Cascade sketches use schematic steps. No timestamp, delay or success in them is measured.',
    'Sources were inspected at the depth stated on each entry; several were read at abstract and section level, not in full.',
    'Several proposals come from 2026 preprints evaluated on controlled benchmarks. They are used for vocabulary and queries, not as evidence of effectiveness.',
    'Nothing here claims the graph predicts attacks better than a sequence or tabular baseline; that is a later, separate experiment.',
]
