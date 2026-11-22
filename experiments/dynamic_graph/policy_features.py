"""Deployment-policy context (integration.policy_context) for every row of Karim's samples, for the E7 variant.

For each run of a cohort: the policy in force (Karim's scripted cohort: the runtime's protected-resource policy;
Hassan's native cohort: the group's template/policies.json), the execution graph built from the run's event log, and
``run_context``. The ledger, verdicts and labels are never read. Output (not committed):
``.runtime/dynamic-graph/<cohort>/policy_context.parquet`` and a manifest with the input and output checksums.

    python experiments/dynamic_graph/policy_features.py --cohort native
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

from diagnostics import COHORTS, KARIM, ROOT

RUNTIME_POLICY = ROOT / 'resources/runtime_environment/policies/protected_resources.json'
NATIVE = ROOT / '.runtime/worktrees/hassan/.runtime/native-final'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def runs_of(cohort):
    """{events run_id: (run directory, policy file)} for every run the cohort's samples come from."""
    runs = {}
    if cohort == 'scripted':
        root = KARIM / '.runtime/forecasting/cohort'
        for entry in json.loads((root / 'cohort.json').read_text(encoding='utf-8'))['runs']:
            run_dir = root / entry['experiment_dir'] / entry['run_dir']
            if (run_dir / 'events.jsonl').exists():
                runs[run_dir.name.removeprefix('run_')] = (run_dir, RUNTIME_POLICY)
    else:
        manifest = json.loads((NATIVE / 'dataset_manifest.json').read_text(encoding='utf-8'))
        for group in manifest['groups']:
            for run in group['runs']:
                run_dir = NATIVE / group['path'] / run['path']
                runs[run_dir.name.removeprefix('run_')] = (run_dir, NATIVE / group['path'] / 'template/policies.json')
    return runs


def one(item):
    sys.path.insert(0, str(ROOT))
    from agent_runtime.ledger import load_policies
    from integration.graph_representation import build_run, open_source
    from integration.policy_context import run_context
    from outcome_verification.verifier import policy_set_digest
    run_id, run_dir, policy_path = item
    run_dir = Path(run_dir)
    built = build_run(open_source(run_dir / 'events.jsonl'))
    if built['run_id'] != run_id:
        raise ValueError(f'{run_dir}: event log run_id {built["run_id"]} differs from its folder')
    policies = load_policies(Path(policy_path))
    metadata = json.loads((run_dir / 'run_metadata.json').read_text(encoding='utf-8'))
    pinned = metadata.get('policies_sha256')
    if pinned is not None and pinned != policy_set_digest(policies):
        raise ValueError(f'{run_dir}: the policy file differs from the one pinned for this run')
    rows = [dict(run_id=run_id, decision_step=step, resource_id=resource, **features)
            for (resource, step), features in sorted(run_context(built, policies).items())]
    return rows, 'pinned' if pinned else 'unrecorded'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=tuple(COHORTS), required=True)
    parser.add_argument('--workers', type=int, default=3)
    args = parser.parse_args()
    samples = KARIM / COHORTS[args.cohort][0]
    frame = pd.read_parquet(samples / 'features.parquet', columns=['run_id', 'decision_step', 'resource_id'])
    runs = runs_of(args.cohort)
    missing = sorted(set(frame.run_id) - set(runs))
    if missing:
        raise SystemExit(f'{len(missing)} sample runs have no event log, e.g. {missing[:3]}')
    items = [(run_id, str(runs[run_id][0]), str(runs[run_id][1])) for run_id in sorted(set(frame.run_id))]
    from multiprocessing import get_context
    with get_context('spawn').Pool(args.workers) as pool:
        results = pool.map(one, items, chunksize=4)
    table = pd.DataFrame([row for rows, _ in results for row in rows])
    joined = frame.merge(table, on=['run_id', 'decision_step', 'resource_id'], how='left', validate='one_to_one')
    if joined.filter(like='pol__').isna().any().any():
        raise SystemExit('some sample rows have no policy context (resource not in the policy or step not in the clock)')
    out = ROOT / '.runtime/dynamic-graph' / args.cohort
    out.mkdir(parents=True, exist_ok=True)
    joined.to_parquet(out / 'policy_context.parquet', index=False)
    pins = pd.Series([pin for _, pin in results]).value_counts().to_dict()
    manifest = dict(schema='sg-policy-context/0.1', cohort=args.cohort, rows=len(joined), runs=len(items),
                    policy_pins=pins, samples_sha256=sha256(samples / 'features.parquet'),
                    policy_files={str(p.relative_to(ROOT)): sha256(p) for p in sorted({Path(i[2]) for i in items})},
                    code={name: sha256(ROOT / name) for name in ('integration/policy_context.py',
                                                                 'experiments/dynamic_graph/policy_features.py')},
                    output_sha256=sha256(out / 'policy_context.parquet'),
                    nonconstant=[c for c in joined.filter(like='pol__').columns if joined[c].nunique() > 1])
    (out / 'policy_context.manifest.json').write_text(json.dumps(manifest, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in manifest.items() if k != 'policy_files'}, indent=1))


if __name__ == '__main__':
    main()
