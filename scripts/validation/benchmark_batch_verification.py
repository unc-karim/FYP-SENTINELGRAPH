"""Compare checkpoint replay strategies on one fixed capture."""

import argparse
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter, process_time

from agent_runtime.evidence_checkpoint import MANIFEST_NAME, verified_capture
from agent_runtime.ledger import load_policies, read_runtime_ledger
from agent_runtime.verification import TRACE, _verification_inputs, verify_ledger
from event_normalization.normalization import digest
from forecasting.exporter import protected_registry, run_labels
from integration.graph_representation import build_run, open_source
from outcome_verification.batch import _verify_replicate, _verify_session
from outcome_verification.memory_audit import audit_experiment
from outcome_verification.verifier import policy_set_digest


def _peak_memory_bytes():
    if sys.platform == 'win32':
        import psutil
        return psutil.Process().memory_info().peak_wset
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == 'darwin' else peak * 1024


def _trial(args):
    manifest = json.loads(args.experiment.read_text(encoding='utf-8'))
    root = args.experiment.parent
    policies = load_policies(args.policies)
    approval = policy_set_digest(policies)
    registry = protected_registry([policy.model_dump(mode='json') for policy in policies])
    # Load the OS measurement dependency for both variants before timing.
    _peak_memory_bytes()
    wall_start, cpu_start = perf_counter(), process_time()
    memory = None
    if args.worker == 'repeated':
        results = []
        for session in manifest['sessions']:
            with _verification_inputs(root / session['run_dir'], args.policies, args.checkpoint) as (staged, rules):
                report = verify_ledger(read_runtime_ledger(staged, rules), rules,
                                       lambda: build_run(open_source(staged / TRACE)), checkpointed=True,
                                       include_onset_details=True)
                graph = build_run(open_source(staged / TRACE))
                labels = run_labels(graph, report, registry, rule='strict')
                results.append((report, [{'run_id': report['run_id'], **row} for row in labels]))
    elif args.worker in ('combined', 'separate'):
        standalone = (audit_experiment(args.experiment, policy_versions=(policies,), checkpoint=args.checkpoint)
                      if args.worker == 'separate' else None)
        _, checked, memory = _verify_replicate(root, args.checkpoint, manifest, policies, registry, approval, set())
        if standalone is not None and standalone != memory:
            raise ValueError('standalone and integrated memory audits disagree')
        results = [(result.report, result.labels) for result in checked]
    else:
        with verified_capture(root, args.checkpoint) as (staged, approved):
            if approved != approval:
                raise ValueError('supply the approved starting policy named in the checkpoint')
            staged_manifest = json.loads((staged / MANIFEST_NAME).read_text(encoding='utf-8'))
            checked = [_verify_session(read_runtime_ledger(staged / entry['run_dir'], policies), entry['run_id'], policies, registry)
                       for entry in staged_manifest['sessions']]
        results = [(result.report, result.labels) for result in checked]
    cpu_s, wall_s = process_time() - cpu_start, perf_counter() - wall_start
    output = {'reports_and_labels': results, 'memory_audit': memory} if memory is not None else results
    return {'wall_seconds': wall_s, 'cpu_seconds': cpu_s, 'cpu_percent_of_one_core': 100 * cpu_s / wall_s,
            'peak_rss_bytes': _peak_memory_bytes(), 'sessions': len(results), 'output_sha256': digest(output),
            **({'memory_links': len(memory['graph_context']['links'])} if memory is not None else {})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment', type=Path)
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--policies', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=5)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--include-memory', action='store_true', help='compare separate and combined graph and label handoffs')
    parser.add_argument('--worker', choices=('repeated', 'batch', 'separate', 'combined'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(_trial(args)))
        return
    if args.repeats < 1 or args.out is None:
        parser.error('supply a positive repeat count and a new --out JSON file')
    command = [sys.executable, '-m', __spec__.name, str(args.experiment), '--checkpoint', str(args.checkpoint),
               '--policies', str(args.policies)]
    modes = ('separate', 'combined') if args.include_memory else ('repeated', 'batch')
    trials = {mode: [] for mode in modes}
    for index in range(args.repeats):
        order = tuple(trials) if index % 2 == 0 else tuple(reversed(trials))
        for mode in order:
            run = subprocess.run([*command, '--worker', mode], check=True, capture_output=True, text=True)
            trials[mode].append(json.loads(run.stdout))
    all_trials = [trial for measurements in trials.values() for trial in measurements]
    if len({trial['output_sha256'] for trial in all_trials}) != 1:
        raise ValueError('baseline and batch outputs differ')
    measured = 'checkpoint staging, verification, graph build and label generation'
    if args.include_memory:
        measured += ' with cross-session links. Separate adds one independently authenticated standalone memory audit'
    result = {'host': platform.platform(), 'python': platform.python_version(),
              'sessions_per_trial': all_trials[0]['sessions'], 'trial_count_per_variant': args.repeats,
              'scope': measured + '; excludes file export and startup',
              **({'memory_links_per_trial': all_trials[0]['memory_links']} if args.include_memory else {}),
              'output_sha256': all_trials[0]['output_sha256'], 'trials': trials,
              'medians': {mode: {metric: median(trial[metric] for trial in measurements)
                                 for metric in ('wall_seconds', 'cpu_seconds', 'cpu_percent_of_one_core', 'peak_rss_bytes')}
                          for mode, measurements in trials.items()}}
    with args.out.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(result['medians'], indent=2))


if __name__ == '__main__':
    main()
