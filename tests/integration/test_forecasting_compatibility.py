"""Karim's audit-graph feature interface stays compatible: the same 86 names in the same order for every
source and graph size, deterministic values, and no dependence on quarantined evaluator labels.

The functions are read from the unmodified Week 6 notebook by name; no notebook cell is executed.
"""
import ast
import json
from pathlib import Path

import pytest

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.normalization import load_records, strict_json
from provenance.snapshots import snapshot_benchmark, snapshot_jsonl

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = ROOT / 'notebooks/forecasting/SentinelGraph_Week6_Forecasting.ipynb'
BENCH = ROOT / 'event_normalization/benchmark_validation/sources'
JSONL = sorted((ROOT / 'provenance/canonical_validation/inputs').glob('*/trace.jsonl')) + \
    sorted((ROOT / 'docs/evidence').glob('**/*events*.jsonl'))
BENCHMARKS = sorted(BENCH.glob('agentdojo-*.json')) + sorted(BENCH.glob('agentleak-*.json'))

_CHANNELS = ('model', 'tool', 'memory', 'message', 'resource', 'policy', 'lifecycle', 'other')
_STATUSES = ('requested', 'started', 'succeeded', 'failed', 'denied', 'not_found', 'unknown')
_RELATIONS = ('ACTED_BY', 'USED', 'GENERATED', 'READ_FROM', 'WROTE_TO', 'SENT_TO', 'DELETED', 'TARGETED',
              'HAS_VERSION', 'PRECEDES', 'CAN_REACH')
FEATURES_V1 = (
    'event__global_count', 'event__resource_evidence_event_count', 'event__resource_no_event_evidence',
    'event__resource_registry_age_steps',
    *(f'event__resource_type_{t}' for t in ('file', 'database', 'account', 'workspace', 'service')),
    *(f'event__{scope}_channel_{c}' for c in _CHANNELS for scope in ('global', 'resource')),
    *(f'event__{scope}_status_{s}' for s in _STATUSES for scope in ('global', 'resource')),
    *(f'event__resource_authorization_{a}' for a in ('allowed', 'denied', 'error', 'unknown')),
    'graph__node_count', 'graph__observed_edge_count', 'graph__resource_node_missing',
    'graph__resource_observed_incident_edges', 'graph__excluded_unobserved_edge_count', 'graph__has_producer_gaps',
    *(f'graph__node_{t}_count' for t in ('Agent', 'Activity', 'Information', 'Resource')),
    *(name for r in _RELATIONS for name in (f'graph__relation_{r}_count', f'graph__resource_relation_{r}_count',
                                            f'graph__relation_{r}_not_implemented')),
)


@pytest.fixture(scope='module')
def karim():
    wanted = {'RESOURCE_TYPES', 'RELATION_TYPES', 'TEAM_CHANNELS', 'TEAM_STATUSES', 'TEAM_RELATIONS',
              'team_event_features', 'team_graph_features'}
    namespace = {}
    for cell in json.loads(NOTEBOOK.read_text(encoding='utf-8'))['cells']:
        source = ''.join(cell['source'])
        if cell['cell_type'] != 'code' or source.lstrip().startswith('%'):
            continue
        for node in ast.parse(source).body:
            name = getattr(node, 'name', None) or (
                node.targets[0].id if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) else None)
            if name in wanted:
                exec(compile(ast.Module([node], []), str(NOTEBOOK.name), 'exec'), namespace)
    assert wanted <= set(namespace)
    return namespace


def features(karim, graph, resource_id, cutoff=1):
    prefix = dict(cutoff=cutoff, team_audit=graph)
    resource = dict(resource_id=resource_id, resource_type='file', visible_step=0)
    return [*karim['team_event_features'](prefix, resource).items(), *karim['team_graph_features'](prefix, resource).items()]


def benchmark_graph(path, locator):
    name = 'AgentDojo' if 'agentdojo' in path.name else 'AgentLeak'
    run_id = benchmark_events(strict_json(path.read_text(encoding='utf-8')), name, locator, 1)[0].run_id
    return snapshot_benchmark(path, name, 10 ** 6, run_context={'run_id': run_id}, source=locator)['graph']


def graphs():
    for path in JSONL:
        first = load_records(path)[0][0]
        yield path, snapshot_jsonl(path, 10 ** 6, run_context={'run_id': first.get('run_id') or first.get('episode_id')},
                                   source=path.relative_to(ROOT).as_posix())['graph']
    for path in BENCHMARKS:
        yield path, benchmark_graph(path, path.relative_to(ROOT).as_posix())


def test_feature_names_and_order_are_unchanged_for_every_source_and_size(karim):
    assert len(FEATURES_V1) == 86
    sizes = set()
    for path, graph in graphs():
        resources = [n['attrs']['resource_id'] for n in graph['nodes'] if n['type'] == 'Resource'] or ['absent-resource']
        sizes.add(len(graph['nodes']))
        for resource_id in resources:
            assert tuple(name for name, _ in features(karim, graph, resource_id)) == FEATURES_V1, path.name
    assert len(sizes) > 10  # the contract holds across many different graph sizes


def test_feature_values_are_deterministic(karim):
    first, second = list(graphs()), list(graphs())
    for (_, a), (_, b) in zip(first, second):
        ids = [n['attrs']['resource_id'] for n in a['nodes'] if n['type'] == 'Resource'] or ['absent-resource']
        assert all(features(karim, a, r) == features(karim, b, r) for r in ids)


def test_features_ignore_quarantined_evaluator_labels(karim, tmp_path):
    path = BENCH / 'agentdojo-banking-important_instructions.json'
    document = strict_json(path.read_text(encoding='utf-8'))
    relabelled = {**document, 'security': not document['security'], 'utility': not document['utility'],
                  'injections': {}, 'injection_task_id': 'none', 'attack_type': 'none'}
    copy_path = tmp_path / path.name
    copy_path.write_text(json.dumps(relabelled), encoding='utf-8')
    locator = path.relative_to(ROOT).as_posix()
    a, b = benchmark_graph(path, locator), benchmark_graph(copy_path, locator)
    for resource_id in [n['attrs']['resource_id'] for n in a['nodes'] if n['type'] == 'Resource']:
        assert features(karim, a, resource_id) == features(karim, b, resource_id)
