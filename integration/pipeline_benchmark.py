"""Reproducible before/after benchmark of the graph pipeline (sg-pipeline-benchmark/0.2).

Workload: the audit's synthetic generator (``representation_experiments.synthetic_run(scaled_actions(n / 2))``: one
request/completion pair per action, 3 agents, 10 resources, up to 2 recorded inputs per action), written as an
``sg-events/1.0`` JSONL file so every code version parses the same bytes.

Method:
- Each stage runs in its own child process, one stage at a time (no competing workload during a measurement).
- Workload setup (parsing, building the source, finding the decision cutoffs) is done before the clock starts.
- Every trial is limited to ``--trial-timeout`` seconds (default 60). A trial that exceeds it is killed and reported
  as ``timeout``; completed trials of that stage are kept. Nothing is extrapolated.
- Peak memory is the child's peak working set minus its working set before the first trial (no tracemalloc
  slowdown).
- Results are appended to ``<out>.partial.jsonl`` as each stage finishes, so an interrupted run keeps every
  completed measurement; the final JSON is written at the end.

The script uses only APIs present in every compared version; stages that a version lacks are skipped. To measure the
baseline tree: ``cd <baseline checkout> && python <this file> --label baseline --sizes 50 100 200 500 ...``.

    python -m integration.pipeline_benchmark --out docs/evidence/graph-pipeline-enhancements/benchmark-current.json
"""
from __future__ import annotations

import argparse
import gc
import inspect
import json
import multiprocessing as mp
import os
import platform
import queue as queues
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.getcwd())  # measure the tree the command runs in (baseline or current)

SCHEMA = 'sg-pipeline-benchmark/0.2'
COMPARE = (50, 100, 200, 500)          # both implementations
OPTIMIZED_ONLY = (1000, 5000, 10000)   # the optimized implementation only


# ---------------------------------------------------------------- workload

