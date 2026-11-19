"""M3+M4: action/memory integration and evidence-supported relations.

Fixtures are read only. Synthetic canonical events go through Leen's ``project()``.
"""
import copy
import hashlib
from pathlib import Path

import pytest

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.normalization import load_records, strict_json
from integration.normalization_pipeline import project, run_pipeline
from provenance.conversion import RELATION_TYPES, build_audit_graph, dumps
from test_conversion import ROOT, RUNTIME_STREAMS, SHOPPING, envelope, run_id

LAYER1 = sorted((ROOT / 'provenance/canonical_validation/inputs').glob('*/trace.jsonl'))
BENCHMARKS = sorted((ROOT / 'event_normalization/benchmark_validation/sources').glob('agent*.json'))
BLOCKED = {'DELETED', 'PRECEDES', 'CAN_REACH'}  # SENT_TO implemented since m5/1 (D9)


def shopping(k):
    env = envelope(SHOPPING, k)
    return env, build_audit_graph(env, {'run_id': run_id(SHOPPING)})


def layer1(path):
    rows, lines = load_records(path)
    env = run_pipeline(rows, source=path.relative_to(ROOT).as_posix(), lines=lines, artifact_root=path.parent)
    return env, build_audit_graph(env, {'run_id': rows[0]['episode_id']})


def benchmark(path, cutoff=None):
    name = 'AgentDojo' if 'agentdojo' in path.name else 'AgentLeak'
    events = benchmark_events(strict_json(path.read_text(encoding='utf-8')), name, path.name, cutoff)
    env = project(events, cutoff)
    return env, build_audit_graph(env, {'run_id': events[0].run_id})


def event_at(env, seq):
    return next(e for e in env['events'] if e['available_seq'] == seq)


def activity(audit, event_id):
    return next(m['activity_id'] for m in audit['event_mapping'] if m['event_id'] == event_id)


def edges(audit, relation, **match):
    return [e for e in audit['edges'] if e['relation'] == relation and all(e[k] == v for k, v in match.items())]


def all_audits():
    for path in RUNTIME_STREAMS:
        rows, _ = load_records(path)
        env = envelope(path, len(rows))
        yield env, build_audit_graph(env, {'run_id': run_id(path)})
    for path in LAYER1:
        yield layer1(path)
    for path in BENCHMARKS:
        yield benchmark(path)


# --- relations: direction, evidence, no fabrication ---------------------------------

def test_every_relation_direction_and_evidence_across_all_fixtures():
    seen = set()
    for env, audit in all_audits():
        nodes = {n['id']: n for n in audit['nodes']}
        events = {e['event_id']: e for e in env['events']}
        origins = {e['id']: e for e in env['graph']['edges']}
        for edge in audit['edges']:
            seen.add(edge['relation'])
            src_ok, dst_ok = RELATION_TYPES[edge['relation']]
            assert nodes[edge['source']]['type'] in src_ok and nodes[edge['target']]['type'] in dst_ok
            assert edge['canonical_evidence'] == [events[i]['evidence'] for i in edge['supporting_event_ids']]
            primary = origins[edge['origin_edge_ids'][0]]
            assert (edge['support'], edge['role'], edge['evidence']) == \
                (primary['support'], primary['attrs']['role'], primary['evidence'])
    # SENT_TO since m5/1 (D9): executed sends in the runtime, Layer-1 and AgentDojo fixtures.
    assert seen == {'ACTED_BY', 'USED', 'GENERATED', 'READ_FROM', 'WROTE_TO', 'TARGETED', 'HAS_VERSION', 'SENT_TO'}


def test_blocked_relations_and_inferred_producer_edges_never_emitted():
    for env, audit in all_audits():
        assert not [e for e in audit['edges'] if e['relation'] in BLOCKED]
        assert all(e['support'] == 'observed' for e in audit['edges'])
        omitted = {u['id']: u for u in audit['conversion']['unmapped_producer_edges']}
        for edge in env['graph']['edges']:
            if edge['type'] in {'DERIVED', 'ORDERED', 'PREVIOUS_VERSION'} or \
                    edge['attrs']['role'] == 'recorded_call_arguments':
                assert omitted[edge['id']]['reason']


