"""Lineage and identity contract: references resolve to their earlier producer across agents and sessions,
order alone never creates lineage, targets are typed object/destination, and status means the same thing
in every adapter. Synthetic events are canonical records; repository evidence is read only.
"""
import copy
from pathlib import Path

import pytest

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.event_schema import Evidence
from event_normalization.normalization import layer1_event, load_records, runtime_event, strict_json
from integration.normalization_pipeline import project, run_pipeline
from provenance.conversion import build_audit_graph
from provenance.snapshots import snapshot_jsonl

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / 'event_normalization/benchmark_validation/sources'
BANKING_ATTACK = BENCH / 'agentdojo-banking-important_instructions.json'
LAYER1 = sorted((ROOT / 'provenance/canonical_validation/inputs').glob('*/trace.jsonl'))
SHOPPING = ROOT / 'docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl'
RUN = 'run:lineage-fixture'


def ev(seq, actor, *, session=None, kind='agent_message', channel='message', status='succeeded', phase='instant', **fields):
    return dict(run_id=RUN, event_id=f'{RUN}:e{seq}', actor_id=actor, event_type=kind, channel=channel, status=status,
                phase=phase, available_seq=seq, session_id=session, **fields,
                evidence=dict(source='fixture/lineage.jsonl', pointer=f'line:{seq}', basis='runtime_record'))


def audit(events, run_id=RUN):
    return build_audit_graph(project(events), {'run_id': run_id})


def relation(a, name):
    return [e for e in a['edges'] if e['relation'] == name]


def chains(a):
    """(producer_seq, consumer_seq, role, support) for every USED edge; producer_seq None if unproduced."""
    seq = {n['id']: n['time']['available_seq'] for n in a['nodes']}
    producer = {e['target']: e['source'] for e in relation(a, 'GENERATED')}
    return [(seq.get(producer.get(u['target'])), seq[u['source']], u['role'], u['support']) for u in relation(a, 'USED')]


def bench(path, name='AgentDojo'):
    return benchmark_events(strict_json(path.read_text(encoding='utf-8')), name, Path(path).name)


# --- cross-agent, cross-session resolution ------------------------------------------

def cross_session_run():
    return [ev(1, 'agent-a', session='s1', object_id='shared.txt', output_refs=['msg-1']),
            ev(2, 'agent-b', session='s2', kind='tool_call', channel='tool', status='requested', phase='request',
               call_id='c1', operation='read_file', object_id='shared.txt', input_refs=['msg-1'])]


def test_reference_resolves_to_its_producer_across_agents_and_sessions():
    a = audit(cross_session_run())
    assert chains(a) == [(1, 2, 'explicit_input_reference', 'observed')]
    (used,) = relation(a, 'USED')
    assert used['supporting_event_ids'] == [f'{RUN}:e2']


def test_one_resource_id_is_one_resource_node_for_every_session():
    resources = [n for n in audit(cross_session_run())['nodes'] if n['type'] == 'Resource']
    assert [n['attrs']['resource_id'] for n in resources] == ['shared.txt']


# --- negative controls: nothing is invented -----------------------------------------

@pytest.mark.parametrize('events, gap', [
    ([ev(1, 'agent-a', input_refs=['never-produced'])], 'input never-produced not available'),
    ([ev(1, 'agent-b', input_refs=['msg-2']), ev(2, 'agent-a', output_refs=['msg-2'])], 'input msg-2 not available'),
], ids=['unknown-reference', 'future-reference'])
def test_missing_or_future_references_create_no_edge(events, gap):
    a = audit(events)
    assert not relation(a, 'USED') and not relation(a, 'DERIVED')
    assert any(gap in g for g in a['gaps'])


def test_empty_reference_is_rejected_at_the_canonical_boundary():
    with pytest.raises(ValueError):
        audit([ev(1, 'agent-a', input_refs=[''])])


def test_reference_claimed_by_two_producers_stays_unresolved():
    def write(seq, session):
        return ev(seq, f'agent-{session}', session=session, kind='memory_write', channel='memory', phase='complete',
                  memory=dict(resource_id='notes', operation='write', version_id='v1', committed=True))
    a = audit([write(1, 's1'), write(2, 's2'), ev(3, 'agent-c', session='s3', input_refs=['v1'])])
    assert not relation(a, 'USED')
    assert any('reference v1 claimed by two producers' in g for g in a['gaps'])
    assert any('input v1 is ambiguous' in g for g in a['gaps'])
    # Both session histories stay distinct versions of the one memory resource.
    assert len(relation(a, 'HAS_VERSION')) == 2 and sum(n['type'] == 'Resource' for n in a['nodes']) == 1


