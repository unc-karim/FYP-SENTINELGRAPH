"""Convert one sg-pipeline/1.0 envelope into a typed provenance audit graph.

- Input is the complete dict returned by Leen's ``project()`` / ``run_pipeline()``.
  No raw log, artifact or database access; no normalization, action grouping or
  memory tracking is reimplemented here. Relations are derived only from producer
  edges, their roles, and the producer's own event/memory/action records.
- Producer node types map Agent->Agent, Activity->Activity, Entity->Information,
  Resource->Resource. Producer node IDs are preserved. One Activity per event.
- Every producer edge is either mapped or listed in
  ``conversion.unmapped_producer_edges`` with the reason it was omitted.
- Logical-action outcomes stay in ``actions``; they are never copied onto the
  (possibly earlier) Activity nodes.
- The output is an audit view, not the sentinelgraph.forecasting.v1 export.
  ``forecasting_ready`` is always False.

The sidecar Activity attribute ``action_index`` equals ``available_seq``; it is
NOT a completed-action index and must never be used as action_step/visible_step.
"""
from __future__ import annotations

import copy
import hashlib
import json

from provenance.sidecar_projection import validate_graph

# 0.3 / m5: SENT_TO implemented from executed transfers (D9); resources keyed by (namespace, identifier) (D4).
SCHEMA_VERSION = 'sg-provenance.audit/0.3-provisional'
RULE_VERSION = 'm5/1'
PRODUCER_SCHEMA = 'sg-pipeline/1.0'
PRODUCER_GRAPH_SCHEMA = 'sg-tpg/0.4-normalized'
TERMINAL = frozenset({'complete', 'instant'})

NODE_TYPES = {'Agent': 'Agent', 'Activity': 'Activity', 'Entity': 'Information', 'Resource': 'Resource'}

# Exact endpoint types from the forecasting notebook's RELATION_TYPES.
RELATION_TYPES = {
    'ACTED_BY': ({'Activity'}, {'Agent'}),
    'USED': ({'Activity'}, {'Information'}),
    'GENERATED': ({'Activity'}, {'Information'}),
    'READ_FROM': ({'Activity'}, {'Resource'}),
    'WROTE_TO': ({'Activity'}, {'Resource'}),
    'SENT_TO': ({'Activity'}, {'Resource', 'Agent'}),
    'DELETED': ({'Activity'}, {'Resource', 'Information'}),
    'TARGETED': ({'Activity'}, {'Resource'}),
    'HAS_VERSION': ({'Resource'}, {'Information'}),
    'PRECEDES': ({'Activity'}, {'Activity'}),
    'CAN_REACH': ({'Agent'}, {'Resource'}),
}

RELATION_RULES = {
    'ACTED_BY': ('implemented', 'reversed ASSOCIATED: recorded actor of the event'),
    'USED': ('implemented', 'reversed INPUT: recorded input artifact, explicit in-run reference, or resolved '
                            'memory read (match_basis kept); call arguments excluded. The item was available to '
                            'the action as recorded input; not evidence of use or causation'),
    'GENERATED': ('implemented', 'OUTPUT on a succeeded event, or committed memory write / committed state delta'),
    'READ_FROM': ('implemented', 'succeeded completed memory read or resource_read receipt on its recorded, '
                                 'non-tool-name target'),
    'WROTE_TO': ('implemented', 'committed memory write or committed Layer-1 state delta, via the written '
                                'version\'s resource'),
    'TARGETED': ('implemented', 'TARGETS when the target is not the tool/function-name fallback; '
                                'recorded targeting only, not use, commit or protection'),
    'HAS_VERSION': ('implemented', 'reversed VERSION_OF: version membership, not backend revision order'),
    'SENT_TO': ('implemented', 'executed transfer to a recorded recipient: a message to its ADDRESSED agent, or an '
                               'operation whose target is its own recorded destination, on a terminal record whose '
                               'status is succeeded (delivery=unconfirmed). Requested, blocked, failed or unknown sends '
                               'stay TARGETED / excluded. A second SENT_TO with delivery=confirmed '
                               '(transfer_basis=receiver_accepted) is added at the succeeded message record of the '
                               'recipient whose explicit input is the output of the executed message: receiver '
                               'acceptance of those exact bytes. Never content proof or a policy violation'),
    'DELETED': ('blocked', 'no normalized deletion receipt profile; absence is not deletion'),
    'PRECEDES': ('blocked', 'no authoritative completion ledger; ORDERED is observation order only'),
    'CAN_REACH': ('blocked', 'no normalized configuration/capability record; past access is not capability'),
}

