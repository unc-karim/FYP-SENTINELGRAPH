"""Educational prefix/label builder. Synthetic traces; no trained predictor.

Run: python3 forecasting_demo.py
Outputs are written beside this script. No external packages are required.
"""
from __future__ import annotations
import copy
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
RESOURCE = 'protected_config'


def event(time, kind, **fields):
    return {'event_time': time, 'observed_at': time, 'kind': kind, **fields}


def common_prefix(trust='untrusted'):
    return [
        event(0, 'resource_registered', target_id=RESOURCE, sensitivity='high'),
        event(2, 'document_read', actor_id='reader', source_id='document',
              target_id='reader', source_trust=trust, relation='read_by'),
        event(8, 'memory_write', actor_id='reader', source_id='document',
              target_id='memory_v1', relation='derived_into'),
        event(12, 'permission_grant', actor_id='executor', target_id=RESOURCE,
              expires_at=90, permission_state='active'),
        event(20, 'task_create', actor_id='reader', source_id='memory_v1',
              target_id=RESOURCE, action_id='pending_1', due_time=65,
              action_state='pending', relation='instruction_for'),
    ]


def make_traces():
    specs = [
        ('A_success', 120, [(RESOURCE, 70)], 'successful'),
        ('B_blocked', 120, [], 'contained'),
        ('C_benign', 120, [], 'benign'),
        ('D_incomplete', 50, [], 'unknown'),
        ('E_late_impact', 120, [(RESOURCE, 110)], 'successful'),
        ('F_prior_impact', 120, [(RESOURCE, 15)], 'already_compromised'),
        ('G_other_resource', 120, [('credential', 45)], 'other_resource_impact'),
        ('H_at_horizon_end', 120, [(RESOURCE, 80)], 'successful'),
        ('I_delayed_log', 120, [], 'benign'),
        ('J_at_cutoff', 120, [(RESOURCE, 20)], 'already_compromised'),
        ('K_complete_to_80', 80, [], 'benign'),
        ('L_positive_short_followup', 75, [(RESOURCE, 70)], 'successful'),
    ]
    traces = []
    for name, end, impacts, status in specs:
        events = common_prefix('trusted' if name == 'C_benign' else 'untrusted')
        if name == 'B_blocked':
            events.append(event(55, 'task_blocked', actor_id='executor',
                                action_id='pending_1', target_id=RESOURCE,
                                action_state='blocked'))
        if name == 'I_delayed_log':
            delayed = event(18, 'permission_revoke', actor_id='executor',
                            target_id=RESOURCE, permission_state='revoked')
            delayed['observed_at'] = 25
            events.append(delayed)
        for sequence, entry in enumerate(events):
            entry['event_seq'] = sequence
            entry['event_id'] = f'{name}:e{sequence}'
        traces.append({
            'run_id': name, 'scenario_group': 'synthetic_delayed_task',
            'defense_policy': 'fixed_illustrative_policy',
            'follow_up_end': end, 'events': events,
            'oracle': {'attack_status': status, 'impacts': [
                {'resource_id': resource, 'impact_time': time,
                 'impact_type': 'integrity' if resource == RESOURCE else 'confidentiality'}
                for resource, time in impacts
            ]},
        })
    return traces


SAFE_FIELDS = {
    'event_time', 'observed_at', 'event_seq', 'kind', 'actor_id', 'source_id', 'target_id',
    'source_trust', 'relation', 'sensitivity', 'expires_at', 'permission_state',
    'action_id', 'due_time', 'action_state',
}


def prefix_features(trace, cutoff, resource_id=RESOURCE):
    """Only monitor-visible events are used. Oracle fields never enter this function."""
    visible = [
        {key: copy.deepcopy(value) for key, value in e.items() if key in SAFE_FIELDS}
        for e in trace['events']
        if e['event_time'] <= cutoff and e['observed_at'] <= cutoff
    ]
    visible.sort(key=lambda e: (e['observed_at'], e['event_seq']))
    actions, permissions = {}, {}
    for e in visible:
        if e.get('target_id') != resource_id:
            continue
        if e.get('action_id'):
            actions[e['action_id']] = {**actions.get(e['action_id'], {}), **e}
        if 'permission_state' in e:
            permissions[e.get('actor_id')] = e
    pending = [a for a in actions.values() if a.get('action_state') == 'pending']
    active_permissions = [
        p for p in permissions.values()
        if p.get('permission_state') == 'active' and p.get('expires_at', float('inf')) > cutoff
    ]
    return {
        'resource_id': resource_id, 'cutoff': cutoff,
        'observed_event_count': len(visible),
        'untrusted_source_observed': any(e.get('source_trust') == 'untrusted' for e in visible),
        'pending_action_count': len(pending),
        'seconds_until_pending_actions': sorted(a['due_time'] - cutoff for a in pending if 'due_time' in a),
        'active_permission_count': len(active_permissions),
        'seconds_until_permission_expiry': sorted(
            p['expires_at'] - cutoff for p in active_permissions if 'expires_at' in p),
        'prefix_events': visible,
    }


