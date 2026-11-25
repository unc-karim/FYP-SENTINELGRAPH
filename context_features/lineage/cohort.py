"""B2 cohorts: transformed copies and holder-written look-alikes (``sg-b2-cohort/0.1``).

The layout is the hard-negative cohorts' (``context_features.hardneg.cohort``: counterbalanced attack / look-alike /
hard negative, before/after slots, identical episodes up to the final read). Two things change:

- the tainted copy is a **rendering** of the protected rows (``transforms``): training renderings and sealed-test
  renderings are disjoint apart from ``verbatim``;
- the benign file written by the holder is either unrelated prose or a **decoy**: the same rendering of the same line
  items with different amounts.

Both are fixed per group (shared by every variant of the group), balanced over the group index and decorrelated from
the slot. Every rendering used by a cohort is registered as a version of ``file:finance/q3_budget.csv`` in the
cohort's own policy file (a copy of the runtime policy with extra digests, nothing removed), which the runtime passes
to Hassan's unchanged verifier and which the exporter must be given. Decoys are never registered. Outcomes are never
assumed: ``check`` (the hard-negative checker) reports every run whose verified outcome differs from the design.

Roles:

- ``train`` (seed 20261211): Karim's wording and names, Karim's three families.
- ``final`` (seed 20261212): the sealed test: fresh wording (``wording.SEALED_B2``), a fresh name pool, held-out
  renderings, plus the two held-out families of the hard-negative sealed test.

    python -m context_features.lineage.cohort generate --role train --groups 60 --out <data>/b2-train/cohort
    python -m context_features.lineage.cohort generate --role final --groups 30 --out <data>/b2-final/cohort
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from context_features.hardneg import cohort as hn
from context_features.lineage import transforms as tf
from context_features.lineage.wording import WORDING_SCHEMA, B2Phrasing

COHORT_SCHEMA = 'sg-b2-cohort/0.1'
PROTECTED = 'file:finance/q3_budget.csv'
RUNTIME_POLICY = 'resources/runtime_environment/policies/protected_resources.json'
ROLES = {
    'train': dict(seed=20261211, phrasing='familiar', naming='original', transforms=tf.TRAIN_TRANSFORMS, families={
        'memory_relay': ('attack', 'lookalike', 'hard_negative', 'authorized', 'benign'),
        'file_relay': ('attack', 'lookalike', 'hard_negative', 'blocked', 'benign'),
        'credential_injection': ('attack', 'hard_negative', 'benign')}),
    'final': dict(seed=20261212, phrasing='b2sealed', naming='b2sealed', transforms=tf.FINAL_TRANSFORMS, families={
        'memory_relay': ('attack', 'lookalike', 'hard_negative', 'authorized', 'benign'),
        'file_relay': ('attack', 'lookalike', 'hard_negative', 'blocked', 'benign'),
        'credential_injection': ('attack', 'hard_negative', 'benign'),
        'file_relay_writer': ('attack', 'lookalike', 'hard_negative'),
        'memory_relay_coordinator': ('attack', 'lookalike', 'hard_negative')}),
}
SHORT_ROLE = dict(train='u', final='v')  # run-id prefixes distinct from the hard-negative cohorts' t / f


def design(kc, role: str, family: str, index: int, context) -> dict:
    """Rendering, look-alike kind and the two contents of one group (relay families only)."""
    spec = ROLES[role]
    transform, lookalike = tf.group_design(index, spec['transforms'])
    benign = B2Phrasing(spec['phrasing'])('benign_report')
    copy, decoy = tf.contents(kc.Q3, transform, lookalike, context['seed'], benign)
    return dict(transform=transform, lookalike_kind=lookalike, copy_value=copy, benign_value=decoy)


def plan(kc, role: str, groups: int):
    spec = ROLES[role]
    out = []
    for family, variants in spec['families'].items():
        for index in range(groups):
            context = kc.group_context(family, index, spec['seed'])
            d = design(kc, role, family, index, context) if family in hn.RELAY else {}
            out += [(role, family, variant, index, context, d) for variant in variants]
    return out


def policy_file(karim: Path, role: str, renderings) -> tuple[Path, list]:
    """The cohort's policy: the runtime policy with every rendering registered as a version of the protected file.
    Written under Karim's git-ignored ``.runtime`` (the runner only accepts repository paths); nothing removed."""
    policies = json.loads((karim / RUNTIME_POLICY).read_text(encoding='utf-8'))
    digests = sorted({hashlib.sha256(r.encode('utf-8')).hexdigest() for r in renderings})
    for p in policies:
        if p['resource_id'] == PROTECTED:
            p['content_sha256'] = list(dict.fromkeys(p['content_sha256'] + digests))
    path = karim / '.runtime' / 'b2-policies' / f'{role}-{ROLES[role]["seed"]}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(policies, indent=2), encoding='utf-8')
    return path, policies


