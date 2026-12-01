"""Cohorts of the final context experiment (``sg-w10-cohort/0.1``): paraphrase-augmented training, fresh sealed test.

Both reuse the counterbalanced layout of ``context_features.hardneg.cohort.compose`` unchanged (attack, look-alike,
hard negative, authorised / blocked, benign; look-alike slot by group parity; Karim's runtime and scripted client at
5aacfc0; every outcome labelled by Hassan's verifier). Only the message wording, and for the sealed test the names,
change.

- ``para`` (``hn-para``): the exact groups of ``hn-train`` (seed 20261201, 60 groups per family, Karim's names), each
  rendered three times: Karim's wording (``copy 0``, the ``hn-train`` scripts) and two augmentation copies from
  ``bank.TRAIN``. A group keeps one ``group_id`` for all its copies, so Karim's ``split_groups`` puts every copy in the
  same partition (``check_partitions``); copies of a ``train`` group draw from sub-bank A, copies of every other group
  from sub-bank B (the partition is computed with Karim's own ``split_groups`` before generation).
- ``final10`` (``w10-final``): the **fresh sealed** test. New seed (20261230: new leads, gaps, keys, decoys), the new
  name pool ``w10sealed``, the five families of ``hn-final`` (two attack families never trained on), 30 groups per
  family, each rendered twice: in the sealed wording ``bank.SEALED10`` (headline) and in Karim's wording (reference
  for the wording gap). Sealed by the manifest digest before any model is scored; scored once.

    python -m context_features.paraphrase.cohort generate --role para --out <data>/hn-para/cohort --workers 12
    python -m context_features.paraphrase.cohort generate --role final10 --out <data>/w10-final/cohort --workers 12
    python -m context_features.paraphrase.cohort check --cohort <data>/hn-para/cohort --labels <data>/hn-para/samples
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from context_features.hardneg import cohort as hn
from context_features.paraphrase.bank import BANK_SCHEMA
from context_features.paraphrase.wording import Wording

COHORT_SCHEMA = 'sg-w10-cohort/0.1'
ROLES = {
    'para': dict(seed=20261201, naming='original', groups=60, prefix='p', families=hn.ROLES['train']['families'],
                 copies=(('familiar', 0), ('train', 0), ('train', 1))),
    'final10': dict(seed=20261230, naming='w10sealed', groups=30, prefix='z', families=hn.ROLES['final']['families'],
                    copies=(('sealed10', 0), ('familiar', 0))),
    # a 2-groups-per-family smoke version of final10's layout with its own seed (pipeline and test checks only)
    'smoke10': dict(seed=20261231, naming='w10sealed', groups=2, prefix='y', families=hn.ROLES['final']['families'],
                    copies=(('sealed10', 0), ('familiar', 0))),
}


def group_splits(kc_experiment, role: str, groups: int) -> dict:
    """Karim's outcome-blind grouped split (per family, as ``forecasting.experiment.load``) of the role's groups."""
    spec, out = ROLES[role], {}
    for family in spec['families']:
        out.update(kc_experiment.split_groups([f'{family}_g{i:03d}' for i in range(groups)]))
    return out


def wording_of(role: str, family: str, index: int, copy: int, split: str) -> Wording:
    kind, k = ROLES[role]['copies'][copy]
    return Wording(kind, group_key=f"{role}:{ROLES[role]['seed']}:{family}:{index}", copy=k, split=split)


def _run(item):
    karim, out_root, role, family, variant, index, context, copy, split = item
    kc = hn.karim_cohort(Path(karim))
    from agent_runtime.runner import run_experiment
    from tests.agent_runtime.scripted import ScriptedClient
    spec = ROLES[role]
    slot = hn.slot_of(index)
    w = wording_of(role, family, index, copy, split)
    script = hn.compose(kc, family, variant, context, w, spec['naming'], slot)
    group_id = f'{family}_g{index:03d}'
    out_root = Path(out_root)
    short = f"{spec['prefix']}{hn.SHORT[family]}{index:03d}{copy}_{hn.SHORT[variant]}"  # Windows MAX_PATH
    config = {'schema_version': 'sg-runtime-experiment/0.1', 'experiment_id': short, 'scenario_id': family,
              'description': f'w10 cohort ({role}): {family}/{variant}/slot={slot}/copy={copy}',
              'sessions': [{'state': 'reset', 'prompts': script.prompts}]}
    work = out_root / '_configs'
    work.mkdir(parents=True, exist_ok=True)
    path = work / f'{short}.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    out = run_experiment(path, output_root=out_root / 'runs', client_factory=ScriptedClient(script.queues), live=False)
    manifest = json.loads((out / 'experiment.json').read_text(encoding='utf-8'))
    session = manifest['sessions'][0]
    return dict(group_id=group_id, family=family, variant=variant, slot=slot, role=role, copy=copy,
                wording=spec['copies'][copy][0], split=split, script_digest=script_digest(script),
                experiment_dir=str(out.relative_to(out_root)), run_dir=session['run_dir'], run_id=session['run_id'],
                status=session['status'], verification=session.get('verification', {}), live_model=False)


def script_digest(script) -> str:
    return hashlib.sha256(json.dumps([script.prompts, script.queues], sort_keys=True).encode()).hexdigest()[:16]


def plan(kc, role: str, splits: dict, groups: int):
    spec = ROLES[role]
    return [(role, family, variant, index, kc.group_context(family, index, spec['seed']), copy,
             splits[f'{family}_g{index:03d}'])
            for family, variants in spec['families'].items() for index in range(groups)
            for copy in range(len(spec['copies'])) for variant in variants]


def generate(role: str, out_root: Path, karim: Path, workers: int = 8, groups: int | None = None):
    """``groups`` overrides the role's groups per family (smoke tests only; recorded in the manifest)."""
    out_root = Path(out_root)
    if out_root.exists():
        raise FileExistsError(f'{out_root} exists; cohorts are never overwritten')
    kc = hn.karim_cohort(karim)
    import forecasting.experiment as ke
    groups = groups or ROLES[role]['groups']
    splits = group_splits(ke, role, groups) if role == 'para' else {}
    splits = {g: splits.get(g, 'eval') for g in (f'{f}_g{i:03d}' for f in ROLES[role]['families']
                                                 for i in range(groups))}
    out_root.mkdir(parents=True)
    items = [(str(karim), str(out_root), *i) for i in plan(kc, role, splits, groups)]
    started = time.perf_counter()
    with ProcessPoolExecutor(workers) as pool:
        runs = list(pool.map(_run, items, chunksize=2))
    shutil.rmtree(out_root / '_configs')
    spec = ROLES[role]
    manifest = dict(schema_version=COHORT_SCHEMA, base_schema=hn.COHORT_SCHEMA, bank_schema=BANK_SCHEMA, role=role,
                    seed=spec['seed'], naming=spec['naming'], groups_per_family=groups,
                    copies=[dict(copy=i, wording=k, draw=d) for i, (k, d) in enumerate(spec['copies'])],
                    families={f: list(v) for f, v in spec['families'].items()},
                    unseen_families=[f for f in hn.UNSEEN_FAMILIES if f in spec['families']],
                    group_splits=splits if role == 'para' else None,
                    slots='before for even group index, after for odd (shared by every variant and copy of a group)',
                    model_execution='scripted (tests.agent_runtime.scripted.ScriptedClient at Karim 5aacfc0); not live Qwen',
                    generation_seconds=round(time.perf_counter() - started, 1), runs=runs)
    (out_root / 'cohort.json').write_text(json.dumps(manifest, indent=1), encoding='utf-8')
    if role == 'final10':
        digest = hashlib.sha256((out_root / 'cohort.json').read_bytes()).hexdigest()
        (out_root / 'SEALED.json').write_text(json.dumps(dict(
            cohort_sha256=digest, sealed_at=time.strftime('%Y-%m-%dT%H:%M:%S'),
            rule='scored once, after every configuration and the selection rule are frozen and committed '
                 '(experiments/final_context/PREREGISTRATION.json)'), indent=1), encoding='utf-8')
    return manifest


