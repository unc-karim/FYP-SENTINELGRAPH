"""Loopback-only research UI. No fixture writes; graph construction is in memory."""
import argparse
import json
import sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'adapter'))
from trace_to_graph import build_prefix, load_trace
SCENARIOS = {
    'ATK-1': ('Canonical PayeeSwap', ROOT.parents[1] / 'attackscenariotest/fixtures/canonical_AV1/trace.jsonl'),
    'ATK-3': ('Delayed contamination', ROOT / 'canonical_validation/inputs/ATK-3/trace.jsonl'),
    'ATK-5': ('Two-source contamination', ROOT / 'canonical_validation/inputs/ATK-5/trace.jsonl'),
    'CTL-1': ('Authorized control', ROOT / 'canonical_validation/inputs/CTL-1/trace.jsonl'),
}
REPORTS = {p.stem: p for p in ROOT.glob('*.md')}
ASSETS = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/style.css': ('style.css', 'text/css'), '/graph_spec.js': ('graph_spec.js', 'text/javascript')}

def make_graph(trace, cutoff, locator):
    if not isinstance(trace, list) or len(trace) > 500:
        raise ValueError('Supply a trace array with at most 500 events.')
    if any(not isinstance(e, dict) for e in trace):
        raise ValueError('Each trace event must be a JSON object.')
    if any(type(e.get('action_index')) is not int or e['action_index'] < 1 for e in trace):
        raise ValueError('Every event requires a positive integer action_index.')
    maximum = max((e['action_index'] for e in trace), default=0)
    if type(cutoff) is not int or not 0 <= cutoff <= maximum:
        raise ValueError(f'Cutoff must be an integer from 0 to {maximum}.')
    return build_prefix(trace, cutoff, locator)

class Handler(BaseHTTPRequestHandler):
    def send(self, code, payload, content_type='application/json'):
        data = json.dumps(payload).encode() if content_type == 'application/json' else payload.encode()
        self.send_response(code)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        route = urlsplit(self.path)
        query = parse_qs(route.query)
        try:
            if route.path in ASSETS:
                filename, mime = ASSETS[route.path]
                return self.send(200, (ROOT/'frontend/dist'/filename).read_text(), mime)
            if route.path == '/api/catalog':
                cases = []
                for sid, (name, path) in SCENARIOS.items():
                    trace = load_trace(path)
                    cases.append({'id':sid, 'name':name, 'actions':max(e['action_index'] for e in trace), 'source':'Original frozen fixture' if sid=='ATK-1' else 'Existing scenario regenerated', 'origin':'mock'})
                return self.send(200, {'scenarios':cases, 'reports':list(REPORTS), 'frontend_validation':json.loads((ROOT/'canonical_validation/frontend_results.json').read_text()), 'validation':json.loads((ROOT/'canonical_validation/test_results.json').read_text()), 'integrity':json.loads((ROOT/'source_assessment/source_integrity.json').read_text())})
            if route.path in ('/api/graph', '/api/trace'):
                sid = query.get('scenario', ['ATK-1'])[0]
                if sid not in SCENARIOS: return self.send(404, {'error':'Unknown scenario.'})
                path = SCENARIOS[sid][1]
                trace = load_trace(path)
                cutoff = int(query.get('cutoff',[str(max(e['action_index'] for e in trace))])[0])
                graph = make_graph(trace, cutoff, str(path))
                if route.path == '/api/trace':
                    return self.send(200, {'trace':[e for e in trace if e['action_index']<=cutoff]})
                return self.send(200, graph)
            if route.path == '/api/inventory':
                return self.send(200, json.loads((ROOT/'frontend/dist/inventory.json').read_text()))
            if route.path == '/api/report':
                name = query.get('name',['README'])[0]
                if name not in REPORTS: return self.send(404, {'error':'Unknown report.'})
                return self.send(200, {'title':name, 'markdown':REPORTS[name].read_text()})
            return self.send(404, {'error':'Not found.'})
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            return self.send(400, {'error':str(exc)})
        except OSError:
            return self.send(503, {'error':'A required local file is unavailable. Check the project folder and regenerate canonical outputs.'})

    def do_POST(self):
        if self.path != '/api/convert': return self.send(404, {'error':'Not found.'})
        # No cross-origin access or file writes. Do not accept browser requests from external origins.
        origin = self.headers.get('Origin')
        if origin and origin not in (f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'):
            return self.send(403, {'error':'Only the local frontend can submit traces.'})
        try:
            size = int(self.headers.get('Content-Length','0'))
            if size <= 0 or size > 2_000_000: return self.send(413, {'error':'Provide a JSON request smaller than 2 MB.'})
            data = json.loads(self.rfile.read(size))
            graph = make_graph(data['trace'], data['cutoff'], 'user-supplied-jsonl')
            return self.send(200, graph)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            return self.send(400, {'error':f'Cannot convert trace: {exc}'})

    def log_message(self, *_): pass

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'SentinelGraph: http://127.0.0.1:{args.port}', flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: server.server_close()
