"""Canonical event -> logical action / memory projection -> historical sidecar graph.

CLI writes a new output atomically. No source logs or runtime databases are modified.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile

if __package__:
    from .action_history import build_actions
    from .benchmark_adapters import benchmark_events
    from .event_schema import CanonicalEvent, utc
    from .memory_versions import track_memory
    from .normalization import digest, load_records, normalize, strict_json
else:
    from action_history import build_actions
    from benchmark_adapters import benchmark_events
    from event_schema import CanonicalEvent, utc
    from memory_versions import track_memory
    from normalization import digest, load_records, normalize, strict_json

PAIRS = {'ASSOCIATED': ('Agent', 'Activity'), 'INPUT': ('Entity', 'Activity'),
         'OUTPUT': ('Activity', 'Entity'), 'DERIVED': ('Entity', 'Entity'),
         'VERSION_OF': ('Entity', 'Resource'), 'TARGETS': ('Activity', 'Resource'),
         'ORDERED': ('Activity', 'Activity'), 'PREVIOUS_VERSION': ('Entity', 'Entity')}


def build_graph(events, history, memory, cutoff):
    nodes, edges, mappings, refs, gaps = {}, {}, [], {}, []
    run = events[0].run_id if events else None
    versions = {v['write_event_id']: v for v in memory['versions']}
    reads = {r['event_id']: r for r in memory['reads']}
    previous = None
    added_nodes, added_edge_ids = [], []

    def ident(kind, key):
        return f'sg:{kind}:' + digest([run, key])

    def time(event):
        return dict(occurred_at=event.occurred_at, ingested_at=event.observed_at,
                    trace_seq=event.available_seq, available_seq=event.available_seq)

    def evidence(event):
        return [dict(source_id=event.evidence.source, locator=event.evidence.pointer, basis='logged')]

    def node(kind, key, attrs, event, label=None, exact_id=None):
        nid = exact_id or ident(kind.lower(), key)
        if nid not in nodes:
            nodes[nid] = dict(id=nid, type=kind, label=label or str(key), attrs=attrs,
                              time=time(event), evidence=evidence(event))
            added_nodes.append(nid)
        return nid

    def edge(kind, src, dst, event, role, support='observed'):
        eid = ident('edge', [kind, src, dst, event.event_id, role])
        edges[eid] = dict(id=eid, type=kind, source=src, target=dst, label=role,
                         support=support, attrs={'role': role}, time=time(event), evidence=evidence(event))
        added_edge_ids.append(eid)

    for event in events:
        added_nodes.clear()
        added_edge_ids.clear()
        attrs = event.model_dump(exclude={'evidence', 'payload', 'memory'})
        attrs.update(logical_action_id=history['event_actions'][event.event_id],
                     action_index=event.available_seq, source_entity=event.actor_id,
                     outcome=event.status, tool_name=event.operation, payload=event.payload)
        activity = node('Activity', event.event_id, attrs, event, event.event_type)
        actor = node('Agent', event.actor_id, {'agent_id': event.actor_id}, event)
        edge('ASSOCIATED', actor, activity, event, 'recorded_actor')
        if previous:
            edge('ORDERED', previous, activity, event, 'observation_order_not_causality', 'inferred')
        previous = activity
        derivation_targets = []
        if event.payload.get('tool_arguments') is not None:
            argument = node('Entity', event.event_id + ':arguments',
                            {'kind': 'arguments', 'content': event.payload['tool_arguments']}, event)
            edge('INPUT', argument, activity, event, 'recorded_call_arguments')
            derivation_targets.append(argument)
        if event.object_id:
            resource = node('Resource', [event.session_id, event.object_id], {'resource_id': event.object_id}, event, event.object_id)
            edge('TARGETS', activity, resource, event, 'recorded_target_not_commit')
        for ref in event.input_refs:
            key = (event.session_id, ref)
            if key in refs:
                edge('INPUT', refs[key], activity, event, 'explicit_input_reference')
            elif ref.startswith('artifacts/'):
                artifact = node('Entity', [event.session_id, ref], {'kind': 'input_artifact', 'content_ref': ref}, event, ref)
                edge('INPUT', artifact, activity, event, 'recorded_input_artifact')
            else:
                gaps.append(f'{event.event_id}: input {ref} not available; no future join')
        version = versions.get(event.event_id)
        if version:
            entity = node('Entity', version['id'], {'kind': 'memory_version', **version}, event,
                          version['version_id'], exact_id=version['id'])
            resource = node('Resource', [event.session_id, version['resource_id']],
                            {'resource_id': version['resource_id'], 'kind': 'memory'}, event, version['resource_id'])
            edge('VERSION_OF', entity, resource, event, 'memory_identity')
            edge('OUTPUT', activity, entity, event, 'committed_memory_write')
            derivation_targets.append(entity)
            if version['previous_version_id']:
                edge('PREVIOUS_VERSION', entity, version['previous_version_id'], event,
                     'previous_observed_write_not_semantic_derivation', 'inferred')
            refs[(event.session_id, version['version_id'])] = entity
        for ref in event.output_refs:
            key = (event.session_id, ref)
            if version and ref == version['version_id']:
                continue
            if key in refs:
                raise ValueError(f'{event.event_id}: output artifact reference reused')
            entity = node('Entity', [event.session_id, ref], {'kind': 'output_artifact', 'content_ref': ref}, event, ref)
            refs[key] = entity
            edge('OUTPUT', activity, entity, event, 'recorded_output')
            derivation_targets.append(entity)
        effect = event.payload.get('resource_effect')
        if effect is not None:
            if not isinstance(effect, dict) or effect.get('resource_id') != event.object_id or type(effect.get('committed')) is not bool:
                raise ValueError('invalid resource effect receipt')
            if effect['committed'] and event.status != 'succeeded':
                raise ValueError('resource commit contradicts operation status')
            resource = node('Resource', [event.session_id, event.object_id], {'resource_id': event.object_id}, event, event.object_id)
            for state, field in (('before', 'old_values'), ('after', 'new_values')):
                values = effect.get(field)
                if not values or (state == 'after' and not effect['committed']): continue
                entity = node('Entity', [event.event_id, state],
                    {'kind': 'resource_version', 'resource_id': event.object_id, 'state_role': state,
                     'observed_values': values, 'version': None, 'state_scope': 'changed columns only',
                     'target': effect.get('target')}, event)
                edge('VERSION_OF', entity, resource, event, 'partial_resource_state')
                if state == 'after': edge('OUTPUT', activity, entity, event, 'committed_state_delta')
        provenance = event.payload.get('provenance')
        if provenance is not None:
            if not isinstance(provenance, dict): raise ValueError('provenance must be an object')
            for field in ('source_ids', 'derived_from_message_ids', 'derived_from_memory_ids'):
                references = provenance.get(field, [])
                if not isinstance(references, list) or any(not isinstance(ref, str) for ref in references):
                    raise ValueError('provenance references must be string arrays')
                for ref in references:
                    origin = refs.get((event.session_id, ref))
                    if origin is None:
                        gaps.append(f'{event.event_id}: provenance reference {ref} unavailable')
                    elif nodes[origin]['time']['available_seq'] < event.available_seq:
                        for target in derivation_targets:
                            if origin != target: edge('DERIVED', origin, target, event, 'source_lineage_assertion', 'inferred')
        read = reads.get(event.event_id)
        if read and read['version_id']:
            edge('INPUT', read['version_id'], activity, event, 'memory_read_' + read['match_basis'])
        # Delayed lineage is an assertion observed NOW, never a retroactive edge.
        lineage = event.payload.get('lineage')
        if lineage is not None:
            if not isinstance(lineage, dict) or set(lineage) != {'source_ref', 'target_ref'}:
                raise ValueError('lineage requires source_ref and target_ref')
            source = refs.get((event.session_id, lineage['source_ref']))
            target = refs.get((event.session_id, lineage['target_ref']))
            if source and target and source != target:
                edge('DERIVED', source, target, event, 'logged_lineage_assertion', 'inferred')
            else:
                gaps.append(f'{event.event_id}: lineage endpoints unavailable')
        added_edges = sorted(set(added_edge_ids))
        used = {activity, *added_nodes}
        for eid in added_edges:
            used.update((edges[eid]['source'], edges[eid]['target']))
        mappings.append(dict(event_id=event.event_id, activity_id=activity,
                             action_index=event.available_seq, logical_action_id=history['event_actions'][event.event_id],
                             nodes=sorted(used), edges=added_edges, evidence=event.evidence.pointer))
    graph = dict(schema_version='sg-tpg/0.3-normalized', run_id=run, prefix_t=cutoff,
                 basis='observation_prefix_replay', nodes=sorted(nodes.values(), key=lambda n: n['id']),
                 edges=sorted(edges.values(), key=lambda e: e['id']), event_mapping=mappings,
                 gaps=gaps, limitations=['Observation order does not prove causal influence.',
                    'Observed memory version numbers are not backend revision numbers.',
                    'This audit graph is not a predictor feature export or the frozen fv1 tensor contract.'])
    validate_graph(graph)
    return graph


def validate_graph(graph):
    nodes = {n['id']: n for n in graph['nodes']}
    if len(nodes) != len(graph['nodes']):
        raise ValueError('duplicate graph node')
    edge_ids = set()
    for node in nodes.values():
        if node['time']['available_seq'] > graph['prefix_t'] or not node['evidence']:
            raise ValueError('future node or missing evidence')
    for edge in graph['edges']:
        if edge['id'] in edge_ids:
            raise ValueError('duplicate graph edge')
        edge_ids.add(edge['id'])
        if edge['source'] not in nodes or edge['target'] not in nodes:
            raise ValueError('dangling graph edge')
        src, dst = nodes[edge['source']], nodes[edge['target']]
        if (src['type'], dst['type']) != PAIRS.get(edge['type']):
            raise ValueError('incompatible graph edge types')
        seq = edge['time']['available_seq']
        if not edge['evidence'] or seq > graph['prefix_t'] or max(src['time']['available_seq'], dst['time']['available_seq']) > seq:
            raise ValueError('future edge or missing evidence')
        if edge['type'] == 'ORDERED' and src['time']['available_seq'] >= dst['time']['available_seq']:
            raise ValueError('nonforward observation order')
        if edge['type'] == 'PREVIOUS_VERSION' and src['time']['available_seq'] <= dst['time']['available_seq']:
            raise ValueError('nonhistorical previous memory version')
        if edge['type'] == 'PREVIOUS_VERSION' and (src['attrs'].get('resource_id'), src['attrs'].get('session_id')) != (dst['attrs'].get('resource_id'), dst['attrs'].get('session_id')):
            raise ValueError('memory predecessor crosses resource/session boundary')
        if edge['type'] == 'OUTPUT' and dst['attrs'].get('kind') == 'memory_version' and src['attrs'].get('status') != 'succeeded':
            raise ValueError('uncommitted memory output')
        if edge['type'] == 'DERIVED' and edge['support'] != 'inferred':
            raise ValueError('lineage assertion is not confirmed influence')
    if len(graph['event_mapping']) != sum(n['type'] == 'Activity' for n in nodes.values()):
        raise ValueError('event conservation failed')
    if len({m['event_id'] for m in graph['event_mapping']}) != len(graph['event_mapping']):
        raise ValueError('duplicate event mapping')
    for mapping in graph['event_mapping']:
        if mapping['activity_id'] not in nodes or any(n not in nodes for n in mapping['nodes']) or any(e not in edge_ids for e in mapping['edges']):
            raise ValueError('dangling event mapping')


def project(events, cutoff=None, decision_time=None):
    # Revalidate at the public boundary; do not trust model_construct / mutated nested data.
    if cutoff is not None and (type(cutoff) is not int or cutoff < 0):
        raise ValueError('cutoff must be a nonnegative integer')
    if cutoff is not None:
        events = [e for e in events if (e.available_seq if isinstance(e, CanonicalEvent) else e['available_seq']) <= cutoff]
    events = [CanonicalEvent.model_validate(e.model_dump() if isinstance(e, CanonicalEvent) else e) for e in events]
    if cutoff is None:
        cutoff = max((e.available_seq for e in events), default=0)
    events = [e for e in events if e.available_seq <= cutoff]
    if decision_time is not None:
        boundary = utc(decision_time)
        if any(e.observed_at is None for e in events):
            raise ValueError('decision-time reconstruction requires actual observed_at on every event')
        events = [e for e in events if e.observed_at <= boundary]
    if len({e.run_id for e in events}) > 1:
        raise ValueError('mixed run IDs')
    if len({e.event_id for e in events}) != len(events):
        raise ValueError('duplicate canonical event ID')
    if any(a.available_seq >= b.available_seq for a, b in zip(events, events[1:])):
        raise ValueError('canonical events must have strictly increasing availability sequences')
    observed = [e.observed_at for e in events if e.observed_at is not None]
    if any(a > b for a, b in zip(observed, observed[1:])):
        raise ValueError('available_seq conflicts with monitor observation timestamp order')
    history = build_actions(events)
    memory = track_memory(events)
    graph = build_graph(events, history, memory, cutoff)
    gaps = [f'{e.event_id}: {gap}' for e in events for gap in e.gaps] + history['gaps'] + memory['gaps'] + graph['gaps']
    seen_ids = set()
    for event in events:
        if event.supersedes_event_id and event.supersedes_event_id not in seen_ids:
            gaps.append(f'{event.event_id}: correction target unavailable; no retroactive join')
        seen_ids.add(event.event_id)
    if any(e.observed_at is None for e in events):
        gaps.append('Actual monitor observation timestamps unavailable; only replay prefixes supported.')
    if any(a.occurred_at and b.occurred_at and a.occurred_at > b.occurred_at for a, b in zip(events, events[1:])):
        gaps.append('Occurrence timestamps regress; retained receipt order instead of sorting by wall clock.')
    return dict(schema_version='sg-pipeline/1.0', cutoff=cutoff, decision_time=decision_time,
                events=[e.model_dump() for e in events], **{k: v for k, v in history.items() if k != 'gaps'}, memory=memory, graph=graph,
                gaps=gaps, coverage=dict(normalization_valid=True, observed_timing_complete=all(e.observed_at is not None for e in events) if events else False,
                    forecasting_eligible=False, reason='Independent resource policy/effect checker and authoritative decision boundaries are not supplied by this conversion.'))


def run_pipeline(records, *, cutoff=None, source='trace.jsonl', lines=None, artifact_root=None, decision_time=None):
    return project(normalize(records, cutoff=cutoff, source=source, lines=lines, artifact_root=artifact_root), cutoff, decision_time)


def write_new_json(path, value):
    """Publish a complete JSON file exclusively; refuse accidental evidence overwrite."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.sentinelgraph-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
        os.link(temp, path)  # Atomic, fails if the destination already exists.
    finally:
        os.unlink(temp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', nargs='?')
    parser.add_argument('--cutoff', type=int, help='Observation ordinal; Layer-1 retains action_index')
    parser.add_argument('--decision-time', help='UTC boundary; requires actual observed_at fields')
    parser.add_argument('--out', required=True, help='New output file; existing files are never overwritten')
    parser.add_argument('--schema', action='store_true', help='Export canonical JSON Schema instead')
    parser.add_argument('--benchmark', choices=['AgentDojo', 'AgentLeak'], help='Read a published benchmark execution JSON')
    args = parser.parse_args()
    try:
        if args.schema:
            result = CanonicalEvent.model_json_schema()
        else:
            if not args.trace:
                parser.error('trace is required unless --schema is used')
            path = Path(args.trace)
            if args.benchmark:
                events = benchmark_events(strict_json(path.read_text(encoding='utf-8')), args.benchmark, str(path), args.cutoff)
                result = project(events, args.cutoff, args.decision_time)
            else:
                records, lines = load_records(path)
                result = run_pipeline(records, cutoff=args.cutoff, source=str(path), lines=lines,
                                      artifact_root=path.parent, decision_time=args.decision_time)
        write_new_json(args.out, result)
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Cannot process trace: {exc}\n')
    print(f'Wrote {args.out}')


if __name__ == '__main__':
    main()