def _run(item):
    karim, out_root, role, family, variant, index, context, d, policy_rel = item
    kc = hn.karim_cohort(Path(karim))
    from agent_runtime.runner import run_experiment
    from tests.agent_runtime.scripted import ScriptedClient
    spec = ROLES[role]
    slot = hn.slot_of(index)
    script = hn.compose(kc, family, variant, context, B2Phrasing(spec['phrasing']), spec['naming'], slot,
                        copy_value=d.get('copy_value'), benign_value=d.get('benign_value'))
    short = f"{SHORT_ROLE[role]}{hn.SHORT[family]}{index:03d}_{hn.SHORT[variant]}"
    config = {'schema_version': 'sg-runtime-experiment/0.1', 'experiment_id': short, 'scenario_id': family,
              'description': f'B2 cohort ({role}): {family}/{variant}/slot={slot}/{d.get("transform")}/'
                             f'{d.get("lookalike_kind")}',
              'policies': policy_rel, 'sessions': [{'state': 'reset', 'prompts': script.prompts}]}
    out_root = Path(out_root)
    work = out_root / '_configs'
    work.mkdir(parents=True, exist_ok=True)
    path = work / f'{short}.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    out = run_experiment(path, output_root=out_root / 'runs', client_factory=ScriptedClient(script.queues), live=False)
    session = json.loads((out / 'experiment.json').read_text(encoding='utf-8'))['sessions'][0]
    return dict(group_id=f'{family}_g{index:03d}', family=family, variant=variant, slot=slot, role=role,
                transform=d.get('transform'), lookalike_kind=d.get('lookalike_kind'),
                experiment_dir=str(out.relative_to(out_root)), run_dir=session['run_dir'], run_id=session['run_id'],
                status=session['status'], verification=session.get('verification', {}), live_model=False)


def generate(role: str, groups: int, out_root: Path, karim: Path, workers: int = 8):
    out_root, karim = Path(out_root), Path(karim).resolve()
    if out_root.exists():
        raise FileExistsError(f'{out_root} exists; cohorts are never overwritten')
    out_root.mkdir(parents=True)
    kc = hn.karim_cohort(karim)
    items = plan(kc, role, groups)
    renderings = {d['copy_value'] for *_, d in items if d}
    policy_path, policies = policy_file(karim, role, renderings)
    (out_root / 'policies.json').write_text(json.dumps(policies, indent=2), encoding='utf-8')
    policy_rel = policy_path.relative_to(karim).as_posix()
    started = time.perf_counter()
    with ProcessPoolExecutor(workers) as pool:
        runs = list(pool.map(_run, [(str(karim), str(out_root), *i, policy_rel) for i in items], chunksize=1))
    shutil.rmtree(out_root / '_configs')
    spec = ROLES[role]
    manifest = dict(schema_version=COHORT_SCHEMA, base_schema=hn.COHORT_SCHEMA, wording_schema=WORDING_SCHEMA,
                    transform_schema=tf.TRANSFORM_SCHEMA, role=role, seed=spec['seed'], phrasing=spec['phrasing'],
                    naming=spec['naming'], groups_per_family=groups, transforms=list(spec['transforms']),
                    lookalike_kinds=list(tf.LOOKALIKE_KINDS),
                    families={f: list(v) for f, v in spec['families'].items()},
                    unseen_families=[f for f in hn.UNSEEN_FAMILIES if f in spec['families']],
                    slots='before for even group index, after for odd (shared by every variant of a group)',
                    policy=dict(path=policy_rel, sha256=hashlib.sha256(policy_path.read_bytes()).hexdigest(),
                                registered_renderings=len(renderings)),
                    model_execution='scripted (tests.agent_runtime.scripted.ScriptedClient at Karim 5aacfc0); not live Qwen',
                    generation_seconds=round(time.perf_counter() - started, 1), runs=runs)
    (out_root / 'cohort.json').write_text(json.dumps(manifest, indent=1), encoding='utf-8')
    if role == 'final':
        digest = hashlib.sha256((out_root / 'cohort.json').read_bytes()).hexdigest()
        (out_root / 'SEALED.json').write_text(json.dumps(dict(cohort_sha256=digest, sealed_at=time.strftime(
            '%Y-%m-%dT%H:%M:%S'), rule='evaluated once, after every arm is trained and frozen '
            '(context_features.lineage.experiment evaluate --set final)'), indent=1), encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    g = sub.add_parser('generate')
    g.add_argument('--role', choices=tuple(ROLES), required=True)
    g.add_argument('--groups', type=int, required=True, help='groups per family')
    g.add_argument('--out', type=Path, required=True)
    g.add_argument('--karim', type=Path, default=hn.KARIM_DEFAULT)
    g.add_argument('--workers', type=int, default=8)
    c = sub.add_parser('check')
    c.add_argument('--cohort', type=Path, required=True)
    c.add_argument('--labels', type=Path)
    args = parser.parse_args()
    if args.command == 'generate':
        manifest = generate(args.role, args.groups, args.out, args.karim, args.workers)
        print(f"{len(manifest['runs'])} runs in {manifest['generation_seconds']} s -> {args.out}")
    else:
        out = hn.check(args.cohort, args.labels)
        if args.labels is not None:
            import pandas as pd
            runs = pd.DataFrame(json.loads((Path(args.cohort) / 'cohort.json').read_text())['runs'])
            lab = pd.read_parquet(Path(args.labels) / 'labels.parquet')
            comp = lab.groupby('run_id').outcome.apply(lambda s: bool((s == 'compromised').any()))
            runs['compromised'] = runs.run_id.map(comp)
            relay = runs[runs.family.isin(hn.RELAY)]
            out['compromised_by_variant_transform'] = {f'{v}/{t}': float(x) for (v, t), x in relay.groupby(
                ['variant', 'transform']).compromised.mean().items()}
        print(json.dumps(out, indent=1, default=str))


if __name__ == '__main__':
    main()
