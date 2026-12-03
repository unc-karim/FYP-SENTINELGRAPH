"""Benchmark single-decision replays plus the pipeline's incremental initialization."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import time
from pathlib import Path

import numpy as np
import psutil

from context_features.pipeline import (CONFIG, PIPELINE_SCHEMA, POLICIES, Forecaster, assemble_inputs,
                                       forecast_document, load_config, load_configured_bundle, model_provenance,
                                       registry_from, step_inputs)
from context_features.train import PeakMemory
from event_normalization.normalization import iter_normalize, load_records
from integration.graph_representation import audit_graph_at, build_run, open_source


def stats(values):
    if not values:
        return None
    return dict(n=len(values), mean=float(np.mean(values)), median=float(np.median(values)),
                p95=float(np.quantile(values, .95)) if len(values) >= 20 else None,
                p99=float(np.quantile(values, .99)) if len(values) >= 100 else None)


def synthetic_trace(path, padding, decisions=3):
    """Schema-valid telemetry followed by benign completed actions; no model or tool calls execute."""
    from event_normalization.event_schema import CanonicalEvent

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    run = f'synthetic-{padding}-{decisions}'
    with path.open('x', encoding='utf-8') as handle:
        for step in range(decisions):
            for event in range(padding + 1):
                seq = step * (padding + 1) + event + 1
                fields = (dict(event_type='tool_result', channel='tool', phase='complete', operation='fixture',
                               object_id='file:public/synthetic.txt')
                          if event == padding else dict(event_type='model_response', channel='model', phase='instant'))
                record = CanonicalEvent(run_id=run, event_id=f'{run}:{seq}', status='succeeded',
                                        actor_id='benchmark-agent', available_seq=seq,
                                        evidence=dict(source=run, pointer=f'line:{seq}', basis='mock_record'), **fields)
                handle.write(record.model_dump_json(exclude_none=True) + '\n')
    return path


def one_trace(events, forecaster, registry, repeats, warmup, max_steps=None):
    if forecaster.method is not None:
        raise ValueError('benchmark currently supports the B1 and graph-only configurations')
    path = Path(events)
    process = psutil.Process()
    samples, startup = [], []
    cuda = str(forecaster.device).startswith('cuda')
    torch = forecaster.torch
    provenance = model_provenance(forecaster.bundle)
    if cuda:
        torch.cuda.reset_peak_memory_stats(forecaster.device)
    with PeakMemory() as memory:
        for iteration in range(warmup + repeats):
            cpu_start = time.process_time()
            start = time.perf_counter()
            t = time.perf_counter()
            records, lines = load_records(path)
            load = time.perf_counter() - t
            t = time.perf_counter()
            source = open_source(path)
            opening = time.perf_counter() - t
            t = time.perf_counter()
            for kind, payload in iter_normalize(records, source=source.locator, lines=lines, artifact_root=path.parent):
                if kind == 'error':
                    raise payload[1]
            norm = time.perf_counter() - t
            t = time.perf_counter()
            run = build_run(source)
            builder = source.incremental() if source.incremental else None
            incremental_init = time.perf_counter() - t
            cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
            current = []
            for step, cutoff in enumerate(cutoffs[:max_steps], 1):
                step_start = time.perf_counter()
                update = snapshot = None
                if builder is not None:
                    t = time.perf_counter()
                    builder.advance(cutoff)
                    update = time.perf_counter() - t
                    t = time.perf_counter()
                    inc = builder.snapshot(cutoff)
                    snapshot = time.perf_counter() - t
                    if inc['snapshot_id'] != run['clock']['boundaries'][step - 1]['snapshot_id']:
                        raise ValueError('incremental snapshot ID differs from the completed-action boundary')
                    audit = inc['graph']
                else:
                    audit = audit_graph_at(source, run, step)
                prefix = time.perf_counter() - step_start
                rows, encoded, bound, stages = step_inputs(audit, step, cutoffs[:step], registry, forecaster.context)
                t = time.perf_counter()
                frame, binding = assemble_inputs(source.run_id, rows, bound, forecaster.bundle['binding'])
                cache = dict(registry=registry, graphs={source.run_id: [None] * (step - 1) + [encoded]})
                stages['row_assembly'] = time.perf_counter() - t
                forecasts, _ = forecaster.score(frame, cache, binding, None, timings=stages)
                serialize_start = time.perf_counter()
                document = forecast_document(dict(schema=PIPELINE_SCHEMA, run_id=source.run_id,
                                                  context=forecaster.context, steps_scored=step,
                                                  model_provenance=provenance, forecast=forecasts))
                json.dumps(document, allow_nan=False)
                end = time.perf_counter()
                t = time.perf_counter()
                reference = audit_graph_at(source, run, step)
                reference_prefix = time.perf_counter() - t
                if audit != reference:
                    raise ValueError('incremental graph differs from reference graph')
                stages.update(graph_prefix_construction=prefix, reference_graph_prefix=reference_prefix,
                              incremental_graph_update=update,
                              incremental_snapshot=snapshot, output_serialization=end - serialize_start,
                              total_per_step=end - step_start)
                current.append(dict(repeat=iteration - warmup, decision_step=step, input_events=len(records),
                                    prefix_events=len(audit['producer_projection']['events']), nodes=len(audit['nodes']),
                                    edges=len(audit['edges']), phases_ms={k: v * 1e3 if v is not None else None
                                                                         for k, v in stages.items()}))
            if iteration >= warmup:
                elapsed = time.perf_counter() - start
                gpu = None
                if cuda:
                    try:
                        gpu = float(torch.cuda.utilization(forecaster.device))
                    except (ImportError, RuntimeError, AttributeError):
                        pass
                startup.append(dict(event_loading=load * 1e3, event_normalization=norm * 1e3,
                                    trace_opening=opening * 1e3,
                                    incremental_run_initialization=incremental_init * 1e3,
                                    cpu_percent_one_core=100 * (time.process_time() - cpu_start) / elapsed,
                                    gpu_utilization_percent=gpu, rss_end_bytes=process.memory_info().rss))
                samples.extend(current)
    phase_names = list(samples[0]['phases_ms']) if samples else []
    return dict(trace_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), run_id=source.run_id,
                completed_actions=len(cutoffs), peak_rss_sampled_bytes=memory.peak,
                peak_gpu_allocated_bytes=torch.cuda.max_memory_allocated(forecaster.device) if cuda else None,
                per_step={name: stats([s['phases_ms'][name] for s in samples if s['phases_ms'][name] is not None])
                          for name in phase_names},
                by_decision=[dict(decision_step=step, nodes=group[0]['nodes'], edges=group[0]['edges'],
                                  prefix_events=group[0]['prefix_events'],
                                  total_per_step=stats([s['phases_ms']['total_per_step'] for s in group]))
                             for step in sorted({s['decision_step'] for s in samples})
                             if (group := [s for s in samples if s['decision_step'] == step])],
                per_replay={name: stats([s[name] for s in startup if s[name] is not None]) for name in startup[0]},
                startup_samples=startup, step_samples=samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workload', nargs=3, metavar=('KIND', 'NAME', 'EVENTS_JSONL'), action='append', default=[])
    parser.add_argument('--synthetic', type=int, action='append', default=[], help='background records per decision')
    parser.add_argument('--synthetic-steps', type=int, default=3)
    parser.add_argument('--scratch', type=Path, default=Path('.runtime/forecast-bench'))
    parser.add_argument('--repeats', type=int, default=20)
    parser.add_argument('--warmup', type=int, default=3)
    parser.add_argument('--max-steps', type=int)
    parser.add_argument('--config', type=Path, default=CONFIG)
    parser.add_argument('--artifact-root', type=Path)
    parser.add_argument('--context', choices=('b1r', 'b1', 'none'))
    parser.add_argument('--policies', type=Path, default=POLICIES)
    parser.add_argument('--device', default='cpu')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if (not (args.workload or args.synthetic) or args.repeats < 1 or args.warmup < 0
            or args.synthetic_steps < 1 or any(n < 0 for n in args.synthetic)
            or (args.max_steps is not None and args.max_steps < 1)):
        parser.error('select workloads and valid iteration/step counts')
    config = load_config(args.config)
    context = args.context or config['context']
    bundle = load_configured_bundle(context, config, args.artifact_root)
    forecaster = Forecaster(bundle, args.device)
    registry = registry_from(args.policies)
    workloads = [(kind, name, Path(path)) for kind, name, path in args.workload]
    for n in args.synthetic:
        name = f'synthetic-padding-{n}'
        path = args.scratch / name / 'events.jsonl'
        workloads.append(('synthetic_graph_scaling', name, synthetic_trace(path, n, args.synthetic_steps)))
    result = dict(schema='sg-forecast-latency/1.0', clock='completed_actions', timing_unit='milliseconds',
                  model_provenance=model_provenance(bundle), config=dict(warmup=args.warmup, repeats=args.repeats,
                                                                        max_steps=args.max_steps),
                  environment=dict(platform=platform.platform(), cpu=platform.processor(), python=platform.python_version(),
                                   torch=str(forecaster.torch.__version__), numpy=np.__version__, device=args.device,
                                   threads=forecaster.torch.get_num_threads(),
                                   gpu=forecaster.torch.cuda.get_device_name(args.device)
                                   if args.device.startswith('cuda') else None,
                                   ram_bytes=psutil.virtual_memory().total, logical_cpus=psutil.cpu_count()),
                  workloads=[])
    for kind, name, path in workloads:
        result['workloads'].append(dict(kind=kind, name=name, **one_trace(path, forecaster, registry,
                                                                        args.repeats, args.warmup, args.max_steps)))
    with args.out.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2, allow_nan=False)


if __name__ == '__main__':
    main()