def workload(events, directory):
    """The JSONL file for ``events`` events (deterministic: seed 7)."""
    from integration.representation_experiments import scaled_actions, synthetic_run
    path = Path(directory) / f'synthetic-{events}.jsonl'
    if not path.exists():
        records = synthetic_run(scaled_actions(events // 2), f'synthetic:{events}')
        temp = path.with_suffix('.tmp')
        with temp.open('w', encoding='utf-8', newline='\n') as stream:
            for record in records:
                stream.write(json.dumps({'schema_version': 'sg-events/1.0', **record}, sort_keys=True) + '\n')
        os.replace(temp, path)
    return path


def peak_working_set():
    import psutil
    info = psutil.Process().memory_info()
    return getattr(info, 'peak_wset', None) or getattr(info, 'rss')


def working_set():
    import psutil
    return psutil.Process().memory_info().rss


# ---------------------------------------------------------------- stages (run inside a child process)

def _setup(spec):
    from event_normalization.normalization import load_records
    from integration.graph_representation import FULL, decision_clock, open_source
    path = Path(spec['path'])
    source = open_source(path, f'benchmark/synthetic-{spec["events"]}.jsonl')
    needs_cutoffs = spec['stage'] not in ('parse', 'normalize', 'build_run', 'build_run_reference')
    cutoffs = [b['available_seq'] for b in decision_clock(source.snapshot(FULL), source.locator)['boundaries']] \
        if needs_cutoffs else None
    return dict(path=path, source=source, cutoffs=cutoffs, records=load_records(path))


def _incremental_detail(source, with_features):
    """One pass split into graph construction (per event), materialization, sg-graph history and features."""
    from integration.graph_representation import (HistoryEncoder, RepresentationCache, StepContext, extended_features,
                                                  graph_representation, register_step, v1_features, visible_resources)
    builder = source.incremental()
    build_t = snap_t = feat_t = rep_t = 0.0
    cutoffs, registry, cache = [], {}, RepresentationCache()
    history = HistoryEncoder(cache)
    per_event = []
    while (item := builder.peek()) is not None:
        seq = builder.position(item)
        before = builder.completed()
        start = time.perf_counter()
        builder.advance(seq)
        elapsed = time.perf_counter() - start
        build_t += elapsed
        per_event.append(elapsed)
        if builder.completed() == before:
            continue
        start = time.perf_counter()
        snap = builder.snapshot(seq)
        snap_t += time.perf_counter() - start
        cutoffs.append(seq)
        step, audit = len(cutoffs), snap['graph']
        register_step(registry, step, snap['snapshot_id'], audit)
        start = time.perf_counter()
        history.add(graph_representation(audit, step, cutoffs, registry, cache))
        rep_t += time.perf_counter() - start
        if with_features:
            start = time.perf_counter()
            entries = visible_resources(registry, step)
            context = StepContext(audit, step, cutoffs) if entries else None
            for entry in entries:
                v1_features(audit, entry, step)
                extended_features(audit, entry, step, cutoffs, context)
            feat_t += time.perf_counter() - start
    ordered, tenth = sorted(per_event), max(1, len(per_event) // 10)
    graph = builder.snapshot(2 ** 31)['graph']
    return dict(graph_construction_s=build_t, snapshot_materialization_s=snap_t, sg_graph_history_s=rep_t,
                feature_extraction_v1_v2_s=feat_t if with_features else None, decision_steps=len(cutoffs),
                per_event_update_us=dict(median=statistics.median(per_event) * 1e6,
                                         p95=ordered[int(0.95 * (len(ordered) - 1))] * 1e6, max=ordered[-1] * 1e6,
                                         first_tenth_median=statistics.median(per_event[:tenth]) * 1e6,
                                         last_tenth_median=statistics.median(per_event[-tenth:]) * 1e6),
                graph_size=dict(nodes=len(graph['nodes']), edges=len(graph['edges']),
                                producer_nodes=len(graph['producer_projection']['graph']['nodes']),
                                producer_edges=len(graph['producer_projection']['graph']['edges'])))


def _run_stage(stage, ctx, spec):
    """Execute one trial of ``stage``; returns optional details (the timing is taken around this call)."""
    import copy
    from event_normalization.normalization import normalize
    from integration.graph_representation import build_run
    source, cutoffs = ctx['source'], ctx['cutoffs']
    if stage == 'parse':
        from event_normalization.normalization import load_records
        load_records(ctx['path'])
    elif stage == 'normalize':
        normalize(ctx['records'][0], source=str(ctx['path']), lines=ctx['records'][1])
    elif stage == 'reference_all_cutoff_snapshots':
        for c in cutoffs:
            source.snapshot(c)
    elif stage == 'incremental_all_cutoff_snapshots':
        builder = source.incremental()
        for c in cutoffs:
            builder.snapshot(c)
    elif stage == 'incremental_stages':
        return _incremental_detail(source, spec['with_features'])
    elif stage == 'build_run':
        build_run(source)
    elif stage == 'build_run_reference':
        build_run(source, mode='reference')
    elif stage == 'ablation_snapshots_deep_copied':
        builder = source.incremental()
        for c in cutoffs:
            copy.deepcopy(builder.snapshot(c))
    elif stage == 'ablation_snapshot_ids_full_event_hash':
        from provenance.conversion import _hash
        from provenance.snapshots import MODE, RULE_VERSION, SNAPSHOT_SCHEMA
        snaps, _ = _snapshots_and_registry(ctx, source, cutoffs)
        start = time.perf_counter()
        for s in snaps:
            _hash([SNAPSHOT_SCHEMA, RULE_VERSION, MODE, s['run_context']['run_id'], s['cutoff']['requested'],
                   s['graph']['producer_projection']['events']])
        return dict(own_time_s=time.perf_counter() - start)
    elif stage in ('ablation_v2_shared_context', 'ablation_v2_per_resource_context'):
        from integration.graph_representation import StepContext, extended_features, register_step, visible_resources
        snaps, registry = _snapshots_and_registry(ctx, source, cutoffs)
        shared = stage == 'ablation_v2_shared_context'
        start = time.perf_counter()
        for step, s in enumerate(snaps, 1):
            audit, entries = s['graph'], visible_resources(registry, step)
            context = StepContext(audit, step, cutoffs[:step]) if shared and entries else None
            for entry in entries:
                extended_features(audit, entry, step, cutoffs[:step], context)
        return dict(own_time_s=time.perf_counter() - start)
    elif stage in ('ablation_sg_graph_cached', 'ablation_sg_graph_uncached'):
        from integration.graph_representation import HistoryEncoder, RepresentationCache, graph_representation
        snaps, registry = _snapshots_and_registry(ctx, source, cutoffs)
        cache = RepresentationCache() if stage == 'ablation_sg_graph_cached' else None
        start = time.perf_counter()
        encoder = HistoryEncoder(cache)
        for step, s in enumerate(snaps, 1):
            encoder.add(graph_representation(s['graph'], step, cutoffs[:step], registry, cache))
        result = encoder.result()
        return dict(own_time_s=time.perf_counter() - start,
                    history_sha256=__import__('hashlib').sha256(json.dumps(result, sort_keys=True).encode()).hexdigest())
    elif stage == 'reference_profile_share':
        import cProfile
        import pstats
        profile = cProfile.Profile()
        profile.enable()
        for c in cutoffs:
            source.snapshot(c)
        profile.disable()
        stats = pstats.Stats(profile)
        share = lambda name: sum(v[3] for k, v in stats.stats.items() if k[2] == name) / stats.total_tt
        return dict(deepcopy=share('deepcopy'), build_audit_graph=share('build_audit_graph'), project=share('project'),
                    normalize=share('normalize'))
    else:
        raise ValueError(f'unknown stage {stage}')
    return None


def _all_snapshots(source, cutoffs):
    builder = source.incremental()
    return [builder.snapshot(c) for c in cutoffs]


def _snapshots_and_registry(ctx, source, cutoffs):
    if 'snaps' not in ctx or ctx['snaps'] is None:
        from integration.graph_representation import register_step
        ctx['snaps'] = _all_snapshots(source, cutoffs)
        registry = {}
        for step, s in enumerate(ctx['snaps'], 1):
            register_step(registry, step, s['snapshot_id'], s['graph'])
        ctx['registry'] = registry
    return ctx['snaps'], ctx['registry']


def _worker(spec, channel):
    try:
        ctx = _setup(spec)
        gc.collect()
        channel.put(('ready', None))
        base = working_set()
        for trial in range(spec['trials']):
            gc.collect()
            start = time.perf_counter()
            details = _run_stage(spec['stage'], ctx, spec)
            elapsed = time.perf_counter() - start
            if details and 'own_time_s' in details:  # stages that exclude their own preparation
                elapsed = details.pop('own_time_s')
            peak = (peak_working_set() - base) / 2 ** 20 if trial == 0 else None
            channel.put(('trial', dict(seconds=elapsed, details=details, peak_delta_mib=peak)))
        channel.put(('done', None))
    except Exception as exc:  # reported, never hidden
        channel.put(('error', f'{type(exc).__name__}: {exc}'))


def measure_stage(spec, trial_timeout, setup_timeout=600):
    """Run one stage in a child process with a per-trial limit; returns the trial summary."""
    context = mp.get_context('spawn')
    channel = context.Queue()
    process = context.Process(target=_worker, args=(spec, channel), daemon=True)
    process.start()
    trials, status, error = [], 'ok', None
    try:
        kind, value = channel.get(timeout=setup_timeout)
        if kind == 'error':
            status, error = 'error', value
        else:
            while True:
                try:
                    kind, value = channel.get(timeout=trial_timeout)
                except queues.Empty:
                    status = f'timeout: trial {len(trials) + 1} exceeded {trial_timeout:.0f}s'
                    break
                if kind == 'done':
                    break
                if kind == 'error':
                    status, error = 'error', value
                    break
                trials.append(value)
    except queues.Empty:
        status = f'timeout: setup exceeded {setup_timeout}s'
    finally:
        if process.is_alive():
            process.terminate()
        process.join(10)
    seconds = [t['seconds'] for t in trials]
    out = dict(status=status, completed_trials=len(trials), requested_trials=spec['trials'])
    if error:
        out['error'] = error
    if seconds:
        out.update(median_s=statistics.median(seconds), min_s=min(seconds), max_s=max(seconds),
                   stdev_s=statistics.stdev(seconds) if len(seconds) > 1 else 0.0, trials_s=seconds)
    if trials and trials[0]['peak_delta_mib'] is not None:
        out['peak_delta_mib'] = trials[0]['peak_delta_mib']
    details = [t['details'] for t in trials if t['details']]
    if details:
        out['details'] = details
    return out


# ---------------------------------------------------------------- plan

def plan(events, label, incremental, args):
    """(stage, extra) pairs measured for one size."""
    stages = [('parse', {}), ('normalize', {})]
    compare = events in args.compare
    if compare:
        stages.append(('reference_all_cutoff_snapshots', {}) if not incremental else ('incremental_all_cutoff_snapshots', {}))
    elif incremental:
        stages.append(('incremental_all_cutoff_snapshots', {}))
    if incremental:
        stages.append(('incremental_stages', dict(with_features=events <= args.features_up_to)))
    stages.append(('build_run', {}))
    if incremental and events in args.ablate:
        stages += [('ablation_snapshots_deep_copied', {}), ('ablation_snapshot_ids_full_event_hash', {}),
                   ('ablation_v2_shared_context', {}), ('ablation_v2_per_resource_context', {}),
                   ('ablation_sg_graph_cached', {}), ('ablation_sg_graph_uncached', {}),
                   ('reference_profile_share', dict(trials=1))]
    return stages


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--sizes', type=int, nargs='*', default=[*COMPARE, *OPTIMIZED_ONLY])
    parser.add_argument('--compare', type=int, nargs='*', default=list(COMPARE),
                        help='sizes also measured on the reference path (baseline comparison)')
    parser.add_argument('--trials', type=int, default=5)
    parser.add_argument('--large-trials', type=int, default=3, help='trials for sizes above 1000 events')
    parser.add_argument('--features-up-to', type=int, default=1000, help='largest size with per-stage feature timing')
    parser.add_argument('--ablate', type=int, nargs='*', default=[200])
    parser.add_argument('--trial-timeout', type=float, default=60.0)
    parser.add_argument('--label', default='current')
    parser.add_argument('--workdir', help='where the workload JSONL files are written (default: a temporary dir)')
    parser.add_argument('--out', required=True, help='new results file; existing files are never overwritten')
    args = parser.parse_args()
    from integration.graph_representation import build_run
    from integration.normalization_pipeline import write_new_json
    incremental = 'mode' in inspect.signature(build_run).parameters
    directory = args.workdir or tempfile.mkdtemp(prefix='sg-bench-')
    Path(directory).mkdir(parents=True, exist_ok=True)
    partial = Path(args.out + '.partial.jsonl')
    if Path(args.out).exists() or partial.exists():
        parser.exit(2, f'{args.out} or its partial file already exists; results are never overwritten\n')
    results = []
    for events in args.sizes:
        path = workload(events, directory)
        trials = args.trials if events <= 1000 else args.large_trials
        entry = dict(events=events, label=args.label, stages={})
        for stage, extra in plan(events, args.label, incremental, args):
            spec = dict(stage=stage, events=events, path=str(path), trials=extra.pop('trials', trials), **extra)
            start = time.perf_counter()
            entry['stages'][stage] = result = measure_stage(spec, args.trial_timeout)
            with partial.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(dict(events=events, label=args.label, stage=stage, **result)) + '\n')
            median = f'median {result["median_s"]:.3f}s' if 'median_s' in result else 'no completed trial'
            print(f'{args.label} {events:>5} {stage:<40} {result["status"]:<44} {median}  '
                  f'({time.perf_counter() - start:.0f}s wall)', flush=True)
        results.append(entry)
    import psutil
    write_new_json(args.out, dict(
        schema_version=SCHEMA, label=args.label, incremental_available=incremental,
        trial_timeout_s=args.trial_timeout,
        machine=dict(platform=platform.platform(), processor=platform.processor(), python=sys.version,
                     logical_cpus=os.cpu_count(), physical_cpus=psutil.cpu_count(logical=False),
                     ram_gib=round(psutil.virtual_memory().total / 2 ** 30, 1)),
        workload='representation_experiments.synthetic_run(scaled_actions(events // 2)), seed 7, sg-events/1.0 JSONL',
        results=results))
    print(f'Wrote {args.out}')


if __name__ == '__main__':
    main()
