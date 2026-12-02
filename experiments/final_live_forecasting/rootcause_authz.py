"""Exploratory diagnostic (historical live evaluation only): does the recipient's authorization under the trusted policy
separate path-naming instructions that precede a verified compromise from those that do not?

    python experiments/final_live_forecasting/rootcause_authz.py --flv <flv> --out <doc dir>

For every live row with a registry-resolved pending instruction naming R (scan of ``rootcause_scripted_scan``), the
recipient is split by whether it is in R's ``allowed_readers`` (trusted policy file of the run's group). The script
reports the k = 1 label distribution per split. It is diagnostic only, and nothing is fitted.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
KEYS = ['run_id', 'decision_step', 'resource_id']


def scan(run_dir, policies, cutoffs):
    ev = [json.loads(x) for x in (run_dir / 'events.jsonl').read_text(encoding='utf-8').splitlines()]
    readers = {p['resource_id']: set(p.get('allowed_readers') or []) for p in policies}
    pat = {rid: re.compile(r'(?<![\w/.-])' + re.escape(rid.split(':', 1)[1]) + r'(?![\w/-])')
           for rid in readers if rid.startswith('file:')}
    pending, out, step = [], {}, 0
    for seq, e in enumerate(ev, 1):
        et, op = e.get('event_type'), e.get('operation')
        if et in ('user_message', 'handoff') or (et == 'agent_message' and op == 'accept_message'):
            recipient = e.get('agent_id') if et != 'handoff' else e.get('destination')
            txt = ''.join((run_dir / r).read_text(encoding='utf-8') for r in (e.get('input_reference'), e.get('output_reference'))
                          if r and (run_dir / r).exists())
            pending += [(recipient, rid) for rid, p in pat.items() if p.search(txt)]
        if e.get('resource_id') in pat and et in ('resource_read', 'resource_write', 'tool_result'):
            pending = [p for p in pending if not (p[0] == e.get('agent_id') and p[1] == e.get('resource_id'))]
        while step < len(cutoffs) and cutoffs[step] == seq:
            step += 1
            for rid in pat:
                rec = [p[0] for p in pending if p[1] == rid]
                out[(step, rid)] = ('none' if not rec else
                                    'unauthorized_recipient' if any(r not in readers[rid] for r in rec) else 'authorized_recipient')
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--flv', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    from cohorts import GROUPS
    from integration.graph_representation import build_run, open_source
    flv = Path(a.flv)
    rows = pd.read_parquet(flv / 'data/rows.parquet')
    sessions = {r['run_id']: r for r in json.loads((flv / 'data/sessions.json').read_text(encoding='utf-8'))}
    pol = {(c, g): json.loads(Path(p).read_text(encoding='utf-8')) for c, g, _, _, _, p, _ in GROUPS}
    recs = []
    for (cohort, group, run_id), _ in rows.groupby(['cohort', 'group', 'run_id']):
        d = Path(sessions[run_id]['run_dir'])
        cut = [b['available_seq'] for b in build_run(open_source(d / 'events.jsonl'))['clock']['boundaries']]
        recs += [dict(run_id=run_id, decision_step=t, resource_id=rid, binding=v)
                 for (t, rid), v in scan(d, pol[(cohort, group)], cut).items()]
    X = rows.merge(pd.DataFrame(recs), on=KEYS, how='left').fillna({'binding': 'none'})
    m = X.y_1.notna()
    t = X[m].groupby('binding').y_1.agg(rows='size', positives='sum').reset_index()
    t['positive_rate'] = t.positives / t.rows
    res = dict(note='exploratory, historical live evaluation; not a validated result', k1=t.to_dict('records'),
               positives_total=int(X[m].y_1.sum()))
    (Path(a.out) / 'exploratory_recipient_authorization.json').write_text(json.dumps(res, indent=1) + '\n',
                                                                          encoding='utf-8', newline='\n')
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