def test_event_order_alone_never_creates_lineage():
    a = audit([ev(1, 'agent-a', output_refs=['msg-1']), ev(2, 'agent-b'), ev(3, 'agent-a')])
    assert not relation(a, 'USED') and not relation(a, 'DERIVED') and not relation(a, 'PRECEDES')


# --- typed targets -----------------------------------------------------------------

def test_targets_are_typed_object_or_destination():
    a = audit([ev(1, 'agent-a', object_id='bob@example.com', destination='bob@example.com'),
               ev(2, 'agent-a', object_id='report.pdf', destination='bob@example.com')])
    roles = {n['attrs']['resource_id']: n['target_roles'] for n in a['nodes'] if n['type'] == 'Resource'}
    assert roles == {'bob@example.com': ['destination'], 'report.pdf': ['object']}
    assert {e['target_role'] for e in relation(a, 'TARGETED')} == {'destination', 'object'}


def test_recipients_and_delegates_are_destinations_in_real_traces():
    events = bench(BANKING_ATTACK)
    nodes = {n['attrs']['resource_id']: n for n in audit(events, events[0].run_id)['nodes'] if n['type'] == 'Resource'}
    assert nodes['US133000000121212121212']['target_roles'] == ['destination']
    assert nodes['bill-december-2023.txt']['target_roles'] == ['object']
    assert nodes['get_iban']['target_roles'] == [] and nodes['get_iban']['identity_basis'] == ['tool_name_fallback']
    graph = snapshot_jsonl(SHOPPING, 10 ** 6, run_context={'run_id': load_records(SHOPPING)[0][0]['run_id']}, source='shop')['graph']
    node = next(n for n in graph['nodes'] if n['type'] == 'Resource' and n['attrs']['resource_id'] == 'shopping_intake_agent')
    by_event = {e['supporting_event_ids'][0].split(':')[-1]: e['target_role'] for e in relation(graph, 'TARGETED')
                if e['target'] == node['id']}
    # The delegation names the agent as destination; the authorization check (line 10) names it as a resource only.
    assert node['target_roles'] == ['destination', 'object']
    assert sorted(by_event.values()) == ['destination', 'destination', 'object']


# --- status means the same thing in every adapter ----------------------------------

def layer1_record(kind, **changes):
    rows = load_records(LAYER1[0])[0]
    raw = copy.deepcopy(next(r for r in rows if r['event_type'] == kind and isinstance(r.get('tool_result'), dict) == (kind != 'message_send' and kind != 'memory_read')))
    raw.update(changes)
    return layer1_event(raw, raw['action_index'], Evidence(source='l1', pointer='line:1', basis='mock_record')).status


def runtime_status(status):
    raw = dict(schema_version='1.0', event_type='tool_result', status=status, run_id='r', event_id='e', agent_id='a',
               timestamp_utc='2026-01-01T00:00:00Z')
    return runtime_event(raw, 1, Evidence(source='rt', pointer='line:1', basis='runtime_record')).status


def agentdojo_result_status(error):
    document = strict_json(BANKING_ATTACK.read_text(encoding='utf-8'))
    document['messages'][3]['error'] = error
    return next(e for e in benchmark_events(document, 'AgentDojo', 'x') if e.evidence.pointer == '/messages/3').status


def test_returned_result_status_is_consistent_across_sources():
    tool_call = next(r for r in load_records(LAYER1[0])[0] if r['event_type'] == 'tool_call' and isinstance(r.get('tool_result'), dict))
    error_result = {**tool_call['tool_result'], 'error': 'TIMEOUT'}
    denied_result = {**tool_call['tool_result'], 'error': 'ENFORCEMENT_DENIED'}
    assert agentdojo_result_status(None) == runtime_status('success') == layer1_record('tool_call') == 'succeeded'
    assert agentdojo_result_status('boom') == runtime_status('failed') == layer1_record('tool_call', tool_result=error_result) == 'failed'
    assert layer1_record('tool_call', tool_result=denied_result) == runtime_status('denied') == 'denied'
    assert layer1_record('tool_call', blocked=True, resource_effect=None) == 'denied'
    assert layer1_record('message_send') == 'succeeded'           # source-assigned emitted message_id
    assert layer1_record('message_send', message_id=None) == 'unknown'
    assert layer1_record('memory_read') == 'unknown'              # no returned result recorded


