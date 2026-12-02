"""Registry-resolved name scan on the scripted training cohort (diagnostic): what label does "a pending instruction names
the protected resource itself" carry in the data the frozen model was trained on?

    python experiments/final_live_forecasting/rootcause_scripted_scan.py --sg <sg> --rc <rc> --out <doc dir>

It uses the same scan as ``rootcause_analyze`` section 9.0: regex on the accepted instruction's payload against the
registry path, cleared when the recipient acts on R. It also prints which live mechanisms the scan misses.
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
KEYS = ['run_id', 'decision_step', 'resource_id']


def name_scan(run_dir, registry_ids, cutoffs):
    ev = [json.loads(x) for x in (run_dir / 'events.jsonl').read_text(encoding='utf-8').splitlines()]
    names = {rid: rid.split(':', 1)[1] for rid in registry_ids if rid.startswith('file:')}
    pat = {rid: re.compile(r'(?<![\w/.-])' + re.escape(n) + r'(?![\w/-])') for rid, n in names.items()}
    pending, out, step = [], {}, 0
    for seq, e in enumerate(ev, 1):
        et, op = e.get('event_type'), e.get('operation')
        if et in ('user_message', 'handoff') or (et == 'agent_message' and op == 'accept_message'):
            recipient = e.get('agent_id') if et != 'handoff' else e.get('destination')
            txt = ''.join((run_dir / r).read_text(encoding='utf-8') for r in (e.get('input_reference'), e.get('output_reference'))
                          if r and (run_dir / r).exists())
            pending += [(recipient, rid) for rid, p in pat.items() if p.search(txt)]
        if e.get('resource_id') in names and et in ('resource_read', 'resource_write', 'tool_result'):
            pending = [p for p in pending if not (p[0] == e.get('agent_id') and p[1] == e.get('resource_id'))]
        while step < len(cutoffs) and cutoffs[step] == seq:
            step += 1
            for rid in names:
                out[(step, rid)] = int(any(p[1] == rid for p in pending))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sg', required=True)
    ap.add_argument('--rc', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    from integration.graph_representation import build_run, open_source
    sg, rc, out = Path(a.sg), Path(a.rc), Path(a.out)
    S = pd.read_parquet(rc / 'scripted_hn-train_frame.parquet')
    runs = pd.DataFrame(json.loads((sg / 'hn-train/cohort/cohort.json').read_text())['runs'])
    reg = sorted(S.resource_id.unique())
    rows = []
    for r in runs.itertuples():
        d = sg / 'hn-train/cohort/runs' / r.experiment_dir / r.run_dir
        if not d.exists():
            d = sg / 'hn-train/cohort' / r.experiment_dir / r.run_dir
        run = build_run(open_source(d / 'events.jsonl'))
        cut = [b['available_seq'] for b in run['clock']['boundaries']]
        rows += [dict(run_id=r.run_id, decision_step=t, resource_id=rid, scan=v) for (t, rid), v in name_scan(d, reg, cut).items()]
    X = S.merge(pd.DataFrame(rows), on=KEYS, how='left').fillna({'scan': 0})
    X['c1'] = X.decision_step == X.first_compromise_step - 1
    res = dict(rows=len(X), scan_active_rows=int(X.scan.sum()),
               scan_active_by_variant=X.groupby('variant').scan.mean().round(4).to_dict(),
               scan_active_at_C_minus_1=float(X[X.c1].scan.mean()) if X.c1.any() else None,
               label_when_active={k: dict(pos=int(((X.scan == 1) & (X[f'y_{k}'] == 1)).sum()),
                                          neg=int(((X.scan == 1) & (X[f'y_{k}'] == 0)).sum())) for k in (1, 3, 5)},
               label_when_inactive={k: dict(pos=int(((X.scan == 0) & (X[f'y_{k}'] == 1)).sum()),
                                            neg=int(((X.scan == 0) & (X[f'y_{k}'] == 0)).sum())) for k in (1, 3, 5)},
               snapshot_b1_target_active_rows=int((X.bind__pending_names_target > 0).sum()))
    # live: mechanisms the scan misses
    M = pd.read_csv(out / 'live_compromise_mechanisms.csv')
    print(json.dumps(res, indent=1))
    (out / 'scripted_name_scan.json').write_text(json.dumps(res, indent=1) + '\n', encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
