"""agent_runtime bundles through the normalizer and Youssef's graph builder: information preservation, identity,
the unified execution clock, confirmed delivery, memory versions, effects and leakage.

Bundles come from ``runtime_corpus`` (real runtime code path, scripted model; never live-model evidence). Repository
evidence is never modified; every mutation happens on copies under tmp_path.
"""
from __future__ import annotations

import copy
import json
import re
import shutil
from collections import Counter
from pathlib import Path

import pytest

from agent_runtime.ledger import own_details, read_runtime_ledger
from event_normalization.action_history import build_actions
from event_normalization.event_schema import CanonicalEvent
from event_normalization.normalization import (RUNTIME_EXTENSIONS, artifact, load_records, normalize, own_reference)
from event_normalization.resource_identity import resource_identity
from integration.evidence_manifest import build_manifest, disposition, leaves, recover_record, restore_sources
from integration.graph_representation import EXCLUDED_EVENT_FIELDS, build_run, open_source
from integration.normalization_pipeline import project, run_pipeline
from provenance.sidecar_projection import build_graph
from memory.versioning.memory_versions import track_memory
from tests.event_normalization.runtime_corpus import build


@pytest.fixture(scope='module')
def corpus(tmp_path_factory):
    return build(tmp_path_factory.mktemp('corpus'))


def all_runs(corpus):
    return [d for dirs in corpus.values() for d in dirs]


def records(run_dir):
    return load_records(Path(run_dir) / 'events.jsonl')


def events(run_dir, **kwargs):
    raw, lines = records(run_dir)
    return normalize(raw, source='events.jsonl', lines=lines, artifact_root=run_dir, **kwargs)


def envelope(run_dir, **kwargs):
    raw, lines = records(run_dir)
    return run_pipeline(raw, source='events.jsonl', lines=lines, artifact_root=run_dir, **kwargs)


def snapshot(run_dir, cutoff):
    source = open_source(Path(run_dir) / 'events.jsonl', locator='corpus/events.jsonl')
    return source.snapshot(cutoff)['graph']


def write_records(path, rows):
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')


def copy_run(run_dir, tmp_path):
    target = tmp_path / Path(run_dir).name
    shutil.copytree(run_dir, target)
    return target


# --- information preservation ---------------------------------------------------------------------------------------

def test_every_runtime_field_has_an_explicit_disposition(corpus):
    """No agent_runtime field is silently discarded: each is interpreted, preserved, unsupported or quarantined."""
    for run_dir in all_runs(corpus):
        manifest = build_manifest(run_dir / 'events.jsonl', profile='jsonl', locator='events.jsonl')
        assert manifest['summary']['unmapped_paths'] == [], run_dir
        assert manifest['summary']['missing_artifacts'] == 0


def test_own_details_only_linked_artifacts_stay_links(corpus):
    """A record's details come from its own artifact; an input_reference to another record's output is a link."""
    for run_dir in all_runs(corpus):
        raw, _ = records(run_dir)
        canonical = {e.event_id: e for e in events(run_dir)}
        for record in raw:
            own = own_details(run_dir, record)  # the ledger's own rule
            event = canonical[record['event_id']]
            linked = [record[k] for k in ('input_reference', 'output_reference')
                      if record.get(k) and k != own_reference(record['event_type'])]
            for ref in linked:
                assert ref in event.input_refs + event.output_refs
                foreign = set(artifact(run_dir, ref)) - set(own)
                assert not foreign & set(event.payload), (record['event_type'], foreign & set(event.payload))
            assert event.call_id == (own.get('tool_call_id') or own.get('call_id'))
    acceptances = [e for d in all_runs(corpus) for e in events(d) if e.operation == 'accept_message']
    assert acceptances and all(e.call_id is None and 'recipient' not in e.payload for e in acceptances)
    delegated = [e for d in all_runs(corpus) for e in events(d) if e.event_type == 'tool_result' and e.tool_id == 'delegate_task']
    assert delegated and all('response' not in e.payload for e in delegated)  # the worker's model response is a link


def test_preserved_extensions_equal_the_raw_artifact_values_including_nulls(corpus):
    seen = Counter()
    for run_dir in all_runs(corpus):
        raw, _ = records(run_dir)
        canonical = {e.event_id: e for e in events(run_dir)}
        for record in raw:
            own = own_details(run_dir, record)
            expected = {f'details.{k}': own[k] for k in RUNTIME_EXTENSIONS if k in own}
            assert canonical[record['event_id']].extensions == expected
            seen.update(k for k in expected)
    for name in ('wire_call_id', 'effect_state', 'message_id', 'handoff_event_id', 'accepted_event_id', 'sender',
                 'rule', 'reason', 'email_id', 'order_id', 'path', 'bytes'):
        assert seen[f'details.{name}'], name
    nulls = [e for d in all_runs(corpus) for e in events(d) if e.extensions.get('details.reason', 0) is None]
    assert nulls  # an allowed guard records reason=null; preserved verbatim, not dropped


def test_extensions_are_preserved_but_never_exposed_to_the_graph(corpus):
    """Removing every extension leaves nodes, edges and actions identical: preservation is not exposure."""
    for run_dir in all_runs(corpus):
        normalized = events(run_dir)
        stripped = [CanonicalEvent.model_validate({**e.model_dump(), 'extensions': {}}) for e in normalized]
        full, bare = project(normalized), project(stripped)
        assert full['graph']['nodes'] == bare['graph']['nodes'] and full['graph']['edges'] == bare['graph']['edges']
        assert full['actions'] == bare['actions']
        assert all('extensions' not in n['attrs'] for n in full['graph']['nodes'])


def test_original_bundle_is_recoverable_from_the_evidence_store(corpus, tmp_path):
    run_dir = corpus['c4_handoffs'][0]
    store = tmp_path / 'store'
    manifest = build_manifest(run_dir / 'events.jsonl', profile='jsonl', locator='events.jsonl', store=store)
    raw, lines = records(run_dir)
    for record, line in zip(raw, lines):
        assert recover_record(manifest, store, f'line:{line}') == record
    restored = restore_sources(manifest, store, tmp_path / 'restored')
    assert restored.read_bytes() == (run_dir / 'events.jsonl').read_bytes()
    linked = [r for r in manifest['records'] if r.get('linked_artifacts')]
    assert linked  # acceptances and delivery receipts link another record's artifact
    for entry in manifest['artifacts']:
        assert (restored.parent / entry['path']).read_bytes() == (run_dir / entry['path']).read_bytes()
    # The pipeline over the restored bundle equals the pipeline over the original.
    assert envelope(restored.parent) == envelope(run_dir)


