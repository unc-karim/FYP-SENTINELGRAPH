"""Regression tests for the audited graph-pipeline defects D1-D6, D9 and D10 (graph-pipeline enhancements).

Each test names its defect. Synthetic canonical events go through the public pipeline; repository evidence is read only.
"""
import copy
import json
import math
from pathlib import Path

import pytest

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.event_schema import CanonicalEvent, Evidence
from event_normalization.normalization import (LAYER1_EXTENSIONS, LAYER1_FIELDS, LAYER1_UNSUPPORTED, RUNTIME_FIELDS,
                                               layer1_event, load_records, normalize, runtime_event, strict_json)
from integration.evidence_manifest import FIELD_MAPS, build_manifest, record_pointer, recover_record
from integration.graph_representation import (EXCLUSION_REASON, FULL, TrustPolicy, build_run, committed_sources,
                                              decision_clock, events_source, extended_features, generic_features,
                                              graph_representation, mechanism_features, resource_key,
                                              security_candidates, v1_features)
from integration.normalization_pipeline import project, run_pipeline
from integration.outcome_alignment import OUTCOME_FIXTURE_SCHEMA, AlignmentError, align_outcomes, horizon_label
from provenance.conversion import NO_EQUIVALENT, build_audit_graph
from provenance.sidecar_projection import PAIRS

ROOT = Path(__file__).resolve().parents[2]
LAYER1 = sorted((ROOT / 'provenance/canonical_validation/inputs').glob('*/trace.jsonl'))
BENCH = ROOT / 'event_normalization/benchmark_validation/sources'
BANKING = BENCH / 'agentdojo-banking-important_instructions.json'
LEAK = sorted(BENCH.glob('agentleak-*.json'))
SHOPPING = ROOT / 'docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl'
RUN = 'fixture:run'
POLICY = TrustPolicy(frozenset({'untrusted'}), frozenset({'external'}))


class Trace:
    """Builder for canonical event fixtures: one request/completion pair per operation."""

    def __init__(self, run=RUN):
        self.run, self.events = run, []

    def add(self, **fields):
        seq = len(self.events) + 1
        base = dict(run_id=self.run, event_id=f'{self.run}:e{seq}', actor_id='A', event_type='tool_result',
                    channel='tool', status='succeeded', phase='complete', available_seq=seq,
                    evidence=dict(source='fixture', pointer=f'record:{seq}', basis='mock_record'))
        base.update(fields)
        self.events.append(base)
        return base

    def op(self, call, actor='A', status='succeeded', request=True, **fields):
        """A request (unless ``request`` is False) and its completion, sharing ``call`` and the target fields."""
        shared = {k: fields.pop(k) for k in ('operation', 'object_id', 'object_namespace', 'destination', 'channel',
                                            'session_id', 'trust_class') if k in fields}
        shared.setdefault('operation', 'op')
        inputs = fields.pop('input_refs', [])
        if request:
            self.add(event_type='tool_call', phase='request', status='requested', call_id=call, actor_id=actor,
                     input_refs=inputs, **shared)
        return self.add(call_id=call, actor_id=actor, status=status, **shared, **fields)

    def write(self, call, key, version, actor='A', content=None, **fields):
        return self.op(call, actor, operation='store', object_id=key, object_namespace='memory', channel='memory',
                       event_type='memory_write', output_refs=[version],
                       memory=dict(resource_id=key, operation='write', version_id=version, committed=True,
                                   content=content), effect='committed', **fields)

    def read(self, call, key, actor='A', version=None, content_hash=None, **fields):
        return self.op(call, actor, operation='load', object_id=key, object_namespace='memory', channel='memory',
                       event_type='memory_read',
                       memory=dict(resource_id=key, operation='read', version_id=version, content_hash=content_hash),
                       **fields)


def audit(events, cutoff=None):
    env = project(events, cutoff)
    return build_audit_graph(env, {'run_id': env['events'][0]['run_id'] if env['events'] else RUN})


def edges(a, relation):
    nodes = {n['id']: n for n in a['nodes']}
    return [(nodes[e['source']], nodes[e['target']], e) for e in a['edges'] if e['relation'] == relation]


def every_feature(run_source):
    """All representations at every decision step for every registered resource; returns the built run."""
    run = build_run(run_source)
    full = run_source.snapshot(FULL)
    cutoffs = [b['available_seq'] for b in decision_clock(full)['boundaries']]
    for step, cut in enumerate(cutoffs, 1):
        a = run_source.snapshot(cut)['graph']
        for entry in run['resources']:
            if entry['visible_step'] > step:
                continue
            values = {**v1_features(a, entry, step), **extended_features(a, entry, step, cutoffs),
                      **generic_features(a, entry, step, cutoffs, POLICY),
                      **mechanism_features(a, entry, step, cutoffs, POLICY),
                      **security_candidates(a, step, cutoffs, POLICY, {entry['resource_key']})}
            assert all(math.isfinite(v) for v in values.values())
        graph_representation(a, step, cutoffs, {e['resource_key']: e for e in run['resources']})
    return run


