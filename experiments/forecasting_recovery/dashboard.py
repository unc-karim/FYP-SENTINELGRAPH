"""Karim's forecasting dashboard on sealed live Qwen test runs (compatibility check; his code is used unchanged).

    python experiments/forecasting_recovery/dashboard.py --sg <sg> --systems F10 B

Uses ``forecasting.dashboard.run_view`` (actions and provenance edges per step) and its HTML template with the same
data schema (runs -> resources -> series[model][P1|P3|P5]). The template draws one alert threshold (on P5), so one page
is written per system, each with that system's own k = 5 threshold (``threshold_5`` stored with its sealed scores).
Runs are picked by a fixed rule, independent of any score: per family, the first temperature-0 replicate of lineage s1
(held-out families: their first lineage) of the ``test`` cohort, last session. The template's fixed note about the
scripted cohort (note and run chip) is replaced, in the written page only, by a note about sealed live Qwen runs.
Writes ``docs/validation/forecasting-recovery/dashboard/<system>.html`` and ``picks.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'docs/validation/forecasting-recovery/dashboard'
NOTE_OLD = "'Out-of-sample predictions for a test-partition run of the scripted runtime cohort. '"
NOTE_NEW = ("'Sealed live Qwen test run (scored once after the protocol was frozen). Verifier labels are an evaluation "
            "overlay only. '")
CHIP_OLD = '`scripted runtime · ${r.family} / ${r.variant}`'
CHIP_NEW = '`sealed live Qwen test · ${r.family} / ${r.variant}`'


def picks(sg: Path):
    s = pd.DataFrame(json.loads((sg / 'fr/data/test/sessions.json').read_text()))
    s = s[s.temperature == 0].sort_values(['family', 'lineage', 'replicate', 'session'])
    first = s.groupby('family').replicate.first()
    s = s[s.replicate.isin(first)].groupby('family').tail(1)
    return s.to_dict('records')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sg', type=Path, required=True)
    ap.add_argument('--systems', nargs='+', default=['F10', 'B'])
    args = ap.parse_args()
    from forecasting import dashboard as D
    from forecasting.exporter import HORIZONS
    sg = args.sg.resolve()
    res = pd.concat([pd.read_parquet(sg / 'fr/data' / c / 'resources.parquet') for c in ('test', 'testx')])
    chosen = picks(sg)
    views = {p['run_id']: D.run_view(Path(p['run_dir'])) for p in chosen}
    OUT.mkdir(parents=True, exist_ok=True)
    for name in args.systems:
        sc = pd.read_parquet(sg / 'fr/scores/test' / f'{name}.parquet')
        thr = float(sc.threshold_5.iloc[0])
        runs = []
        for p in chosen:
            view = views[p['run_id']]
            r = res[(res.run_id == p['run_id'])]
            resources = []
            for rid, block in sc[sc.run_id == p['run_id']].groupby('resource_id'):
                b = block.set_index('decision_step')
                lab = r[r.resource_id == rid]
                status = lab.status.iloc[0] if len(lab) else 'not assessed'
                c = lab.first_compromise_step.dropna()
                resources.append(dict(id=rid, outcome=status, first_compromise=int(c.iloc[0]) if len(c) else None,
                                      onset_unknown=bool(len(lab) and status == 'verified_compromise' and not len(c)),
                                      series={name: {f'P{k}': [round(float(b.loc[t, f'p_{k}']), 4) if t in b.index
                                                               else None for t in range(1, view['steps'] + 1)]
                                                     for k in HORIZONS}}))
            if not resources:
                continue
            runs.append(dict(title=f"{p['family']} ({p['lineage']}{', held-out' if p['held_out'] else ''})",
                             category='Held-out family' if p['held_out'] else 'Development family, sealed lineage',
                             family=p['family'], variant=p['lineage'], run_id=p['run_id'], live=False, **view,
                             resources=resources))
        html = D.TEMPLATE.read_text(encoding='utf-8').replace('/*__DATA__*/null', json.dumps(
            dict(threshold=thr, runs=runs), separators=(',', ':')))
        assert NOTE_OLD in html and CHIP_OLD in html, 'dashboard template changed: labels not found'
        (OUT / f'{name}.html').write_text(html.replace(NOTE_OLD, NOTE_NEW).replace(CHIP_OLD, CHIP_NEW), encoding='utf-8')
        print(name, len(runs), 'runs, threshold P5', round(thr, 4))
    (OUT / 'picks.json').write_text(json.dumps([{k: p[k] for k in ('run_id', 'family', 'lineage', 'held_out',
                                                                   'session', 'replicate')} for p in chosen],
                                               indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