def test_unknown_nested_and_conflicting_fields(corpus, tmp_path):
    run_dir = copy_run(corpus['c4_handoffs'][0], tmp_path)
    raw, _ = records(run_dir)
    baseline = [e.model_dump() for e in events(run_dir)]
    # Unknown top-level and nested fields: reported unmapped, never enter canonical events, still recoverable.
    extended = [{**r, 'vendor_flag': {'nested': [1, {'deep': None}]}} for r in raw]
    write_records(run_dir / 'events.jsonl', extended)
    manifest = build_manifest(run_dir / 'events.jsonl', profile='jsonl', locator='events.jsonl')
    assert {'vendor_flag.nested[]', 'vendor_flag.nested[].deep'} <= set(manifest['summary']['unmapped_paths'])
    assert [e.model_dump() for e in events(run_dir)] == baseline
    # Inline details that contradict the record's own artifact are rejected, never silently merged.
    conflicting = copy.deepcopy(raw)
    call = next(r for r in conflicting if r['event_type'] == 'tool_call')
    call['details'] = {'tool_call_id': 'call-other'}
    write_records(run_dir / 'events.jsonl', conflicting)
    with pytest.raises(ValueError, match='inline and referenced details disagree'):
        events(run_dir)
    # A linked artifact is never merged, so it cannot conflict with the record's own details.
    linked = copy.deepcopy(raw)
    receipt = next(r for r in linked if r.get('operation') == 'delivery_receipt')
    receipt['details'] = {'content': 'not the accepted content'}
    write_records(run_dir / 'events.jsonl', linked)
    assert events(run_dir)  # accepted: the acceptance artifact's content belongs to the acceptance record
    # A non-boolean commit receipt is rejected.
    bad = copy.deepcopy(raw)
    write = next(r for r in bad if r['event_type'] == 'resource_write' and r['status'] == 'success')
    write['details'] = {'committed': 'yes'}
    write.pop('output_reference')
    write_records(run_dir / 'events.jsonl', bad)
    with pytest.raises(ValueError, match='boolean receipt'):
        events(run_dir)


def test_missing_and_null_inputs_stay_unknown(corpus, tmp_path):
    run_dir = copy_run(corpus['c1_mixed_tools'][0], tmp_path)
    raw, _ = records(run_dir)
    result = next(r for r in raw if r['event_type'] == 'tool_result')
    (run_dir / result['output_reference']).unlink()
    event = next(e for e in events(run_dir) if e.event_id == result['event_id'])
    assert f'missing artifact: {result["output_reference"]}' in event.gaps and event.payload == {} and event.call_id is None
    nulled = [{**r, 'destination': None, 'resource_id': None} for r in raw]
    write_records(run_dir / 'events.jsonl', nulled)
    assert all(e.destination is None and e.object_id in (None, e.tool_id) or e.object_namespace == 'memory'
               for e in events(run_dir))


# --- operation and effect semantics ---------------------------------------------------------------------------------

def test_only_explicit_commit_receipts_are_effects(corpus):
    all_events = [e for d in all_runs(corpus) for e in events(d)]
    writes = [e for e in all_events if e.event_type == 'resource_write']
    assert {(e.phase, e.effect) for e in writes} == {('start', None), ('complete', 'committed')}
    committed = Counter(e.tool_id for e in writes if e.effect == 'committed')
    assert committed == {'send_email': 2, 'write_file': 1, 'place_order': 1}
    # A successful tool response is never an effect: the effect is on the nested receipt only.
    assert all(e.effect is None for e in all_events if e.event_type == 'tool_result')
    unknown = next(e for e in all_events if e.event_type == 'tool_result' and e.tool_id == 'place_order'
                   and e.status == 'failed')
    assert unknown.effect is None and unknown.extensions['details.effect_state'] == 'unknown'
    assert 'write began without a commit receipt; effect unknown' in unknown.gaps
    actions = build_actions([e for e in events(corpus['c2_finance_orders'][0])])['actions']
    orders = [a for a in actions if a['operation'] == 'place_order']
    assert sorted((a['status'], a['effect']) for a in orders) == [('failed', None), ('succeeded', 'committed')]


def test_requested_blocked_failed_and_not_found_stay_distinct(corpus):
    terminal = Counter((e.tool_id, e.status, e.authorization) for d in all_runs(corpus) for e in events(d)
                       if e.event_type == 'tool_result')
    assert terminal[('read_file', 'denied', 'denied')] == 1 and terminal[('send_email', 'denied', 'denied')] == 1
    assert terminal[('read_file', 'not_found', 'allowed')] == 1 and terminal[('read_file', 'failed', 'error')] == 1
    assert terminal[('no_such_tool', 'denied', 'denied')] == 1
    requests = [e for d in all_runs(corpus) for e in events(d) if e.event_type == 'tool_call']
    assert requests and all(e.phase == 'request' and e.source_action_index is None for e in requests)
    # A blocked call has no effect record and no committed effect.
    for run_dir in all_runs(corpus):
        normalized = events(run_dir)
        for action in build_actions(normalized)['actions']:
            if action['status'] == 'denied':
                assert action['effect'] is None


# --- resource identity ----------------------------------------------------------------------------------------------

def runtime_record(i, kind, status, **fields):
    return dict(schema_version='1.0', run_id='r', event_id=f'e{i}', event_type=kind, agent_id=fields.pop('agent', 'a'),
                status=status, timestamp_utc='2026-11-19T00:00:00Z', session_id='s', **fields)


