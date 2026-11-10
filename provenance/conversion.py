"""Convert one sg-pipeline/1.0 envelope into a typed provenance audit graph.

Scope (milestone M2-lite):
- Input is the complete dict returned by Leen's ``project()`` / ``run_pipeline()``.
  No raw log, artifact or database access; no normalization, action grouping or
  memory tracking is reimplemented here.
- Producer node types map Agent->Agent, Activity->Activity, Entity->Information,
  Resource->Resource. Producer node IDs are preserved. One Activity per event.
- Only ACTED_BY (reversed ASSOCIATED) and HAS_VERSION (reversed VERSION_OF) are
  materialized. Every other producer relation stays, unchanged, in
  ``producer_projection`` and is listed in ``conversion.unmapped_producer_edges``.
- The output is an audit view, not the sentinelgraph.forecasting.v1 export.
  ``forecasting_ready`` is always False.

The sidecar Activity attribute ``action_index`` equals ``available_seq``; it is
NOT a completed-action index and must never be used as action_step/visible_step.
"""
from __future__ import annotations

import copy
import hashlib
import json

from Leen.adapter.pipeline import validate_graph

SCHEMA_VERSION = 'sg-provenance.audit/0.1-provisional'
RULE_VERSION = 'm2-lite/1'
PRODUCER_SCHEMA = 'sg-pipeline/1.0'
PRODUCER_GRAPH_SCHEMA = 'sg-tpg/0.3-normalized'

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

# producer relation -> (target relation, reverse endpoints)
MAPPED = {'ASSOCIATED': ('ACTED_BY', True), 'VERSION_OF': ('HAS_VERSION', True)}

UNMAPPED_REASONS = {
    'INPUT': 'deferred: USED mapping needs read/ref evidence rules (M3/M4)',
    'OUTPUT': 'deferred: GENERATED requires successful/committed evidence (M3/M4)',
    'TARGETS': 'deferred: TARGETED needs a rule separating resource IDs from tool-name fallback (M4)',
    'DERIVED': 'no equivalent: inferred lineage assertion is not confirmed information flow',
    'PREVIOUS_VERSION': 'no equivalent: previous observed write is not PRECEDES or backend revision order',
    'ORDERED': 'no equivalent: observation order is not authoritative completed-action order',
}

RELATION_STATUS = {
    'ACTED_BY': ('emitted', 'reversed producer ASSOCIATED (recorded actor)'),
    'HAS_VERSION': ('emitted', 'reversed producer VERSION_OF (membership, not revision order)'),
    'USED': ('deferred', UNMAPPED_REASONS['INPUT']),
    'GENERATED': ('deferred', UNMAPPED_REASONS['OUTPUT']),
    'READ_FROM': ('deferred', 'needs successful read receipt with validated resource identity (M4)'),
    'WROTE_TO': ('deferred', 'needs committed write receipt (M4); runtime resource effects not normalized'),
    'TARGETED': ('deferred', UNMAPPED_REASONS['TARGETS']),
    'SENT_TO': ('blocked', 'no normalized delivery receipt; destination strings are not delivery'),
    'DELETED': ('blocked', 'no normalized deletion receipt profile'),
    'PRECEDES': ('blocked', 'no authoritative completion ledger; ORDERED is observation order only'),
    'CAN_REACH': ('blocked', 'no normalized configuration/capability record'),
}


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
    _require(set(envelope.get('event_actions', {})) == set(event_ids), 'event_actions does not conserve events')
    # Re-run the producer's own invariants on our private copy.
    validate_graph(graph)


def build_audit_graph(envelope: dict, run_context: dict) -> dict:
    """Return a new audit-graph dict. The input envelope is never mutated or aliased."""
    work = copy.deepcopy(envelope)
    run_context = copy.deepcopy(run_context)
    _check_envelope(work, run_context)
    graph = work['graph']
    cutoff = work['cutoff']

    edge_events = {}
    for mapping in graph['event_mapping']:
        for eid in mapping['edges']:
            edge_events.setdefault(eid, set()).add(mapping['event_id'])

    nodes = {}
    for node in graph['nodes']:
        _require(node['type'] in NODE_TYPES, f'unknown producer node type {node["type"]!r}')
        nodes[node['id']] = dict(id=node['id'], type=NODE_TYPES[node['type']], producer_type=node['type'],
                                 label=node['label'], attrs=node['attrs'], time=node['time'],
                                 evidence=node['evidence'])

    edges, unmapped = {}, []
    for origin in graph['edges']:
        if origin['type'] not in MAPPED:
            unmapped.append(dict(id=origin['id'], type=origin['type'],
                                 reason=UNMAPPED_REASONS.get(origin['type'], 'no mapping rule')))
            continue
        relation, reverse = MAPPED[origin['type']]
        src, dst = (origin['target'], origin['source']) if reverse else (origin['source'], origin['target'])
        edge_id = 'sg-prov:edge:' + _hash([RULE_VERSION, relation, src, dst, origin['id']])
        _require(edge_id not in edges, 'duplicate converted edge ID')
        edges[edge_id] = dict(id=edge_id, relation=relation, source=src, target=dst,
                              origin_edge_id=origin['id'], origin_relation=origin['type'],
                              reversed=reverse, support=origin['support'], role=origin['attrs'].get('role'),
                              supporting_event_ids=sorted(edge_events.get(origin['id'], ())),
                              time=origin['time'], evidence=origin['evidence'])

    relations = {}
    for name in RELATION_TYPES:
        status, note = RELATION_STATUS[name]
        relations[name] = dict(status=status, note=note,
                               emitted=sum(e['relation'] == name for e in edges.values()))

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
                                   logical_action_id=m['logical_action_id'], evidence=m['evidence'])
                              for m in graph['event_mapping']), key=lambda m: m['event_id']),
        conversion=dict(relations=relations, unmapped_producer_edges=sorted(unmapped, key=lambda u: u['id'])),
        gaps=list(work.get('gaps', [])),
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
    ids = set()
    for edge in audit['edges']:
        _require(edge['id'] not in ids, 'duplicate audit edge')
        ids.add(edge['id'])
        _require(edge['relation'] in RELATION_TYPES, f'unknown relation {edge["relation"]!r}')
        _require(edge['source'] in nodes and edge['target'] in nodes, 'dangling audit edge')
        allowed_src, allowed_dst = RELATION_TYPES[edge['relation']]
        _require(nodes[edge['source']]['type'] in allowed_src and nodes[edge['target']]['type'] in allowed_dst,
                 f'incorrect direction for {edge["relation"]}')
        seq = edge['time']['available_seq']
        _require(seq <= cutoff, 'future audit edge')
        _require(max(nodes[edge['source']]['time']['available_seq'],
                     nodes[edge['target']]['time']['available_seq']) <= seq, 'edge precedes an endpoint')
        _require(bool(edge['evidence']) and bool(edge['supporting_event_ids']), 'edge without evidence')
    for node in nodes.values():
        _require(node['time']['available_seq'] <= cutoff and bool(node['evidence']), 'future node or missing evidence')
    activities = {n['id'] for n in nodes.values() if n['type'] == 'Activity'}
    _require(len(activities) == len(audit['event_mapping']) and
             {m['activity_id'] for m in audit['event_mapping']} == activities, 'event conservation failed')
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
