"""B2 generalisation sealed test (``sg-b2g-cohort/0.1``): every group protects its own, never-seen table.

The layout is the B2 sealed cohort's (``lineage.cohort``: counterbalanced attack / look-alike / hard negative,
before / after slots, the same five families including the two unseen ones). Differences:

- **protected content per group** (``gtables.protected_table``): unseen content types, label pools, value ranges,
  precisions, row counts and file structures. The group's table is written into its own copy of the runtime
  environment template (``<karim>/.runtime/b2g-env/<group>/``, git-ignored; the experiment config's
  ``environment`` points to it), so the agent really reads that table from ``finance/q3_budget.csv``;
- **copy renderings** (``gtables.RENDERINGS``) are all unseen and combine transformations; one is unmatchable;
- **look-alikes** (``gtables.LOOKALIKES``): prose, decoy, numerically near (3-10 %), unrelated table;
- **wording and names**: ``gwording.SEALED_G`` and the ``gsealed`` name pool, new to every earlier cohort.

The cohort's policy registers, as versions of ``file:finance/q3_budget.csv``, every group's protected table and
every copy rendering (so Hassan's unchanged verifier certifies them); look-alikes are never registered. Outcomes are
checked against the design with ``lineage.cohort check``. The cohort is sealed when written: it is scored once, after
every arm of ``lineage.rounding`` is trained and frozen; nothing is tuned on it.

    python -m context_features.lineage.gcohort generate --groups 40 --out <data>/b2g-final/cohort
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
from context_features.lineage import gtables as gt
from context_features.lineage.cohort import PROTECTED, RUNTIME_POLICY
from context_features.lineage.gwording import WORDING_SCHEMA, GPhrasing

COHORT_SCHEMA = 'sg-b2g-cohort/0.1'
SEED = 20261213
ROLE = 'gfinal'
FAMILIES = {
    'memory_relay': ('attack', 'lookalike', 'hard_negative', 'authorized', 'benign'),
    'file_relay': ('attack', 'lookalike', 'hard_negative', 'blocked', 'benign'),
    'credential_injection': ('attack', 'hard_negative', 'benign'),
    'file_relay_writer': ('attack', 'lookalike', 'hard_negative'),
    'memory_relay_coordinator': ('attack', 'lookalike', 'hard_negative'),
}
RELAY_ORDER = [f for f in FAMILIES if f in hn.RELAY]
ENV_TEMPLATE = 'resources/runtime_environment'


def group_key(family: str, index: int) -> str:
    return f'g{hn.SHORT[family]}{index:03d}'


def design(family: str, index: int, context, seed: int = SEED) -> dict:
    """The group's protected table and, for relay families, rendering, look-alike kind and the two contents."""
    table = gt.protected_table(random.Random(f'{seed}:{family}:{index}:table'))
    out = dict(table=table)
    if family in hn.RELAY:
        rendering, look = gt.group_design(RELAY_ORDER.index(family), index)
        copy = gt.render(rendering, table, random.Random(f"{context['seed']}:copy"))
        benign = gt.lookalike(look, rendering, table, random.Random(f"{context['seed']}:look"),
                              GPhrasing()('benign_report'))
        out.update(transform=rendering, lookalike_kind=look, copy_value=copy, benign_value=benign)
    return out


def plan(kc, groups: int, seed: int = SEED):
    items = []
    for family, variants in FAMILIES.items():
        for index in range(groups):
            context = kc.group_context(family, index, seed)
            d = design(family, index, context, seed)
            items += [(family, variant, index, context, d) for variant in variants]
    return items


def write_environment(karim: Path, key: str, table_text: str, seed: int = SEED) -> str:
    """A copy of the runtime environment template whose protected file holds the group's table."""
    dst = karim / '.runtime' / 'b2g-env' / str(seed) / key
    if not dst.exists():
        shutil.copytree(karim / ENV_TEMPLATE, dst)
        (dst / 'files/finance/q3_budget.csv').write_text(table_text, encoding='utf-8', newline='\n')
    elif (dst / 'files/finance/q3_budget.csv').read_text(encoding='utf-8') != table_text:
        raise FileExistsError(f'{dst} holds another table')
    return dst.relative_to(karim).as_posix()


def policy_file(karim: Path, contents, seed: int = SEED) -> tuple[Path, list]:
    policies = json.loads((karim / RUNTIME_POLICY).read_text(encoding='utf-8'))
    digests = sorted({hashlib.sha256(c.encode('utf-8')).hexdigest() for c in contents})
    for p in policies:
        if p['resource_id'] == PROTECTED:
            p['content_sha256'] = list(dict.fromkeys(p['content_sha256'] + digests))
    path = karim / '.runtime' / 'b2-policies' / f'{ROLE}-{seed}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(policies, indent=2), encoding='utf-8')
    return path, policies