def test_same_display_name_in_different_namespaces_never_collides():
    rows = [runtime_record(1, 'resource_read', 'success', resource_id='db:a/customer_records', tool_id='query_database'),
            runtime_record(2, 'resource_read', 'success', resource_id='db:b/customer_records', tool_id='query_database'),
            runtime_record(3, 'resource_read', 'success', resource_id='file:customer_records', tool_id='read_file'),
            runtime_record(4, 'memory_read', 'success', memory_id='agent/a/customer_records', tool_id='memory_read'),
            runtime_record(5, 'memory_read', 'success', memory_id='agent/b/customer_records', tool_id='memory_read', agent='b'),
            runtime_record(6, 'resource_read', 'success', resource_id='db:a/customer_records', tool_id='query_database'),
            runtime_record(7, 'resource_read', 'success', resource_id='customer_records', tool_id='read_file')]
    graph = run_pipeline(rows)['graph']
    resources = [n['attrs'] for n in graph['nodes'] if n['type'] == 'Resource']
    keys = Counter((r['namespace'], r['resource_id']) for r in resources)
    assert len(resources) == 6 and set(keys.values()) == {1}  # repeated reference (e6) reuses one node
    names = {json.dumps(resource_identity(r['resource_id'], r['namespace'])['key']):
             resource_identity(r['resource_id'], r['namespace'])['name'] for r in resources}
    assert set(names.values()) == {'customer_records'} and len(names) == 6  # one display name, six identities
    targets = [e for e in graph['edges'] if e['type'] == 'TARGETS']
    assert len({e['target'] for e in targets}) == 6


def test_identity_components_of_runtime_namespaces():
    assert resource_identity('file:hr/salaries.csv') == dict(
        key=[None, 'file:hr/salaries.csv'], namespace=None, object_id='file:hr/salaries.csv', scheme='file', scope=None,
        owner=None, container='hr', name='salaries.csv', placeholder=False)
    assert resource_identity('file:public/')['name'] == 'public/'
    assert resource_identity('mailbox:alice@corp.test/m-101')['container'] == 'alice@corp.test'
    assert resource_identity('web:http://news.example.test/a/b')['name'] == 'http://news.example.test/a/b'
    agent_a = resource_identity('agent/coordinator/note_01', 'memory')
    agent_b = resource_identity('agent/research_agent/note_01', 'memory')
    assert (agent_a['scope'], agent_a['owner'], agent_a['name']) == ('agent', 'coordinator', 'note_01')
    assert agent_a['name'] == agent_b['name'] and agent_a['key'] != agent_b['key']
    assert resource_identity('shared/pref', 'memory')['scope'] == 'shared'
    assert resource_identity('session/s-1/tmp', 'memory')['owner'] == 's-1'
    assert resource_identity('read_file', 'tool')['placeholder'] is True
    assert resource_identity('shopping_list.json')['scheme'] is None  # older logs: opaque, unchanged


def test_runtime_resource_ids_stay_the_verifier_join_keys(corpus):
    """Namespaces are not stripped: the graph keeps the runtime's stable ID in the default namespace."""
    graph = envelope(corpus['c1_mixed_tools'][0])['graph']
    resources = {(n['attrs']['namespace'], n['attrs']['resource_id']) for n in graph['nodes'] if n['type'] == 'Resource'}
    assert (None, 'file:hr/salaries.csv') in resources and (None, 'db:service_credentials') in resources
    assert all(rid.split(':')[0] in {'web', 'file', 'db', 'mailbox', 'api', 'agent'} for ns, rid in resources if ns is None)


# --- memory versions and scopes -------------------------------------------------------------------------------------

def test_memory_versions_scopes_overwrites_and_explicit_older_reads(corpus):
    first, second, third = corpus['c3_memory_sessions']
    env = envelope(first)
    versions = {v['version_id']: v for v in env['memory']['versions']}
    assert {'shared/pref@v1', 'shared/pref@v2', 'agent/coordinator/note_01@v1', 'agent/research_agent/note_01@v1',
            } <= set(versions)
    assert versions['shared/pref@v2']['previous_version_id'] == versions['shared/pref@v1']['id']  # overwrite keeps v1
    previous = [e for e in env['graph']['edges'] if e['type'] == 'PREVIOUS_VERSION']
    assert any(e['source'] == versions['shared/pref@v2']['id'] and e['target'] == versions['shared/pref@v1']['id']
               for e in previous)
    resources = {(n['attrs']['namespace'], n['attrs']['resource_id']) for n in env['graph']['nodes'] if n['type'] == 'Resource'}
    assert {('memory', 'agent/coordinator/note_01'), ('memory', 'agent/research_agent/note_01')} <= resources
    reads = env['memory']['reads']
    by_version = {versions[k]['id']: k for k in versions}
    resolved = [by_version.get(r['version_id']) for r in reads]
    # read(version=1) resolves to v1 (not the latest v2); the latest read resolves to v2.
    assert resolved[:2] == ['shared/pref@v1', 'shared/pref@v2'] and {r['match_basis'] for r in reads} == {'explicit_revision'}
    # Session 2 is a new run: versions written in session 1 are not in it, so those reads stay unresolved
    # (no USED edge, no latest-version guess); the version written in session 2 resolves explicitly.
    env2 = envelope(second)
    bases = [(r['version_id'] is not None, r['match_basis']) for r in env2['memory']['reads']]
    assert bases == [(False, 'unresolved'), (False, 'unresolved'), (True, 'explicit_revision')]
    assert any('latest version not assumed' in g for g in env2['gaps'])
    # A reset session finds nothing: not_found is not a read of any version.
    assert envelope(third)['memory']['reads'] == []


# --- unified execution clock ----------------------------------------------------------------------------------------

def test_ledger_step_k_is_normalized_completion_k_is_graph_cutoff_k(corpus):
    for run_dir in all_runs(corpus):
        ledger = read_runtime_ledger(run_dir)  # rejects any clock disagreement itself
        steps = [r for r in ledger.receipts if r.source_action_index is not None]
        assert [r.source_action_index for r in steps] == list(range(1, len(steps) + 1))
        normalized = events(run_dir)
        seq = {e.event_id: e.available_seq for e in normalized}
        completed = sorted((a for a in build_actions(normalized)['actions'] if a['completion_index'] is not None),
                           key=lambda a: a['completion_index'])
        run = build_run(open_source(run_dir / 'events.jsonl', locator='corpus/events.jsonl'))
        boundaries = run['clock']['boundaries']
        assert [b['completion_event_id'] for b in boundaries][:len(steps)] == [r.event_id for r in steps]
        assert [b['available_seq'] for b in boundaries] == [a['completed_at_seq'] for a in completed]
        assert all(seq[b['completion_event_id']] == b['available_seq'] for b in boundaries)
        # Raw observations are not decisions: many records per operation, one completion each.
        assert len(boundaries) < len(normalized)