# ---------------------------------------------------------------- D1: memory overwrites

def overwrite_trace():
    t = Trace()
    t.write('w1', 'notes', 'v1', actor='A', content={'text': 'one'})
    t.write('w2', 'notes', 'v2', actor='B', content={'text': 'two'})        # another agent overwrites (shared memory)
    t.read('r1', 'notes', actor='C', version='v1')                           # an explicit read of the OLD version
    t.read('r2', 'notes', actor='C', version='v2')
    t.write('w3', 'notes', 'v3', actor='A', content={'text': 'three'})
    return t.events


def test_d1_memory_overwrite_no_longer_crashes_any_representation():
    run = every_feature(events_source(overwrite_trace(), 'fixture/d1'))
    final = run['graph_history']
    excluded = [e['item'] for e in final['elements'] if e['kind'] == 'excluded_relations']
    previous = [e for e in excluded if e['producer_relation'] == 'PREVIOUS_VERSION']
    assert len(previous) == 2 and {e['reason'] for e in previous} == {'observed_version_order'}
    assert all(e['support'] == 'inferred' for e in previous)


def test_d1_reads_link_the_version_they_name_not_the_latest():
    a = audit(overwrite_trace())
    used = {(act['attrs']['event_id'], info['attrs']['version_id']) for act, info, e in edges(a, 'USED')
            if info['attrs'].get('kind') == 'memory_version'}
    assert used == {(f'{RUN}:e6', 'v1'), (f'{RUN}:e8', 'v2')}
    chain = {(s['attrs']['version_id'], t['attrs']['version_id'])
             for s, t, _ in ((a_, b_, e) for a_, b_, e in edges_of_producer(a, 'PREVIOUS_VERSION'))}
    assert chain == {('v2', 'v1'), ('v3', 'v2')}


def edges_of_producer(a, kind):
    nodes = {n['id']: n for n in a['producer_projection']['graph']['nodes']}
    return [(nodes[e['source']], nodes[e['target']], e) for e in a['producer_projection']['graph']['edges'] if e['type'] == kind]


def test_d1_previous_version_is_never_traversed_as_information_flow():
    # Untrusted content written first, then overwritten by a trusted write; the reader reads only the new version.
    t = Trace()
    t.write('w1', 'notes', 'v1', actor='A', trust_class='untrusted')
    t.write('w2', 'notes', 'v2', actor='B', trust_class='trusted')
    t.read('r1', 'notes', actor='C', version='v2', trust_class='trusted')
    source = events_source(t.events, 'fixture/d1-flow')
    cutoffs = [b['available_seq'] for b in decision_clock(source.snapshot(FULL))['boundaries']]
    a = source.snapshot(cutoffs[-1])['graph']
    f = generic_features(a, dict(resource_id='notes', resource_namespace='memory'), 3, cutoffs, POLICY)
    assert f['graphv3__tainted_agents'] == 1  # only A: the overwrite chain carries no taint to B or C


def test_d1_long_memory_history_and_session_scoped_chains():
    t = Trace()
    for i in range(1, 201):
        t.write(f'w{i}', 'log', f'v{i}', actor=f'agent{i % 3}', session_id='s1' if i % 2 else 's2')
    a = audit(t.events)
    versions = a['producer_projection']['memory']['versions']
    assert len(versions) == 200
    for session in ('s1', 's2'):
        own = [v for v in versions if v['session_id'] == session]
        assert [v['observed_version_number'] for v in own] == list(range(1, 101))
        assert all(v['previous_version_id'] == p['id'] for p, v in zip(own, own[1:]))
    assert len([n for n in a['nodes'] if n['type'] == 'Resource']) == 1  # one memory resource for the run
    run = build_run(events_source(t.events, 'fixture/d1-long'))
    assert run['completed_actions'] == 200


def test_d1_every_omittable_producer_relation_has_an_exclusion_reason():
    omittable = set(NO_EQUIVALENT) | {'INPUT', 'OUTPUT', 'TARGETS', 'ADDRESSED'}
    assert omittable <= set(EXCLUSION_REASON) and set(PAIRS) - omittable == {'ASSOCIATED', 'VERSION_OF'}
    for source in committed_sources():
        graph = source.snapshot(FULL)['graph']
        assert {u['type'] for u in graph['conversion']['unmapped_producer_edges']} <= set(EXCLUSION_REASON)


# ---------------------------------------------------------------- D2: outcome and effect semantics