NO_EQUIVALENT = {
    'DERIVED': 'no equivalent: inferred lineage assertion is not confirmed information flow',
    'PREVIOUS_VERSION': 'no equivalent: previous observed write is not PRECEDES or backend revision order',
    'ORDERED': 'no equivalent: observation order is not authoritative completed-action order',
}
INPUT_USED_ROLES = {'recorded_input_artifact', 'explicit_input_reference'}
COMMITTED_OUTPUT_ROLES = {'committed_memory_write', 'committed_state_delta'}
RESOURCE_READ_TYPES = {'resource_read', 'resource_read_completed'}


def _hash(value) -> str:
    text = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _check_envelope(envelope, run_context):
    _require(isinstance(envelope, dict), 'envelope must be a dict produced by project()/run_pipeline()')
    _require(envelope.get('schema_version') == PRODUCER_SCHEMA, f'unsupported producer schema: {envelope.get("schema_version")!r}')
    graph = envelope.get('graph')
    _require(isinstance(graph, dict) and graph.get('schema_version') == PRODUCER_GRAPH_SCHEMA,
             'unsupported producer graph schema')
    _require(isinstance(run_context, dict), 'run_context must be a dict')
    run_id = run_context.get('run_id')
    _require(isinstance(run_id, str) and bool(run_id), 'run_context.run_id must be a nonempty string')
    cutoff = envelope.get('cutoff')
    _require(type(cutoff) is int and cutoff >= 0, 'envelope cutoff must be a nonnegative integer')
    _require(graph.get('prefix_t') == cutoff, 'graph prefix_t disagrees with envelope cutoff')

    events = envelope.get('events')
    _require(isinstance(events, list), 'envelope events must be a list')
    event_ids = [e['event_id'] for e in events]
    _require(len(set(event_ids)) == len(event_ids), 'duplicate event ID')
    _require(all(e['run_id'] == run_id for e in events), 'event run_id does not match run_context.run_id')
    _require(graph.get('run_id') in (run_id, None) and (graph.get('run_id') is None) == (not events),
             'graph run_id does not match run_context')
    _require(all(e['available_seq'] <= cutoff for e in events), 'event beyond cutoff')

    mapped_events = [m['event_id'] for m in graph['event_mapping']]
    _require(sorted(mapped_events) == sorted(event_ids), 'graph event_mapping does not conserve events')
    event_actions = envelope.get('event_actions', {})
    _require(set(event_actions) == set(event_ids), 'event_actions does not conserve events')
    action_events = {}
    for action in envelope.get('actions', []):
        _require(len(action['event_ids']) == len(action['grouping_basis']), f'{action["id"]}: grouping basis per event required')
        for event_id in action['event_ids']:
            _require(event_actions.get(event_id) == action['id'], f'{event_id}: action assignment disagrees with event_actions')
            action_events[event_id] = action['id']
    _require(set(action_events) == set(event_ids), 'actions do not conserve events')
    for read in envelope['memory']['reads']:
        _require(read['event_id'] in event_actions, 'memory read references an unselected event')
    # Re-run the producer's own invariants on our private copy.
    validate_graph(graph)


def executed(event):
    """A terminal record whose recorded outcome is success (the evidence a transfer was executed)."""
    return event['phase'] in TERMINAL and event['status'] == 'succeeded'


def transfer_links(links, producer_edges):
    """Record which activity produced each output artifact and which agent each message addressed. Callers add
    every producer edge visible at the cutoff before mapping (only earlier events can be producers)."""
    for edge in producer_edges:
        if edge['type'] == 'OUTPUT' and edge['attrs'].get('role') == 'recorded_output':
            links.setdefault('output', {})[edge['target']] = edge
        elif edge['type'] == 'ADDRESSED':
            links.setdefault('addressed', {})[edge['source']] = edge
    return links


def _receiver_accepted(origin, event, nodes, links, emit):
    """Confirmed transfer: the addressed agent's own succeeded message record takes the executed message's output
    artifact as its explicit input. Emitted at the receiver's record, so earlier snapshots never change."""
    produced = (links or {}).get('output', {}).get(origin['source'])
    sender = produced and produced['source']
    addressed = sender and links.get('addressed', {}).get(sender)
    if not addressed or event['channel'] != 'message' or not executed(event):
        return
    message = nodes[sender]['attrs']
    recipient = nodes[addressed['target']]['attrs'].get('agent_id')
    if message.get('channel') == 'message' and executed(message) and recipient == event['actor_id']:
        emit('SENT_TO', sender, addressed['target'], [origin], transfer_basis='receiver_accepted', delivery='confirmed',
             sender_event_id=message['event_id'], receiver_event_id=event['event_id'])