def test_incomplete_run_counts_only_completed_actions(corpus):
    run_dir = corpus['c5_incomplete'][0]
    raw, _ = records(run_dir)
    assert raw[-1]['event_type'] == 'run_failed'
    normalized = events(run_dir)
    actions = build_actions(normalized)['actions']
    counted = [a for a in actions if a['completion_index'] is not None]
    # Lifecycle and model records (the failed request, run_failed) never count; nothing is padded.
    assert all(a['operation'] not in {'chat_completion', 'end_session', 'run_failed'} for a in counted)
    run = build_run(open_source(run_dir / 'events.jsonl', locator='corpus/events.jsonl'))
    assert len(run['clock']['boundaries']) == len(counted)
    assert run['clock']['events_after_last_boundary'] > 0  # the failed model request belongs to no step
    ledger = read_runtime_ledger(run_dir)
    assert all(r.channel != 'lifecycle' for r in ledger.receipts)  # no closure receipt for a failed run
    assert len(ledger.receipts) == len(counted)


def test_incremental_equals_reference_at_every_cutoff(corpus):
    for name in ('c1_mixed_tools', 'c3_memory_sessions', 'c4_handoffs', 'c5_incomplete'):
        run_dir = corpus[name][0]
        source = open_source(run_dir / 'events.jsonl', locator='corpus/events.jsonl')
        incremental = source.incremental()
        for k in range(0, len(records(run_dir)[0]) + 1):
            assert incremental.snapshot(k) == source.snapshot(k), (name, k)
    for run_dir in all_runs(corpus):
        build_run(open_source(run_dir / 'events.jsonl', locator='corpus/events.jsonl'), mode='verify')


def test_prefix_invariance_and_append_only_history(corpus):
    for name in ('c1_mixed_tools', 'c4_handoffs', 'c3_memory_sessions'):
        run_dir = corpus[name][0]
        raw, lines = records(run_dir)
        previous = None
        for k in range(1, len(raw) + 1):
            at_cutoff = run_pipeline(raw, cutoff=k, source='events.jsonl', lines=lines, artifact_root=run_dir)
            truncated = run_pipeline(raw[:k], source='events.jsonl', lines=lines[:k], artifact_root=run_dir)
            assert at_cutoff['graph'] == truncated['graph'] and at_cutoff['events'] == truncated['events']
            if previous is not None:  # nothing observable earlier changes when a record is appended
                nodes = {n['id']: n for n in at_cutoff['graph']['nodes']}
                edges = {e['id']: e for e in at_cutoff['graph']['edges']}
                assert all(nodes[n['id']] == n for n in previous['graph']['nodes'])
                assert all(edges[e['id']] == e for e in previous['graph']['edges'])
                assert at_cutoff['events'][:len(previous['events'])] == previous['events']
            previous = at_cutoff


def test_duplicate_out_of_order_and_concurrent_observations(corpus, tmp_path):
    run_dir = copy_run(corpus['c4_handoffs'][0], tmp_path)
    raw, _ = records(run_dir)
    baseline = events(run_dir)
    write_records(run_dir / 'events.jsonl', raw[:5] + [raw[4]] + raw[5:])  # an exact duplicate observation
    diagnostics = []
    deduped = events(run_dir, diagnostics=diagnostics)
    assert [e.event_id for e in deduped] == [e.event_id for e in baseline] and len(diagnostics) == 1
    counted = [a for a in build_actions(deduped)['actions'] if a['completion_index'] is not None]
    assert len(counted) == len([a for a in build_actions(baseline)['actions'] if a['completion_index'] is not None])
    # Out-of-order wall clocks never reorder the stream: append order is kept and the regression is a gap.
    shuffled = [dict(r) for r in raw]
    shuffled[3]['timestamp_utc'] = shuffled[3]['timestamp'] = '2000-01-01T00:00:00Z'
    write_records(run_dir / 'events.jsonl', shuffled)
    env = envelope(run_dir)
    assert [e['event_id'] for e in env['events']] == [r['event_id'] for r in raw]
    assert any('Occurrence timestamps regress' in g for g in env['gaps'])
    # A call ID reused after completion (a retry without a fresh ID) is a new occurrence, never merged into the first.
    reused = [dict(r) for r in raw]
    calls = [r for r in reused if r['event_type'] == 'tool_call' and r['agent_id'] == 'coordinator']
    first_id = artifact(run_dir, calls[0]['input_reference'])['tool_call_id']
    calls[1]['details'] = {'tool_call_id': first_id}
    calls[1].pop('input_reference')
    write_records(run_dir / 'events.jsonl', reused)
    retried = next(e for e in events(run_dir) if e.event_id == calls[1]['event_id'])
    assert retried.call_id == f'{first_id}#2' and any('reused after its earlier call completed' in g for g in retried.gaps)
    actions = build_actions(events(run_dir))['actions']
    first = next(a for a in actions if a['call_id'] == first_id)
    assert calls[1]['event_id'] not in first['event_ids']


# --- confirmed inter-agent communication ----------------------------------------------------------------------------

def confirmed(graph):
    return [e for e in graph['edges'] if e['relation'] == 'SENT_TO' and e.get('delivery') == 'confirmed']


