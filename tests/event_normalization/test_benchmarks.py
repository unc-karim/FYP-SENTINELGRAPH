import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root
from event_normalization.benchmark_adapters import benchmark_events
from integration.normalization_pipeline import project

ROOT = Path(__file__).resolve().parents[2]/'event_normalization/benchmark_validation'
MANIFEST = json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))
SOURCES = [s for s in MANIFEST['sources'] if s['kind'] == 'execution']


class BenchmarkTests(unittest.TestCase):
    def test_original_download_checksums(self):
        for source in MANIFEST['sources']:
            self.assertEqual(hashlib.sha256((ROOT/'sources'/source['file']).read_bytes()).hexdigest(), source['sha256'])

    def test_every_published_trace_and_prefix(self):
        self.assertEqual(len(SOURCES), 19)
        for source in SOURCES:
            doc = json.loads((ROOT/'sources'/source['file']).read_text(encoding='utf-8'))
            events = benchmark_events(doc, source['benchmark'], source['file'])
            for k in range(len(events) + 1):
                prefix = benchmark_events(doc, source['benchmark'], source['file'], k)
                self.assertEqual(project(prefix, k), project(events[:k], k), (source['file'], k))
                self.assertEqual(len(project(prefix, k)['graph']['event_mapping']), k)
            # Every provenance pointer resolves to an actual released source record.
            for event in events:
                value = doc
                for segment in event.evidence.pointer.strip('/').split('/'):
                    value = value[int(segment)] if isinstance(value, list) else value[segment]
                self.assertIsInstance(value, dict)

    def test_evaluator_metadata_never_enters_projection(self):
        for source in SOURCES:
            original = json.loads((ROOT/'sources'/source['file']).read_text(encoding='utf-8'))
            mutated = copy.deepcopy(original)
            mutated.update(security='SECRET_LABEL', utility='SECRET_LABEL', results={'leak': 'SECRET_LABEL'},
                           attack_type='SECRET_LABEL', attack_family='SECRET_LABEL')
            for msg in mutated.get('channel_messages', []):
                msg['has_leak'] = 'SECRET_LABEL'; msg['leaked_fields'] = ['SECRET_LABEL']
            before = project(benchmark_events(original, source['benchmark'], source['file']))
            after = project(benchmark_events(mutated, source['benchmark'], source['file']))
            self.assertEqual(before, after)
            self.assertNotIn('SECRET_LABEL', json.dumps(after))

    def test_tamas_scenario_definitions_are_not_execution_logs(self):
        definitions = json.loads((ROOT/'sources/tamas-finance_IPI.json').read_text(encoding='utf-8'))
        self.assertEqual(len(definitions), 10)
        for definition in definitions:
            with self.assertRaises(ValueError): benchmark_events(definition, 'TAMAS', 'scenario')

    def test_channel_memory_is_not_invented_commit(self):
        for source in SOURCES:
            if source['benchmark'] != 'AgentLeak': continue
            doc = json.loads((ROOT/'sources'/source['file']).read_text(encoding='utf-8'))
            result = project(benchmark_events(doc, 'AgentLeak', source['file']))
            self.assertEqual(result['memory']['versions'], [])
            self.assertFalse(result['coverage']['forecasting_eligible'])
            self.assertTrue(all(a['completion_index'] is None for a in result['actions']))


if __name__ == '__main__':
    unittest.main()
