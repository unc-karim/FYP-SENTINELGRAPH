"""Target-conditioned flow marks (flow-marks/1): same walk as the static lin__ block, placed on nodes."""

import json
from pathlib import Path

import numpy as np
import pytest

from forecasting.exporter import potential_flow
from forecasting.flow_labels import COL, FLOW_DIM, aggregates, dense, flow_state, marks, sparse

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / '.runtime/forecasting/native-final'


def node(nid, node_type, seq, label=None, **attrs):
    return dict(id=nid, type=node_type, label=label or nid, attrs=attrs, time=dict(available_seq=seq))


def edge(relation, source, target, seq, **extra):
    return dict(id=f'{relation}:{source}:{target}', relation=relation, source=source, target=target,
                time=dict(available_seq=seq), **extra)


def audit():
    """a reads R (step 1), sends to b (2), b writes memory M (3), c reads M (4); d is denied on R (2)."""
    nodes = [node('A', 'Agent', 1, 'a'), node('B', 'Agent', 1, 'b'), node('C', 'Agent', 1, 'c'), node('D', 'Agent', 1, 'd'),
             node('R', 'Resource', 1, resource_id='db:payroll', namespace=None),
             node('M', 'Resource', 3, resource_id='shared/notes', namespace='memory'),
             node('V', 'Information', 3, kind='memory_version'),
             node('read', 'Activity', 1, 'resource_read'), node('send', 'Activity', 2, 'agent_message'),
             node('deny', 'Activity', 2, 'resource_read'), node('write', 'Activity', 3, 'memory_write'),
             node('mread', 'Activity', 4, 'memory_read'), node('noise', 'Activity', 4, 'tool_call')]
    acts = ('read', 'send', 'deny', 'write', 'mread', 'noise')
    status = dict(read='succeeded', send='succeeded', deny='denied', write='succeeded', mread='succeeded', noise='succeeded')
    actions = [dict(id=f'L{a}', status=status[a], completed_at_seq=1) for a in acts]
    mapping = [dict(activity_id=a, logical_action_id=f'L{a}') for a in acts]
    edges = [edge('ACTED_BY', 'read', 'A', 1), edge('READ_FROM', 'read', 'R', 1),
             edge('ACTED_BY', 'send', 'A', 2), edge('SENT_TO', 'send', 'B', 2, delivery='confirmed'),
             edge('ACTED_BY', 'deny', 'D', 2), edge('TARGETED', 'deny', 'R', 2),
             edge('ACTED_BY', 'write', 'B', 3), edge('WROTE_TO', 'write', 'M', 3), edge('HAS_VERSION', 'M', 'V', 3),
             edge('ACTED_BY', 'mread', 'C', 4), edge('TARGETED', 'mread', 'M', 4),
             edge('ACTED_BY', 'noise', 'D', 4)]
    return dict(nodes=nodes, actions=actions, event_mapping=mapping, edges=edges)


RESOURCE = dict(resource_id='db:payroll', resource_namespace=None)
CUTOFFS = [1, 2, 3, 4]


def test_marks_follow_the_flow_of_r_from_agent_to_agent():
    a = audit()
    index = {n['id']: i for i, n in enumerate(a['nodes'])}
    m = marks(a, 4, CUTOFFS, RESOURCE, index['R'])
    assert m.shape == (len(a['nodes']), FLOW_DIM)
    marked = lambda col: {n['id'] for n in a['nodes'] if m[index[n['id']], COL[col]]}
    assert marked('target') == {'R'}
    assert marked('holder') == {'A', 'B', 'C'}       # D was denied, so it never holds R
    assert marked('direct_reader') == {'A'}
    assert marked('copy') == {'M'}
    assert marked('copy_reader') == {'C'}
    assert marked('copy_version') == {'V'}
    assert marked('denied') == {'deny'}
    assert marked('flow_activity') == {'read', 'send', 'write', 'mread'}
    assert m[index['A'], COL['holder_age']] == pytest.approx(3 / 20)  # holder since step 1, cutoff step 4
    assert m[index['M'], COL['copy_age']] == pytest.approx(1 / 20)