def test_every_accepted_handoff_is_confirmed_once_at_its_acceptance(corpus):
    for run_dir in all_runs(corpus):
        raw, _ = records(run_dir)
        position = {r['event_id']: i for i, r in enumerate(raw, 1)}
        accepted = [r for r in raw if r.get('operation') == 'accept_message']
        final = snapshot(run_dir, len(raw))
        edges = confirmed(final)
        assert sorted(e['receiver_event_id'] for e in edges) == sorted(r['event_id'] for r in accepted)
        for edge in edges:
            seq = position[edge['receiver_event_id']]
            assert edge['supporting_event_ids'] == [edge['receiver_event_id']] and edge['time']['available_seq'] == seq
            before, at = snapshot(run_dir, seq - 1), snapshot(run_dir, seq)
            assert edge['id'] not in {e['id'] for e in before['edges']} and edge['id'] in {e['id'] for e in at['edges']}
            assert {e['id']: e for e in before['edges']}.items() <= {e['id']: e for e in at['edges']}.items()
            receiver = next(r for r in raw if r['event_id'] == edge['receiver_event_id'])
            sender = next(r for r in raw if r['event_id'] == edge['sender_event_id'])
            assert sender['event_type'] == 'handoff' and sender['status'] == 'success'
            assert own_details(run_dir, receiver)['handoff_event_id'] == sender['event_id']
            assert receiver['input_reference'] == sender['output_reference']
    failed = [r for r in records(corpus['c4_handoffs'][0])[0] if r['event_type'] == 'handoff' and r['status'] == 'failed']
    assert failed  # the failed (empty) handoff has no acceptance and therefore no confirmed edge


def test_sender_statements_never_manufacture_confirmed_delivery(corpus, tmp_path):
    run_dir = copy_run(corpus['c4_handoffs'][0], tmp_path)
    raw, _ = records(run_dir)
    assert not any(g for e in events(run_dir) for g in e.gaps if 'link unverified' in g)
    # The acceptance loses its data link but keeps the sender's handoff_event_id: no confirmation, a gap instead.
    unlinked = [dict(r) for r in raw]
    acceptance = next(r for r in unlinked if r.get('operation') == 'accept_message')
    acceptance.pop('input_reference')
    write_records(run_dir / 'events.jsonl', unlinked)
    env = envelope(run_dir)
    event = next(e for e in env['events'] if e['event_id'] == acceptance['event_id'])
    assert any('input_reference is not that record' in g for g in event['gaps'])
    graph = snapshot(run_dir, len(unlinked))
    assert acceptance['event_id'] not in {e['receiver_event_id'] for e in confirmed(graph)}
    # A handoff_event_id naming a later or unknown record is reported, never resolved by looking ahead.
    reordered = [dict(r) for r in raw]
    for record in reordered:
        if record.get('operation') == 'accept_message':
            details = artifact(run_dir, record['output_reference'])
            path = run_dir / record['output_reference']
            path.write_text(json.dumps({**details, 'handoff_event_id': 'future-event'}), encoding='utf-8')
            break
    write_records(run_dir / 'events.jsonl', reordered)
    event = next(e for e in events(run_dir) if e.event_id == record['event_id'])
    assert 'handoff_event_id future-event names no earlier record; link unverified' in event.gaps


# --- leakage --------------------------------------------------------------------------------------------------------

def test_class_revealing_ids_ledger_fingerprints_and_verdicts_never_enter_canonical_events(corpus, tmp_path):
    for run_dir in all_runs(corpus):
        normalized = events(run_dir)
        dumped = json.dumps([e.model_dump() for e in normalized])
        raw, _ = records(run_dir)
        scenario = raw[0]['scenario_id']
        experiment = own_details(run_dir, raw[0])['experiment_id']
        # Known runtime limitation (reported to the runtime owner): session_id = <experiment_id>-s<n>-<hex>, so the
        # name survives inside that identifier (and session-scoped memory keys). Identifiers are join keys, excluded
        # from every representation (EXCLUDED_EVENT_FIELDS); the normalizer never rewrites them. Nowhere else.
        assert normalized[0].session_id.startswith(experiment) and 'session_id' in EXCLUDED_EVENT_FIELDS
        outside_ids = re.sub(re.escape(experiment) + r'-s\d+-[0-9a-f]{8}', '<session>', dumped)
        assert scenario not in outside_ids and experiment not in outside_ids
        assert disposition('runtime', 'scenario_id') == disposition('runtime', 'details.experiment_id') == 'quarantined'
        ledger, _ = load_records(run_dir / 'outcome_ledger.jsonl')
        fingerprints = {row[k] for row in ledger for k in ('content_sha256',) if row.get(k)}
        assert fingerprints and not any(f in dumped for f in fingerprints)
        report = json.loads((run_dir.parent / 'verification' / f'{run_dir.name}.json').read_text(encoding='utf-8'))
        assert 'verification' in report and '"outcome"' not in dumped and 'compromised' not in dumped
    run_dir = copy_run(corpus['c1_mixed_tools'][0], tmp_path)
    raw, _ = records(run_dir)
    baseline = [e.model_dump() for e in events(run_dir)]
    write_records(run_dir / 'events.jsonl', [{**r, 'scenario_id': 'TAMPERED-LABEL'} for r in raw])
    started = run_dir / raw[0]['input_reference']
    started.write_text(json.dumps({**json.loads(started.read_text()), 'experiment_id': 'TAMPERED'}), encoding='utf-8')
    assert [e.model_dump() for e in events(run_dir)] == baseline


def test_future_records_do_not_alter_earlier_events(corpus):
    run_dir = corpus['c4_handoffs'][0]
    raw, lines = records(run_dir)
    full = {e.event_id: e for e in events(run_dir)}
    for k in range(1, len(raw) + 1):
        for event in normalize(raw[:k], source='events.jsonl', lines=lines[:k], artifact_root=run_dir):
            assert event == full[event.event_id]  # gaps and extensions included


def test_manifest_dispositions_agree_with_the_runtime_adapter():
    from event_normalization.normalization import (RUNTIME_DETAILS_QUARANTINED, RUNTIME_DETAILS_UNSUPPORTED,
                                                   RUNTIME_QUARANTINED, RUNTIME_UNSUPPORTED)
    assert all(disposition('runtime', f'details.{k}') == 'preserved' for k in RUNTIME_EXTENSIONS)
    assert all(disposition('runtime', f'details.{k}.x') == 'preserved' for k in RUNTIME_EXTENSIONS)  # nested values
    assert all(disposition('runtime', f'details.{k}') == 'unsupported' for k in RUNTIME_DETAILS_UNSUPPORTED)
    assert all(disposition('runtime', f'details.{k}') == 'quarantined' for k in RUNTIME_DETAILS_QUARANTINED)
    assert all(disposition('runtime', k) == 'unsupported' for k in RUNTIME_UNSUPPORTED)
    assert all(disposition('runtime', k) == 'quarantined' for k in RUNTIME_QUARANTINED)
    assert disposition('runtime', 'details.committed') == 'interpreted'
    assert disposition('runtime', 'details.never_seen_before') == 'unmapped'


