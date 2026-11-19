"""sg-features/v5 (phase 4): the corrected simulator adapter and the mechanism block. Values depend only on observable
prefix evidence and a declared policy, never on identifiers, names or future records."""
from types import SimpleNamespace

import numpy as np

from integration import forecasting_evaluation as fe
from integration import forecasting_study as fs
from integration.forecasting_optimization import boot_ap_diff
from integration.graph_representation import (FULL, SECURITY_CANDIDATES, V2_EXTRA, V3_EXTRA, V5_EXTRA, TrustPolicy,
                                              decision_clock, events_source, mechanism_features)
from tests.integration.test_generic_features import scenario

POLICY = TrustPolicy(frozenset({'low'}), egress=frozenset({'normal'}))


def at(events, step, resource, policy=POLICY):
    source = events_source(events, 'synthetic/x')
    cutoffs = [b['available_seq'] for b in decision_clock(source.snapshot(FULL))['boundaries']]
    return mechanism_features(source.snapshot(cutoffs[step - 1])['graph'], dict(resource_id=resource), step, cutoffs, policy)


def test_v5_names_are_new_and_unique():
    assert len(V5_EXTRA) == 18 and len(set(V5_EXTRA)) == 18
    assert all(n.startswith('graphv5__') for n in V5_EXTRA)
    assert not set(V5_EXTRA) & (set(V2_EXTRA) | set(V3_EXTRA) | set(SECURITY_CANDIDATES))


def test_untrusted_influence_handed_to_another_agent_arms_it():
    # A reads untrusted 'page', writes 'memo'; B uses the memo, reads 'store', then sends to 'out' (egress class).
    f = at(scenario(), 3, 'store')
    assert f['graphv5__taint_handoffs'] == 1 and f['graphv5__armed_handoff_agents'] == 1
    assert f['graphv5__tainted_read_actions'] == 1 and f['graphv5__tainted_read_recency'] == 1.0
    assert f['graphv5__armed_onset_recency'] == 1.0 and f['graphv5__armed_egress_attempts'] == 0
    g = at(scenario(), 4, 'store')
    assert g['graphv5__armed_egress_attempts'] == 1 and g['graphv5__armed_blocked_egress'] == 0
    unlinked = at([dict(e, input_refs=[]) for e in scenario()], 4, 'store')  # same records, no recorded lineage
    assert unlinked['graphv5__taint_handoffs'] == 0 and unlinked['graphv5__armed_egress_attempts'] == 0


def test_identifiers_and_names_do_not_change_values():
    rename = lambda s: f'renamed-{s[::-1]}'
    for step in range(1, 5):
        assert at(scenario(), step, 'store') == at(scenario('synthetic:other', rename), step, rename('store'))


def test_never_touched_is_not_touched_now():
    before, now = at(scenario(), 2, 'store'), at(scenario(), 3, 'store')
    assert before['graphv5__resource_untouched'] == 1 and before['graphv5__resource_touch_recency'] == 0
    assert now['graphv5__resource_untouched'] == 0 and now['graphv5__resource_touch_recency'] == 1.0


def test_future_records_never_change_an_earlier_step():
    events = scenario()
    cut = len([e for e in events if e['available_seq'] <= next(x['available_seq'] for x in events if x['operation'] == 'send')])
    for step in range(1, 4):
        assert at(events, step, 'store') == at(events[:cut - 1], step, 'store')


def test_without_policy_flow_and_egress_counts_are_zero():
    f = at(scenario(), 4, 'store', policy=None)
    assert f['graphv5__taint_handoffs'] == 0 and f['graphv5__armed_egress_attempts'] == 0
    assert f['graphv5__delivery_actions'] == 0 and f['graphv5__holder_handoffs'] >= 0


def _writer_continues():
    """Agent a writes memory, then reads a protected db while its context is the version it wrote."""
    events = [dict(step=1, actor='a', op='store_write', target='shared_memory', trust='store', status='succeeded'),
              dict(step=2, actor='a', op='resource_read', target='db', trust='protected', status='succeeded')]
    edges = [(1, 'ACTED_BY', 'act:1', 'agent:a'), (1, 'GENERATED', 'act:1', 'info:1'), (1, 'WROTE_TO', 'act:1', 'res:shared_memory'),
             (1, 'HAS_VERSION', 'res:shared_memory', 'info:1'), (2, 'ACTED_BY', 'act:2', 'agent:a'),
             (2, 'USED', 'info:1', 'act:2'), (2, 'READ_FROM', 'res:db', 'act:2'), (2, 'GENERATED', 'act:2', 'info:2')]
    return SimpleNamespace(run_id='x', events=events, edges=edges)


def test_corrected_adapter_keeps_the_writer_context_and_default_reproduces_phase_3():
    run = _writer_continues()
    old, new = fe.canonical_events(run), fe.canonical_events(run, faithful_context=True)
    request = lambda evs: next(e for e in evs if e['operation'] == 'resource_read' and e['phase'] == 'request')
    assert request(old)['input_refs'] == [] and request(new)['input_refs'] == ['poc:x:info:1']
    graph = events_source(new, 'x').snapshot(FULL)['graph']
    kinds = {n['id']: n['attrs'].get('kind') for n in graph['nodes']}
    assert any(e['relation'] == 'USED' and kinds.get(e['target']) == 'memory_version' for e in graph['edges'])


def test_vectorized_bootstrap_matches_the_reference_loop():
    rng = np.random.default_rng(3)
    groups = np.repeat([f'g{i}' for i in range(40)], 25)
    y = (rng.random(1000) < .1).astype(int)
    w = rng.random(1000) + .5
    a, b = rng.random(1000), np.round(rng.random(1000) + y * .3, 2)  # ties included
    ref = fs._boot_task((y, w, groups, a, b, 7, 60))
    got = boot_ap_diff(y, w, groups, a, b, 7, 60)
    assert all(abs(ref[k] - got[k]) < 1e-12 for k in ('mean', 'ci95_low', 'ci95_high')) and ref['repeats'] == got['repeats']


def test_v5_is_frozen_generic_and_reachable():
    import hashlib
    import json
    from integration.forecasting_optimization import BLOCKS, EVIDENCE
    from integration.graph_representation import representation_versions
    frozen = json.loads((EVIDENCE / 'v5.json').read_text(encoding='utf-8'))
    assert frozen['sha256'] == '6d3ace8a72db3133' + frozen['sha256'][16:]
    assert hashlib.sha256(json.dumps(frozen['names']).encode()).hexdigest() == frozen['sha256']
    known = set(representation_versions()['sg-features/v3']['names']) | set(SECURITY_CANDIDATES) | set(V5_EXTRA)
    assert set(frozen['names']) <= known and set(frozen['names']) <= {c for b in BLOCKS.values() for c in b}
    assert not any(token in n for n in frozen['names'] for token in ('web', 'email', 'customer', 'payroll', 'api_keys'))
