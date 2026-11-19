"""M2-lite: audit-graph conversion of Leen's sg-pipeline/1.0 output.

Evidence files are read only. Leen's producer is imported by package path only.
"""
import copy
import json
from pathlib import Path

import networkx as nx
import pytest

from event_normalization.normalization import load_records
from integration.normalization_pipeline import run_pipeline
from provenance.conversion import RELATION_TYPES, SCHEMA_VERSION, build_audit_graph, dumps, to_networkx

ROOT = Path(__file__).resolve().parents[2]
SHOPPING = ROOT / 'docs/evidence/experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl'
RUNTIME_STREAMS = sorted((ROOT / 'docs/evidence').glob('**/*events*.jsonl'))


def envelope(path, cutoff):
    rows, lines = load_records(path)
    return run_pipeline(rows, cutoff=cutoff, source=path.relative_to(ROOT).as_posix(),
                        lines=lines, artifact_root=path.parent)


def run_id(path):
    return load_records(path)[0][0]['run_id']


@pytest.fixture(scope='module')
def shopping_rows():
    rows, _ = load_records(SHOPPING)
    return rows


def test_runtime_streams_present():
    assert len(RUNTIME_STREAMS) == 4


@pytest.mark.parametrize('path', RUNTIME_STREAMS, ids=lambda p: p.parent.name)
def test_every_prefix_converts_and_conserves_events(path):
    rows, _ = load_records(path)
    for k in range(len(rows) + 1):
        env = envelope(path, k)
        audit = build_audit_graph(env, {'run_id': run_id(path)})
        activities = [n for n in audit['nodes'] if n['type'] == 'Activity']
        assert len(activities) == len(env['events']) == len(audit['event_mapping'])
        assert {m['event_id'] for m in audit['event_mapping']} == {e['event_id'] for e in env['events']}
        assert all(n['time']['available_seq'] <= k for n in audit['nodes'])
        assert all(e['time']['available_seq'] <= k for e in audit['edges'])
        assert audit['forecasting_ready'] is False


def test_node_types_and_ids_preserved(shopping_rows):
    env = envelope(SHOPPING, len(shopping_rows))
    audit = build_audit_graph(env, {'run_id': run_id(SHOPPING)})
    producer = {n['id']: n['type'] for n in env['graph']['nodes']}
    converted = {n['id']: (n['type'], n['producer_type']) for n in audit['nodes']}
    assert set(converted) == set(producer)
    rename = {'Agent': 'Agent', 'Activity': 'Activity', 'Entity': 'Information', 'Resource': 'Resource'}
    assert all(converted[i] == (rename[t], t) for i, t in producer.items())


def test_directions_match_notebook_and_origin_is_reversed(shopping_rows):
    env = envelope(SHOPPING, len(shopping_rows))
    audit = build_audit_graph(env, {'run_id': run_id(SHOPPING)})
    types = {n['id']: n['type'] for n in audit['nodes']}
    origin = {e['id']: e for e in env['graph']['edges']}
    for edge in audit['edges']:
        src_ok, dst_ok = RELATION_TYPES[edge['relation']]
        assert types[edge['source']] in src_ok and types[edge['target']] in dst_ok
        assert edge['supporting_event_ids']
        if edge['relation'] in {'ACTED_BY', 'HAS_VERSION', 'USED'}:
            source_edge = origin[edge['origin_edge_ids'][0]]
            assert (edge['source'], edge['target']) == (source_edge['target'], source_edge['source'])
    acted = [e for e in audit['edges'] if e['relation'] == 'ACTED_BY']
    assert len(acted) == sum(e['type'] == 'ASSOCIATED' for e in env['graph']['edges']) == len(env['events'])
    assert sum(e['relation'] == 'HAS_VERSION' for e in audit['edges']) == \
        sum(e['type'] == 'VERSION_OF' for e in env['graph']['edges'])


def test_all_eleven_relations_declared_and_unmapped_edges_retained(shopping_rows):
    env = envelope(SHOPPING, len(shopping_rows))
    audit = build_audit_graph(env, {'run_id': run_id(SHOPPING)})
    relations = audit['conversion']['relations']
    assert set(relations) == set(RELATION_TYPES)
    # SENT_TO is implemented since m5/1 (D9: executed transfers to a recorded recipient); the rest stay blocked.
    assert {r for r, v in relations.items() if v['status'] == 'blocked'} == {'DELETED', 'PRECEDES', 'CAN_REACH'}
    assert all(v['emitted'] == 0 for r, v in relations.items() if v['status'] == 'blocked')
    unmapped = {u['id'] for u in audit['conversion']['unmapped_producer_edges']}
    mapped = {o for e in audit['edges'] for o in e['origin_edge_ids']}
    assert unmapped | mapped == {e['id'] for e in env['graph']['edges']}
    assert not unmapped & mapped
    assert all(u['reason'] for u in audit['conversion']['unmapped_producer_edges'])