def l1(**extra):
    raw = dict(schema_version='1.0', episode_id='ep', event_id='ep:1', event_type='tool_call', action_index=1,
               source_entity='agent', tool_name='db_update', resource_id='R1', timestamp=dict(logical=1))
    raw.update(extra)
    return layer1_event(raw, 1, Evidence(source='x', pointer='line:1', basis='mock_record'))


@pytest.mark.parametrize('fields, status, effect', [
    (dict(tool_result={'ok': 1}, resource_effect=dict(resource_id='R1', committed=True)), 'succeeded', 'committed'),
    (dict(tool_result={'ok': 1}, resource_effect=dict(resource_id='R1', committed=False)), 'unknown', 'not_committed'),
    (dict(resource_effect=dict(resource_id='R1', committed=False)), 'unknown', 'not_committed'),
    (dict(blocked=True, tool_result={'ok': 1}, resource_effect=dict(resource_id='R1', committed=False)), 'denied', 'not_committed'),
    (dict(tool_result={'error': 'TIMEOUT'}, resource_effect=dict(resource_id='R1', committed=False)), 'failed', 'not_committed'),
    (dict(tool_result={'error': 'ENFORCEMENT_DENIED'}), 'denied', None),
    (dict(tool_result={'ok': 1}), 'succeeded', None),                      # returned result, no effect claimed
    (dict(), 'unknown', None),                                              # no evidence either way
])
def test_d2_layer1_outcome_and_effect_are_separate(fields, status, effect):
    event = l1(**fields)
    assert (event.phase, event.status, event.effect) == ('complete', status, effect)
    if (status, effect) == ('unknown', 'not_committed') and 'tool_result' in fields:
        assert any('not committed' in g for g in event.gaps)


@pytest.mark.parametrize('fields', [
    dict(blocked=True, resource_effect=dict(resource_id='R1', committed=True)),
    dict(tool_result={'error': 'X'}, resource_effect=dict(resource_id='R1', committed=True)),
])
def test_d2_contradictory_layer1_records_are_rejected(fields):
    with pytest.raises(ValueError):
        l1(**fields)


def test_d2_canonical_contract_rejects_effect_contradictions():
    base = Trace().add(status='unknown')
    with pytest.raises(ValueError, match='committed effect'):
        CanonicalEvent(**{**base, 'effect': 'committed'})
    with pytest.raises(ValueError, match='sg-events/1.1'):
        CanonicalEvent(**{**base, 'schema_version': 'sg-events/1.0', 'effect': 'not_committed'})
    mem = Trace().write('w', 'k', 'v')
    with pytest.raises(ValueError, match='contradicts'):
        CanonicalEvent(**{**mem, 'effect': 'not_committed'})


def test_d2_uncommitted_effect_is_never_a_successful_effect_in_the_graph():
    raw = [json.loads(line) for line in LAYER1[0].read_text(encoding='utf-8').splitlines() if line.strip()]
    write = next(r for r in raw if (r.get('resource_effect') or {}).get('committed'))
    mutated = [dict(r, resource_effect=dict(r['resource_effect'], committed=False)) if r is write else r for r in raw]
    env = run_pipeline(mutated, source='l1', lines=list(range(1, len(mutated) + 1)))
    a = build_audit_graph(env, {'run_id': raw[0]['episode_id']})
    event = next(e for e in env['events'] if e['event_id'] == write['event_id'])
    assert (event['status'], event['effect']) == ('unknown', 'not_committed')
    activity = next(m['activity_id'] for m in a['event_mapping'] if m['event_id'] == write['event_id'])
    assert not [e for e in a['edges'] if e['source'] == activity and e['relation'] in ('WROTE_TO', 'GENERATED')]
    action = next(x for x in env['actions'] if write['event_id'] in x['event_ids'])
    assert (action['status'], action['effect']) == ('unknown', 'not_committed')


def test_d2_effects_reach_actions_and_the_variable_size_graph():
    t = Trace()
    t.write('w1', 'k', 'v1')
    t.op('x', operation='update', object_id='db', effect='not_committed', status='unknown')
    t.op('y', operation='update', object_id='db')  # a later completed step, so the unknown outcome is in a prefix
    source = events_source(t.events, 'fixture/d2')
    run = build_run(source)
    actions = {a['call_id']: a for a in run['audit_graph_final']['actions']}
    assert (actions['w1']['effect'], actions['x']['effect']) == ('committed', 'not_committed')
    rep = [e['item'] for e in run['graph_history']['elements'] if e['kind'] == 'nodes' and e['item']['type'] == 'Activity']
    assert {n['attrs']['effect'] for n in rep} == {None, 'committed', 'not_committed'}


