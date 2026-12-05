"""Self-contained HTTP integration checks. Binds loopback only, shuts down on exit."""
import json
from pathlib import Path
import sys
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from server import Handler, ThreadingHTTPServer
from pipeline_sources import catalog, read_source, sources


class PipelineHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()

    def request(self, path, body=None, headers=None):
        request = Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                          headers=headers or {'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=15) as response: return response.status, response.read()
        except HTTPError as error:
            with error: return error.code, error.read()

    def test_catalog_and_all_sources(self):
        code, body = self.request('/api/pipeline/catalog')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), catalog())
        runtime_ids = {s['id'] for s in json.loads(body)['sources'] if s['kind'] == 'runtime'}
        self.assertEqual(runtime_ids, {
            'runtime:experiment-001-events-sample.jsonl',
            'runtime:experiment-002-shopping-handoff/run_fae8cc98-33da-4a90-88c6-8aec2f8fc52a/events.jsonl',
            'runtime:framework-comparison/langgraph-events-sample.jsonl',
            'runtime:framework-comparison/microsoft_agent_framework-events-sample.jsonl',
        })
        for key, item in sources().items():
            for cutoff in (0, 1, None):
                query = {'source': key}
                if cutoff is not None: query['cutoff'] = cutoff
                code, body = self.request('/api/pipeline?' + urlencode(query))
                self.assertEqual(code, 200, key)
                self.assertEqual(json.loads(body), read_source(item, cutoff))

    def test_uploaded_runtime_and_invalid_event(self):
        raw = dict(schema_version='1.0', run_id='r', event_id='e', agent_id='a',
                   timestamp_utc='2026-10-01T10:00:00Z', event_type='tool_call', status='success')
        code, body = self.request('/api/normalize', {'trace': [raw], 'cutoff': 1})
        self.assertEqual(code, 200)
        self.assertIsNone(json.loads(body)['actions'][0]['completion_index'])
        raw['agent_id'] = 100
        self.assertEqual(self.request('/api/normalize', {'trace': [raw]})[0], 400)

    def test_uploaded_artifacts_are_never_opened(self):
        raw = dict(schema_version='1.0', run_id='r', event_id='e', agent_id='a',
                   timestamp_utc='2026-10-01T10:00:00Z', event_type='tool_call', status='success',
                   input_reference='/etc/passwd')
        code, body = self.request('/api/normalize', {'trace': [raw]})
        self.assertEqual(code, 200)
        self.assertIn('artifact not loaded', body.decode())

    def test_source_whitelist(self):
        # '../../etc/passwd' itself is cut off by host security software on some Windows machines; any traversal works.
        self.assertEqual(self.request('/api/pipeline?source=../../secret.txt')[0], 404)
        key = next(iter(sources()))
        for cutoff in ('-1', 'NaN', '1.5'):
            self.assertEqual(self.request('/api/pipeline?' + urlencode({'source': key, 'cutoff': cutoff}))[0], 400)

    def test_origin_and_upload_limits(self):
        self.assertEqual(self.request('/api/normalize', {'trace': []}, {'Origin': 'https://untrusted.example'})[0], 403)
        for body in ({'trace': [None]*501}, {'trace': {}}, [], {'trace': [], 'cutoff': True}):
            self.assertEqual(self.request('/api/normalize', body)[0], 400)

    def test_page_is_the_forecast_replay_only(self):
        self.assertIn(b'id="fcFrame"', self.request('/')[1])
        self.assertEqual(self.request('/pipeline.js')[0], 404)
        self.assertEqual(self.request('/history_graph.js')[0], 404)

    def test_saved_forecast_catalog_and_unavailable_model(self):
        status, payload = self.request('/api/forecast')
        self.assertEqual(status, 200)
        recordings = json.loads(payload)['runs']
        self.assertEqual(len(recordings), 18)
        self.assertEqual(recordings[0]['available']['F10'], [1, 3, 5])
        query = urlencode({'run': recordings[0]['run_id'], 'model': 'does-not-exist', 'embedded': '1'})
        self.assertEqual(self.request('/forecast/explorer?' + query)[0], 404)


if __name__ == '__main__':
    unittest.main(verbosity=2)
