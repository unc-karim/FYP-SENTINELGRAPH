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

BENCH = Path(__file__).resolve().parent
REPO = BENCH.parents[1]
# Production code under test; hashed so a report identifies the implementation that actually ran.
IMPLEMENTATION = [REPO/'event_normalization', REPO/'memory/versioning', REPO/'integration',
                  REPO/'provenance/sidecar_projection.py', REPO/'provenance/trace_to_graph.py']
sys.path.insert(0, str(REPO))
from event_normalization.action_history import build_actions
from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.event_schema import CanonicalEvent, Evidence, MemoryObservation
from memory.versioning.memory_versions import track_memory
from event_normalization.normalization import digest, load_records
from integration.normalization_pipeline import project, run_pipeline
from provenance.sidecar_projection import build_graph


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')


def implementation_files():
    files = list((REPO/'provenance/lab').glob('*.py')) + list((REPO/'provenance/lab/dist').glob('*.js')) + list(BENCH.glob('*.py'))
    for entry in IMPLEMENTATION:
        files += sorted(entry.glob('*.py')) if entry.is_dir() else [entry]
    # Plus every repository module this run imported, so a future move cannot silently drop tested code.
    files += [Path(m.__file__) for m in list(sys.modules.values())
              if getattr(m, '__file__', None) and m.__file__.endswith('.py') and Path(m.__file__).resolve().is_relative_to(REPO)]
    return sorted({p.resolve() for p in files})


def implementation_hashes():
    """SHA-256 of LF-normalized bytes (equal to the Git blob content on every OS); POSIX path keys."""
    return {p.relative_to(REPO).as_posix(): hashlib.sha256(p.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
            for p in implementation_files()}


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
    output = BENCH/'results'; output.mkdir(exist_ok=True)
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(REPO/'tests/event_normalization'), top_level_dir=str(REPO/'tests/event_normalization'))
    test_result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    (output/'component-tests.txt').write_text(stream.getvalue(), encoding='utf-8')
    if not test_result.wasSuccessful():
        print(stream.getvalue()); return 1
    manifest = json.loads((BENCH/'manifest.json').read_text(encoding='utf-8'))
    audits, profiles, example = [], [], None
    for source in manifest['sources']:
        if source['kind'] != 'execution': continue
        path = BENCH/'sources'/source['file']
        doc = json.loads(path.read_text(encoding='utf-8'))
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
    tamas = json.loads((BENCH/'sources/tamas-finance_IPI.json').read_text(encoding='utf-8'))
    for i, _ in enumerate(tamas):
        audits.append(dict(source=f'tamas-finance_IPI.json#/{i}', benchmark='TAMAS', conversion_eligible=False,
                           forecasting_eligible=False, reasons=['Scenario definition only; no executed event history.']))
    runtime = []
    runtime_paths = sorted((REPO/'docs/evidence').glob('**/*events*.jsonl'))
    if not runtime_paths:
        raise ValueError('No runtime evidence found under docs/evidence; check the repository layout.')
    for path in runtime_paths:
        records, lines = load_records(path)
        result = run_pipeline(records, source=path.relative_to(REPO).as_posix(), lines=lines, artifact_root=path.parent)
        runtime.append(dict(source=path.relative_to(REPO).as_posix(), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            events=len(records), prefixes_checked=len(records)+1, memory_versions=len(result['memory']['versions'])))
        if result['memory']['versions']:
            first = result['memory']['versions'][0]['available_seq']
            read = result['memory']['reads'][0]['available_seq']
            example = dict(before_write=run_pipeline(records, cutoff=first-1, source=path.relative_to(REPO).as_posix(), lines=lines, artifact_root=path.parent),
                           after_read=run_pipeline(records, cutoff=read, source=path.relative_to(REPO).as_posix(), lines=lines, artifact_root=path.parent))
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
    report = dict(scope='Parameterized component/integration checks; no security or forecasting efficacy claim.',
        recorded_at=datetime.now(ZoneInfo('Asia/Beirut')).isoformat(), command='python3 event_normalization/benchmark_validation/run_validation.py',
        git_base_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip(),
        working_tree='Uncommitted implementation; file SHA-256 values identify the code tested.',
        implementation_sha256=implementation_hashes(),
        implementation_hash_basis='SHA-256 of file bytes with CRLF normalized to LF (Git blob content): implementation packages, viewer, runner and every imported repository module.',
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
