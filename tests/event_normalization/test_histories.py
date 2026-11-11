import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root
from event_normalization.action_history import build_actions
from event_normalization.event_schema import CanonicalEvent, Evidence, MemoryObservation
from memory.versioning.memory_versions import track_memory


def event(seq, kind='tool_call', **fields):
    values = dict(run_id='r', event_id=f'e{seq}', actor_id='a', event_type=kind,
                  channel='tool', phase='request', status='requested', available_seq=seq,
                  operation='read', call_id='c1', evidence=Evidence(source='test', pointer=f'line:{seq}', basis='runtime_record'))
    return CanonicalEvent(**{**values, **fields})


def memory(seq, operation='write', revision=None, content='a', **fields):
    from event_normalization.normalization import digest
    return event(seq, 'memory_'+operation, channel='memory', phase='complete', status='succeeded',
                 call_id=None, memory=MemoryObservation(resource_id='shared/key', operation=operation,
                     version_id=revision, content=content, content_hash=digest(content), committed=operation=='write'), **fields)


class ActionTests(unittest.TestCase):
    def test_pending_retry_delayed_result(self):
        events = [event(1), event(2, 'tool_result', phase='complete', status='failed'),
                  event(3, call_id='retry-2'), event(4, call_id='pending-3'),
                  event(5, 'tool_result', call_id='retry-2', phase='complete', status='succeeded')]
        before = build_actions(events[:4]); after = build_actions(events)
        self.assertEqual([a['completion_index'] for a in before['actions']], [1, None, None])
        self.assertEqual([a['completion_index'] for a in after['actions']], [1, 2, None])
        self.assertEqual(before['actions'][1]['id'], after['actions'][1]['id'])

    def test_same_call_id_different_actor_is_separate(self):
        result = build_actions([event(1), event(2, actor_id='other')])
        self.assertEqual(len(result['actions']), 2)

    def test_reused_call_id_and_conflicting_operations_rejected(self):
        with self.assertRaisesRegex(ValueError, 'reused'):
            build_actions([event(1), event(2, phase='complete', status='failed'), event(3)])
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            build_actions([event(1), event(2, operation='write', phase='complete', status='succeeded')])

    def test_nested_receipt_does_not_advance_clock(self):
        result = build_actions([event(1), event(2, 'resource_read', channel='resource', call_id=None,
            parent_call_id='c1', phase='complete', status='succeeded'),
            event(3, 'tool_result', phase='complete', status='succeeded')])
        self.assertEqual(len(result['actions']), 1)
        self.assertEqual(result['actions'][0]['completion_index'], 1)
        self.assertEqual(result['actions'][0]['completed_at_seq'], 3)

    def test_ambiguous_concurrency_never_guesses(self):
        result = build_actions([event(1, call_id=None), event(2, call_id=None),
                                event(3, call_id=None, phase='complete', status='succeeded')])
        self.assertEqual(len(result['actions']), 3)
        self.assertTrue(any('ambiguous' in gap for gap in result['gaps']))

    def test_policy_and_delayed_receipt_share_explicit_call(self):
        events = [event(1), event(2, 'authorization_check', channel='policy', phase='instant', status='succeeded'),
                  event(3, 'tool_result', phase='complete', status='succeeded'),
                  event(4, 'resource_read', channel='resource', phase='complete', status='succeeded')]
        result = build_actions(events)
        self.assertEqual(len(result['actions']), 1)
        self.assertEqual(result['actions'][0]['event_ids'], ['e1', 'e2', 'e3', 'e4'])
        self.assertEqual(result['actions'][0]['completed_at_seq'], 3)
        self.assertEqual(result['actions'][0]['completion_index'], 1)


class MemoryTests(unittest.TestCase):
    def test_overwrite_and_old_version_read(self):
        result = track_memory([memory(1, revision='v1'), memory(2, revision='v2', content='b'),
                               memory(3, 'read', revision='v1')])
        v1, v2 = result['versions']
        self.assertEqual(v2['previous_version_id'], v1['id'])
        self.assertEqual(result['reads'][0]['version_id'], v1['id'])
        self.assertEqual(v1['content'], 'a')
        self.assertIsNone(v2['backend_version_number'])

    def test_failed_write_creates_no_version(self):
        e = event(1, 'memory_write', channel='memory', phase='complete', status='failed',
                  memory=MemoryObservation(resource_id='shared/key', operation='write'))
        self.assertEqual(track_memory([e])['versions'], [])

    def test_unknown_read_does_not_assume_latest(self):
        result = track_memory([memory(1, revision='v1'), memory(2, 'read', content='different')])
        self.assertIsNone(result['reads'][0]['version_id'])

    def test_content_match_ambiguous_identical_writes(self):
        result = track_memory([memory(1), memory(2), memory(3, 'read')])
        self.assertIsNone(result['reads'][0]['version_id'])

    def test_revision_collision_and_conflicting_read(self):
        for events in ([memory(1, revision='v1'), memory(2, revision='v1')],
                       [memory(1, revision='v1'), memory(2, 'read', revision='v1', content='b')]):
            with self.assertRaises(ValueError): track_memory(events)

    def test_session_isolation(self):
        result = track_memory([memory(1, session_id='s1'), memory(2, 'read', session_id='s2')])
        self.assertIsNone(result['reads'][0]['version_id'])


if __name__ == '__main__':
    unittest.main()
