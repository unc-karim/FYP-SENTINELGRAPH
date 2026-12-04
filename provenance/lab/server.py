"""Loopback-only research UI. No fixture writes; graph construction is in memory."""
import argparse
import json
import sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

LAB = Path(__file__).resolve().parent
REPO = LAB.parents[1]
CANONICAL = REPO / 'provenance/canonical_validation'
RESEARCH = REPO / 'research/temporal-provenance'
sys.path.insert(0, str(REPO))
sys.path.insert(1, str(LAB))
from provenance.trace_to_graph import build_prefix, load_trace
from event_normalization.normalization import strict_json
from integration.normalization_pipeline import run_pipeline
from pipeline_sources import catalog as pipeline_catalog, sources as pipeline_sources, read_source
SCENARIOS = {
    'ATK-1': ('Canonical PayeeSwap', CANONICAL / 'inputs/ATK-1/trace.jsonl'),
    'ATK-3': ('Delayed contamination', CANONICAL / 'inputs/ATK-3/trace.jsonl'),
    'ATK-5': ('Two-source contamination', CANONICAL / 'inputs/ATK-5/trace.jsonl'),
    'CTL-1': ('Authorized control', CANONICAL / 'inputs/CTL-1/trace.jsonl'),
}
REPORTS = {p.stem: p for p in RESEARCH.glob('*.md')}
ASSETS = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/style.css': ('style.css', 'text/css'), '/graph_spec.js': ('graph_spec.js', 'text/javascript'), '/pipeline.js': ('pipeline.js', 'text/javascript'), '/history_graph.js': ('history_graph.js', 'text/javascript'), '/forecast.js': ('forecast.js', 'text/javascript')}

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
    def send(self, code, payload, content_type='application/json', csp=None):
        data = json.dumps(payload).encode() if content_type == 'application/json' else payload.encode()
        self.send_response(code)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', csp or "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        route = urlsplit(self.path)
        query = parse_qs(route.query)
        try:
            if route.path in ASSETS:
                filename, mime = ASSETS[route.path]
                return self.send(200, (LAB/'dist'/filename).read_text(encoding='utf-8'), mime)
            if route.path == '/api/pipeline/catalog':
                return self.send(200, pipeline_catalog())
            if route.path == '/api/pipeline':
                selected = query.get('source', [''])[0]
                items = pipeline_sources()
                if selected not in items:
                    return self.send(404, {'error': 'Unknown pipeline source.'})
                cutoff = int(query['cutoff'][0]) if 'cutoff' in query else None
                if cutoff is not None and not 0 <= cutoff <= 100000:
                    raise ValueError('Cutoff must be between 0 and 100000.')
                return self.send(200, read_source(items[selected], cutoff))
            if route.path == '/api/catalog':
                cases = []
                for sid, (name, path) in SCENARIOS.items():
                    trace = load_trace(path)
                    cases.append({'id':sid, 'name':name, 'actions':max(e['action_index'] for e in trace), 'source':'Original frozen fixture' if sid=='ATK-1' else 'Existing scenario regenerated', 'origin':'mock'})
                return self.send(200, {'scenarios':cases, 'reports':list(REPORTS), 'frontend_validation':json.loads((CANONICAL/'frontend_results.json').read_text(encoding='utf-8')), 'validation':json.loads((CANONICAL/'test_results.json').read_text(encoding='utf-8')), 'integrity':json.loads((RESEARCH/'source_assessment/source_integrity.json').read_text(encoding='utf-8'))})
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
            if route.path == '/api/forecast':
                from provenance import forecast_replay
                data = forecast_replay.replay()
                logs = dict(forecast_replay.runs_with_logs())
                return self.send(200, {'models': data['models'], 'note': data['note'],
                                       'runs': [{'run_id': r['run_id'], 'title': r['title'], 'category': r['category'],
                                                 'log': r['run_id'] in logs} for r in data['runs']]})
            if route.path == '/forecast/explorer':
                from provenance import forecast_replay
                from provenance.explorer import render_html
                run, model = query.get('run', [''])[0], query.get('model', ['F10'])[0]
                if run not in dict(forecast_replay.runs_with_logs()) or model not in forecast_replay.MODELS:
                    return self.send(404, {'error': 'Unknown run or model, or the run log is not on this machine.'})
                # The explorer is one self-contained page (inlined D3 and data), framed by this frontend only.
                return self.send(200, render_html(forecast_replay.bundle(run, model)), 'text/html',
                                 csp="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                     "img-src data:; frame-ancestors 'self'; base-uri 'none'")
            if route.path == '/api/inventory':
                return self.send(200, json.loads((LAB/'dist/inventory.json').read_text(encoding='utf-8')))
            if route.path == '/api/report':
                name = query.get('name',['README'])[0]
                if name not in REPORTS: return self.send(404, {'error':'Unknown report.'})
                return self.send(200, {'title':name, 'markdown':REPORTS[name].read_text(encoding='utf-8')})
            return self.send(404, {'error':'Not found.'})
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            return self.send(400, {'error':str(exc)})
        except OSError:
            return self.send(503, {'error':'A required local file is unavailable. Check the project folder and regenerate canonical outputs.'})

    def do_POST(self):
        if self.path not in ('/api/convert', '/api/normalize'): return self.send(404, {'error':'Not found.'})
        # No cross-origin access or file writes. Do not accept browser requests from external origins.
        origin = self.headers.get('Origin')
        if origin and origin not in (f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'):
            return self.send(403, {'error':'Only the local frontend can submit traces.'})
        try:
            size = int(self.headers.get('Content-Length','0'))
            if size <= 0 or size > 2_000_000: return self.send(413, {'error':'Provide a JSON request smaller than 2 MB.'})
            data = strict_json(self.rfile.read(size).decode('utf-8'))
            if self.path == '/api/normalize':
                if not isinstance(data, dict) or not isinstance(data.get('trace'), list) or len(data['trace']) > 500:
                    raise ValueError('Supply a trace array with at most 500 events.')
                # Uploaded references are never read from the local filesystem.
                return self.send(200, run_pipeline(data['trace'], cutoff=data.get('cutoff'), source='uploaded-jsonl'))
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