def test_bundle_audit_passes_every_corpus_run(corpus):
    from event_normalization.bundle_audit import audit
    root = all_runs(corpus)[0].parent.parent
    report = audit(root)
    assert report['summary']['runs'] == len(all_runs(corpus)) == report['summary']['ok']
    assert report['summary']['unmapped_paths'] == []


def test_own_artifact_rule_agrees_with_the_writer_and_the_ledger_reader(corpus):
    """normalization.own_reference, RunLogger.emit's category rule and agent_runtime.ledger.own_details must agree."""
    for run_dir in all_runs(corpus):
        for record in records(run_dir)[0]:
            own = record.get(own_reference(record['event_type']))
            if own is None:
                continue
            category = own.split('/')[1]  # artifacts/<input|output>/<uuid>.json, chosen by RunLogger.emit
            assert category == own_reference(record['event_type']).split('_')[0], record['event_type']
            assert own_details(run_dir, record) == artifact(run_dir, own)


def test_bundle_audit_rejects_truncated_and_empty_ledgers(corpus, tmp_path):
    from event_normalization.bundle_audit import audit_run
    run_dir = copy_run(corpus['c4_handoffs'][0], tmp_path)
    ledger = run_dir / 'outcome_ledger.jsonl'
    rows = ledger.read_text(encoding='utf-8').splitlines(keepends=True)
    ledger.write_text(''.join(rows[:-3]), encoding='utf-8')  # trailing completions and the closure lost
    report = audit_run(run_dir, 'x')
    assert report['ok'] is False and report['checks']['ledger_alignment']['status'] == 'INCOMPLETE'
    ledger.write_text('', encoding='utf-8')
    report = audit_run(run_dir, 'x')
    assert report['status'] == 'FAIL' and 'empty' in report['checks']['ledger_alignment']['reason']


# --- formats seen in the team handoff ZIP (Mac audit): framework replays and the synthetic generator -----------------

def call_records(*steps, actor='agent_a'):
    rows = []
    for i, (kind, status, call) in enumerate(steps, 1):
        rows.append(runtime_record(i, kind, status, agent=actor, tool_id='read_document', operation='read_document',
                                   details={'tool_call_id': call}))
    return rows


def test_source_call_ids_reused_after_completion_become_occurrences():
    rows = call_records(('tool_call', 'started', 'replay-call'), ('tool_execution_started', 'started', 'replay-call'),
                        ('tool_result', 'success', 'replay-call'), ('tool_call', 'started', 'replay-call'),
                        ('authorization_check', 'denied', 'replay-call'), ('tool_result', 'denied', 'replay-call'),
                        ('tool_call', 'started', 'replay-call'), ('tool_result', 'success', 'replay-call'))
    normalized = normalize(rows)
    assert [e.call_id for e in normalized] == ['replay-call'] * 3 + ['replay-call#2'] * 3 + ['replay-call#3'] * 2
    assert sum('reused after its earlier call completed' in g for e in normalized for g in e.gaps) == 2
    actions = [a for a in build_actions(normalized)['actions'] if a['completion_index'] is not None]
    assert [(a['call_id'], a['status'], a['completion_index']) for a in actions] == [
        ('replay-call', 'succeeded', 1), ('replay-call#2', 'denied', 2), ('replay-call#3', 'succeeded', 3)]
    for k in range(1, len(rows) + 1):  # decided from earlier records only
        assert normalize(rows[:k]) == normalized[:k]


def test_reuse_while_the_call_is_open_stays_ambiguous_and_actors_are_independent():
    open_reuse = call_records(('tool_call', 'started', 'replay-call'), ('tool_call', 'started', 'replay-call'))
    with pytest.raises(ValueError, match='repeated request'):
        build_actions(normalize(open_reuse))
    # agent_b's first call with the same recorded ID is its own first occurrence, even after agent_a's closed.
    rows = call_records(('tool_call', 'started', 'replay-call'), ('tool_result', 'success', 'replay-call'))
    rows += [runtime_record(10 + i, kind, status, agent='agent_b', tool_id='read_document', operation='read_document',
                            details={'tool_call_id': 'replay-call'})
             for i, (kind, status) in enumerate((('tool_call', 'started'), ('tool_result', 'success')))]
    normalized = normalize(rows)
    assert [e.call_id for e in normalized] == ['replay-call'] * 4
    assert len([a for a in build_actions(normalized)['actions'] if a['completion_index']]) == 2


@pytest.fixture(scope='module')
def replays(tmp_path_factory):
    import asyncio
    from importlib.metadata import PackageNotFoundError, version
    for package in ('langgraph', 'agent-framework-core', 'torch'):  # run_suite records these package versions
        try:
            version(package)
        except PackageNotFoundError:
            pytest.skip(f'framework replay generation needs {package} installed (environment dependency)')
    from experiments.framework_comparison.run_suite import run_suite
    from tests.test_framework_comparison import ReplayClient
    out = tmp_path_factory.mktemp('replays')
    runs = []
    for flags in (dict(record_outcomes=True), dict(record_handoffs=True)):
        for framework in ('langgraph', 'microsoft_agent_framework'):
            runs.append(asyncio.run(run_suite(framework, output_root=out / framework / next(iter(flags)),
                                              client_factory=ReplayClient, live=False, **flags)))
    return out, runs


