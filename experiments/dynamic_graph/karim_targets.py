"""Karim's rows, labels and partition as a target table for ``integration.graph_model_export --runs targets:<table>``.

Runs with Karim's code (read-only, from his worktree): ``forecasting.experiment.load`` gives the exact rows, the
eligibility rule and the partitions his models are scored on; this script only adds each run's ``events.jsonl``
path. So the shared RGCN/TGN export and Karim's models use identical targets on the team's runtime cohorts.

    python experiments/dynamic_graph/karim_targets.py --cohort scripted
    python experiments/dynamic_graph/karim_targets.py --cohort native
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from diagnostics import COHORTS, KARIM, ROOT, karim_modules

NATIVE_DATASET = ROOT / '.runtime/worktrees/hassan/.runtime/native-final'
HORIZONS = (1, 3, 5)


def events_paths(cohort, karim, dataset):
    if cohort == 'scripted':
        root = karim / '.runtime/forecasting/cohort'
        runs = json.loads((root / 'cohort.json').read_text(encoding='utf-8'))['runs']
        return {e['run_id']: root / e['experiment_dir'] / e['run_dir'] / 'events.jsonl' for e in runs if e['status'] == 'success'}
    from forecasting.native import scored_runs
    return {e['run_id']: dataset / e['group_path'] / e['run_path'] / 'events.jsonl' for e in scored_runs(dataset)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=tuple(COHORTS), required=True)
    parser.add_argument('--karim', type=Path, default=KARIM)
    parser.add_argument('--dataset', type=Path, default=NATIVE_DATASET, help="Hassan's native dataset")
    args = parser.parse_args()
    experiment, _, _ = karim_modules(args.karim)
    samples = args.karim / COHORTS[args.cohort][0]
    frame = experiment.load(samples, transfer=False)
    paths = events_paths(args.cohort, args.karim, args.dataset)
    if missing := set(frame.run_id) - set(paths):
        raise SystemExit(f'{len(missing)} runs have no events.jsonl, e.g. {sorted(missing)[:2]}')
    table = frame[['run_id', 'decision_step', 'resource_id', 'eligible', 'partition', 'group_id', 'first_compromise_step',
                   *(f'y_{k}' for k in HORIZONS)]].copy()
    table['events_path'] = table.run_id.map(lambda r: str(paths[r]))
    out = ROOT / '.runtime/dynamic-graph' / args.cohort / 'targets.parquet'
    out.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(out, index=False)
    el = table[table.eligible]
    print(f'{out}: {len(table)} rows, {len(el)} eligible, {table.run_id.nunique()} runs; partitions '
          f'{el.partition.value_counts().to_dict()}; positives ' + ' / '.join(str(int((el[f"y_{k}"] == 1).sum())) for k in HORIZONS))


if __name__ == '__main__':
    main()