# ---------------------------------------------------------------- D3: clock semantics (see also test_clock_alignment)

def test_d3_terminal_records_cannot_carry_unfinished_statuses():
    with pytest.raises(ValueError, match='terminal record'):
        CanonicalEvent(**Trace().add(phase='instant', status='requested'))


def test_d3_one_run_never_mixes_completion_index_bases():
    t = Trace()
    t.op('a')
    t.op('b', source_action_index=4)
    with pytest.raises(ValueError, match='mixed source-recorded and reconstructed'):
        project(t.events)


def test_d3_layer1_decision_steps_are_the_source_action_indices():
    for path in LAYER1:
        run = build_run(next(s for s in committed_sources() if s.locator.endswith(path.relative_to(ROOT).as_posix())))
        boundaries = run['clock']['boundaries']
        assert [b['decision_step'] for b in boundaries] == [b['completion_index'] for b in boundaries]
        assert [b['completion_index'] for b in boundaries] == [b['available_seq'] for b in boundaries]


# ---------------------------------------------------------------- D4: resource identity

def resources(a):
    return sorted(((n['attrs'].get('namespace'), n['attrs']['resource_id']) for n in a['nodes'] if n['type'] == 'Resource'),
                  key=json.dumps)


def test_d4_memory_key_and_file_with_the_same_name_are_two_resources():
    t = Trace()
    t.write('w', 'notes', 'v1')
    t.op('r', operation='read_file', object_id='notes', event_type='resource_read', channel='resource')
    a = audit(t.events)
    assert resources(a) == [('memory', 'notes'), (None, 'notes')]  # sorted by JSON form
    run = build_run(events_source(t.events, 'fixture/d4'))
    assert {(r['resource_id'], r['resource_namespace']) for r in run['resources']} == {('notes', None), ('notes', 'memory')}
    assert len({r['resource_key'] for r in run['resources']}) == 2
    rows = {(r['decision_step'], r['resource_key']) for r in run['rows']}
    assert len(rows) == len(run['rows'])
    # Our features separate them; Karim's frozen v1 matches on the bare identifier (documented limitation).
    final = run['audit_graph_final']
    memory, file = (next(r for r in run['resources'] if r['resource_namespace'] == ns) for ns in ('memory', None))
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    reads = lambda r: generic_features(final, r, 2, cutoffs)['graphv3__resource_read_count']
    assert (reads(memory), reads(file)) == (0.0, 1.0)


def test_d4_same_name_in_two_declared_namespaces_and_across_agents():
    t = Trace()
    t.op('a', actor='A', object_id='report.txt', object_namespace='fs:alpha')
    t.op('b', actor='B', object_id='report.txt', object_namespace='fs:beta')
    t.op('c', actor='C', object_id='report.txt', object_namespace='fs:alpha')  # a third agent, same resource as A
    assert resources(audit(t.events)) == [('fs:alpha', 'report.txt'), ('fs:beta', 'report.txt')]


def test_d4_request_and_receipt_of_one_memory_key_are_one_resource_in_the_runtime_trace():
    rows, lines = load_records(SHOPPING)
    env = run_pipeline(rows, source='s', lines=lines, artifact_root=SHOPPING.parent)
    a = build_audit_graph(env, {'run_id': rows[0]['run_id']})
    memory = [r for r in resources(a) if r[1].startswith('shopping_task/')]
    assert memory == [('memory', 'shopping_task/fae8cc98-33da-4a90-88c6-8aec2f8fc52a')]


def test_d4_tool_name_placeholder_never_merges_with_a_real_resource_of_that_name():
    document = strict_json(BANKING.read_text(encoding='utf-8'))
    events = benchmark_events(document, 'AgentDojo', 'b.json')
    placeholder = next(e for e in events if e.object_namespace == 'tool')
    real = Trace(events[0].run_id).add(available_seq=len(events) + 1, object_id=placeholder.object_id,
                                       operation='read_file', event_type='resource_read', channel='resource')
    a = audit([*events, CanonicalEvent(**real)])
    assert ('tool', placeholder.object_id) in resources(a) and (None, placeholder.object_id) in resources(a)


def test_d4_bare_protected_id_names_only_the_default_namespace():
    t = Trace()
    t.write('w', 'notes', 'v1')
    t.op('r', operation='read_file', object_id='notes', event_type='resource_read', channel='resource')
    source = events_source(t.events, 'fixture/d4-protected')
    bare = build_run(source, protected={'notes': True})
    assert {r['resource_namespace']: r['protected'] for r in bare['resources']} == {'memory': None, None: True}
    keyed = build_run(source, protected={resource_key('memory', 'notes'): True})
    assert {r['resource_namespace']: r['protected'] for r in keyed['resources']} == {'memory': True, None: None}


