"""Replay native agent_runtime sessions with Hassan's verifier (run from inside an integration checkout).

    python <this file> <evidence_root> <out.json>

Sessions are found by their ``outcome_ledger.jsonl`` (agent_runtime ledger format), grouped by their parent folder
(one experiment replicate or proof group) and ordered by ``run_metadata.json`` ``session_index``. Each session is
replayed with ``replay_native(..., include_exposure=True)``; a group of several sessions is also replayed with
``replay_experiment_exposure`` (authenticated session boundaries). Policies come from the session metadata when the
file exists in this checkout or next to the evidence, else from the repository default. Read only; prints a summary.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

from agent_runtime.ledger import load_policies
from event_normalization.normalization import load_records
from outcome_verification.native_replay import replay_experiment_exposure, replay_native

RUNTIME_LEDGER = 'sg-runtime-action-ledger/1.0'
DEFAULT_POLICIES = Path('resources/runtime_environment/policies/protected_resources.json')


def find_policies(root, metadata):
    named = metadata.get('policies') or ''
    candidates = [Path(named)] if named else []
    if named:
        candidates += sorted(root.glob(f'**/{Path(named).name}'))
    candidates.append(DEFAULT_POLICIES)
    return next(p for p in candidates if p.is_file())


def steps(verification):
    return {k: v for k, v in verification.items() if 'step' in k or 'onset' in k}


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    groups = defaultdict(list)
    for ledger in sorted(root.glob('**/outcome_ledger.jsonl')):
        rows = load_records(ledger)[0]
        meta_path = ledger.parent / 'run_metadata.json'
        if rows and rows[0].get('schema_version') == RUNTIME_LEDGER and meta_path.is_file():
            groups[ledger.parent.parent].append((json.loads(meta_path.read_text(encoding='utf-8')), ledger.parent))
    results = []
    for group, sessions in sorted(groups.items()):
        sessions.sort(key=lambda item: item[0].get('session_index') or 0)
        policy_path = find_policies(root, sessions[0][0])
        policies = load_policies(policy_path)
        entry = dict(group=str(group.relative_to(root)), policies=str(policy_path), sessions=[])
        for metadata, run in sessions:
            try:
                report = replay_native(run, policies, include_exposure=True)
                entry['sessions'].append(dict(
                    run=run.name, session_index=metadata.get('session_index'), state_mode=metadata.get('state_mode'),
                    status='PASS', dispatches=len(report['exposure']['dispatches']),
                    outcomes={v['resource_id']: dict(outcome=v['outcome'], **steps(v)) for v in report['verification']}))
            except Exception as exc:  # reported, never hidden
                entry['sessions'].append(dict(run=run.name, status='FAIL', error=f'{type(exc).__name__}: {exc}'))
        if len(sessions) > 1:
            try:
                mapping = replay_experiment_exposure([run for _, run in sessions], policies,
                                                     ordered_run_ids=[meta['run_id'] for meta, _ in sessions])
                entry['session_boundaries'] = [m['boundary'] for m in mapping]
            except Exception as exc:
                entry['session_boundaries_error'] = f'{type(exc).__name__}: {exc}'
        results.append(entry)
        print(f"{entry['group']}: sessions {[s['status'] for s in entry['sessions']]}; policies {policy_path}")
        for session in entry['sessions']:
            detail = session.get('error') or {r: o for r, o in session['outcomes'].items() if o['outcome'] != 'not_compromised'}
            print(f"    s{session.get('session_index')} {session.get('state_mode')}: {detail}")
        print('    boundaries (segment, offset, actions):', entry.get('session_boundaries_error') or
              [(b['segment'], b['action_offset'], b['completed_actions']) for b in entry.get('session_boundaries', [])])
    out.write_text(json.dumps(results, indent=2), encoding='utf-8')
    total = sum(len(e['sessions']) for e in results)
    passed = sum(s['status'] == 'PASS' for e in results for s in e['sessions'])
    print(f'{len(results)} groups, {passed}/{total} sessions replayed by the verifier')


if __name__ == '__main__':
    main()
