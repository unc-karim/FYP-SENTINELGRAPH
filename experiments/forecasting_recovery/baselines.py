"""Baselines of the recovery protocol: the registry-aware rule and an XGBoost tabular model.

- ``rule``: alert at step t for resource R iff a pending instruction names R (B1r ``pending_names_target``), the
  instruction is still open and its recipient is not an allowed reader of R. The score is that indicator (0 / 1), the
  same for every horizon; no fitting.
- ``xgb``: Karim's XGBoost parameters (``forecasting.experiment.make_model('XGBoost')``) on the 117 static columns
  plus the 7 B1r columns, one model per horizon, trained on the scripted + live training rows (run-equal weights),
  Platt on the live calibration partition, thresholds from the live validation partition (the arms' protocol).
"""
from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from experiments.forecasting_recovery.featurize import KEYS
from experiments.forecasting_recovery.train import HORIZONS, weighted_threshold_at_fpr

TRAIN_ROLES = ('scr_train', 'live_train')


def rule_scores(data: dict, mask=None) -> pd.DataFrame:
    from context_features.binding_registry import COLUMNS
    sel = np.ones(len(data['frame']), bool) if mask is None else np.asarray(mask)
    b = data['b1r'][sel]
    c = {name: b[:, i] for i, name in enumerate(COLUMNS)}
    fire = ((c['bind__pending_names_target'] > 0) & (c['bind__pending_target_open'] > 0) &
            (c['bind__pending_target_allowed_recipient'] == 0)).astype(float)
    out = data['frame'].loc[sel, KEYS].reset_index(drop=True)
    for k in HORIZONS:
        out[f'p_{k}'] = fire
    return out


def _x(data, sel):
    from context_features.binding_registry import COLUMNS
    import forecasting.exporter as exporter
    f = data['frame']
    cols = exporter.feature_columns(f.columns, ('event', 'graph', 'graphx', 'lin'))
    return np.concatenate([f.loc[sel, cols].to_numpy(np.float32), data['b1r'][sel]], 1), list(cols) + list(COLUMNS)


def xgb_train(data: dict, out: Path) -> dict:
    from sklearn.linear_model import LogisticRegression
    from forecasting.experiment import make_model
    f = data['frame']
    models = {}
    for k in HORIZONS:
        tr = (f.role.isin(TRAIN_ROLES) & f.eligible & f[f'y_{k}'].notna()).to_numpy()
        x, cols = _x(data, tr)
        y = f.loc[tr, f'y_{k}'].astype(int).to_numpy()
        w = 1.0 / f[tr].groupby('run_id').run_id.transform('size').to_numpy()
        m = make_model('XGBoost').fit(x, y, sample_weight=w)
        cal = (f.role.eq('live_cal') & f.eligible & f[f'y_{k}'].notna()).to_numpy()
        z = m.predict_proba(_x(data, cal)[0])[:, 1]
        logit = np.log(np.clip(z, 1e-6, 1 - 1e-6) / np.clip(1 - z, 1e-6, 1)).reshape(-1, 1)
        platt = LogisticRegression(C=1e6, max_iter=1000).fit(logit, f.loc[cal, f'y_{k}'].astype(int))
        models[k] = dict(model=m, platt=(float(platt.coef_[0, 0]), float(platt.intercept_[0])), columns=cols)
    out.mkdir(parents=True, exist_ok=True)
    with (out / 'xgb.pkl').open('wb') as fh:
        pickle.dump(models, fh)
    return models


def xgb_scores(models: dict, data: dict, mask=None) -> pd.DataFrame:
    from forecasting.projection import project
    sel = np.ones(len(data['frame']), bool) if mask is None else np.asarray(mask)
    x, _ = _x(data, sel)
    out = data['frame'].loc[sel, KEYS].reset_index(drop=True)
    raw = []
    for k in HORIZONS:
        z = models[k]['model'].predict_proba(x)[:, 1]
        a, b = models[k]['platt']
        logit = np.log(np.clip(z, 1e-6, 1 - 1e-6) / np.clip(1 - z, 1e-6, 1))
        raw.append(1 / (1 + np.exp(-(a * logit + b))))
    proj = project(np.stack(raw, 1))
    for j, k in enumerate(HORIZONS):
        out[f'p_{k}'] = proj[:, j]
    return out


