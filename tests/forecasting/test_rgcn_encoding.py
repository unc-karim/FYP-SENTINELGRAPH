"""R-GCN graph encoding (rgcn-encoding/2): each fix of the first version is pinned here."""

import numpy as np
import pytest
import torch

from forecasting import rgcn
from forecasting.rgcn import (ACTIVITY_KINDS, ENCODING, NODE_DIM, RECENCY, RELATIONS, STATUSES, UNRESOLVED, encode,
                              positive_rate, relation_of)

ACT0 = 4  # first activity-kind column (after the 4 node types)
STATUS0 = 4 + len(ACTIVITY_KINDS) + 1 + len(rgcn.INFO_KINDS) + 1 + len(rgcn.NAMESPACES)


def node(nid, node_type, seq, **attrs):
    return dict(id=nid, type=node_type, label=attrs.get('event_type', nid), attrs=attrs, time=dict(available_seq=seq))


def audit():
    """Two agents; a completed read, an unresolved request, a delivered and an undelivered message."""
    nodes = [
        node('ag1', 'Agent', 1, agent_id='a'), node('ag2', 'Agent', 1, agent_id='b'),
        node('read', 'Activity', 1, event_type='resource_read'),
        node('pend', 'Activity', 2, event_type='tool_call'),
        node('msg', 'Activity', 3, event_type='agent_message'),
        node('odd', 'Activity', 3, event_type='run_failed'),
        node('info', 'Information', 1, kind='output_artifact'),
        node('db', 'Resource', 1, resource_id='db:payroll', namespace=None),
        node('mem', 'Resource', 2, resource_id='db:payroll', namespace='memory'),
    ]
    actions = [dict(id='A1', status='succeeded', completed_at_seq=1), dict(id='A2', status='pending', completed_at_seq=None),
               dict(id='A3', status='succeeded', completed_at_seq=3), dict(id='A4', status='unknown', completed_at_seq=3)]
    mapping = [dict(activity_id='read', logical_action_id='A1'), dict(activity_id='pend', logical_action_id='A2'),
               dict(activity_id='msg', logical_action_id='A3'), dict(activity_id='odd', logical_action_id='A4')]
    edges = [dict(id='e1', relation='READ_FROM', source='read', target='db'),
             dict(id='e2', relation='SENT_TO', source='msg', target='ag2', delivery='unconfirmed'),
             dict(id='e3', relation='SENT_TO', source='msg', target='ag2', delivery='confirmed'),
             dict(id='e4', relation='ACTED_BY', source='read', target='ag1')]
    return dict(nodes=nodes, actions=actions, event_mapping=mapping, edges=edges)


REGISTRY = [dict(resource_id='db:payroll', resource_namespace=None)]


def test_activities_are_encoded_by_their_event_type():
    g = encode(audit(), 3, [1, 2, 3], REGISTRY)
    index = {n['id']: i for i, n in enumerate(audit()['nodes'])}
    kinds = g['x'][:, ACT0:ACT0 + len(ACTIVITY_KINDS) + 1]
    assert kinds[index['read'], ACTIVITY_KINDS.index('resource_read')] == 1
    assert kinds[index['pend'], ACTIVITY_KINDS.index('tool_call')] == 1
    assert kinds[index['msg'], ACTIVITY_KINDS.index('agent_message')] == 1
    assert kinds[index['odd'], len(ACTIVITY_KINDS)] == 1  # outside the list: "other"
    assert kinds[[index['ag1'], index['info'], index['db']]].sum() == 0  # only Activities carry a kind
    assert (kinds.sum(1)[[index[a] for a in ('read', 'pend', 'msg', 'odd')]] == 1).all()


def test_sent_to_is_split_by_delivery_and_never_guessed():
    g = encode(audit(), 3, [1, 2, 3], REGISTRY)
    assert len(g['edges']['SENT_TO_EMITTED']) == 1 and len(g['edges']['SENT_TO_ACCEPTED']) == 1
    assert 'SENT_TO' not in RELATIONS
    with pytest.raises(ValueError, match='delivery'):
        relation_of(dict(id='x', relation='SENT_TO'))


def test_target_is_matched_on_namespace_and_identifier():
    g = encode(audit(), 3, [1, 2, 3], REGISTRY)
    nodes = audit()['nodes']
    assert nodes[g['targets']['db:payroll']]['id'] == 'db'  # not the memory key with the same identifier
    duplicated = audit()
    duplicated['nodes'][-1]['attrs']['namespace'] = None
    with pytest.raises(ValueError, match='Resource nodes'):
        encode(duplicated, 3, [1, 2, 3], REGISTRY)
    assert encode(audit(), 3, [1, 2, 3], [dict(resource_id='file:x', resource_namespace=None)])['targets']['file:x'] == -1


def test_status_columns_and_unresolved_actions():
    g = encode(audit(), 3, [1, 2, 3], REGISTRY)
    index = {n['id']: i for i, n in enumerate(audit()['nodes'])}
    x = g['x']
    assert x[index['read'], STATUS0 + STATUSES.index('succeeded')] == 1 and x[index['read'], UNRESOLVED] == 0
    assert x[index['pend'], UNRESOLVED] == 1 and x[index['pend'], STATUS0:STATUS0 + len(STATUSES)].sum() == 0
    assert x[index['odd'], UNRESOLVED] == 1  # unknown outcome
    assert x[:, UNRESOLVED].sum() == 2 and UNRESOLVED == NODE_DIM - 1 and RECENCY == NODE_DIM - 2
    assert x[index['read'], RECENCY] == pytest.approx(2 / 20)  # visible since step 1, cutoff step 3


def test_positive_rate_uses_only_train_labels():
    y = torch.tensor([[1., 1., 1.], [0., 0., 0.], [1., 1., 1.], [0., 0., 0.]])
    known = torch.ones_like(y)
    train = torch.tensor([True, True, False, False])
    assert positive_rate(y, known, train) == pytest.approx(0.5)
    known[1] = 0  # censored labels are not counted
    assert positive_rate(y, known, train) == pytest.approx(1.0)


def test_training_refuses_a_cache_built_by_another_encoding():
    import pandas as pd
    with pytest.raises(ValueError, match='rebuild the cache'):
        rgcn.train(pd.DataFrame(), dict(graphs={}, registry=[], encoding='rgcn-encoding/1'))
    with pytest.raises(ValueError, match='rebuild the cache'):
        rgcn.train(pd.DataFrame(), dict(graphs={}, registry=[]))
    assert ENCODING == 'rgcn-encoding/2'


def test_model_width_follows_the_encoding():
    model = rgcn.RGCN()
    assert model.l1.rel.shape == (2 * len(RELATIONS), NODE_DIM, 32)
    assert np.isclose(sum(p.numel() for p in model.parameters()), 2 * len(RELATIONS) * (NODE_DIM + 32) * 32
                      + (NODE_DIM + 1) * 32 + 33 * 32 + (2 * 32 + 1 + len(rgcn.RTYPES) + 1) * 32 + 33 * len(rgcn.HORIZONS))