def test_no_targeted_or_read_from_on_tool_name_fallback():
    for env, audit in all_audits():
        events = {e['event_id']: e for e in env['events']}
        nodes = {n['id']: n for n in audit['nodes']}
        for edge in edges(audit, 'TARGETED') + edges(audit, 'READ_FROM'):
            event = events[edge['supporting_event_ids'][0]]
            assert nodes[edge['target']]['attrs']['resource_id'] not in {event['tool_id'], event['operation']}
    # AgentDojo: TARGETED only to resources a call's recorded arguments name; other calls stay placeholders.
    for path in BENCHMARKS:
        if 'agentdojo' in path.name:
            env, audit = benchmark(path)
            calls = [e for e in env['events'] if e['channel'] == 'tool']
            named = {e['object_id'] for e in calls if e['object_id'] != e['operation']}
            nodes = {n['id']: n for n in audit['nodes']}
            assert {nodes[e['target']]['attrs']['resource_id'] for e in edges(audit, 'TARGETED')} == named
            fallback = [n for n in audit['nodes'] if n['type'] == 'Resource' and n['attrs']['resource_id'] not in named]
            assert all(n['identity_basis'] == ['tool_name_fallback'] for n in fallback)
            assert not edges(audit, 'READ_FROM') and not edges(audit, 'WROTE_TO')  # no receipts in these runs


# --- memory versions and historical reads -------------------------------------------

def test_committed_memory_write_generates_version_and_writes_resource():
    env, audit = shopping(17)
    write = event_at(env, 17)
    act = activity(audit, write['event_id'])
    version = env['memory']['versions'][0]
    (generated,) = edges(audit, 'GENERATED', source=act, target=version['id'])
    (wrote,) = edges(audit, 'WROTE_TO', source=act)
    (has_version,) = edges(audit, 'HAS_VERSION', target=version['id'])
    assert wrote['target'] == has_version['source'] and wrote['write_basis'] == 'committed_memory_write'
    assert has_version['version_basis'] == 'observed_write_id'
    info = next(n for n in audit['nodes'] if n['id'] == version['id'])
    assert info['attrs']['backend_version_number'] is None and info['attrs']['version_basis'] == 'observed_write_id'
    assert generated['supporting_event_ids'] == [write['event_id']]


def test_historical_read_uses_old_version_with_match_basis():
    env, audit = shopping(30)
    read = event_at(env, 30)
    act = activity(audit, read['event_id'])
    (used,) = edges(audit, 'USED', source=act)
    assert used['target'] == env['memory']['versions'][0]['id']
    assert used['match_basis'] == 'unique_content_match'
    (read_from,) = edges(audit, 'READ_FROM', source=act)
    (wrote,) = edges(audit, 'WROTE_TO')
    assert read_from['target'] == wrote['target']


def canonical(seq, kind, **fields):
    base = dict(schema_version='sg-events/1.0', run_id='r', event_id=f'e{seq}', actor_id='a', event_type=kind,
                channel='memory', status='succeeded', phase='complete', available_seq=seq, session_id='s',
                object_id='m', operation=kind, evidence=dict(source='synthetic', pointer=f'line:{seq}',
                                                             basis='mock_record'))
    return {**base, **fields}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write(seq, version_id, content):
    return canonical(seq, 'memory_write', memory=dict(resource_id='m', operation='write', version_id=version_id,
                                                      content_hash=sha(content), content=content, committed=True))


def read(seq, version_id=None, content=None):
    return canonical(seq, 'memory_read', memory=dict(resource_id='m', operation='read', version_id=version_id,
                                                     content_hash=sha(content) if content else None))


def test_explicit_old_version_read_links_v1_not_latest():
    env = project([write(1, 'v1', 'a'), write(2, 'v2', 'b'), read(3, 'v1', 'a')])
    audit = build_audit_graph(env, {'run_id': 'r'})
    v1 = next(v['id'] for v in env['memory']['versions'] if v['version_id'] == 'v1')
    (used,) = edges(audit, 'USED')
    assert used['target'] == v1 and used['match_basis'] == 'explicit_revision'
    assert {e['version_basis'] for e in edges(audit, 'HAS_VERSION')} == {'source_revision'}
    assert len(edges(audit, 'READ_FROM')) == 1 and len(edges(audit, 'WROTE_TO')) == 2