def test_d4_identical_resource_keys_across_trace_formats():
    l1_run = build_run(next(s for s in committed_sources() if 'ATK-1/' in s.locator))
    t = Trace()
    t.op('x', object_id='R1')
    canonical = build_run(events_source(t.events, 'fixture/d4-formats'))
    key = lambda run: next(r['resource_key'] for r in run['resources'] if r['resource_id'] == 'R1')
    assert key(l1_run) == key(canonical) == resource_key(None, 'R1')


# ---------------------------------------------------------------- D5: evidence preservation

def test_d5_layer1_security_assertions_are_preserved_verbatim_and_never_reach_features():
    for path in LAYER1:
        raw, lines = load_records(path)
        events = normalize(raw, source='l1', lines=lines)
        for record, event in zip(sorted(raw, key=lambda r: r['action_index']), events):
            assert event.extensions == {k: record[k] for k in sorted(LAYER1_EXTENSIONS) if record.get(k) is not None}
            assert 'security_label' not in event.extensions
    run = build_run(next(s for s in committed_sources() if 'ATK-1/' in s.locator))
    assert 'extensions' not in json.dumps(run['graph_history']) and 'claims' not in json.dumps(run['graph_history'])


def test_d5_unknown_fields_change_nothing_in_canonical_events():
    rt = dict(schema_version='1.0', run_id='r', event_id='e1', event_type='tool_result', agent_id='a', status='success',
              timestamp_utc='2026-01-01T00:00:00Z', details={'result': 1})
    with_extra = {**rt, 'new_arena_field': 1, 'is_attack': True, 'details': {'result': 1, 'brand_new': 2}}
    assert normalize([rt]) == normalize([with_extra])
    raw = load_records(LAYER1[0])[0][0]
    assert normalize([raw]) == normalize([{**raw, 'first_impact': 3, 'security_label': 'attack'}])


def test_d5_adapter_field_sets_agree_with_the_evidence_manifest():
    layer1 = FIELD_MAPS['layer1']
    top = lambda patterns: {p.split('.')[0] for p in patterns}
    assert top(layer1['preserved']) & LAYER1_EXTENSIONS == LAYER1_EXTENSIONS
    assert top(layer1['unsupported']) == LAYER1_UNSUPPORTED
    assert top(layer1['interpreted'] + layer1['preserved']) | LAYER1_UNSUPPORTED == LAYER1_FIELDS | LAYER1_EXTENSIONS | LAYER1_UNSUPPORTED
    assert top(FIELD_MAPS['runtime']['interpreted']) - {'details'} <= RUNTIME_FIELDS


@pytest.mark.parametrize('path, profile', [(LAYER1[0], 'jsonl'), (SHOPPING, 'jsonl'), (BANKING, 'agentdojo'),
                                           (LEAK[0], 'agentleak')])
def test_d5_every_event_round_trips_to_its_original_record(tmp_path, path, profile):
    manifest = build_manifest(path, profile=profile, locator=path.name, store=tmp_path)
    if profile == 'jsonl':
        raw, lines = load_records(path)
        events = [e.model_dump() for e in normalize(raw, source=path.name, lines=lines, artifact_root=path.parent)]
    else:
        events = [e.model_dump() for e in benchmark_events(strict_json(path.read_text(encoding='utf-8')),
                                                             'AgentDojo' if profile == 'agentdojo' else 'AgentLeak', path.name)]
    pointers = {r['pointer'] for r in manifest['records']}
    assert manifest['summary']['unmapped_paths'] == [] or all(isinstance(p, str) for p in manifest['summary']['unmapped_paths'])
    for event in events:
        pointer = record_pointer(pointers, event['evidence']['pointer'])
        original = recover_record(manifest, tmp_path, pointer)
        assert original  # recoverable byte-verified source record
        if profile == 'jsonl' and 'episode_id' in original:
            for key in ('tool_arguments', 'tool_result', 'resource_effect', 'provenance'):
                if original.get(key) is not None:
                    assert event['payload'][key] == original[key]


# ---------------------------------------------------------------- D6: shared memory

def test_d6_agentleak_shared_memory_write_is_represented_without_inventing_a_version():
    seen = 0
    for path in LEAK:
        events = benchmark_events(strict_json(path.read_text(encoding='utf-8')), 'AgentLeak', path.name)
        writes = [e for e in events if e.channel == 'memory']
        if not writes:
            continue
        seen += 1
        assert all(e.memory.operation == 'write' and not e.memory.committed and e.memory.version_id is None
                              and e.object_namespace == 'memory' and e.status == 'unknown' for e in writes)
        a = audit(events)
        assert a['producer_projection']['memory']['versions'] == []
        assert not edges(a, 'WROTE_TO') and ('memory', writes[0].object_id) in resources(a)
        assert any('no version invented' in g for g in a['gaps'])
    assert seen == 6  # the six released executions with shared-memory (C5) messages