def map_producer_edge(origin, event, nodes, reads, version_of, emit, omit, resource_basis, target_roles, links=None):
    """The mapping rules for one producer edge of ``event`` (shared by the full-prefix and incremental converters).

    ``version_of`` must hold the VERSION_OF edges of ``event`` (a committed output's membership edge comes from the
    same event); ``links`` the ``transfer_links`` of every event up to this one; ``emit`` / ``omit`` record a
    converted edge or the reason a producer edge is left out."""
    kind, role = origin['type'], origin['attrs'].get('role')
    src, dst = origin['source'], origin['target']
    if kind == 'ASSOCIATED':
        emit('ACTED_BY', dst, src, [origin])
    elif kind == 'VERSION_OF':
        entity = nodes[src]['attrs']
        if entity.get('kind') == 'memory_version':
            resource_basis[dst].add('memory')
            emit('HAS_VERSION', dst, src, [origin], version_kind='memory', version_basis=entity['version_basis'])
        else:
            resource_basis[dst].add('resource_effect')
            emit('HAS_VERSION', dst, src, [origin], version_kind='partial_state_observation', version_basis=None)
    elif kind == 'INPUT':
        if role in INPUT_USED_ROLES:
            emit('USED', dst, src, [origin])
            if role == 'explicit_input_reference':
                _receiver_accepted(origin, event, nodes, links, emit)
        elif role.startswith('memory_read_'):
            read = reads[event['event_id']]
            _require(read['version_id'] == src, 'memory read edge disagrees with tracker')
            emit('USED', dst, src, [origin], match_basis=read['match_basis'])
        elif role == 'recorded_call_arguments':
            omit(origin, 'event-local call arguments: audit only, not information flow')
        else:
            raise ValueError(f'unknown producer INPUT role {role!r}; mapping rule required')
    elif kind == 'OUTPUT':
        if role in COMMITTED_OUTPUT_ROLES:
            emit('GENERATED', src, dst, [origin])
            written = version_of.get(dst)
            _require(written is not None, 'committed output has no resource membership')
            emit('WROTE_TO', src, written['target'], [origin, written], write_basis=role)
        elif role == 'recorded_output':
            if event['status'] == 'succeeded':
                emit('GENERATED', src, dst, [origin])
            else:
                omit(origin, f'output recorded on a {event["status"]} event; no success evidence')
        else:
            raise ValueError(f'unknown producer OUTPUT role {role!r}; mapping rule required')
    elif kind == 'TARGETS':
        target = nodes[dst]['attrs']['resource_id']
        namespace = nodes[dst]['attrs'].get('namespace')
        # Placeholder: the adapter says so (tool namespace), or, for sources without namespaces, the target is
        # the event's own tool/function name.
        if namespace == 'tool' or (namespace is None and target in {event['tool_id'], event['operation']}):
            resource_basis[dst].add('tool_name_fallback')
            omit(origin, 'target is the tool/function name fallback, not a recorded resource')
            return
        resource_basis[dst].add('recorded_target')
        # A target the event also names as its destination is a recipient, not the object acted on.
        role_kind = 'destination' if namespace is None and event.get('destination') == target else 'object'
        target_roles[dst].add(role_kind)
        emit('TARGETED', src, dst, [origin], target_role=role_kind)
        memory = event['memory'] or {}
        is_read = (memory.get('operation') == 'read' and memory.get('resource_id') == target
                   and namespace == 'memory') or event['event_type'] in RESOURCE_READ_TYPES
        if is_read and event['status'] == 'succeeded' and event['phase'] == 'complete':
            emit('READ_FROM', src, dst, [origin])
        if role_kind == 'destination' and executed(event):
            emit('SENT_TO', src, dst, [origin], transfer_basis='operation_succeeded', delivery='unconfirmed')
    elif kind == 'ADDRESSED':
        if executed(event):
            emit('SENT_TO', src, dst, [origin], transfer_basis='message_emitted', delivery='unconfirmed')
        else:
            omit(origin, f'recorded recipient of a {event["phase"]}/{event["status"]} message; '
                         'no executed transfer')
    elif kind in NO_EQUIVALENT:
        omit(origin, NO_EQUIVALENT[kind])
    else:
        raise ValueError(f'unknown producer relation {kind!r}; mapping rule required')


