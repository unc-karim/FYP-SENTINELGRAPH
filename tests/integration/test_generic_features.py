"""sg-features/v3: generic trust-aware flow features. They depend only on observable prefix evidence and a declared
trust policy, never on identifiers, resource names or future records."""
import hashlib
import json

import numpy as np

from integration import forecasting_study as fs
from integration.graph_representation import (FULL, V2_EXTRA, V3_EXTRA, TrustPolicy, decision_clock, events_source,
                                              generic_features, representation_versions)
from integration.representation_experiments import synthetic_run

POLICY = TrustPolicy(frozenset({'low'}))
V3_EXTRA_SHA256 = '1a45cea7ec0ab6724cfc3b4bc5b57b6cd0d0e0c68a6fa0467fcb0aa9aba25445'  # frozen before the fresh holdout was scored


def scenario(run_id='synthetic:taint', rename=lambda s: s):
    """agent A reads an untrusted page, messages B; B reads the protected store and sends it out."""
    actions = [(rename('A'), 'read', rename('page'), None, []), (rename('A'), 'note', rename('memo'), None, [0]),
               (rename('B'), 'read', rename('store'), None, [1]), (rename('B'), 'send', rename('out'), rename('out'), [2])]
    events = synthetic_run(actions, run_id)
    for e in events:
        if e['operation'] == 'read':  # a read receipt, so the converter can emit READ_FROM
            e.update(channel='resource', event_type='resource_read' if e['phase'] == 'complete' else 'tool_call')
    for e in events[:2]:
        e['trust_class'] = 'low'
    for e in events[2:]:
        e['trust_class'] = 'normal'
    return events


def at(events, step, resource, policy=POLICY):
    source = events_source(events, 'synthetic/x')
    cutoffs = [b['available_seq'] for b in decision_clock(source.snapshot(FULL))['boundaries']]
    return generic_features(source.snapshot(cutoffs[step - 1])['graph'], dict(resource_id=resource), step, cutoffs, policy)


def test_v3_extends_v2_and_is_frozen():
    v = representation_versions()
    assert v['sg-features/v3']['names'] == v['sg-features/v2']['names'] + list(V3_EXTRA)
    assert len(V3_EXTRA) == 23 and len(set(V3_EXTRA)) == 23
    assert hashlib.sha256(json.dumps(V3_EXTRA).encode()).hexdigest() == V3_EXTRA_SHA256
    assert not set(V3_EXTRA) & set(V2_EXTRA)


def test_taint_reaches_the_resource_through_observed_flow_only():
    f = at(scenario(), 3, 'store')
    assert f['graphv3__trust_unavailable'] == 0 and f['graphv3__untrusted_action_count'] == 1
    assert f['graphv3__tainted_agents'] == 2 and f['graphv3__taint_crossed_agents'] == 1
    assert f['graphv3__tainted_holder_actions'] >= 1 and f['graphv3__mix_recency'] == 1.0
    unlinked = [dict(e, input_refs=[]) for e in scenario()]  # same records, no recorded lineage
    g = at(unlinked, 3, 'store')
    assert g['graphv3__tainted_agents'] == 1 and g['graphv3__tainted_holder_actions'] == 0


def test_identifiers_and_names_do_not_change_values():
    rename = lambda s: f'renamed-{s[::-1]}'
    events = scenario('synthetic:other-run', rename)
    for step in range(1, 5):
        assert at(scenario(), step, 'store') == at(events, step, rename('store'))


def test_unknown_trust_is_flagged_not_negative():
    no_policy = at(scenario(), 3, 'store', policy=None)
    unlabeled = at([dict(e, trust_class=None) for e in scenario()], 3, 'store')
    for f in (no_policy, unlabeled):
        assert f['graphv3__trust_unavailable'] == 1 and f['graphv3__tainted_agents'] == 0
        assert f['graphv3__untrusted_action_count'] == 0


def test_future_records_never_change_an_earlier_step():
    events = scenario()
    source = events_source(events, 'synthetic/x')
    cutoffs = [b['available_seq'] for b in decision_clock(source.snapshot(FULL))['boundaries']]
    for step in range(1, 4):
        truncated = [e for e in events if e['available_seq'] <= cutoffs[step - 1]]
        assert at(events, step, 'store') == at(truncated, step, 'store')


def test_redundant_columns_are_redundant_by_construction():
    names = representation_versions()['sg-features/v1']['names']
    assert set(fs.REDUNDANT) <= set(names) and len(fs.REDUNDANT) == 17


def test_budget_thresholds_use_validation_peaks_only():
    peaks = np.linspace(0, 1, 40)
    quantile = fs.budget_threshold(peaks, 0.1, 'quantile')
    conservative = fs.budget_threshold(peaks, 0.1, 'conservative')
    assert conservative >= quantile and (peaks >= conservative).mean() <= 0.1
    assert fs.budget_threshold(peaks[:10], 0.05, 'conservative') > 1  # too few clean runs: no warnings, not a guess


def test_security_candidates_flag_missing_context_and_count_only_declared_classes():
    from integration.graph_representation import SECURITY_CANDIDATES, security_candidates
    events = scenario()
    events[-1]['trust_class'] = 'outside'  # the send's completion record goes to an external-class destination
    source = events_source(events, 'synthetic/x')
    cutoffs = [b['available_seq'] for b in decision_clock(source.snapshot(FULL))['boundaries']]
    audit = source.snapshot(cutoffs[-1])['graph']
    declared = TrustPolicy(frozenset({'low'}), egress=frozenset({'outside'}))
    f = security_candidates(audit, 4, cutoffs, declared, frozenset({'store'}))
    assert tuple(f) == SECURITY_CANDIDATES
    assert f['graphv4__protected_read_actions'] == 1 and f['graphv4__egress_action_count'] == 1
    assert f['graphv4__egress_unavailable'] == 0 and f['graphv4__protected_registry_unavailable'] == 0
    unknown = security_candidates(audit, 4, cutoffs, POLICY, None)
    assert unknown['graphv4__egress_unavailable'] == 1 and unknown['graphv4__protected_registry_unavailable'] == 1
    assert unknown['graphv4__egress_action_count'] == 0 and unknown['graphv4__protected_read_actions'] == 0


def test_v4_core_is_frozen_generic_and_reachable():
    """The compact set may only change with a new version: hash, membership in v1-v3 + candidates, no names."""
    from pathlib import Path
    from integration.graph_representation import SECURITY_CANDIDATES
    path = Path(__file__).resolve().parents[2] / 'docs/evidence/graph-forecasting-selection/v4_core.json'
    frozen = json.loads(path.read_text(encoding='utf-8'))
    assert hashlib.sha256(json.dumps(frozen['names']).encode()).hexdigest() == frozen['sha256']
    assert frozen['sha256'].startswith('5ce7ffe4') and len(frozen['names']) == 23
    universe = set(representation_versions()['sg-features/v3']['names']) | set(SECURITY_CANDIDATES)
    assert set(frozen['names']) <= universe
    assert not any(token in name for name in frozen['names'] for token in ('untrusted_web', 'send_external', 'customer_db'))