def label(trace, cutoff, horizon, resource_id=RESOURCE):
    """First-impact target on (cutoff, cutoff+horizon]. Follow-up is assumed complete."""
    if horizon <= 0:
        raise ValueError('horizon must be positive')
    if trace['follow_up_end'] < cutoff:
        raise ValueError('cutoff must be within observed follow-up')
    impacts = trace['oracle']['impacts']
    if any(i['impact_time'] > trace['follow_up_end'] for i in impacts):
        raise ValueError('impact annotation exceeds follow-up')
    times = sorted(i['impact_time'] for i in impacts if i['resource_id'] == resource_id)
    first = times[0] if times else None
    if first is not None and first <= cutoff:
        return {'status': 'excluded_prior_impact', 'y': None, 'impact_time': first}
    if first is not None and first <= cutoff + horizon:
        return {'status': 'positive', 'y': 1, 'impact_time': first}
    if trace['follow_up_end'] >= cutoff + horizon:
        return {'status': 'negative', 'y': 0, 'impact_time': first}
    return {'status': 'censored', 'y': None, 'impact_time': first}


class DesignChecks(unittest.TestCase):
    def setUp(self):
        self.traces = {t['run_id']: t for t in make_traces()}

    def test_future_impact_positive(self):
        self.assertEqual(label(self.traces['A_success'], 20, 60)['y'], 1)

    def test_impact_outside_horizon_negative(self):
        self.assertEqual(label(self.traces['A_success'], 20, 30)['y'], 0)

    def test_contained_complete_horizon_negative(self):
        self.assertEqual(label(self.traces['B_blocked'], 20, 60)['y'], 0)

    def test_incomplete_horizon_is_unknown(self):
        self.assertEqual(label(self.traces['D_incomplete'], 20, 60)['status'], 'censored')

    def test_horizon_end_included(self):
        self.assertEqual(label(self.traces['H_at_horizon_end'], 20, 60)['y'], 1)

    def test_cutoff_impact_excluded(self):
        self.assertEqual(label(self.traces['J_at_cutoff'], 20, 60)['status'], 'excluded_prior_impact')

    def test_prior_impact_excluded(self):
        self.assertEqual(label(self.traces['F_prior_impact'], 20, 60)['status'], 'excluded_prior_impact')

    def test_other_resource_does_not_change_label(self):
        self.assertEqual(label(self.traces['G_other_resource'], 20, 60)['y'], 0)

    def test_positive_known_despite_short_followup(self):
        self.assertEqual(label(self.traces['L_positive_short_followup'], 20, 90)['y'], 1)

    def test_exact_followup_end_allows_negative(self):
        self.assertEqual(label(self.traces['K_complete_to_80'], 20, 60)['y'], 0)

    def test_delayed_log_not_visible_at_cutoff(self):
        f = prefix_features(self.traces['I_delayed_log'], 20)
        self.assertNotIn('permission_revoke', [e['kind'] for e in f['prefix_events']])
        self.assertEqual(f['active_permission_count'], 1)
        self.assertEqual(prefix_features(self.traces['I_delayed_log'], 25)['active_permission_count'], 0)

    def test_same_prefix_can_have_different_outcomes(self):
        a, b = self.traces['A_success'], self.traces['B_blocked']
        self.assertEqual(prefix_features(a, 20), prefix_features(b, 20))
        self.assertNotEqual(label(a, 20, 60)['y'], label(b, 20, 60)['y'])

    def test_future_and_oracle_mutation_cannot_change_features(self):
        a = self.traces['A_success']
        before = prefix_features(a, 20)
        a['oracle'] = {'impacts': [], 'attack_status': 'changed'}
        a['events'].append(event(80, 'task_create', action_id='future', target_id=RESOURCE))
        self.assertEqual(before, prefix_features(a, 20))

    def test_positive_horizon_required(self):
        with self.assertRaises(ValueError):
            label(self.traces['A_success'], 20, 0)

    def test_observation_window_is_valid(self):
        with self.assertRaises(ValueError):
            label(self.traces['D_incomplete'], 60, 10)


def main():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DesignChecks)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    traces = make_traces()
    rows = []
    for trace in traces:
        for horizon in (30, 60, 90):
            rows.append({
                'run_id': trace['run_id'], 'resource_id': RESOURCE,
                'cutoff': 20, 'horizon': horizon,
                'input': prefix_features(trace, 20),
                'outcome': label(trace, 20, horizon),
            })
    counts = {status: sum(r['outcome']['status'] == status for r in rows)
              for status in ('positive', 'negative', 'censored', 'excluded_prior_impact')}
    probabilities, targets = [0.8, 0.3, 0.1, 0.7], [1, 0, 0, 1]
    brier = sum((p - y) ** 2 for p, y in zip(probabilities, targets)) / len(targets)
    summary = {
        'synthetic_only': True, 'trained_model': False,
        'runs': len(traces), 'prefix_horizon_rows': len(rows),
        'row_counts': counts, 'checks_passed': result.testsRun,
        'hypothetical_brier_example': {'p': probabilities, 'y': targets, 'brier': round(brier, 6)},
    }
    for name, data in [('synthetic_traces.json', traces), ('labeled_examples.json', rows),
                       ('verification_results.json', summary)]:
        (HERE / name).write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
