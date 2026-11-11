import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root
from event_normalization.normalization import load_records
from integration.normalization_pipeline import project, run_pipeline, validate_graph, write_new_json
from test_histories import event, memory
from test_normalization import EVIDENCE


class PipelineTests(unittest.TestCase):
    def test_all_existing_runtime_prefixes(self):
        paths = list(EVIDENCE.glob('**/*events*.jsonl'))
        self.assertEqual(len(paths), 4, 'The four runtime fixtures must be present.')
        for path in paths:
            rows, lines = load_records(path)
            for k in range(len(rows) + 1):
                full = run_pipeline(rows, cutoff=k, source=str(path), lines=lines, artifact_root=path.parent)
                prefix = run_pipeline(rows[:k], cutoff=k, source=str(path), lines=lines[:k], artifact_root=path.parent)
                self.assertEqual(full, prefix, (path, k))
                self.assertEqual(len(full['graph']['event_mapping']), k)

    def test_layer1_prefixes_and_source_clock(self):
        root = Path(__file__).resolve().parents[2]/'provenance'
        for path in (root/'canonical_validation/inputs').glob('*/trace.jsonl'):
            rows, lines = load_records(path)
            for k in range(len(rows) + 1):
                full = run_pipeline(rows, cutoff=k)
                self.assertEqual(full, run_pipeline(rows[:k], cutoff=k))
                self.assertEqual([a['completion_index'] for a in full['actions']], list(range(1, k + 1)))

    def test_future_mutation_and_policy_changes(self):
        records = [event(1, policy_ref='policy-v1').model_dump(),
                   event(2, 'policy_change', channel='policy', phase='instant', status='succeeded', call_id=None,
                         policy_ref='policy-v2', payload={'policy': {'allow': False}}).model_dump()]
        before = project(records, cutoff=1)
        records[1]['payload'] = {'secret_future': True}
        self.assertEqual(before, project(records, cutoff=1))
        after = project(records)
        self.assertEqual(after['events'][0]['policy_ref'], 'policy-v1')
        self.assertEqual(after['events'][1]['policy_ref'], 'policy-v2')

    def test_delayed_lineage_never_backdates(self):
        events = [event(1, call_id=None, phase='instant', status='succeeded', output_refs=['out1']),
                  event(2, call_id=None, phase='instant', status='succeeded', output_refs=['out2']),
                  event(3, 'lineage_assertion', call_id=None, channel='other', phase='instant', status='unknown',
                        payload={'lineage': {'source_ref': 'out1', 'target_ref': 'out2'}})]
        self.assertFalse(any(e['type'] == 'DERIVED' for e in project(events, 2)['graph']['edges']))
        edge = next(e for e in project(events)['graph']['edges'] if e['type'] == 'DERIVED')
        self.assertEqual(edge['time']['available_seq'], 3)
        self.assertEqual(edge['support'], 'inferred')

    def test_actual_decision_time_requires_receipts(self):
        with self.assertRaisesRegex(ValueError, 'observed_at'):
            project([event(1)], decision_time='2026-10-01T10:00:01Z')
        events = [event(1, observed_at='2026-10-01T10:00:01Z'),
                  event(2, phase='complete', status='succeeded', occurred_at='2026-10-01T10:00:00Z',
                        observed_at='2026-10-01T10:00:03Z')]
        prefix = project(events, decision_time='2026-10-01T10:00:02Z')
        self.assertEqual(len(prefix['events']), 1)
        self.assertIsNone(prefix['actions'][0]['completion_index'])
        with self.assertRaisesRegex(ValueError, 'observation timestamp order'):
            project([event(1, observed_at='2026-10-01T10:00:02Z'),
                     event(2, call_id='c2', observed_at='2026-10-01T10:00:01Z')])

    def test_corrections_append_without_rewriting(self):
        first = event(1, phase='complete', status='failed')
        correction = event(2, 'correction', call_id=None, phase='instant', status='unknown',
                           supersedes_event_id='e1', payload={'note': 'additional evidence'})
        output = project([first, correction])
        self.assertEqual(output['events'][0]['status'], 'failed')
        self.assertEqual(output['events'][1]['supersedes_event_id'], 'e1')
        self.assertEqual(project([first, correction], 1), project([first], 1))

    def test_memory_graph_prefix_and_old_read(self):
        events = [memory(1, revision='v1'), memory(2, revision='v2', content='b'), memory(3, 'read', revision='v1')]
        output = project(events)
        self.assertEqual(len(output['memory']['versions']), 2)
        self.assertEqual(sum(e['type'] == 'PREVIOUS_VERSION' for e in output['graph']['edges']), 1)
        self.assertEqual(project(events, 1), project(events[:1], 1))
        broken = copy.deepcopy(output['graph']); broken['edges'][0]['target'] = 'missing'
        with self.assertRaisesRegex(ValueError, 'dangling'): validate_graph(broken)

    def test_atomic_output_does_not_overwrite_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'result.json'
            write_new_json(path, {'x': 1})
            with self.assertRaises(FileExistsError): write_new_json(path, {'x': 2})
            self.assertEqual(path.read_text(), '{\n  "x": 1\n}\n')
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)


if __name__ == '__main__':
    unittest.main()
