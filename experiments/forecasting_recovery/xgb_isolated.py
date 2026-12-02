"""XGBoost baseline, run in its own pinned environment (``$SG/envs/xgb``, see ``xgb-requirements.txt``).

    <xgb-python> experiments/forecasting_recovery/xgb_isolated.py fit   --matrix <dev.parquet>  --out <dir>
    <xgb-python> experiments/forecasting_recovery/xgb_isolated.py score --matrix <any.parquet>  --out <dir> --scores <raw.parquet>

Imports nothing from the repository (numpy, pandas, scikit-learn, xgboost only), so the shared ``fyp-ai`` environment
is untouched. The matrix is exported by ``baselines.export_matrix`` in fyp-ai: KEYS, ``role``, ``eligible``,
``y_1/3/5`` and the model inputs (Leen's 117 static columns + the 7 B1r columns, in that order).

``fit``: one model per horizon with Karim's parameters (``forecasting.experiment.make_model('XGBoost')``) on the
eligible, labelled rows of the training roles (scripted + live train, run-equal weights), Platt on the live calibration
rows (logit of the model probability). Saves ``xgb_k{k}.json`` (booster) and ``platt.json``.
``score``: raw Platt-calibrated probabilities ``q_1/3/5`` for every row; Karim's horizon projection and the operating
points are applied in fyp-ai (``baselines.import_scores``), exactly as for the other arms.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

KEYS = ['run_id', 'decision_step', 'resource_id']
H = (1, 3, 5)
TRAIN_ROLES = ('scr_train', 'live_train')
META = KEYS + ['role', 'eligible'] + [f'y_{k}' for k in H]


def model():
    from xgboost import XGBClassifier  # Karim's parameters, verbatim
    return XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.9, colsample_bytree=0.8,
                         min_child_weight=1.0, reg_lambda=1.0, tree_method='hist', n_jobs=4, random_state=7,
                         eval_metric='logloss')


def logit(z):
    z = np.clip(z, 1e-6, 1 - 1e-6)
    return np.log(z / (1 - z))


def fit(m: pd.DataFrame, out: Path):
    from sklearn.linear_model import LogisticRegression
    cols = [c for c in m.columns if c not in META]
    out.mkdir(parents=True, exist_ok=True)
    platt, census = {}, {}
    for k in H:
        tr = (m.role.isin(TRAIN_ROLES) & m.eligible & m[f'y_{k}'].notna()).to_numpy()
        w = 1.0 / m[tr].groupby('run_id').run_id.transform('size').to_numpy()
        clf = model().fit(m.loc[tr, cols].to_numpy(np.float32), m.loc[tr, f'y_{k}'].astype(int).to_numpy(), sample_weight=w)
        clf.save_model(out / f'xgb_k{k}.json')
        cal = (m.role.eq('live_cal') & m.eligible & m[f'y_{k}'].notna()).to_numpy()
        z = clf.predict_proba(m.loc[cal, cols].to_numpy(np.float32))[:, 1]
        lr = LogisticRegression(C=1e6, max_iter=1000).fit(logit(z).reshape(-1, 1), m.loc[cal, f'y_{k}'].astype(int))
        platt[k] = (float(lr.coef_[0, 0]), float(lr.intercept_[0]))
        census[k] = dict(train_rows=int(tr.sum()), train_runs=int(m[tr].run_id.nunique()),
                         train_pos=int(m.loc[tr, f'y_{k}'].sum()), cal_rows=int(cal.sum()))
    (out / 'platt.json').write_text(json.dumps(dict(platt=platt, columns=cols, census=census), indent=1), encoding='utf-8')
    print(json.dumps(census))


def score(m: pd.DataFrame, out: Path, dest: Path):
    from xgboost import XGBClassifier
    meta = json.loads((out / 'platt.json').read_text())
    cols = meta['columns']
    if [c for c in m.columns if c not in META] != cols:
        raise SystemExit('the matrix columns differ from the fitted model')
    x = m[cols].to_numpy(np.float32)
    res = m[KEYS].copy()
    for k in H:
        clf = XGBClassifier()
        clf.load_model(out / f'xgb_k{k}.json')
        a, b = meta['platt'][str(k)]
        res[f'q_{k}'] = 1 / (1 + np.exp(-(a * logit(clf.predict_proba(x)[:, 1]) + b)))
    res.to_parquet(dest, index=False)
    print(f'scored {len(res)} rows -> {dest}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('cmd', choices=['fit', 'score'])
    ap.add_argument('--matrix', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--scores', type=Path)
    args = ap.parse_args()
    m = pd.read_parquet(args.matrix)
    print('matrix sha256', hashlib.sha256(args.matrix.read_bytes()).hexdigest()[:16], len(m), 'rows')
    if args.cmd == 'fit':
        fit(m, args.out)
    else:
        score(m, args.out, args.scores)


if __name__ == '__main__':
    main()
