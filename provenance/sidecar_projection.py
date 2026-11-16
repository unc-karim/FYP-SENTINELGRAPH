"""Leen's normalized sidecar graph projection (sg-tpg/0.3-normalized).
Orchestration and the CLI live in integration.normalization_pipeline.
"""
from event_normalization.normalization import digest

PAIRS = {'ASSOCIATED': ('Agent', 'Activity'), 'INPUT': ('Entity', 'Activity'),
         'OUTPUT': ('Activity', 'Entity'), 'DERIVED': ('Entity', 'Entity'),
         'VERSION_OF': ('Entity', 'Resource'), 'TARGETS': ('Activity', 'Resource'),
         'ORDERED': ('Activity', 'Activity'), 'PREVIOUS_VERSION': ('Entity', 'Entity')}


AMBIGUOUS = object()


def build_graph(events, history, memory, cutoff):
    """Identity contract: a run is one namespace. An output or version reference resolves to its single
    earlier producer for every agent and session in the run, and one ``object_id`` names one Resource node;
    sessions are attributes, not scopes. A reference two producers claim stays unresolved (gap), as do
    unknown and not-yet-produced references; no edge is ever made from order alone. Memory version
    histories stay per session (``track_memory``)."""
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

    def resource(event, object_id, attrs):
        # Run-scoped identity; the null slot keeps node IDs of session-less exports unchanged.
        return node('Resource', [None, object_id], attrs, event, object_id)

    def register(event, ref, entity):
        if refs.get(ref, entity) != entity:
            gaps.append(f'{event.event_id}: reference {ref} claimed by two producers; left unresolved')
            entity = AMBIGUOUS
        refs[ref] = entity

    def resolve(event, ref, what):
        origin = refs.get(ref)
        if origin is AMBIGUOUS:
            gaps.append(f'{event.event_id}: {what} {ref} is ambiguous; not resolved')
            return None
        return origin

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
            target = resource(event, event.object_id, {'resource_id': event.object_id})
            edge('TARGETS', activity, target, event, 'recorded_target_not_commit')
        for ref in event.input_refs:
            origin = resolve(event, ref, 'input')
            if origin is not None:
                edge('INPUT', origin, activity, event, 'explicit_input_reference')
            elif ref in refs:
                continue  # ambiguous: resolve() recorded the gap; never fall back to a guess
            elif ref.startswith('artifacts/'):
                artifact = node('Entity', [event.session_id, ref], {'kind': 'input_artifact', 'content_ref': ref}, event, ref)
                edge('INPUT', artifact, activity, event, 'recorded_input_artifact')
            else:
                gaps.append(f'{event.event_id}: input {ref} not available; no future join')
        version = versions.get(event.event_id)
        if version:
            entity = node('Entity', version['id'], {'kind': 'memory_version', **version}, event,
                          version['version_id'], exact_id=version['id'])
            memory_resource = resource(event, version['resource_id'], {'resource_id': version['resource_id'], 'kind': 'memory'})
            edge('VERSION_OF', entity, memory_resource, event, 'memory_identity')
            edge('OUTPUT', activity, entity, event, 'committed_memory_write')
            derivation_targets.append(entity)
            if version['previous_version_id']:
                edge('PREVIOUS_VERSION', entity, version['previous_version_id'], event,
                     'previous_observed_write_not_semantic_derivation', 'inferred')
            register(event, version['version_id'], entity)
        for ref in event.output_refs:
            if version and ref == version['version_id']:
                continue
            if ref in refs:
                raise ValueError(f'{event.event_id}: output artifact reference reused')
            entity = node('Entity', [event.session_id, ref], {'kind': 'output_artifact', 'content_ref': ref}, event, ref)
            refs[ref] = entity
            edge('OUTPUT', activity, entity, event, 'recorded_output')
            derivation_targets.append(entity)
        effect = event.payload.get('resource_effect')
        if effect is not None:
            if not isinstance(effect, dict) or effect.get('resource_id') != event.object_id or type(effect.get('committed')) is not bool:
                raise ValueError('invalid resource effect receipt')
            if effect['committed'] and event.status != 'succeeded':
                raise ValueError('resource commit contradicts operation status')
            changed = resource(event, event.object_id, {'resource_id': event.object_id})
            for state, field in (('before', 'old_values'), ('after', 'new_values')):
                values = effect.get(field)
                if not values or (state == 'after' and not effect['committed']): continue
                entity = node('Entity', [event.event_id, state],
                    {'kind': 'resource_version', 'resource_id': event.object_id, 'state_role': state,
                     'observed_values': values, 'version': None, 'state_scope': 'changed columns only',
                     'target': effect.get('target')}, event)
                edge('VERSION_OF', entity, changed, event, 'partial_resource_state')
                if state == 'after': edge('OUTPUT', activity, entity, event, 'committed_state_delta')
        provenance = event.payload.get('provenance')
        if provenance is not None:
            if not isinstance(provenance, dict): raise ValueError('provenance must be an object')
            for field in ('source_ids', 'derived_from_message_ids', 'derived_from_memory_ids'):
                references = provenance.get(field, [])
                if not isinstance(references, list) or any(not isinstance(ref, str) for ref in references):
                    raise ValueError('provenance references must be string arrays')
                for ref in references:
                    origin = resolve(event, ref, 'provenance reference')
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
            source = resolve(event, lineage['source_ref'], 'lineage source')
            target = resolve(event, lineage['target_ref'], 'lineage target')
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