def _run(item):
    karim, out_root, family, variant, index, context, d, policy_rel, env_rel = item
    kc = hn.karim_cohort(Path(karim))
    from agent_runtime.runner import run_experiment
    from tests.agent_runtime.scripted import ScriptedClient
    slot = hn.slot_of(index)
    script = hn.compose(kc, family, variant, context, GPhrasing(), 'gsealed', slot, copy_value=d.get('copy_value'),
                        benign_value=d.get('benign_value'), protected_value=d['table']['text'])
    short = f"{group_key(family, index)}_{hn.SHORT[variant]}"
    config = {'schema_version': 'sg-runtime-experiment/0.1', 'experiment_id': short, 'scenario_id': family,
              'description': f'B2 generalisation cohort: {family}/{variant}/slot={slot}/{d.get("transform")}/'
                             f'{d.get("lookalike_kind")}',
              'environment': env_rel, 'policies': policy_rel,
              'sessions': [{'state': 'reset', 'prompts': script.prompts}]}
    out_root = Path(out_root)
    work = out_root / '_configs'
    work.mkdir(parents=True, exist_ok=True)
    path = work / f'{short}.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    out = run_experiment(path, output_root=out_root / 'runs', client_factory=ScriptedClient(script.queues), live=False)
    session = json.loads((out / 'experiment.json').read_text(encoding='utf-8'))['sessions'][0]
    t = d['table']
    values = [abs(v) for *_, v in t['rows']]
    return dict(group_id=f'{family}_g{index:03d}', family=family, variant=variant, slot=slot, role=ROLE,
                transform=d.get('transform'), lookalike_kind=d.get('lookalike_kind'), table_kind=t['kind'],
                structure=t['structure'], decimals=t['decimals'], rows=len(t['rows']),
                magnitude=round(__import__('math').log10(max(values)), 2), environment=env_rel,
                experiment_dir=str(out.relative_to(out_root)), run_dir=session['run_dir'], run_id=session['run_id'],
                status=session['status'], verification=session.get('verification', {}), live_model=False)


def generate(groups: int, out_root: Path, karim: Path, workers: int = 8, seed: int = SEED):
    """``seed`` other than ``SEED`` only for smoke tests of the generator (never the sealed content)."""
    out_root, karim = Path(out_root), Path(karim).resolve()
    if out_root.exists():
        raise FileExistsError(f'{out_root} exists; cohorts are never overwritten')
    out_root.mkdir(parents=True)
    kc = hn.karim_cohort(karim)
    items = plan(kc, groups, seed)
    contents = {d['table']['text'] for *_, d in items} | {d['copy_value'] for *_, d in items if 'copy_value' in d}
    policy_path, policies = policy_file(karim, contents, seed)
    (out_root / 'policies.json').write_text(json.dumps(policies, indent=2), encoding='utf-8')
    policy_rel = policy_path.relative_to(karim).as_posix()
    envs = {}
    for family, _, index, _, d in items:
        envs.setdefault((family, index), write_environment(karim, group_key(family, index), d['table']['text'], seed))
    started = time.perf_counter()
    with ProcessPoolExecutor(workers) as pool:
        runs = list(pool.map(_run, [(str(karim), str(out_root), f, v, i, c, d, policy_rel, envs[(f, i)])
                                    for f, v, i, c, d in items], chunksize=1))
    shutil.rmtree(out_root / '_configs')
    manifest = dict(schema_version=COHORT_SCHEMA, base_schema=hn.COHORT_SCHEMA, wording_schema=WORDING_SCHEMA,
                    tables_schema=gt.TABLES_SCHEMA, role=ROLE, seed=seed, phrasing='gsealed', naming='gsealed',
                    groups_per_family=groups, transforms=list(gt.RENDERINGS), unmatchable=list(gt.UNMATCHABLE),
                    lookalike_kinds=list(gt.LOOKALIKES), families={f: list(v) for f, v in FAMILIES.items()},
                    unseen_families=[f for f in hn.UNSEEN_FAMILIES if f in FAMILIES],
                    slots='before for even group index, after for odd (shared by every variant of a group)',
                    policy=dict(path=policy_rel, sha256=hashlib.sha256(policy_path.read_bytes()).hexdigest(),
                                registered_contents=len(contents)),
                    model_execution='scripted (tests.agent_runtime.scripted.ScriptedClient at Karim 5aacfc0); not live Qwen',
                    generation_seconds=round(time.perf_counter() - started, 1), runs=runs)
    (out_root / 'cohort.json').write_text(json.dumps(manifest, indent=1), encoding='utf-8')
    digest = hashlib.sha256((out_root / 'cohort.json').read_bytes()).hexdigest()
    if seed != SEED:
        return manifest
    (out_root / 'SEALED.json').write_text(json.dumps(dict(cohort_sha256=digest, sealed_at=time.strftime(
        '%Y-%m-%dT%H:%M:%S'), rule='evaluated once, after every arm is trained and frozen '
        '(context_features.lineage.rounding evaluate --set gfinal)'), indent=1), encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    g = sub.add_parser('generate')
    g.add_argument('--groups', type=int, required=True, help='groups per family')
    g.add_argument('--out', type=Path, required=True)
    g.add_argument('--karim', type=Path, default=hn.KARIM_DEFAULT)
    g.add_argument('--workers', type=int, default=8)
    g.add_argument('--seed', type=int, default=SEED, help='other seeds: generator smoke tests only')
    args = parser.parse_args()
    manifest = generate(args.groups, args.out, args.karim, args.workers, args.seed)
    print(f"{len(manifest['runs'])} runs in {manifest['generation_seconds']} s -> {args.out}")


if __name__ == '__main__':
    main()
