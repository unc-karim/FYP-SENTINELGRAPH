"""Method A recurrent baseline: a causal GRU over each (run, resource) ordered event history.

The input at decision step t is that step's resource-conditioned event features (Method A columns) and their
change since step t-1. A unidirectional GRU's output at t depends only on steps 1..t, so later execution never
reaches an earlier forecast (tested in tests/forecasting/test_sequence.py). One head per horizon; masked BCE on
eligible, labelled training rows; epoch chosen on validation AP (K=3); Platt calibration on the calibration
partition; exact horizon projection.
"""
from __future__ import annotations

import time

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score

from forecasting.exporter import HORIZONS
from forecasting.projection import inconsistency_rate, project

KEYS = ['run_id', 'decision_step', 'resource_id']


class CausalGRU(torch.nn.Module):
    def __init__(self, inputs, hidden=48, horizons=len(HORIZONS)):
        super().__init__()
        self.gru = torch.nn.GRU(inputs, hidden, batch_first=True)
        self.head = torch.nn.Sequential(torch.nn.Linear(hidden, hidden), torch.nn.ReLU(), torch.nn.Linear(hidden, horizons))

    def forward(self, x):
        out, _ = self.gru(x)
        return self.head(out)


def sequences(frame, cols, mean=None, std=None):
    frame = frame.sort_values(['run_id', 'resource_id', 'decision_step'])
    x = frame[cols].to_numpy(np.float32)
    keys = frame[['run_id', 'resource_id']].to_numpy()
    starts = np.r_[True, (keys[1:] != keys[:-1]).any(axis=1)]
    delta = np.diff(x, axis=0, prepend=np.zeros((1, x.shape[1]), np.float32))
    delta[starts] = x[starts]
    feats = np.concatenate([x, delta], axis=1)
    if mean is None:
        mean, std = feats.mean(0), feats.std(0) + 1e-6
    feats = (feats - mean) / std
    index = np.flatnonzero(starts).tolist() + [len(frame)]
    seqs = [feats[a:b] for a, b in zip(index[:-1], index[1:])]
    rows = [frame.iloc[a:b] for a, b in zip(index[:-1], index[1:])]
    return seqs, rows, mean, std


def _batch(seqs):
    length = max(len(s) for s in seqs)
    out = np.zeros((len(seqs), length, seqs[0].shape[1]), np.float32)
    for i, s in enumerate(seqs):
        out[i, :len(s)] = s
    return torch.from_numpy(out)


def _targets(rows):
    length = max(len(r) for r in rows)
    y = np.zeros((len(rows), length, len(HORIZONS)), np.float32)
    mask = np.zeros_like(y)
    for i, r in enumerate(rows):
        weight = 1.0 / max(1, int(r.eligible.sum()))
        for j, k in enumerate(HORIZONS):
            known = (r.eligible & r[f'y_{k}'].notna()).to_numpy()
            y[i, :len(r), j] = np.nan_to_num(r[f'y_{k}'].to_numpy(float))
            mask[i, :len(r), j] = known * weight
    return torch.from_numpy(y), torch.from_numpy(mask)


def _predict(model, seqs, rows):
    model.eval()
    with torch.no_grad():
        logits = model(_batch(seqs)).numpy()
    out = []
    for i, r in enumerate(rows):
        block = r[KEYS].copy()
        for j, k in enumerate(HORIZONS):
            block[f'logit_{k}'] = logits[i, :len(r), j]
        out.append(block)
    return pd.concat(out, ignore_index=True)


def run_gru(frame, cols, epochs=60, seed=7):
    torch.manual_seed(seed)
    np.random.seed(seed)
    started = time.perf_counter()
    train = frame[frame.partition == 'train']
    seqs, rows, mean, std = sequences(train, cols)
    model = CausalGRU(seqs[0].shape[1])
    optimizer = torch.optim.Adam(model.parameters(), lr=3e-3, weight_decay=1e-4)
    x, (y, mask) = _batch(seqs), _targets(rows)
    pos = float((y * (mask > 0)).sum() / max(1.0, float((mask > 0).sum())))
    loss_fn = torch.nn.BCEWithLogitsLoss(reduction='none', pos_weight=torch.tensor((1 - pos) / max(pos, 1e-3)).sqrt())
    val = frame[frame.partition == 'validation']
    vseqs, vrows, _, _ = sequences(val, cols, mean, std)
    best, best_state = -1.0, None
    for epoch in range(epochs):
        model.train()
        order = torch.randperm(len(seqs))
        for batch in order.split(64):
            optimizer.zero_grad()
            loss = (loss_fn(model(x[batch]), y[batch]) * mask[batch]).sum() / mask[batch].sum().clamp(min=1e-6)
            loss.backward()
            optimizer.step()
        pred = _predict(model, vseqs, vrows).merge(val[KEYS + ['eligible', 'y_3']], on=KEYS)
        pred = pred[pred.eligible & pred.y_3.notna()]
        ap = average_precision_score(pred.y_3.astype(int), pred.logit_3)
        if ap > best:
            best, best_state = ap, {k: v.clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    fit_seconds = time.perf_counter() - started
    allseqs, allrows, _, _ = sequences(frame, cols, mean, std)
    t = time.perf_counter()
    pred = _predict(model, allseqs, allrows)
    batch_us = 1e6 * (time.perf_counter() - t) / len(pred)
    data = pred.merge(frame[KEYS + ['eligible', 'partition'] + [f'y_{k}' for k in HORIZONS]], on=KEYS)
    cal = data[(data.partition == ('calibration' if (data.partition == 'calibration').any() else 'validation')) & data.eligible]
    for k in HORIZONS:
        known = cal[cal[f'y_{k}'].notna()]
        platt = LogisticRegression(C=1e6, max_iter=1000).fit(known[[f'logit_{k}']].to_numpy(), known[f'y_{k}'].astype(int))
        data[f'raw_{k}'] = platt.predict_proba(data[[f'logit_{k}']].to_numpy())[:, 1]
    data = data[data.eligible].copy()
    raw = data[[f'raw_{k}' for k in HORIZONS]].to_numpy()
    projected = project(raw)
    for i, k in enumerate(HORIZONS):
        data[f'p_{k}'] = projected[:, i]
    data['method'], data['model'] = 'A-seq', 'GRU'
    # single-step online cost: one GRU step from a carried hidden state
    step_in = torch.zeros(1, 1, seqs[0].shape[1])
    hidden = torch.zeros(1, 1, model.gru.hidden_size)
    times = []
    with torch.no_grad():
        for _ in range(200):
            t = time.perf_counter()
            out, hidden = model.gru(step_in, hidden)
            model.head(out)
            times.append(time.perf_counter() - t)
    params = sum(p.numel() for p in model.parameters())
    costs = {k: dict(fit_seconds=fit_seconds, model_bytes=4 * params, batch_inference_us_per_row=batch_us,
                     single_row_p50_ms=1e3 * float(np.median(times)), single_row_p95_ms=1e3 * float(np.quantile(times, .95)))
             for k in HORIZONS}
    return data, dict(raw_inconsistency=inconsistency_rate(raw), projection_us_per_row=0.0, costs=costs,
                      best_validation_ap_k3=best, parameters=params)