def operating_points(data: dict, scores: pd.DataFrame, mask) -> dict:
    """F1 optimum and 1 / 5 / 10 % FPR thresholds on the live validation rows ``mask``."""
    from forecasting.experiment import f1_threshold
    rows = data['frame'][mask]
    ops = {}
    for k in HORIZONS:
        h = rows[rows.eligible & rows[f'y_{k}'].notna()].copy()
        h['w'] = 1.0 / h.groupby('run_id').run_id.transform('size')
        h = h[KEYS + [f'y_{k}', 'w']].merge(scores[KEYS + [f'p_{k}']], on=KEYS)
        y, p, w = h[f'y_{k}'].astype(int).to_numpy(), h[f'p_{k}'].to_numpy(), h.w.to_numpy()
        ops[k] = dict(f1=f1_threshold(y, p, w),
                      **{f'fpr{int(q * 100)}': weighted_threshold_at_fpr(p, y, w, q) for q in (0.01, 0.05, 0.10)})
    return ops


def save_ops(path: Path, ops: dict, meta: dict):
    path.write_text(json.dumps(dict(meta, operating_points=ops), indent=1), encoding='utf-8')


# --- XGBoost in its own pinned environment (xgb_isolated.py); the shared fyp-ai environment has no xgboost ---------

XGB_ENV = 'envs/xgb/Scripts/python.exe'  # relative to $SG


def export_matrix(data: dict, path: Path, mask=None):
    """KEYS, role, eligible, labels and the XGBoost inputs (117 static + 7 B1r columns) of the selected rows."""
    sel = np.ones(len(data['frame']), bool) if mask is None else np.asarray(mask)
    x, cols = _x(data, sel)
    f = data['frame'].loc[sel]
    out = f[KEYS + ['role', 'eligible'] + [f'y_{k}' for k in HORIZONS]].reset_index(drop=True)
    out = pd.concat([out, pd.DataFrame(x, columns=cols)], axis=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(path, index=False)
    return path


def run_isolated(sg: Path, *args):
    import subprocess
    here = Path(__file__).resolve().parent / 'xgb_isolated.py'
    subprocess.run([str(sg / XGB_ENV), '-I', str(here), *map(str, args)], check=True)


def import_scores(raw: Path, data: dict, mask=None) -> pd.DataFrame:
    """Raw Platt-calibrated q_k from the isolated environment -> Karim's projection -> KEYS + p_k for the rows."""
    from forecasting.projection import project
    sel = np.ones(len(data['frame']), bool) if mask is None else np.asarray(mask)
    rows = data['frame'].loc[sel, KEYS].reset_index(drop=True)
    q = rows.merge(pd.read_parquet(raw), on=KEYS, how='left', validate='one_to_one')
    if q[[f'q_{k}' for k in HORIZONS]].isna().any().any():
        raise ValueError(f'{raw}: rows without XGBoost scores')
    proj = project(q[[f'q_{k}' for k in HORIZONS]].to_numpy())
    for j, k in enumerate(HORIZONS):
        rows[f'p_{k}'] = proj[:, j]
    return rows


def xgb_isolated_dev(sg: Path, data: dict, val_mask) -> pd.DataFrame:
    """Fit once (if not fitted) on the development matrix and score the live validation rows."""
    d = sg / 'fr/models/XGB'
    matrix = d / 'dev_matrix.parquet'
    if not (d / 'platt.json').exists():
        export_matrix(data, matrix)
        run_isolated(sg, 'fit', '--matrix', matrix, '--out', d)
    raw = d / 'raw_live_val.parquet'
    if not raw.exists():
        export_matrix(data, d / 'live_val_matrix.parquet', val_mask)
        run_isolated(sg, 'score', '--matrix', d / 'live_val_matrix.parquet', '--out', d, '--scores', raw)
    return import_scores(raw, data, val_mask)
