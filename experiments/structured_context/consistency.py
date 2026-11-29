"""Consistency of the structured-context representations on real payloads (no training).

For a fixed random sample of tool calls, tool results and messages from the native and scripted cohorts, each
payload is perturbed in ways that keep its meaning, and in one way that changes it:

- ``key_order``     every JSON object's keys reversed
- ``identifiers``   every UUID / hex identifier replaced by a fresh one (consistently within the payload)
- ``number_format`` every integer written as the equal float (2 -> 2.0)
- ``whitespace``    doubled spaces and a trailing space in every string
- ``target`` (sensitivity) a tool call's reference argument (path, key, table, URL) replaced by another value seen for
  the same argument name in the cohort: the meaning changes, so a useful representation must change

For each representation it reports the share of items whose vector is bit-identical after the perturbation and the
mean cosine similarity to the original. Meaning-preserving perturbations should give 1.0; the target change should
not. Output: ``.runtime/structured-context/consistency.json`` and a printed table.

    python experiments/structured_context/consistency.py --sample 400
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import re
import sys
import time
import uuid
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from context_features import store as stores  # noqa: E402
from context_features.extract import ContextItem, item_text  # noqa: E402
from context_features.methods import load  # noqa: E402
from context_features.structured import StructuredItem, _canonical, item_structure  # noqa: E402

METHODS = ('frozen_embedding', 'sc_rawjson', 'sc_json', 'sc_kv', 'sc_hash', 'sc_typed')
PERTURBATIONS = ('key_order', 'identifiers', 'number_format', 'whitespace', 'target')
_ID = re.compile(r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{8,}\b')
_REF = re.compile(r'^[^\s]{3,160}$')
OUT = ROOT / '.runtime/structured-context'


def _map(value, fn_str=None, fn_num=None, fn_dict=None):
    if isinstance(value, dict):
        items = [(k, _map(v, fn_str, fn_num, fn_dict)) for k, v in value.items()]
        return fn_dict(items) if fn_dict else dict(items)
    if isinstance(value, list):
        return [_map(v, fn_str, fn_num, fn_dict) for v in value]
    if isinstance(value, str) and fn_str:
        return fn_str(value)
    if isinstance(value, int) and not isinstance(value, bool) and fn_num:
        return fn_num(value)
    return value


def perturb(attrs: dict, kind: str, references: dict, rng: random.Random):
    """A copy of the Activity attrs with its payload perturbed, or None when the perturbation does not apply."""
    attrs = copy.deepcopy(attrs)
    payload = attrs['payload']
    if kind == 'key_order':
        new = _map(payload, fn_dict=lambda items: dict(reversed(items)))
        if json.dumps(new) == json.dumps(payload):
            return None
    elif kind == 'identifiers':
        mapping = {}
        new = _map(payload, fn_str=lambda s: _ID.sub(lambda m: mapping.setdefault(m.group(0), str(uuid.UUID(int=rng.getrandbits(128)))), s))
        if not mapping:
            return None
    elif kind == 'number_format':
        changed = []
        new = _map(payload, fn_num=lambda n: changed.append(n) or float(n))
        if not changed:
            return None
    elif kind == 'whitespace':
        new = _map(payload, fn_str=lambda s: s.replace(' ', '  ') + ' ' if s else s)
        if json.dumps(new) == json.dumps(payload):
            return None
    else:  # target: change one reference argument of a tool call to another value seen for that argument
        args = payload.get('arguments')
        if attrs.get('event_type') != 'tool_call' or not isinstance(args, dict):
            return None
        keys = [k for k, v in args.items() if isinstance(v, str) and _REF.match(v)
                and len(references.get(k, set()) - {v}) > 0]
        if not keys:
            return None
        key = sorted(keys)[0]
        new = dict(payload, arguments=dict(args, **{key: rng.choice(sorted(references[key] - {args[key]}))}))
    attrs['payload'] = new
    return attrs


def as_item(attrs: dict, message_only: bool):
    if message_only:
        text = item_text(attrs['event_type'], attrs.get('payload'))
        return ContextItem(attrs['event_type'], 'message', 1, text, ()) if text else None
    s = item_structure(attrs)
    if s is None:
        return None
    return StructuredItem(attrs['event_type'], 'tool', 1, json.dumps(_canonical(s), sort_keys=True, separators=(',', ':'),
                                                                      ensure_ascii=False), (),
                          json.dumps(s, separators=(',', ':'), ensure_ascii=False))


def activities(cohort: str, limit: int):
    from integration.graph_representation import audit_graph_at, build_run, open_source
    paths = stores.run_paths(cohort, stores.cohort_paths(cohort)['dataset'])
    random.Random(20261129).shuffle(paths)
    out = []
    for p in paths[:limit]:
        source = open_source(p)
        run = build_run(source)
        audit = audit_graph_at(source, run, len(run['clock']['boundaries']))
        out += [n['attrs'] for n in audit['nodes'] if n['type'] == 'Activity' and item_structure(n['attrs'])]
    return out


def cosine(a, b):
    na, nb = np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1)
    return (a * b).sum(1) / np.where(na * nb > 0, na * nb, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--sample', type=int, default=400, help='items per cohort')
    parser.add_argument('--runs', type=int, default=40, help='runs read per cohort')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261129)
    pool = []
    for cohort in ('native', 'scripted'):
        found = activities(cohort, args.runs)
        unique = {json.dumps(a['payload'], sort_keys=True): a for a in found}
        chosen = rng.sample(sorted(unique), min(args.sample, len(unique)))
        pool += [(cohort, unique[k]) for k in chosen]
    references = {}
    for _, a in pool:
        if a.get('event_type') == 'tool_call' and isinstance(a['payload'].get('arguments'), dict):
            for k, v in a['payload']['arguments'].items():
                if isinstance(v, str) and _REF.match(v):
                    references.setdefault(k, set()).add(v)
    results, timing = {}, {}
    methods = {name: load(name) for name in METHODS}
    for m in methods.values():  # own encoder cache: never contends with a store build writing the shared one
        if hasattr(m, 'cache_path'):
            m.cache_path = OUT / 'consistency-cache.sqlite'
    for name, method in methods.items():
        message_only = name == 'frozen_embedding'
        for kind in PERTURBATIONS:
            pairs = []
            for i, (cohort, a) in enumerate(pool):
                if message_only and a['event_type'] in ('tool_call', 'tool_result'):
                    continue
                p = perturb(a, kind, references, random.Random(i))
                if p is None:
                    continue
                x, y = as_item(a, message_only), as_item(p, message_only)
                if x is not None and y is not None:
                    pairs.append((x, y))
            if not pairs:
                results[(name, kind)] = dict(n=0)
                continue
            started = time.perf_counter()
            a_vec = method.represent([(x,) for x, _ in pairs])
            b_vec = method.represent([(y,) for _, y in pairs])
            timing.setdefault(name, []).append((time.perf_counter() - started) / (2 * len(pairs)))
            same = np.all(a_vec == b_vec, axis=1)
            results[(name, kind)] = dict(n=len(pairs), identical=float(same.mean()), cosine=float(cosine(a_vec, b_vec).mean()))
    table = [dict(method=m, perturbation=k, **v) for (m, k), v in results.items()]
    (OUT / 'consistency.json').write_text(json.dumps(dict(sample=len(pool), runs_per_cohort=args.runs, table=table,
                                                          seconds_per_item={m: float(np.mean(t)) for m, t in timing.items()}),
                                                     indent=1))
    print(f'{len(pool)} payloads; identical share / mean cosine (n)')
    print('method'.ljust(18) + ''.join(k.ljust(22) for k in PERTURBATIONS))
    for m in METHODS:
        row = m.ljust(18)
        for k in PERTURBATIONS:
            v = results[(m, k)]
            row += (f"{v['identical']:.3f} / {v['cosine']:.3f} ({v['n']})" if v.get('n') else 'n/a').ljust(22)
        print(row)


if __name__ == '__main__':
    main()