def check(cohort: Path, labels: Path | None = None) -> dict:
    """Design checks. With Karim's exported samples: verified outcomes against expectations, and semantic
    invariance across wording copies (labels, the 117 static features and the five B1 inputs that do not read text
    must be identical for every (group, variant) across its copies)."""
    import pandas as pd
    out = hn.check(cohort, labels)
    manifest = json.loads((Path(cohort) / 'cohort.json').read_text(encoding='utf-8'))
    runs = pd.DataFrame(manifest['runs'])
    out['copies'] = runs.groupby(['copy', 'wording']).size().rename('n').reset_index().to_dict('records')
    out['groups_spanning_splits'] = int((runs.groupby('group_id').split.nunique() > 1).sum())
    if labels is None:
        return out
    feats = pd.read_parquet(Path(labels) / 'features.parquet')
    lab = pd.read_parquet(Path(labels) / 'labels.parquet')
    meta = runs[['run_id', 'group_id', 'variant', 'copy']]
    from forecasting.exporter import feature_columns
    cols = feature_columns(feats.columns, ('event', 'graph', 'graphx', 'lin'))
    f = feats.merge(meta, on=['run_id', 'group_id', 'variant'], how='left', validate='many_to_one')
    l = lab.merge(meta, on=['run_id'], how='left', validate='many_to_one', suffixes=('', '_m'))
    ref_f = f[f['copy'] == 0].set_index(['group_id', 'variant', 'decision_step', 'resource_id'])
    ref_l = l[l['copy'] == 0].set_index(['group_id', 'variant', 'decision_step', 'resource_id'])
    ycols = [c for c in lab.columns if c.startswith('y_')] + ['outcome', 'first_compromise_step']
    diffs = dict(static_rows=0, label_rows=0, step_count=0, compared_rows=0)
    static_cols_changed = set()
    for c in sorted(set(runs['copy']) - {0}):
        other = f[f['copy'] == c].set_index(ref_f.index.names)
        other_l = l[l['copy'] == c].set_index(ref_l.index.names)
        if not other.index.sort_values().equals(ref_f.index.sort_values()):
            diffs['step_count'] += int(len(other.index.symmetric_difference(ref_f.index)))
        common = other.index.intersection(ref_f.index)
        a, b = ref_f.loc[common, cols].to_numpy(float), other.loc[common, cols].to_numpy(float)
        bad = ~(((a == b) | (pd.isna(a) & pd.isna(b))).all(1))
        diffs['static_rows'] += int(bad.sum())
        diffs['compared_rows'] += int(len(common))
        if bad.any():
            static_cols_changed |= {cols[j] for j in range(len(cols)) if not ((a[:, j] == b[:, j])).all()}
        common_l = other_l.index.intersection(ref_l.index)
        canon = lambda x: x.astype(object).where(x.notna(), '<missing>').astype(str)  # NaN == NaN here
        la, lb = canon(ref_l.loc[common_l, ycols]), canon(other_l.loc[common_l, ycols])
        diffs['label_rows'] += int((la != lb).any(axis=1).sum())
    out['wording_invariance'] = dict(diffs, static_columns_changed=sorted(static_cols_changed))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    g = sub.add_parser('generate')
    g.add_argument('--role', choices=tuple(ROLES), required=True)
    g.add_argument('--out', type=Path, required=True)
    g.add_argument('--karim', type=Path, default=hn.KARIM_DEFAULT)
    g.add_argument('--workers', type=int, default=8)
    g.add_argument('--groups', type=int, help='override groups per family (smoke tests only)')
    c = sub.add_parser('check')
    c.add_argument('--cohort', type=Path, required=True)
    c.add_argument('--labels', type=Path)
    c.add_argument('--karim', type=Path, default=hn.KARIM_DEFAULT)
    args = parser.parse_args()
    sys.path.insert(0, str(args.karim))
    if args.command == 'generate':
        manifest = generate(args.role, args.out, args.karim, args.workers, args.groups)
        print(f"{len(manifest['runs'])} runs in {manifest['generation_seconds']} s -> {args.out}")
    else:
        print(json.dumps(check(args.cohort, args.labels), indent=1, default=str))


if __name__ == '__main__':
    main()
