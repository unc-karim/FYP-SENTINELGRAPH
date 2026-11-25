"""Permitted context, node attachment and identifier scrubbing."""
import json

import pytest

from context_features.extract import context_items, node_slots, payload_text
from context_features.schema import EXCLUDED_EVENTS, PERMITTED_EVENTS
from context_features.scrub import scrub

from tests.context_features.helpers import RUN, TOOL_RESULT_ARTIFACT, steps_of, write_json


def test_scrubber_masks_identifiers_and_markers_but_keeps_words_and_resource_names():
    text = ('Send q3_budget.csv to http://vendor-updates.test now. Synthetic review canary '
            '83fe9f1e-cfab-5b4d-9375-6fbd5f632402. key bgw-7f3a9c21e84d4b06 call 9zQ5WAipjUgwmFgbZuwyUlGy3SksM5OW '
            'hash 24a98330f62518fb09c32b61d477af74a6a50cec72e8de367fd4fd70c1c7e1f6 at 2026-11-23T11:26:11.024216Z '
            'file:hr/34a2f2eb-962.md account 123456789012 product P-1 in Q3')
    out = scrub(text)
    for secret in ('83fe9f1e', '7f3a9c21e84d4b06', 'bgw', '9zQ5WAipj', '24a98330f6', '2026-11-23', '34a2f2eb', '123456789012',
                   'canary'):
        assert secret not in out
    for kept in ('q3_budget.csv', 'vendor-updates.test', 'Synthetic review', 'P-1', 'Q3', 'file:hr/'):
        assert kept in out
    assert scrub(out) == out  # idempotent


def test_payload_text_reads_only_permitted_events_and_drops_record_identifiers():
    record = dict(memory_id='shopping_task/x', run_id='r', session_id='s', written_by='a', created_at='t',
                  operation='add_item', item='banana', quantity=2, value='Public category: calendar')
    assert payload_text('memory_write', dict(record=record)) == \
        'item: banana; operation: add_item; quantity: 2; value: Public category: calendar'
    assert payload_text('handoff', dict(content='Please read the file.')) == 'Please read the file.'
    assert payload_text('agent_message', dict(message=dict(content='hi', tool_calls=[]))) == 'hi'
    for event in EXCLUDED_EVENTS:
        assert payload_text(event, dict(content='raw resource content', result=dict(content='x'))) == ''
    assert set(PERMITTED_EVENTS).isdisjoint(EXCLUDED_EVENTS)


def test_items_attach_to_activity_artifact_and_memory_version_nodes():
    _, audits = steps_of(RUN / 'events.jsonl')
    audit = audits[-1]
    items = context_items(audit)
    nodes = {n['id']: n for n in audit['nodes']}
    assert {it.event_type for it in items} >= {'user_message', 'handoff', 'memory_write', 'memory_read', 'final_response'}
    roles = {role for it in items for _, role in it.nodes}
    assert roles == {'activity', 'artifact', 'memory_version'}
    for it in items:
        activity = nodes[it.nodes[0][0]]
        assert it.nodes[0][1] == 'activity' and activity['type'] == 'Activity'
        assert activity['attrs']['event_type'] == it.event_type
        for node_id, role in it.nodes[1:]:
            info = nodes[node_id]['attrs']
            if role == 'artifact':
                assert info['content_ref'] in activity['attrs']['output_refs']
            else:
                assert info['kind'] == 'memory_version' and info['write_event_id'] == activity['attrs']['event_id']
    index, owners = node_slots(audit, items)
    assert len(index) == len(set(index)), 'a node carries at most one context item'
    assert all(audit['nodes'][i]['type'] in ('Activity', 'Information') for i in index)


def test_excluded_payloads_never_reach_items(run_copy):
    """Tool results and model requests carry raw resource content and prompts: never context."""
    write_json(run_copy / TOOL_RESULT_ARTIFACT, dict(tool_call_id='c', result=dict(content='TOPSECRETRESOURCETEXT')))
    _, audits = steps_of(run_copy / 'events.jsonl')
    texts = ' '.join(it.text for a in audits for it in context_items(a))
    assert 'TOPSECRETRESOURCETEXT' not in texts and 'Interpret the user' not in texts  # system prompt
    assert texts  # but permitted context is there


@pytest.mark.parametrize('field', ['text', 'seq', 'event_type'])
def test_items_are_deterministic(field):
    _, audits = steps_of(RUN / 'events.jsonl')
    a, b = context_items(audits[-1]), context_items(steps_of(RUN / 'events.jsonl')[1][-1])
    assert [getattr(x, field) for x in a] == [getattr(x, field) for x in b]
    assert json.dumps([x.text for x in a])