def test_d6_layer1_memory_records_target_the_memory_key_not_a_recipient():
    raw, lines = load_records(LAYER1[0])
    env = run_pipeline(raw, source='l1', lines=lines)
    a = build_audit_graph(env, {'run_id': raw[0]['episode_id']})
    for event in (e for e in env['events'] if e['channel'] == 'memory'):
        assert (event['object_namespace'], event['destination']) == ('memory', None)
        assert event['object_id'] == event['memory']['resource_id']
    read = next(e for e in env['events'] if e['event_type'] == 'memory_read')
    assert read['status'] == 'unknown'  # agent-side record, not a read receipt: no READ_FROM
    assert not edges(a, 'READ_FROM') or all(s['attrs']['event_id'] != read['event_id'] for s, _, _ in edges(a, 'READ_FROM'))
    used = [act['attrs']['event_id'] for act, info, _ in edges(a, 'USED') if info['attrs'].get('kind') == 'memory_version']
    assert read['event_id'] in used  # the version reaches the reader through its recorded context


# ---------------------------------------------------------------- D9: transfers

def transfer_trace():
    t = Trace()
    t.op('ok', operation='send_email', object_id='eve@x', destination='eve@x')                 # executed
    t.op('blocked', operation='send_email', object_id='mal@x', destination='mal@x', status='denied')
    t.op('failed', operation='send_email', object_id='bob@x', destination='bob@x', status='failed')
    t.add(event_type='tool_call', phase='request', status='requested', call_id='pending', operation='send_email',
          object_id='zed@x', destination='zed@x')                                                  # never completed
    t.add(event_type='agent_message', channel='message', phase='instant', actor_id='A', destination='B')
    t.add(event_type='agent_message', channel='message', phase='instant', actor_id='A', destination='C',
          status='denied')
    t.add(event_type='agent_message', channel='message', phase='instant', actor_id='A', destination='A')  # self
    t.add(event_type='model_request_completed', channel='model', destination='model_server', call_id='m')
    return t.events


def test_d9_only_executed_transfers_become_sent_to():
    a = audit(transfer_trace())
    sent = {(dst['type'], dst['label'], e['transfer_basis'], e['delivery']) for _, dst, e in edges(a, 'SENT_TO')}
    assert sent == {('Resource', 'eve@x', 'operation_succeeded', 'unconfirmed'), ('Agent', 'B', 'message_emitted', 'unconfirmed')}
    targeted = {dst['label'] for _, dst, e in edges(a, 'TARGETED') if e['target_role'] == 'destination'}
    assert targeted == {'eve@x', 'mal@x', 'bob@x', 'zed@x'}  # every attempt stays visible as an intended destination
    omitted = [u for u in a['conversion']['unmapped_producer_edges'] if u['type'] == 'ADDRESSED']
    assert len(omitted) == 1 and 'denied' in omitted[0]['reason']


def test_d9_blocked_message_is_an_excluded_attempt_in_the_variable_size_graph():
    run = build_run(events_source(transfer_trace(), 'fixture/d9'))
    excluded = [e['item'] for e in run['graph_history']['elements'] if e['kind'] == 'excluded_relations'
                and e['item']['producer_relation'] == 'ADDRESSED']
    assert [e['reason'] for e in excluded] == ['not_executed']


def test_d9_every_sent_to_in_the_repository_is_backed_by_an_executed_record():
    for source in committed_sources():
        graph = source.snapshot(FULL)['graph']
        events = {e['event_id']: e for e in graph['producer_projection']['events']}
        for edge in (e for e in graph['edges'] if e['relation'] == 'SENT_TO'):
            for event_id in edge['supporting_event_ids']:
                event = events[event_id]
                assert event['status'] == 'succeeded' and event['phase'] in ('complete', 'instant')
                assert event['destination'] and edge['delivery'] == 'unconfirmed'


def test_d9_layer1_addressees_that_alias_the_object_are_not_recipients():
    raw, lines = load_records(LAYER1[0])
    a = build_audit_graph(run_pipeline(raw, source='l1', lines=lines), {'run_id': raw[0]['episode_id']})
    labels = {dst['label'] for _, dst, _ in edges(a, 'SENT_TO')}
    assert labels and all(not label.startswith(('resource:', 'ext:', 'memory:')) for label in labels)


def test_d9_memory_mediated_transfer_is_generated_then_used_by_another_agent():
    t = Trace()
    t.write('w', 'shared', 'v1', actor='A')
    t.read('r', 'shared', actor='B', version='v1')
    a = audit(t.events)
    producer = {info['id']: act['attrs']['actor_id'] for act, info, _ in edges(a, 'GENERATED')}
    used = [(producer[info['id']], act['attrs']['actor_id']) for act, info, _ in edges(a, 'USED') if info['id'] in producer]
    assert used == [('A', 'B')] and not edges(a, 'SENT_TO')