def test_marks_depend_only_on_the_prefix():
    """At step 2 the later write and copy read do not exist yet; marks must not anticipate them."""
    a = audit()
    keep = lambda item: item['time']['available_seq'] <= 2
    prefix = dict(nodes=[n for n in a['nodes'] if keep(n)], edges=[e for e in a['edges'] if keep(e)],
                  actions=a['actions'], event_mapping=a['event_mapping'])
    index = {n['id']: i for i, n in enumerate(prefix['nodes'])}
    m = marks(prefix, 2, CUTOFFS[:2], RESOURCE, index['R'])
    holders = {n['id'] for n in prefix['nodes'] if m[index[n['id']], COL['holder']]}
    assert holders == {'A', 'B'}
    assert m[:, COL['copy']].sum() == 0 and m[:, COL['copy_reader']].sum() == 0


def test_aggregates_equal_the_static_potential_flow_block():
    a = audit()
    for step in range(1, 5):
        assert aggregates(flow_state(a, RESOURCE), a, step, CUTOFFS[:step]) == potential_flow(a, RESOURCE, step, CUTOFFS[:step])


def test_sparse_round_trip():
    a = audit()
    m = marks(a, 4, CUTOFFS, RESOURCE, 4)
    assert np.allclose(dense(sparse(m), len(m)), m, atol=1e-3)


@pytest.mark.skipif(not (NATIVE / 'dataset_manifest.json').exists(), reason='native dataset not present locally')
def test_aggregates_match_potential_flow_on_native_runs():
    """On real runs, at every decision step and for every protected resource."""
    from forecasting.exporter import protected_registry
    from forecasting.native import scored_runs
    from integration.graph_representation import audit_graph_at, build_run, open_source
    checked = 0
    for entry in list(scored_runs(NATIVE))[:6]:
        group = NATIVE / entry['group_path']
        registry = protected_registry(json.loads((group / 'template' / 'policies.json').read_text(encoding='utf-8')))
        source = open_source(group / entry['run_path'] / 'events.jsonl')
        run = build_run(source)
        cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
        for step in range(1, len(cutoffs) + 1):
            a = audit_graph_at(source, run, step)
            for resource in registry:
                assert aggregates(flow_state(a, resource), a, step, cutoffs[:step]) == \
                    potential_flow(a, resource, step, cutoffs[:step])
                checked += 1
    assert checked > 0


def test_strip_gives_the_plain_encoding_2_cache_with_exact_recency(tmp_path, monkeypatch):
    import gzip
    import pickle
    from forecasting import flow_labels
    from forecasting.rgcn import ENCODING, NODE_DIM, RECENCY
    x = np.zeros((21, NODE_DIM), np.float32)
    x[:, RECENCY] = [min(k, 20) / 20.0 for k in range(21)]  # what encode writes
    g = dict(x=x.astype(np.float16), edges={'ACTED_BY': np.array([[0, 1]], np.int32)}, targets={'db:a': 0},
             flow={'db:a': sparse(np.ones((21, FLOW_DIM), np.float32))})
    src = tmp_path / 'graphs_flow.pkl.gz'
    with gzip.open(src, 'wb') as stream:
        pickle.dump(dict(graphs={'run': [g]}, registry=[dict(resource_id='db:a')], encoding=ENCODING,
                         flow_encoding='flow-marks/1'), stream)
    monkeypatch.setattr(flow_labels, 'cache_path', lambda cohort: src)
    out = flow_labels.strip('scripted', tmp_path / 'graphs.pkl')
    cache = pickle.loads(out.read_bytes())
    plain = cache['graphs']['run'][0]
    assert cache['encoding'] == ENCODING and 'flow' not in plain
    assert plain['x'].dtype == np.float32 and plain['edges']['ACTED_BY'].dtype == np.int64
    assert np.array_equal(plain['x'], x)  # bit-identical to encode's float32 output
