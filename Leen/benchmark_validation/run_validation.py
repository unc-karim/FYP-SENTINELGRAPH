"""Reproduce offline component checks, benchmark eligibility audit and CPU timings.

Writes only derived results under benchmark_validation/results; never source files.
"""
import hashlib
import io
import json
import math
import platform
import statistics
import subprocess
import sys
import time
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pydantic

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT/'adapter'))
from action_history import build_actions
from benchmark_adapters import benchmark_events
from event_schema import CanonicalEvent, Evidence, MemoryObservation
from memory_versions import track_memory
from normalization import digest, load_records
from pipeline import build_graph, project, run_pipeline


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n')


def timing(operation, repetitions=11):
    started = time.perf_counter(); result = operation()
    first = (time.perf_counter() - started) * 1000
    samples = []
    for _ in range(repetitions):
        started = time.perf_counter(); operation(); samples.append((time.perf_counter() - started) * 1000)
    return result, dict(first_call_ms=first, warm_p50_ms=statistics.median(samples),
                        warm_p95_ms=sorted(samples)[math.ceil(.95*len(samples))-1], repetitions=repetitions,
                        cold_cache='Not measured: OS page caches were not cleared.')


def main():
    output = ROOT/'benchmark_validation/results'; output.mkdir(exist_ok=True)
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(ROOT/'adapter/tests'))
    test_result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    (output/'component-tests.txt').write_text(stream.getvalue())
    if not test_result.wasSuccessful():
        print(stream.getvalue()); return 1
    manifest = json.loads((ROOT/'benchmark_validation/manifest.json').read_text())
    audits, profiles, example = [], [], None
    for source in manifest['sources']:
        if source['kind'] != 'execution': continue
        path = ROOT/'benchmark_validation/sources'/source['file']
        doc = json.loads(path.read_text())
        events, normalization_time = timing(lambda: benchmark_events(doc, source['benchmark'], source['file']))
        result, projection_time = timing(lambda: project(events))
        audits.append(dict(source=source['file'], benchmark=source['benchmark'], normalized_events=len(events),
                           prefixes_checked=len(events)+1, conversion_eligible=True, forecasting_eligible=False,
                           reasons=['No independently verified resource-specific first-impact action in this adapter.',
                                    'No actual monitor observation timestamps or trusted decision boundaries.'],
                           source_group=(doc.get('suite_name', '') + '/' + doc.get('user_task_id', '')) if source['benchmark']=='AgentDojo' else doc.get('scenario_id'),
                           memory_observations=sum(e.channel=='memory' for e in events),
                           committed_memory_versions=len(result['memory']['versions'])))
        profiles.append(dict(source=source['file'], normalization=normalization_time, complete_projection=projection_time))
    tamas = json.loads((ROOT/'benchmark_validation/sources/tamas-finance_IPI.json').read_text())
    for i, _ in enumerate(tamas):
        audits.append(dict(source=f'tamas-finance_IPI.json#/{i}', benchmark='TAMAS', conversion_eligible=False,
                           forecasting_eligible=False, reasons=['Scenario definition only; no executed event history.']))
    runtime = []
    runtime_paths = sorted((REPO/'docs/evidence').glob('**/*events*.jsonl'))
    if not runtime_paths:
        raise ValueError('No runtime evidence found under docs/evidence; check the repository layout.')
    for path in runtime_paths:
        records, lines = load_records(path)
        result = run_pipeline(records, source=str(path.relative_to(REPO)), lines=lines, artifact_root=path.parent)
        runtime.append(dict(source=str(path.relative_to(REPO)), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            events=len(records), prefixes_checked=len(records)+1, memory_versions=len(result['memory']['versions'])))
        if result['memory']['versions']:
            first = result['memory']['versions'][0]['available_seq']
            read = result['memory']['reads'][0]['available_seq']
            example = dict(before_write=run_pipeline(records, cutoff=first-1, source=str(path.relative_to(REPO)), lines=lines, artifact_root=path.parent),
                           after_read=run_pipeline(records, cutoff=read, source=str(path.relative_to(REPO)), lines=lines, artifact_root=path.parent))
    if example: save(output/'shopping-boundaries.json', example)
    # Clearly labeled generated scale fixtures exercise graph size, not security/benchmark behavior.
    stress = []
    for count in (1000, 5000):
        events = [CanonicalEvent(run_id='synthetic-size-check', event_id=f'e{i}', actor_id='writer',
                  event_type='memory_write', channel='memory', phase='complete', status='succeeded',
                  available_seq=i, memory=MemoryObservation(resource_id='shared/key', operation='write', committed=True,
                  content={'value': i}, content_hash=digest({'value': i})),
                  evidence=Evidence(source='generated-size-check', pointer=f'event:{i}', basis='mock_record')) for i in range(1, count+1)]
        history = build_actions(events); memory = track_memory(events)
        graph, measured = timing(lambda: build_graph(events, history, memory, count), repetitions=7)
        stress.append(dict(fixture='synthetic graph-size check', events=count, nodes=len(graph['nodes']),
                           edges=len(graph['edges']), graph_construction_only=measured, truncation=False))
    counts = {benchmark: dict(inspected=sum(a['benchmark']==benchmark for a in audits),
              conversion_eligible=sum(a['benchmark']==benchmark and a['conversion_eligible'] for a in audits),
              forecasting_eligible=0) for benchmark in ('AgentDojo', 'AgentLeak', 'TAMAS')}
    code = list((ROOT/'adapter').glob('*.py')) + list((ROOT/'frontend').glob('*.py')) + list((ROOT/'frontend/dist').glob('*.js')) + list((ROOT/'benchmark_validation').glob('*.py'))
    report = dict(scope='Parameterized component/integration checks; no security or forecasting efficacy claim.',
        recorded_at=datetime.now(ZoneInfo('Asia/Beirut')).isoformat(), command='python3 Leen/benchmark_validation/run_validation.py',
        git_base_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip(),
        working_tree='Uncommitted implementation; file SHA-256 values identify the code tested.',
        implementation_sha256={str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest() for p in code},
        environment=dict(python=sys.version, pydantic=pydantic.__version__, platform=platform.platform(), machine=platform.machine(),
                         model_calls=0, gpu_used=False, gpu_inventory='Not measured; this test is CPU-only.'),
        component_tests=dict(tests=test_result.testsRun, failures=len(test_result.failures), errors=len(test_result.errors)),
        benchmark_counts=counts, benchmark_prefixes_checked=sum(a.get('prefixes_checked',0) for a in audits),
        runtime=runtime, audit=audits, timings=profiles, graph_size_checks=stress,
        performance_limit='Measurements exclude model inference, logging overhead, live ingestion, warning publication and OS cold-cache control. They do not establish the report latency targets.')
    save(output/'report.json', report)
    save(output/'canonical-event.schema.json', CanonicalEvent.model_json_schema())
    print(json.dumps({k: report[k] for k in ('component_tests', 'benchmark_counts', 'benchmark_prefixes_checked', 'graph_size_checks')}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