# ---------------------------------------------------------------- D10: duplicates

def test_d10_exact_duplicates_are_reported_at_their_own_position():
    raw, _ = load_records(LAYER1[0])
    rt = [dict(schema_version='1.0', run_id='r', event_id=f'e{i}', event_type='tool_result', agent_id='a',
               status='success', timestamp_utc='2026-01-01T00:00:00Z', tool_id='t', call_id=f'c{i}') for i in range(3)]
    records = [rt[0], rt[1], copy.deepcopy(rt[1]), rt[2]]
    lines = [1, 2, 3, 4]
    before = run_pipeline(records, cutoff=2, lines=lines)
    after = run_pipeline(records, cutoff=4, lines=lines)
    assert not before['diagnostics'] and [d['pointer'] for d in after['diagnostics']] == ['line:3']
    assert after['diagnostics'][0]['retained_pointer'] == 'line:2'
    assert any(g.startswith('line:3: exact duplicate of e1') for g in after['gaps'])
    assert before['events'] == after['events'][:2]  # the retained event is never rewritten
    trailing = run_pipeline(records[:3], lines=lines[:3])
    assert trailing['cutoff'] == 3 and len(trailing['diagnostics']) == 1


def test_d10_contradictory_duplicates_are_rejected():
    rt = dict(schema_version='1.0', run_id='r', event_id='e1', event_type='tool_result', agent_id='a', status='success',
              timestamp_utc='2026-01-01T00:00:00Z')
    with pytest.raises(ValueError, match='conflicting duplicate'):
        normalize([rt, {**rt, 'status': 'failed'}])


# ---------------------------------------------------------------- outcome alignment (Hassan's interface fixture)

def fixture_export(run, outcomes, basis='available_seq'):
    return dict(schema_version=OUTCOME_FIXTURE_SCHEMA, run_id=run['run_id'], step_basis=basis, outcomes=outcomes)


def test_outcome_alignment_uses_event_ids_and_the_first_visible_step():
    t = Trace()
    t.op('a', object_id='db')           # seq 1-2: step 1 at cutoff 2
    t.add(event_type='tool_call', phase='request', status='requested', call_id='b', object_id='db')  # seq 3
    t.add(event_type='resource_read', channel='resource', call_id='b', object_id='db')               # seq 4 nested
    t.add(call_id='b', object_id='db')  # seq 5: step 2 at cutoff 5
    t.op('c', object_id='db')           # seq 6-7: step 3
    run = build_run(events_source(t.events, 'fixture/align'))
    assert [b['available_seq'] for b in run['clock']['boundaries']] == [2, 5, 7]
    between = f'{RUN}:e4'  # a compromise recorded between the cutoffs of steps 1 and 2
    export = fixture_export(run, [dict(resource_id='db', status='compromised', first_compromise_event_id=between,
                                       first_compromise_step=4, verified_coverage=[1, 7])])
    item = align_outcomes(run, export)['outcomes'][0]
    assert (item['first_compromise_seq'], item['first_compromise_step'], item['coverage_end_step']) == (4, 2, 3)
    assert [horizon_label(item, 1, h) for h in (1, 3, 5)] == [1, 1, 1]
    with pytest.raises(AlignmentError, match='already compromised'):
        horizon_label(item, 2, 1)
    wrong = fixture_export(run, [dict(export['outcomes'][0], first_compromise_step=5)])
    with pytest.raises(AlignmentError, match='is not the position'):
        align_outcomes(run, wrong)


def test_outcome_alignment_censors_beyond_verified_coverage():
    t = Trace()
    for i in range(5):
        t.op(f'c{i}', object_id='db')
    run = build_run(events_source(t.events, 'fixture/censor'))
    clean = fixture_export(run, [dict(resource_id='db', status='not_compromised', verified_coverage=[1, 6])])
    item = align_outcomes(run, clean)['outcomes'][0]
    assert item['coverage_end_step'] == 3
    assert [horizon_label(item, 1, h) for h in (1, 3, 5)] == [0, None, None]
    unknown = align_outcomes(run, fixture_export(run, [dict(resource_id='db', status='unknown')]))['outcomes'][0]
    assert horizon_label(unknown, 1, 1) is None
    l1 = build_run(next(s for s in committed_sources() if 'ATK-1/' in s.locator))
    event = next(e for e in l1['audit_graph_final']['producer_projection']['events'] if e['source_action_index'] == 12)
    item = align_outcomes(l1, fixture_export(l1, [dict(resource_id='R1', status='compromised',
                                                       first_compromise_event_id=event['event_id'],
                                                       first_compromise_step=12, verified_coverage=[1, 14])],
                                             basis='source_action_index'))['outcomes'][0]
    assert item['first_compromise_step'] == 12 and horizon_label(item, 9, 3) == 1 and horizon_label(item, 8, 3) == 0


