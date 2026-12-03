"""Leakage and input-identity audit of the Week 9 encoder stores.

For every (cohort, method) store of the study:

1. ``context_features.audit.audit`` (the team's audit: identifiers, protected hashes, canaries / keys must not occur in
   any encoder input; inputs quoting protected lines are reported);
2. the same forbidden-value check on the **exact strings each encoder receives** (``method.key``: for ``*_kv``
   methods the key-value rendering, not the stored JSON);
3. input identity: the new store's items (run, item index, sequence, event type, text) must be byte-identical to its
   reference method's store (``frozen_embedding`` / ``sc_json`` / ``sc_kv``), so a difference in AP can only come
   from the encoder;
4. store alignment: the same (run, step) -> node slots as the reference store.

Writes ``docs/week9/context-encoders/results/input_audit.json``.

    python experiments/context_encoders/audit_inputs.py --cohorts native scripted unseen hn-train hn-final
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from context_features import store as stores  # noqa: E402
import study as S  # noqa: E402

REFERENCE = {'enc_unix_msg': 'frozen_embedding', 'enc_unix_json': 'sc_kv', 'enc_log_json': 'sc_kv',
             'enc_unix_kv': 'sc_kv', 'enc_log_kv': 'sc_kv', 'enc_mpnet_kv': 'sc_kv', 'sc_hash': 'sc_kv', 'sc_kv': None}


class _Item:
    def __init__(self, text):
        self.text = text


def _items(data, cohort, method):
    path = data / 'context' / cohort / method / 'items.jsonl'
    return path.read_bytes() if path.exists() else None


def _slots(data, cohort, method):
    with gzip.open(data / 'context' / cohort / method / 'store.pkl.gz', 'rb') as f:
        runs = pickle.load(f)['runs']
    h = hashlib.sha256()
    for run in sorted(runs):
        h.update(run.encode())
        for n, nodes, rows in runs[run]:
            h.update(str(n).encode()); h.update(bytes(nodes.tobytes())); h.update(bytes(rows.tobytes()))
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohorts', nargs='+', default=['native', 'scripted', 'unseen', 'hn-train', 'hn-final'])
    parser.add_argument('--methods', nargs='+', default=list(REFERENCE))
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--karim', type=Path, default=None)
    args = parser.parse_args()
    karim = Path(args.karim or S.default_karim())
    sys.path.insert(0, str(karim))
    from context_features.audit import audit, forbidden
    from context_features.methods import load
    out = []
    for cohort in args.cohorts:
        secrets = forbidden(cohort, args.data, karim)
        for method in args.methods:
            folder = args.data / 'context' / cohort / method
            if not (folder / 'items.jsonl').exists():
                out.append(dict(cohort=cohort, method=method, status='missing store'))
                continue
            team = audit(cohort, method, args.data, karim)
            m = load(method)
            texts = [json.loads(l)['text'] for l in (folder / 'items.jsonl').read_text(encoding='utf-8').splitlines()]
            keys = sorted({m.key((_Item(t),)) for t in texts})
            blob = '\n'.join(keys).lower()
            hits = {kind: sorted(v for v in secrets[kind] if len(v) >= 6 and v.lower() in blob)[:5]
                    for kind in ('identifier', 'protected_hash', 'canary_or_key')}
            quoting = sum(any(line.lower() in k.lower() for line in secrets['protected_lines']) for k in keys)
            ref = REFERENCE.get(method)
            ref_items = _items(args.data, cohort, ref) if ref else None
            identical = None if ref_items is None else ref_items == _items(args.data, cohort, method)
            slots = None
            if ref_items is not None:
                slots = _slots(args.data, cohort, ref) == _slots(args.data, cohort, method)
            out.append(dict(cohort=cohort, method=method, team_audit_passed=team['passed'],
                            encoder_inputs=team['encoder_inputs'], unique_items=team['unique_encoder_inputs'],
                            unique_encoder_strings=len(keys),
                            encoder_string_hits={k: len(v) for k, v in hits.items()},
                            encoder_strings_quoting_protected_lines=quoting,
                            reference=ref, items_identical_to_reference=identical,
                            node_slots_identical_to_reference=slots,
                            passed=team['passed'] and not any(hits.values()) and identical is not False
                            and slots is not False))
            print(json.dumps(out[-1]), flush=True)
    dest = ROOT / 'docs' / 'week9' / 'context-encoders' / 'results' / 'input_audit.json'
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1))
    failed = [r for r in out if r.get('passed') is False]
    print(f'{len(out)} stores audited, {len(failed)} failed')
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