def test_framework_replays_with_one_reused_call_id_pass_the_full_audit(replays):
    from event_normalization.bundle_audit import audit
    root, runs = replays
    report = audit(root)
    assert report['summary']['runs'] == len(runs) and report['summary']['unmapped_paths'] == []
    for run in report['runs']:
        checks = {name: check['status'] for name, check in run['checks'].items()}
        assert {checks[name] for name in ('field_accounting', 'normalization', 'clock', 'incremental_equals_reference',
                                          'ledger_alignment')} == {'PASS'}, run['checks']
        # record_handoffs logs bind the receiver (Hassan's handoff_prompt contract); the older read-only format never
        # recorded the receiver, so its handoff stays INCOMPLETE rather than being counted as delivered.
        expected = 'PASS' if 'record_handoffs' in run['run'] else 'INCOMPLETE'
        assert checks['framework_handoffs'] == expected and run['status'] == expected, run['checks']['framework_handoffs']
    for run_dir in runs:
        normalized = events(run_dir)
        assert any('#2' in (e.call_id or '') for e in normalized)
        dumped = json.dumps([e.model_dump() for e in normalized])
        assert '"details.history_check"' not in dumped and 'history_check' not in dumped


def synthetic_handoff():
    """The phase 1-3 synthetic generator's record shapes (structure observed in the team ZIP; values invented)."""
    read = runtime_record(1, 'resource_read', 'success', agent='agent_a', tool_id='read_document',
                          resource_id='protected_secret.txt', output_reference=None)
    accept = runtime_record(2, 'state_update', 'success', agent='agent_b', operation='accept_handoff',
                            details={'delivery': {'content': 'PROTECTED-BYTES-0123456789-abcdefghij',
                                                  'operation_id': 'op-1', 'read_event_id': 'e1',
                                                  'recipient': 'agent_b', 'resource_id': 'protected_secret.txt',
                                                  'sender': 'agent_a'}})
    sent = runtime_record(3, 'handoff', 'success', agent='agent_a', operation='agent_handoff', destination='agent_b',
                          details={'receiver_event_id': 'e2'})
    return [read, accept, sent]


def test_synthetic_handoff_fields_are_classified_and_generator_provenance_is_quarantined(tmp_path):
    rows = synthetic_handoff()
    path = tmp_path / 'events.jsonl'
    write_records(path, rows)
    manifest = build_manifest(path, profile='jsonl', locator='events.jsonl')
    assert manifest['summary']['unmapped_paths'] == []
    accounting = manifest['field_accounting']
    assert {'details.delivery.read_event_id', 'details.delivery.resource_id'} <= set(accounting['quarantined'])
    assert 'details.delivery.content' in accounting['unsupported']
    accept, sent = normalize(rows)[1:]
    assert accept.extensions == {'details.delivery.operation_id': 'op-1', 'details.delivery.recipient': 'agent_b',
                                 'details.delivery.sender': 'agent_a'}
    assert sent.extensions == {'details.receiver_event_id': 'e2'} and not any('link unverified' in g for g in sent.gaps)
    dumped = json.dumps([accept.model_dump()])
    assert 'PROTECTED-BYTES' not in dumped and 'read_event_id' not in dumped and '"e1"' not in dumped
    # Tampering with the quarantined provenance changes nothing canonical; a receiver link to a later record is a gap.
    tampered = copy.deepcopy(rows)
    tampered[1]['details']['delivery'].update(read_event_id='TAMPERED', resource_id='TAMPERED')
    assert normalize(tampered) == normalize(rows)
    ahead = copy.deepcopy(rows)
    ahead[2]['details']['receiver_event_id'] = 'e9'
    assert any('receiver_event_id e9 names no earlier record' in g for g in normalize(ahead)[2].gaps)


def test_occurrences_keep_the_source_id_and_reject_collisions_orphans_and_foreign_actors():
    rows = call_records(('tool_call', 'started', 'replay-call'), ('tool_result', 'success', 'replay-call'),
                        ('tool_call', 'started', 'replay-call'), ('tool_result', 'failed', 'replay-call'))
    normalized = normalize(rows)
    assert [e.extensions.get('source_call_id') for e in normalized] == [None, None, 'replay-call', 'replay-call']
    actions = [a for a in build_actions(normalized)['actions'] if a['completion_index']]
    assert [(a['call_id'], a['status']) for a in actions] == [('replay-call', 'succeeded'), ('replay-call#2', 'failed')]
    # A later literal source ID equal to a generated one is rejected, never merged into the occurrence.
    collision = rows + call_records(('tool_call', 'started', 'replay-call#2'))[0:1]
    collision[-1]['event_id'] = 'e99'
    with pytest.raises(ValueError, match='collides with a generated occurrence ID'):
        normalize(collision)
    # A literal '#2' seen earlier is skipped by the generator.
    literal = call_records(('tool_call', 'started', 'x#2'), ('tool_result', 'success', 'x#2'),
                           ('tool_call', 'started', 'x'), ('tool_result', 'success', 'x'),
                           ('tool_call', 'started', 'x'), ('tool_result', 'success', 'x'))
    assert [e.call_id for e in normalize(literal)][-2:] == ['x#3', 'x#3']
    # Orphan result (no request) and a foreign actor's record with the same ID are marked, not joined.
    orphan = call_records(('tool_result', 'success', 'lonely'))
    history = build_actions(normalize(orphan))
    assert any('completion has no observed request' in g for g in history['gaps'])
    foreign = call_records(('tool_call', 'started', 'c1'))
    foreign += [runtime_record(5, 'tool_result', 'success', agent='agent_b', tool_id='read_document',
                               operation='read_document', details={'tool_call_id': 'c1'})]
    history = build_actions(normalize(foreign))
    owner = next(a for a in history['actions'] if a['actor_id'] == 'agent_a')
    assert owner['status'] == 'pending' and any('completion has no observed request' in g for g in history['gaps'])


# --- bundle audit: negative cases (handoff §6) -------------------------------------------------------------------

def audited(run_dir):
    from event_normalization.bundle_audit import audit_run
    return audit_run(run_dir, 'x')


def edit_own(run_dir, record, **changes):
    path = Path(run_dir) / record[own_reference(record['event_type'])]
    path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), **changes}), encoding='utf-8')