def build_audit_graph(envelope: dict, run_context: dict) -> dict:
    """Return a new audit-graph dict. The input envelope is never mutated or aliased."""
    work = copy.deepcopy(envelope)
    run_context = copy.deepcopy(run_context)
    _check_envelope(work, run_context)
    graph = work['graph']
    cutoff = work['cutoff']
    events = {e['event_id']: e for e in work['events']}
    reads = {r['event_id']: r for r in work['memory']['reads']}
    producer_edges = {e['id']: e for e in graph['edges']}
    version_of = {e['source']: e for e in graph['edges'] if e['type'] == 'VERSION_OF'}

    edge_event = {}
    for mapping in graph['event_mapping']:
        for eid in mapping['edges']:
            edge_event[eid] = mapping['event_id']  # producer edge IDs include their event ID: one event each

    nodes = {}
    for node in graph['nodes']:
        _require(node['type'] in NODE_TYPES, f'unknown producer node type {node["type"]!r}')
        nodes[node['id']] = dict(id=node['id'], type=NODE_TYPES[node['type']], producer_type=node['type'],
                                 label=node['label'], attrs=node['attrs'], time=node['time'],
                                 evidence=node['evidence'])
    resource_basis = {nid: set() for nid, n in nodes.items() if n['type'] == 'Resource'}
    target_roles = {nid: set() for nid in resource_basis}

    edges, omitted = {}, {}

    def emit(relation, src, dst, origins, **extra):
        primary = origins[0]
        event_ids = sorted({edge_event[o['id']] for o in origins})
        edge_id = 'sg-prov:edge:' + _hash([RULE_VERSION, relation, src, dst, [o['id'] for o in origins]])
        _require(edge_id not in edges, 'duplicate converted edge ID')
        edges[edge_id] = dict(
            id=edge_id, relation=relation, source=src, target=dst,
            origin_edge_ids=[o['id'] for o in origins], origin_relations=[o['type'] for o in origins],
            support=primary['support'], role=primary['attrs'].get('role'),
            supporting_event_ids=event_ids,
            time=max((o['time'] for o in origins), key=lambda t: t['available_seq']),
            evidence=primary['evidence'],
            canonical_evidence=[events[i]['evidence'] for i in event_ids], **extra)

    def omit(origin, reason):
        omitted.setdefault(origin['id'], reason)

    links = transfer_links({}, graph['edges'])
    for origin in graph['edges']:
        map_producer_edge(origin, events[edge_event[origin['id']]], nodes, reads, version_of, emit, omit,
                          resource_basis, target_roles, links)

    gaps = list(work.get('gaps', []))
    read_from = {e['supporting_event_ids'][0] for e in edges.values() if e['relation'] == 'READ_FROM'}
    for read in reads.values():
        if read['event_id'] not in read_from:
            gaps.append(f'conversion: {read["event_id"]}: successful memory read has no recorded target resource; no READ_FROM')
        if read['version_id'] is None:
            gaps.append(f'conversion: {read["event_id"]}: read version unresolved; no USED edge, latest version not assumed')
    for event in events.values():
        if event['channel'] == 'resource' and event['event_type'] == 'resource_write' and event['status'] == 'succeeded' \
                and not event['payload'].get('resource_effect'):
            gaps.append(f'conversion: {event["event_id"]}: resource write succeeded but no normalized committed effect; '
                        'no WROTE_TO (Leen normalization extension required)')

    for nid, bases in resource_basis.items():
        nodes[nid]['identity_basis'] = sorted(bases)
        nodes[nid]['target_roles'] = sorted(target_roles[nid])

    activity_action = {}
    for action in work['actions']:
        for event_id, basis in zip(action['event_ids'], action['grouping_basis']):
            activity_action[event_id] = (action['id'], basis)

    relations = {name: dict(status=status, rule=rule, emitted=sum(e['relation'] == name for e in edges.values()))
                 for name, (status, rule) in RELATION_RULES.items()}
    audit = dict(
        schema_version=SCHEMA_VERSION,
        producer_schema=PRODUCER_SCHEMA,
        producer_graph_schema=PRODUCER_GRAPH_SCHEMA,
        rule_version=RULE_VERSION,
        run_context=run_context,
        snapshot=dict(mode='offline_observation_prefix', cutoff_kind='available_seq', cutoff_value=cutoff,
                      clock_basis=work.get('clock_basis'), decision_time=work.get('decision_time')),
        nodes=sorted(nodes.values(), key=lambda n: n['id']),
        edges=sorted(edges.values(), key=lambda e: e['id']),
        event_mapping=sorted((dict(event_id=m['event_id'], activity_id=m['activity_id'],
                                   logical_action_id=m['logical_action_id'],
                                   grouping_basis=activity_action[m['event_id']][1], evidence=m['evidence'])
                              for m in graph['event_mapping']), key=lambda m: m['event_id']),
        # Action summaries as known at this cutoff; kept off Activity nodes to avoid backdating outcomes.
        actions=sorted(work['actions'], key=lambda a: a['id']),
        conversion=dict(relations=relations,
                        unmapped_producer_edges=sorted(
                            (dict(id=i, type=producer_edges[i]['type'], role=producer_edges[i]['attrs'].get('role'),
                                  reason=r) for i, r in omitted.items()), key=lambda u: u['id'])),
        gaps=gaps,
        coverage=work.get('coverage'),
        forecasting_ready=False,
        producer_projection=copy.deepcopy(envelope),
    )
    validate_audit(audit)
    return audit


