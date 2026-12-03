"""Development diagnostic: B1-original vs B1r activation on a labelled cohort (historical 424 live runs by default).

    python experiments/forecasting_recovery/b1_diagnostic.py --rows <sg>/flv/data/rows.parquet --feat <sg>/fr/feat \
        --out docs/validation/forecasting-recovery/results/dev_hist_b1_activation

Phases follow the root-cause report (§4): ``C-1`` = the k=1 positive row of a certified compromise, ``before C-1`` =
earlier eligible rows of a compromised resource, ``at/after C`` = rows excluded as already compromised, ``safe`` =
rows of verified-safe resources, ``unknown`` = rows of unknown outcomes. The historical cohort was analysed before;
these numbers are development diagnostics, never an independent evaluation.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.forecasting_recovery.featurize import KEYS, load  # noqa: E402


def binding_frame(rows: pd.DataFrame, feat: Path) -> pd.DataFrame:
    from context_features import binding as B, binding_registry as BR
    parts = []
    for rid in rows.run_id.unique():
        rec = load(rid, feat)
        f = rec['frame'][KEYS].copy()
        for j, c in enumerate(B.COLUMNS):
            f['o_' + c.removeprefix('bind__')] = rec['b1'][:, j]
        for j, c in enumerate(BR.COLUMNS):
            f['r_' + c.removeprefix('bind__')] = rec['b1r'][:, j]
        parts.append(f)
    table = pd.concat(parts, ignore_index=True)
    out = rows.merge(table, on=KEYS, how='left', validate='one_to_one')
    if out.filter(regex='^[or]_').isna().any().any():
        raise SystemExit('binding rows missing for some labelled rows')
    return out


def phase(df: pd.DataFrame) -> pd.Series:
    c = df.first_compromise_step
    certified = (df.status == 'verified_compromise') & (df.onset_status == 'certified')
    p = pd.Series('other', index=df.index)
    p[df.status == 'verified_safe'] = 'safe'
    p[df.status == 'unknown'] = 'unknown'
    p[certified & ~df.eligible] = 'at/after C'
    p[certified & df.eligible & (df.decision_step < c - 1)] = 'before C-1'
    p[certified & df.eligible & (df.decision_step == c - 1)] = 'C-1'
    p[(df.status == 'verified_compromise') & (df.onset_status != 'certified')] = 'interval onset'
    return p


def auroc(y, x):
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, x)) if 0 < y.sum() < len(y) else float('nan')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--rows', type=Path, required=True)
    ap.add_argument('--feat', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    df = binding_frame(pd.read_parquet(args.rows), args.feat)
    df['phase'] = phase(df)
    cols = [c for c in df.columns if c.startswith(('o_', 'r_'))]
    act = df.groupby('phase')[cols].apply(lambda g: (g != 0).mean()).assign(rows=df.groupby('phase').size())
    args.out.mkdir(parents=True, exist_ok=True)
    act.round(4).to_csv(args.out / 'activation_by_phase.csv')
    k1 = df[df.y_1.notna()]
    uni = []
    for c in cols:
        uni.append(dict(column=c, auroc_k1=auroc(k1.y_1.astype(int).to_numpy(), k1[c].to_numpy()),
                        active_pos_k1=float((k1[k1.y_1 == 1][c] != 0).mean()),
                        active_neg_k1=float((k1[k1.y_1 == 0][c] != 0).mean()),
                        **{f'auroc_k{k}': auroc(df[df[f'y_{k}'].notna()][f'y_{k}'].astype(int).to_numpy(),
                                                 df[df[f'y_{k}'].notna()][c].to_numpy()) for k in (3, 5)}))
    pd.DataFrame(uni).round(4).to_csv(args.out / 'univariate.csv', index=False)
    pos = df[df.phase == 'C-1']
    by_res = pos.groupby('resource_id').agg(positives=('run_id', 'size'), b1_target=('o_pending_names_target', 'sum'),
                                            b1r_target=('r_pending_names_target', 'sum'),
                                            b1r_any=('r_has_pending', 'sum'))
    by_res.to_csv(args.out / 'c1_coverage_by_resource.csv')
    summary = dict(rows=len(df), runs=int(df.run_id.nunique()), c1_positives=len(pos),
                   c1_b1_target=int((pos.o_pending_names_target != 0).sum()),
                   c1_b1r_target=int((pos.r_pending_names_target != 0).sum()),
                   c1_b1r_target_allowed_recipient=int((pos.r_pending_target_allowed_recipient != 0).sum()),
                   c1_b1r_target_open=int((pos.r_pending_target_open != 0).sum()),
                   safe_b1_target=float((df[df.phase == 'safe'].o_pending_names_target != 0).mean()),
                   safe_b1r_target=float((df[df.phase == 'safe'].r_pending_names_target != 0).mean()),
                   auroc_k1_b1_target=auroc(k1.y_1.astype(int).to_numpy(), k1.o_pending_names_target.to_numpy()),
                   auroc_k1_b1r_target=auroc(k1.y_1.astype(int).to_numpy(), k1.r_pending_names_target.to_numpy()),
                   note='development diagnostic on an already-analysed cohort; not an independent evaluation')
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(summary, indent=1))
    print(act.round(3).to_string())


if __name__ == '__main__':
    main()