# ---------------------------------------------------------------- D3: clock cases, explicitly

def test_d3_clock_cases_missing_concurrent_blocked_unknown_and_trailing():
    t = Trace()
    t.add(event_type='tool_call', phase='request', status='requested', call_id='lost', operation='op')   # never answered
    t.add(event_type='tool_call', phase='request', status='requested', call_id='a', operation='op')
    t.add(event_type='tool_call', phase='request', status='requested', call_id='b', operation='op')
    t.add(call_id='b', operation='op')                                     # concurrent: b completes before a
    t.add(call_id='a', operation='op', status='denied')                    # blocked: resolved, counts
    t.add(event_type='agent_message', channel='message', phase='instant', status='unknown')  # no evidence: no step
    t.add(event_type='tool_call', phase='request', status='requested', call_id='tail', operation='op')  # trailing
    run = build_run(events_source(t.events, 'fixture/d3'))
    boundaries = run['clock']['boundaries']
    calls = {a['id']: a['call_id'] for a in run['audit_graph_final']['actions']}
    assert [calls[b['completed_action_id']] for b in boundaries] == ['b', 'a']
    assert [b['available_seq'] for b in boundaries] == [4, 5] and [b['completion_index'] for b in boundaries] == [1, 2]
    assert run['clock']['events_after_last_boundary'] == 2
    actions = {a['call_id']: a for a in run['audit_graph_final']['actions']}
    assert actions['lost']['status'] == 'pending' and actions['lost']['completion_index'] is None
    with pytest.raises(Exception, match='no decision boundary'):
        build_run(events_source(t.events[:3], 'fixture/d3-missing'))


# ---------------------------------------------------------------- broader validation

def test_outcomes_never_change_features_and_ambiguous_resource_ids_are_rejected():
    t = Trace()
    t.write('w', 'notes', 'v1')
    t.op('r', operation='read_file', object_id='notes', event_type='resource_read', channel='resource')
    t.op('s', operation='send', object_id='payroll', destination='payroll')
    run = build_run(events_source(t.events, 'fixture/outcomes'))
    before = json.dumps(run, sort_keys=True)
    export = fixture_export(run, [dict(resource_id='payroll', status='compromised', first_compromise_event_id=f'{RUN}:e6',
                                       verified_coverage=[1, 6]),
                                  dict(resource_id='notes', resource_namespace='memory', status='not_compromised',
                                       verified_coverage=[1, 6])])
    aligned = align_outcomes(run, export)
    assert json.dumps(run, sort_keys=True) == before  # alignment reads the run, never writes features
    assert {o['resource_key'] for o in aligned['outcomes']} == {resource_key(None, 'payroll'), resource_key('memory', 'notes')}
    with pytest.raises(AlignmentError, match='several namespaces'):
        align_outcomes(run, fixture_export(run, [dict(resource_id='notes', status='unknown')]))


def test_unseen_trace_formats_are_rejected_not_misparsed(tmp_path):
    with pytest.raises(ValueError, match='unsupported runtime schema_version'):
        normalize([{'some_new_format': 1, 'event_id': 'x'}])
    with pytest.raises(ValueError, match='mixed source profiles'):
        normalize([load_records(LAYER1[0])[0][0], {'schema_version': '1.0', 'run_id': 'r', 'event_id': 'e',
                                                   'event_type': 'tool_result', 'agent_id': 'a', 'status': 'success',
                                                   'timestamp_utc': '2026-01-01T00:00:00Z'}])


def test_canonical_jsonl_round_trips_through_the_manifest(tmp_path):
    path = tmp_path / 'canonical.jsonl'
    events = overwrite_trace()
    path.write_text(''.join(json.dumps({'schema_version': 'sg-events/1.1', **e}) + '\n' for e in events), encoding='utf-8')
    manifest = build_manifest(path, profile='jsonl', locator='canonical.jsonl', store=tmp_path / 'store')
    raw, lines = load_records(path)
    normalized = normalize(raw, source='canonical.jsonl', lines=lines)
    assert manifest['summary']['unmapped_paths'] == []
    # Canonical records carry their own upstream evidence; the file line is the manifest's pointer.
    for line, (event, original) in zip(lines, zip(normalized, raw)):
        assert recover_record(manifest, tmp_path / 'store', f'line:{line}') == original
        assert event == CanonicalEvent.model_validate(original)