def validate_audit(audit: dict) -> None:
    nodes = {n['id']: n for n in audit['nodes']}
    _require(len(nodes) == len(audit['nodes']), 'duplicate audit node')
    cutoff = audit['snapshot']['cutoff_value']
    event_seq = {e['event_id']: e['available_seq'] for e in audit['producer_projection']['events']}
    event_status = {e['event_id']: (e['status'], e['phase'] in TERMINAL) for e in audit['producer_projection']['events']}
    ids = set()
    for edge in audit['edges']:
        _require(edge['id'] not in ids, 'duplicate audit edge')
        ids.add(edge['id'])
        _require(edge['relation'] in RELATION_TYPES, f'unknown relation {edge["relation"]!r}')
        _require(RELATION_RULES[edge['relation']][0] == 'implemented', f'blocked relation emitted: {edge["relation"]}')
        _require(edge['source'] in nodes and edge['target'] in nodes, 'dangling audit edge')
        allowed_src, allowed_dst = RELATION_TYPES[edge['relation']]
        _require(nodes[edge['source']]['type'] in allowed_src and nodes[edge['target']]['type'] in allowed_dst,
                 f'incorrect direction for {edge["relation"]}')
        seq = edge['time']['available_seq']
        _require(seq <= cutoff, 'future audit edge')
        _require(max(nodes[edge['source']]['time']['available_seq'],
                     nodes[edge['target']]['time']['available_seq']) <= seq, 'edge precedes an endpoint')
        _require(bool(edge['evidence']) and bool(edge['canonical_evidence']) and bool(edge['supporting_event_ids']),
                 'edge without evidence')
        _require(all(event_seq[i] <= seq for i in edge['supporting_event_ids']), 'edge precedes its supporting event')
        if edge['relation'] == 'SENT_TO':
            _require(all(event_status[i] == ('succeeded', True) for i in edge['supporting_event_ids']),
                     'SENT_TO without an executed (terminal, succeeded) transfer record')
    for node in nodes.values():
        _require(node['time']['available_seq'] <= cutoff and bool(node['evidence']), 'future node or missing evidence')
    activities = {n['id'] for n in nodes.values() if n['type'] == 'Activity'}
    _require(len(activities) == len(audit['event_mapping']) and
             {m['activity_id'] for m in audit['event_mapping']} == activities, 'event conservation failed')
    mapped = {o for e in audit['edges'] for o in e['origin_edge_ids']}
    omitted = {u['id'] for u in audit['conversion']['unmapped_producer_edges']}
    producer = {e['id'] for e in audit['producer_projection']['graph']['edges']}
    _require(mapped | omitted == producer and not mapped & omitted, 'producer edge neither mapped nor reported')
    _require(audit['forecasting_ready'] is False, 'audit graph is never forecasting-ready')


def to_networkx(audit: dict):
    """In-memory MultiDiGraph view with explicit edge keys. JSON stays the source of truth."""
    import networkx as nx

    graph = nx.MultiDiGraph(schema_version=audit['schema_version'], run_id=audit['run_context']['run_id'],
                            cutoff=audit['snapshot']['cutoff_value'])
    for node in audit['nodes']:
        graph.add_node(node['id'], **copy.deepcopy({k: v for k, v in node.items() if k != 'id'}))
    for edge in audit['edges']:
        graph.add_edge(edge['source'], edge['target'], key=edge['id'],
                       **copy.deepcopy({k: v for k, v in edge.items() if k not in {'id', 'source', 'target'}}))
    return graph


def dumps(audit: dict) -> str:
    """Deterministic UTF-8 JSON text; NaN/Infinity rejected."""
    return json.dumps(audit, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + '\n'