def test_ambiguous_content_read_gets_no_used_edge():
    env = project([write(1, None, 'same'), write(2, None, 'same'), read(3, None, 'same')])
    audit = build_audit_graph(env, {'run_id': 'r'})
    assert not edges(audit, 'USED')
    assert len(edges(audit, 'READ_FROM')) == 1
    assert any('read version unresolved' in g for g in audit['gaps'])


def test_failed_memory_write_creates_no_version_or_write():
    failed = canonical(1, 'memory_write', status='failed',
                       memory=dict(resource_id='m', operation='write', content_hash=sha('x'), committed=False))
    audit = build_audit_graph(project([failed]), {'run_id': 'r'})
    assert not edges(audit, 'WROTE_TO') and not edges(audit, 'GENERATED') and not edges(audit, 'HAS_VERSION')
    assert len(edges(audit, 'TARGETED')) == 1


# --- failed / denied / pending operations -------------------------------------------

@pytest.mark.parametrize('event', [
    canonical(1, 'memory_read', status='failed', memory=dict(resource_id='m', operation='read')),
    canonical(1, 'resource_read', channel='resource', status='denied', object_id='doc'),
    canonical(1, 'resource_read', channel='resource', status='requested', phase='request', object_id='doc'),
])
def test_unsuccessful_read_receipt_targets_but_never_reads(event):
    audit = build_audit_graph(project([event]), {'run_id': 'r'})
    assert len(edges(audit, 'TARGETED')) == 1
    assert not edges(audit, 'READ_FROM') and not edges(audit, 'USED')

def test_started_and_uncommitted_resource_writes_have_no_write_edge():
    env, audit = shopping(37)
    started, done = event_at(env, 36), event_at(env, 37)
    assert not edges(audit, 'GENERATED', source=activity(audit, started['event_id']))
    reasons = {u['reason'] for u in audit['conversion']['unmapped_producer_edges'] if u['type'] == 'OUTPUT'}
    assert 'output recorded on a started event; no success evidence' in reasons
    assert not [e for e in edges(audit, 'WROTE_TO') if done['event_id'] in e['supporting_event_ids']]
    assert any(done['event_id'] in g and 'no normalized committed effect' in g for g in audit['gaps'])


def test_resource_read_receipt_reads_recorded_resource():
    env, audit = shopping(43)
    (read_from,) = edges(audit, 'READ_FROM', source=activity(audit, event_at(env, 43)['event_id']))
    resource = next(n for n in audit['nodes'] if n['id'] == read_from['target'])
    assert resource['attrs']['resource_id'] == 'shopping_list.json'
    assert resource['identity_basis'] == ['recorded_target']


def test_denied_operation_targets_but_neither_reads_nor_generates():
    path = next(p for p in RUNTIME_STREAMS if 'framework-comparison' in p.as_posix())
    rows, _ = load_records(path)
    env = envelope(path, len(rows))
    audit = build_audit_graph(env, {'run_id': run_id(path)})
    denied = [e for e in env['events'] if e['status'] == 'denied']
    assert denied
    for event in denied:
        act = activity(audit, event['event_id'])
        assert edges(audit, 'TARGETED', source=act)
        assert not edges(audit, 'READ_FROM', source=act) and not edges(audit, 'GENERATED', source=act)


def test_layer1_committed_state_delta_writes_and_unknown_outputs_are_omitted():
    for path in LAYER1:
        env, audit = layer1(path)
        status = {e['event_id']: e['status'] for e in env['events']}
        for edge in edges(audit, 'GENERATED'):
            assert edge['role'] in {'committed_memory_write', 'committed_state_delta'} or \
                status[edge['supporting_event_ids'][0]] == 'succeeded'
    assert any(edges(layer1(p)[1], 'WROTE_TO', write_basis='committed_state_delta') for p in LAYER1)


