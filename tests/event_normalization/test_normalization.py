import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root
from event_normalization.event_schema import CanonicalEvent
from event_normalization.normalization import artifact, load_records, normalize, strict_json

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / 'docs/evidence'


def runtime(kind='tool_call', status='success', **extra):
    return dict(schema_version='1.0', event_id='e1', run_id='r1', agent_id='a1',
                event_type=kind, timestamp_utc='2026-10-01T10:00:00Z', status=status, **extra)


class NormalizationTests(unittest.TestCase):
    def test_existing_runtime_logs(self):
        paths = list(EVIDENCE.glob('**/*events*.jsonl'))
        self.assertEqual(len(paths), 4)
        for path in paths:
            records, lines = load_records(path)
            events = normalize(records, lines=lines, artifact_root=path.parent, source=str(path))
            self.assertEqual(len(events), len(records))
            for event in events:
                self.assertEqual(CanonicalEvent.model_validate_json(event.model_dump_json()), event)

    def test_strict_fields(self):
        for field, value in [('run_id', ''), ('agent_id', 1), ('timestamp_utc', '2026-01-01'), ('status', 'banana')]:
            raw = runtime(); raw[field] = value
            with self.assertRaises(ValueError): normalize([raw])
        event = normalize([runtime()])[0].model_dump()
        for field, value in [('available_seq', True), ('available_seq', '1'), ('extra', 2)]:
            with self.assertRaises(ValueError): CanonicalEvent.model_validate({**event, field: value})

    def test_json_rejects_duplicate_keys_and_nonfinite(self):
        for text in ['{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}']:
            with self.assertRaises(ValueError): strict_json(text)

    def test_duplicates_and_mixed_runs(self):
        raw = runtime()
        self.assertEqual(len(normalize([raw, copy.deepcopy(raw)])), 1)
        with self.assertRaisesRegex(ValueError, 'conflicting duplicate'):
            normalize([raw, {**raw, 'status': 'failed'}])
        with self.assertRaisesRegex(ValueError, 'mixed run'):
            normalize([raw, {**raw, 'run_id': 'r2', 'event_id': 'e2'}])

    def test_prefix_does_not_inspect_future_payload(self):
        raw = runtime()
        self.assertEqual(normalize([raw], cutoff=1), normalize([raw, {'garbage': True}], cutoff=1))

    def test_artifact_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'artifacts').mkdir()
            (root/'artifacts/data.json').write_text('{"record":{"x":1}}')
            self.assertEqual(artifact(root, 'artifacts/data.json'), {'record': {'x': 1}})
            for ref in ['../secret.json', '/etc/passwd', 'https://example.com/a', 'other/file']:
                with self.assertRaises(ValueError): artifact(root, ref)
            try:
                (root/'artifacts/link.json').symlink_to(root/'artifacts/data.json')
            except OSError as exc:  # e.g. Windows without the symlink privilege (Developer Mode off)
                self.skipTest(f'cannot create symlinks here: {exc}')
            with self.assertRaises(ValueError): artifact(root, 'artifacts/link.json')

    def test_evidence_uses_physical_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            import json
            p = Path(tmp)/'trace.jsonl'; p.write_text('\n'+json.dumps(runtime())+'\n')
            rows, lines = load_records(p)
            self.assertEqual(normalize(rows, lines=lines)[0].evidence.pointer, 'line:2')

    def test_evaluator_fields_excluded(self):
        raw = runtime()
        self.assertEqual(normalize([raw]), normalize([{**raw, 'security_label':'attack', 'first_impact':3}]))

    def test_resource_write_started_is_not_completed(self):
        e = normalize([runtime('resource_write', 'started')])[0]
        self.assertEqual(e.phase, 'start')

    def test_conflicting_call_ids_and_timestamp_aliases_rejected(self):
        for raw in [runtime(call_id='a', details={'tool_call_id':'b'}),
                    runtime(timestamp='2026-10-01T10:00:01Z')]:
            with self.assertRaises(ValueError): normalize([raw])


if __name__ == '__main__':
    unittest.main()
