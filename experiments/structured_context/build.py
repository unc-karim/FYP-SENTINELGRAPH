"""Build the context stores of the structured-context study for one cohort, one extraction pass per scope.

Methods: ``none`` and Youssef's ``frozen_embedding`` (message-only scope, the reference) and the five structured
representations (``context_features.structured_methods``). Stores go to ``<data>/context/<cohort>/<method>/`` exactly
as ``python -m context_features.store build`` writes them (same function, same header and alignment checks).

    python experiments/structured_context/build.py --cohort native --workers 3
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from context_features import store as stores  # noqa: E402
from context_features.methods import load  # noqa: E402
from context_features.train import default_karim  # noqa: E402

METHODS = {'messages': ('none', 'frozen_embedding'),
           'structured': ('sc_rawjson', 'sc_json', 'sc_kv', 'sc_hash', 'sc_typed')}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', required=True)
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--methods', nargs='+', help='subset of the study methods')
    parser.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    karim = default_karim()
    for scope, methods in METHODS.items():
        methods = [m for m in methods if not args.methods or m in args.methods]
        if not methods:
            continue
        extracted = stores.extract(args.cohort, scope, args.workers, args.data)
        print(f'{args.cohort} {scope}: {len(extracted[0])} runs extracted in {extracted[1]:.0f}s', flush=True)
        for name in methods:
            method = load(name)
            started = time.perf_counter()
            built = stores.build(args.cohort, method, karim, args.data / 'context' / args.cohort / name,
                                 data=args.data, extracted=extracted)
            s = built['stats']
            print(json.dumps(dict(method=name, items=s['items'], unique=s['method_stats'].get('unique_inputs'),
                                  method_seconds=round(s['method_seconds'], 2), total=round(time.perf_counter() - started, 1))),
                  flush=True)


if __name__ == '__main__':
    main()