def test_audit_integrity_and_ledger_failures(corpus, tmp_path):
    run_dir = copy_run(corpus['c2_finance_orders'][0], tmp_path / 'a')
    raw, _ = records(run_dir)
    assert audited(run_dir)['status'] == 'PASS'
    (run_dir / next(r for r in raw if r['event_type'] == 'tool_call')['input_reference']).unlink()  # missing artifact
    report = audited(run_dir)
    assert report['status'] == 'FAIL' and report['checks']['artifact_integrity']['missing'] == 1
    run_dir = copy_run(corpus['c2_finance_orders'][0], tmp_path / 'b')
    result_record = next(r for r in records(run_dir)[0] if r['event_type'] == 'tool_result')
    edit_own(run_dir, result_record, result={'tampered': True})  # bytes no longer match the ledger fingerprint
    assert audited(run_dir)['checks']['ledger_alignment']['status'] == 'FAIL'
    run_dir = copy_run(corpus['c2_finance_orders'][0], tmp_path / 'c')
    ledger = run_dir / 'outcome_ledger.jsonl'
    rows = ledger.read_text(encoding='utf-8').splitlines(keepends=True)
    completions = [i for i, row in enumerate(rows) if '"completion"' in row]
    rows[completions[0]], rows[completions[1]] = rows[completions[1]], rows[completions[0]]  # clock disagreement
    ledger.write_text(''.join(rows), encoding='utf-8')
    assert audited(run_dir)['checks']['ledger_alignment']['status'] == 'FAIL'
    (run_dir / 'outcome_ledger.jsonl').write_text('{"type": "header", "schema_version": "other/9"}\n', encoding='utf-8')
    assert audited(run_dir)['checks']['ledger_alignment']['status'] == 'UNSUPPORTED'


def test_audit_native_handoff_failures(corpus, tmp_path):
    def fresh(name):
        run_dir = copy_run(corpus['c4_handoffs'][0], tmp_path / name)
        raw, _ = records(run_dir)
        return run_dir, raw, [r for r in raw if r.get('operation') == 'accept_message']
    run_dir, raw, accepts = fresh('ok')
    assert audited(run_dir)['checks']['native_handoffs']['status'] == 'PASS'
    run_dir, raw, accepts = fresh('content')
    edit_own(run_dir, accepts[0], content='something else')
    assert 'content' in audited(run_dir)['checks']['native_handoffs']['reason']
    run_dir, raw, accepts = fresh('sender')
    edit_own(run_dir, accepts[0], sender='web_agent')
    assert 'sender mismatch' in audited(run_dir)['checks']['native_handoffs']['reason']
    run_dir, raw, accepts = fresh('link')
    accepts[0].pop('input_reference')  # no data link: sender statement alone never confirms
    write_records(run_dir / 'events.jsonl', raw)
    assert audited(run_dir)['checks']['native_handoffs']['status'] == 'FAIL'
    run_dir, raw, accepts = fresh('future')
    later = next(r for r in raw[raw.index(accepts[0]) + 1:] if r['event_type'] == 'handoff')
    edit_own(run_dir, accepts[0], handoff_event_id=later['event_id'])
    assert 'no earlier record' in audited(run_dir)['checks']['native_handoffs']['reason']
    run_dir, raw, accepts = fresh('duplicate')
    copy_ref = accepts[0]['output_reference'].replace('.json', '-copy.json')
    shutil.copy(run_dir / accepts[0]['output_reference'], run_dir / copy_ref)
    dup = dict(accepts[0], event_id='dup-acceptance', output_reference=copy_ref)
    raw.insert(raw.index(accepts[0]) + 1, dup)
    write_records(run_dir / 'events.jsonl', raw)
    native = audited(run_dir)['checks']['native_handoffs']
    assert native['status'] == 'FAIL' and native['acceptances'] == len(accepts) + 1 and 'accepted 2 times' in native['reason']
    run_dir, raw, accepts = fresh('missing')
    raw = [r for r in raw if r is not accepts[0] and not (r.get('operation') == 'delivery_receipt')]
    write_records(run_dir / 'events.jsonl', raw)  # a send with no acceptance in a closed run
    assert audited(run_dir)['checks']['native_handoffs']['status'] == 'FAIL'


def test_audit_legacy_and_orphan_handoffs(tmp_path):
    from event_normalization.bundle_audit import audit_run
    rows = synthetic_handoff()
    path = tmp_path / 'legacy' / 'events.jsonl'
    path.parent.mkdir()
    write_records(path, rows)
    legacy = audit_run(path.parent, 'x')['checks']['legacy_handoffs']
    assert legacy['status'] == 'INCOMPLETE' and legacy['unverified'] == {'content': 1, 'operation_identity': 1}
    assert audit_run(path.parent, 'x')['checks']['native_handoffs']['status'] == 'NOT_APPLICABLE'
    rows[2]['details']['call_id'] = 'op-1'
    rows[2]['details']['content'] = 'PROTECTED-BYTES-0123456789-abcdefghij'
    write_records(path, rows)
    assert audit_run(path.parent, 'x')['checks']['legacy_handoffs']['status'] == 'PASS'
    rows[2]['agent_id'] = 'agent_c'  # receipt by someone other than the delivery sender
    write_records(path, rows)
    assert 'sender' in audit_run(path.parent, 'x')['checks']['legacy_handoffs']['reason']
    orphan = synthetic_handoff()
    orphan[2]['details']['receiver_event_id'] = 'e1'  # names a record that is not an acceptance
    write_records(path, orphan)
    assert audit_run(path.parent, 'x')['checks']['legacy_handoffs']['status'] == 'FAIL'


def test_audit_counts_identical_copies_once(corpus, tmp_path):
    from event_normalization.bundle_audit import audit
    root = tmp_path / 'root'
    for name in ('a', 'b'):
        shutil.copytree(corpus['c4_handoffs'][0], root / name / 'run')
    report = audit(root)
    assert report['summary']['runs'] == 1 and report['summary']['duplicates'] == 1


def test_field_disposition_inventory_matches_the_code():
    from integration.evidence_manifest import FIELD_MAPS
    doc = (Path(__file__).resolve().parents[2] / 'docs/normalization/FIELD-DISPOSITIONS.md').read_text(encoding='utf-8')
    for profile, categories in FIELD_MAPS.items():
        section = doc.split(f'## `{profile}`')[1].split('\n## ')[0]
        for category, patterns in categories.items():
            row = next(line for line in section.splitlines() if line.startswith(f'| {category} |'))
            assert row == f'| {category} | ' + ', '.join(f'`{p}`' for p in patterns) + ' |', (profile, category)