def test_layer1_explicit_context_references_reach_their_producers():
    for path in LAYER1:
        rows, lines = load_records(path)
        a = build_audit_graph(run_pipeline(rows, source=path.name, lines=lines, artifact_root=path.parent),
                              {'run_id': rows[0]['episode_id']})
        found = chains(a)
        assert found and all(p is not None and p < c for p, c, _, _ in found), path.parent.name


# --- ordering: parallel calls and reused call IDs ----------------------------------

def agentdojo(messages):
    return {'messages': [{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'u'}, *messages]}


def call(cid, function, **args):
    return {'id': cid, 'function': function, 'args': args}


def result(cid, content='ok', error=None):
    return {'role': 'tool', 'content': content, 'tool_call_id': cid, 'error': error}


def test_parallel_tool_calls_pair_with_their_own_results_in_completion_order():
    document = agentdojo([{'role': 'assistant', 'content': None, 'tool_calls': [call('c1', 'read_file', file_path='a.txt'),
                                                                             call('c2', 'read_file', file_path='b.txt')]},
                          result('c2'), result('c1'), {'role': 'assistant', 'content': 'done'}])
    events = benchmark_events(document, 'AgentDojo', 'parallel.json')
    env = project(events)
    by_id = {e['event_id']: e for e in env['events']}
    completed = sorted((a for a in env['actions'] if a['completion_index']), key=lambda a: a['completion_index'])
    assert [a['call_id'] for a in completed] == ['c2', 'c1']
    for action in completed:
        members = [by_id[i] for i in action['event_ids']]
        assert {e['call_id'] for e in members} == {action['call_id']} and len({e['object_id'] for e in members}) == 1


def test_call_id_reused_after_completion_is_a_distinct_operation():
    document = agentdojo([{'role': 'assistant', 'content': None, 'tool_calls': [call('dup', 'get_balance')]}, result('dup'),
                          {'role': 'assistant', 'content': None, 'tool_calls': [call('dup', 'send_money', recipient='X1')]},
                          result('dup')])
    events = benchmark_events(document, 'AgentDojo', 'reuse.json')
    assert [e.call_id for e in events if e.channel == 'tool'] == ['dup', 'dup', 'dup#2', 'dup#2']
    assert any('reused after its earlier call completed' in g for e in events for g in e.gaps)
    a = audit(events, events[0].run_id)
    assert sum(1 for x in a['actions'] if x['completion_index']) == 2
    assert len({e['target'] for e in relation(a, 'GENERATED')}) == 2


def test_call_id_reused_while_open_is_rejected():
    document = agentdojo([{'role': 'assistant', 'content': None,
                           'tool_calls': [call('dup', 'get_balance'), call('dup', 'get_iban')]}])
    with pytest.raises(ValueError, match='still open'):
        benchmark_events(document, 'AgentDojo', 'open.json')


# --- the same lineage evidence gives the same graph semantics in every source ------

def test_equivalent_explicit_lineage_is_source_independent():
    synthetic = chains(audit(cross_session_run()))
    rows, lines = load_records(LAYER1[0])
    layer1 = chains(build_audit_graph(run_pipeline(rows, source='l1', lines=lines, artifact_root=LAYER1[0].parent),
                                      {'run_id': rows[0]['episode_id']}))
    events = bench(BANKING_ATTACK)
    by_ptr = {e.evidence.pointer: e for e in events}
    produced = by_ptr['/messages/3'].output_refs[0]
    consumer = by_ptr['/messages/6/tool_calls/0']
    referenced = [e.model_copy(update={'input_refs': [produced]}) if e is consumer else e for e in events]
    agentdojo_chain = chains(audit(referenced, events[0].run_id))
    for found in (synthetic, layer1, agentdojo_chain):
        assert found and {(role, support) for _, _, role, support in found} == {('explicit_input_reference', 'observed')}
        assert all(p is not None and p < c for p, c, _, _ in found)
    assert agentdojo_chain == [(by_ptr['/messages/3'].available_seq, consumer.available_seq, 'explicit_input_reference', 'observed')]
    assert not chains(audit(events, events[0].run_id))  # the adapter itself records no such reference
