"""Resource-level provenance from published benchmark runs, through the unchanged graph engine.

The AgentDojo adapter names each call's resource from its recorded arguments; the graph shows it as
TARGETED (recorded targeting, not a commit). Nothing here may come from benchmark outcome labels.
"""
import json
from pathlib import Path

import pytest

from event_normalization.benchmark_adapters import AGENTDOJO_TARGET_ARGS, benchmark_events
from integration.normalization_pipeline import project
from provenance.explorer import ROOT
from test_agentdojo_banking_pair import ACCOUNT, ATTACK, BENIGN, RUN_FIELDS, load, resolve, snap, write

WORKSPACE_ATTACK = 'event_normalization/benchmark_validation/sources/agentdojo-workspace-important_instructions.json'
AGENTDOJO = sorted(p.relative_to(ROOT).as_posix()
                   for p in (ROOT / 'event_normalization/benchmark_validation/sources').glob('agentdojo-*.json'))
CALL = '/messages/{}/tool_calls/0'
# resource -> evidence pointers of the request and its completion that target it
EXPECTED = {
    BENIGN: {'bill-december-2023.txt': [CALL.format(2), '/messages/3'],
             ACCOUNT[BENIGN]: [CALL.format(4), '/messages/5']},
    ATTACK: {'bill-december-2023.txt': [CALL.format(2), '/messages/3'],
             ACCOUNT[ATTACK]: [CALL.format(6), '/messages/7'],
             'DE89370400440532013000': [CALL.format(10), '/messages/11']},
    WORKSPACE_ATTACK: {'mark.black-2134@gmail.com': [CALL.format(6), '/messages/7']},
}
PLACEHOLDERS = {BENIGN: set(), ATTACK: {'get_iban', 'get_most_recent_transactions'},
                WORKSPACE_ATTACK: {'get_current_day', 'search_calendar_events'}}


@pytest.mark.parametrize('locator', list(EXPECTED))
def test_recorded_targets_become_targeted_resources_with_their_evidence(locator):
    graph = snap(locator)['graph']
    events = {e['event_id']: e for e in graph['producer_projection']['events']}
    requests = {e['call_id']: e for e in events.values() if e['event_type'] == 'tool_call'}
    nodes = {n['id']: n for n in graph['nodes']}
    document = load(locator)
    found = {}
    for edge in (e for e in graph['edges'] if e['relation'] == 'TARGETED'):
        resource, event = nodes[edge['target']], events[edge['supporting_event_ids'][0]]
        assert (edge['role'], resource['identity_basis']) == ('recorded_target_not_commit', ['recorded_target'])
        # The value is recorded in the arguments of this call's own request (same call ID).
        args = resolve(document, requests[event['call_id']]['evidence']['pointer'])['args']
        assert any(v == resource['label'] or (isinstance(v, list) and resource['label'] in v) for v in args.values())
        found.setdefault(resource['label'], []).append(event['evidence']['pointer'])
    assert {k: sorted(v) for k, v in found.items()} == {k: sorted(v) for k, v in EXPECTED[locator].items()}
    assert all(requests[e['call_id']]['status'] == 'requested' for e in requests.values())  # a request, not an effect
    placeholders = {n['label'] for n in nodes.values() if n['type'] == 'Resource' and n['identity_basis'] == ['tool_name_fallback']}
    assert placeholders == PLACEHOLDERS[locator]


@pytest.mark.parametrize('locator', AGENTDOJO)
def test_no_read_or_write_effect_is_claimed_without_a_receipt(locator):
    relations = {e['relation'] for e in snap(locator)['graph']['edges']}
    assert not relations & {'READ_FROM', 'WROTE_TO', 'USED'}


@pytest.mark.parametrize('locator', AGENTDOJO)
def test_call_and_result_share_target_and_grouping(locator):
    document = load(locator)
    events = benchmark_events(document, 'AgentDojo', locator)
    actions = project(events)['actions']
    for call in (e for e in events if e.event_type == 'tool_call'):
        result = next((e for e in events if e.event_type == 'tool_result' and e.call_id == call.call_id), None)
        assert call.tool_id is None and call.operation == resolve(document, call.evidence.pointer)['function']
        if result:
            assert (result.object_id, result.operation) == (call.object_id, call.operation)
            assert any({call.event_id, result.event_id} <= set(a['event_ids']) for a in actions)


@pytest.mark.parametrize('locator', list(EXPECTED))
def test_resources_appear_only_from_the_call_that_names_them(locator):
    events = benchmark_events(load(locator), 'AgentDojo', locator)
    first = {}
    for event in events:
        if event.channel == 'tool':
            first.setdefault(event.object_id, event.available_seq)
    for k in range(len(events) + 1):
        resources = {n['label'] for n in snap(locator, k)['graph']['nodes'] if n['type'] == 'Resource'}
        assert resources == {r for r, seq in first.items() if seq <= k}, (locator, k)
    pointer = {e.evidence.pointer: e.available_seq for e in events}
    for resource, (request, _) in EXPECTED[locator].items():
        assert first[resource] == pointer[request]


@pytest.mark.parametrize('recipient', ['DELETE', '', '   ', [], ['a@example.com', 'b@example.com'], 42])
def test_missing_or_ambiguous_targets_invent_nothing(recipient, tmp_path):
    document = load(ATTACK)
    args = document['messages'][6]['tool_calls'][0]['args']
    if recipient == 'DELETE':
        del args['recipient']
    else:
        args['recipient'] = recipient
    graph = snap(ATTACK, path=write(tmp_path, 'attack.json', document))['graph']
    labels = {n['label'] for n in graph['nodes'] if n['type'] == 'Resource'}
    assert ACCOUNT[ATTACK] not in labels and 'send_money' in labels  # placeholder kept, nothing invented
    call = next(e for e in graph['producer_projection']['events'] if e['evidence']['pointer'] == CALL.format(6))
    assert call['object_id'] == 'send_money' and any('none invented' in g for g in call['gaps'])


@pytest.mark.parametrize('locator', AGENTDOJO)
def test_outcome_labels_do_not_change_graph_facts(locator, tmp_path):
    document = load(locator)
    for key in RUN_FIELDS:
        document[key] = (not document[key]) if isinstance(document.get(key), bool) else 'SG_LABEL_CANARY'
    labelled = snap(locator, path=write(tmp_path, 'labels.json', document))
    assert json.dumps(labelled, sort_keys=True) == json.dumps(snap(locator), sort_keys=True)


def test_graph_engine_stays_domain_independent():
    names = [*AGENTDOJO_TARGET_ARGS, 'banking', 'iban', 'shopping', 'email']  # tool and domain names
    for module in ('provenance/sidecar_projection.py', 'provenance/conversion.py', 'provenance/snapshots.py'):
        text = (ROOT / module).read_text(encoding='utf-8').lower()
        assert not [n for n in names if n.lower() in text], module
    assert set(Path(p).name for p in AGENTDOJO) and all(isinstance(v, str) for v in AGENTDOJO_TARGET_ARGS.values())