def test_shopping_memory_version_first_appears_at_line_17():
    before = build_audit_graph(envelope(SHOPPING, 16), {'run_id': run_id(SHOPPING)})
    at = build_audit_graph(envelope(SHOPPING, 17), {'run_id': run_id(SHOPPING)})
    assert not [e for e in before['edges'] if e['relation'] == 'HAS_VERSION']
    versions = [e for e in at['edges'] if e['relation'] == 'HAS_VERSION']
    assert len(versions) == 1 and versions[0]['role'] == 'memory_identity'
    info = {n['id']: n for n in at['nodes']}[versions[0]['target']]
    assert info['type'] == 'Information' and info['attrs']['kind'] == 'memory_version'


def test_envelope_not_mutated_or_aliased(shopping_rows):
    env = envelope(SHOPPING, len(shopping_rows))
    pristine = copy.deepcopy(env)
    audit = build_audit_graph(env, {'run_id': run_id(SHOPPING)})
    assert env == pristine
    assert audit['producer_projection'] == pristine
    for node in audit['nodes']:
        node['attrs']['__tamper__'] = True
    audit['producer_projection']['graph']['nodes'][0]['attrs']['__tamper__'] = True
    assert env == pristine


def test_prefix_conversion_ignores_future_records(shopping_rows):
    rows, lines = load_records(SHOPPING)
    k = 20
    source = SHOPPING.relative_to(ROOT).as_posix()
    full = run_pipeline(rows, cutoff=k, source=source, lines=lines, artifact_root=SHOPPING.parent)
    prefix = run_pipeline(rows[:k], cutoff=k, source=source, lines=lines[:k], artifact_root=SHOPPING.parent)
    ctx = {'run_id': run_id(SHOPPING)}
    assert dumps(build_audit_graph(full, ctx)) == dumps(build_audit_graph(prefix, ctx))


def test_serialization_is_deterministic_and_round_trips(shopping_rows):
    ctx = {'run_id': run_id(SHOPPING)}
    first = build_audit_graph(envelope(SHOPPING, len(shopping_rows)), ctx)
    second = build_audit_graph(envelope(SHOPPING, len(shopping_rows)), ctx)
    text = dumps(first)
    assert text == dumps(second)
    assert json.loads(text) == first
    assert first['schema_version'] == SCHEMA_VERSION


def test_networkx_view_uses_explicit_edge_keys(shopping_rows):
    audit = build_audit_graph(envelope(SHOPPING, len(shopping_rows)), {'run_id': run_id(SHOPPING)})
    graph = to_networkx(audit)
    assert isinstance(graph, nx.MultiDiGraph)
    assert graph.number_of_nodes() == len(audit['nodes'])
    assert {k for _, _, k in graph.edges(keys=True)} == {e['id'] for e in audit['edges']}
    for edge in audit['edges']:
        assert graph.edges[edge['source'], edge['target'], edge['id']]['relation'] == edge['relation']


def test_empty_prefix_keeps_explicit_run_context():
    audit = build_audit_graph(envelope(SHOPPING, 0), {'run_id': run_id(SHOPPING)})
    assert audit['nodes'] == [] and audit['edges'] == [] and audit['event_mapping'] == []
    assert audit['run_context']['run_id'] == run_id(SHOPPING)


@pytest.mark.parametrize('mutate, message', [
    (lambda env: env.update(schema_version='sg-pipeline/0.9'), 'unsupported producer schema'),
    (lambda env: env['graph'].update(schema_version='sg-tpg/0.2-sidecar'), 'unsupported producer graph schema'),
    (lambda env: env['graph']['event_mapping'].pop(), 'does not conserve events'),
    (lambda env: env['event_actions'].popitem(), 'event_actions does not conserve events'),
])
def test_rejects_invalid_envelopes(mutate, message):
    env = envelope(SHOPPING, 20)
    mutate(env)
    with pytest.raises(ValueError, match=message):
        build_audit_graph(env, {'run_id': run_id(SHOPPING)})


@pytest.mark.parametrize('ctx', [{}, {'run_id': ''}, {'run_id': 'another-run'}])
def test_rejects_missing_or_mismatched_run_context(ctx):
    with pytest.raises(ValueError, match='run_context|run_id'):
        build_audit_graph(envelope(SHOPPING, 20), ctx)
