"""Fixed local data-source catalog; HTTP clients cannot choose filesystem paths."""
import json
from pathlib import Path

import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.normalization import load_records, strict_json
from integration.normalization_pipeline import project, run_pipeline

BENCH = REPO/'event_normalization/benchmark_validation'
RUNTIME = REPO/'docs/evidence'


def sources():
    result = {}
    for p in sorted(RUNTIME.glob('**/*events*.jsonl')):
        key = 'runtime:' + p.relative_to(RUNTIME).as_posix()
        result[key] = dict(id=key, name=p.name if p.name != 'events.jsonl' else 'Shopping handoff · real runtime',
                           kind='runtime', path=p)
    for p in sorted((REPO/'provenance/canonical_validation/inputs').glob('*/trace.jsonl')):
        key = 'layer1:' + p.parent.name
        result[key] = dict(id=key, name=p.parent.name+' · Layer-1 mock', kind='layer1', path=p)
    manifest = json.loads((BENCH/'manifest.json').read_text(encoding='utf-8'))
    for item in manifest['sources']:
        if item['kind'] != 'execution': continue
        key = item['benchmark'] + ':' + item['file']
        result[key] = dict(id=key, name=item['file'], kind=item['benchmark'], path=BENCH/'sources'/item['file'])
    return result


def read_source(item, cutoff=None):
    path = item['path']
    if item['kind'] in {'AgentDojo', 'AgentLeak'}:
        events = benchmark_events(strict_json(path.read_text(encoding='utf-8')), item['kind'], path.relative_to(REPO).as_posix(), cutoff)
        return project(events, cutoff)
    rows, lines = load_records(path)
    return run_pipeline(rows, cutoff=cutoff, source=path.relative_to(REPO).as_posix(), lines=lines, artifact_root=path.parent)


def catalog():
    items = []
    for item in sources().values():
        path = item['path']
        if item['kind'] in {'AgentDojo', 'AgentLeak'}:
            count = len(benchmark_events(strict_json(path.read_text(encoding='utf-8')), item['kind'], item['id']))
        else:
            rows, _ = load_records(path)
            count = max((r.get('action_index', i+1) for i, r in enumerate(rows)), default=0)
        items.append({k: v for k, v in item.items() if k != 'path'} | {'observations': count})
    return {'sources': items, 'note': 'Catalog is retrospective metadata. Only a selected prefix is sent to the graph builder.'}