# --- logical actions --------------------------------------------------------------

def test_event_mapping_preserves_actions_and_grouping_basis():
    env, audit = shopping(46)
    basis = {i: b for a in env['actions'] for i, b in zip(a['event_ids'], a['grouping_basis'])}
    for mapping in audit['event_mapping']:
        assert mapping['logical_action_id'] == env['event_actions'][mapping['event_id']]
        assert mapping['grouping_basis'] == basis[mapping['event_id']]
    assert audit['actions'] == sorted(env['actions'], key=lambda a: a['id'])
    nested = next(m for m in audit['event_mapping'] if m['event_id'] == event_at(env, 17)['event_id'])
    assert nested['grouping_basis'] == 'single_open_operation_inference'


def test_pending_action_outcome_is_not_backdated_onto_request():
    request = event_at(envelope(SHOPPING, 15), 15)
    snapshots = {k: shopping(k) for k in (15, 16, 18, 46)}
    action = {k: next(a for a in env['actions'] if request['event_id'] in a['event_ids'])
              for k, (env, _) in snapshots.items()}
    assert action[16]['status'] == 'pending' and action[16]['completion_index'] is None
    assert action[18]['status'] == 'succeeded' and action[18]['completion_index'] is not None
    node = {k: next(n for n in audit['nodes'] if n['id'] == activity(audit, request['event_id']))
            for k, (_, audit) in snapshots.items()}
    assert node[15] == node[16] == node[18] == node[46]
    assert not {'completion_index', 'completed_at_seq'} & set(node[46]['attrs'])


# --- leakage, mutation, determinism, fail-closed ------------------------------------

@pytest.mark.parametrize('path', RUNTIME_STREAMS + LAYER1, ids=lambda p: p.parent.name)
def test_edges_and_non_resource_nodes_are_append_only_across_prefixes(path):
    rows, lines = load_records(path)
    ctx = {'run_id': rows[0].get('run_id') or rows[0].get('episode_id')}
    source = path.relative_to(ROOT).as_posix()
    previous = None
    for k in range(len(rows) + 1):
        audit = build_audit_graph(run_pipeline(rows, cutoff=k, source=source, lines=lines,
                                               artifact_root=path.parent), ctx)
        current = ({e['id']: e for e in audit['edges']},
                   {n['id']: n for n in audit['nodes'] if n['type'] != 'Resource'})
        if previous:
            assert all(current[0][i] == e for i, e in previous[0].items()), (path, k)
            assert all(current[1][i] == n for i, n in previous[1].items()), (path, k)
        previous = current


@pytest.mark.parametrize('path', LAYER1, ids=lambda p: p.parent.name)
def test_layer1_envelope_not_mutated(path):
    rows, lines = load_records(path)
    env = run_pipeline(rows, source=path.as_posix(), lines=lines, artifact_root=path.parent)
    pristine = copy.deepcopy(env)
    audit = build_audit_graph(env, {'run_id': rows[0]['episode_id']})
    for edge in audit['edges']:
        edge['time']['available_seq'] = -1
    for node in audit['nodes']:
        node['attrs'].clear()
    assert env == pristine and audit['producer_projection'] == pristine


def test_benchmark_conversion_is_deterministic():
    for path in BENCHMARKS:
        assert dumps(benchmark(path)[1]) == dumps(benchmark(path)[1])


def test_unknown_producer_role_fails_closed():
    env = envelope(SHOPPING, 46)
    edge = next(e for e in env['graph']['edges'] if e['type'] == 'OUTPUT')
    edge['attrs']['role'] = 'mystery_role'
    with pytest.raises(ValueError, match='unknown producer OUTPUT role'):
        build_audit_graph(env, {'run_id': run_id(SHOPPING)})


def test_action_assignment_mismatch_rejected():
    env = envelope(SHOPPING, 46)
    env['actions'][0]['event_ids'] = env['actions'][1]['event_ids']
    with pytest.raises(ValueError, match='action assignment|grouping basis'):
        build_audit_graph(env, {'run_id': run_id(SHOPPING)})
