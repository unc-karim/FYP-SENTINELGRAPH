"""Karim's week-10 trainer: ``forecasting.rgcn.train`` with keyword-only training options (learning rate, weight
decay, positive weighting, focal loss, the partition fitted, the Platt partition, last-epoch fine-tuning, initial and
returned weights). Left at their defaults it is exactly ``rgcn.train`` (pinned by tests).

**Why a separate module.** ``experiments/forecasting_recovery/featurize.code_version()`` hashes the whole of
``forecasting/rgcn.py``, and Youssef's frozen feature cache (``<sg>/fr/feat``, code ``84fe7d27ef2d19cd``) is refused
under any other hash. ``rgcn.py`` therefore stays byte-identical to ``main``; everything new lives here.

Every name of ``rgcn`` is looked up on the module at call time (``R.RGCN``, ``R.collate``, ...), so the harnesses that
swap ``rgcn.RGCN`` / ``rgcn.collate`` (``dynamic_rgcn.fit_seed``, Leen's variants) still take effect.
"""
from __future__ import annotations

import time

import numpy as np
import torch

from forecasting import rgcn as R

TRAIN_DEFAULTS = dict(lr=3e-3, weight_decay=1e-4, pos_weight_power=0.5, focal_gamma=0.0, train_partition='train',
                      calibrate_on=None, select_best=True)


def train(frame, cache, epochs=25, seed=7, batch_size=48, device=None, layers=None, residual=False, static=False, *,
          lr=3e-3, weight_decay=1e-4, pos_weight_power=0.5, focal_gamma=0.0, train_partition='train',
          calibrate_on=None, select_best=True, init_state=None, state_out=None):
    """``layers``/``residual``/``static`` select ``RGCNVariant`` (E6-L4-static: layers=4, residual=True, static=True).
    Left at their defaults, training is exactly the original 2-layer ``RGCN`` (same model, batches and results).

    Keyword-only options (week 10; their defaults are the original expressions, so the default path is unchanged):
    ``lr``, ``weight_decay``; ``pos_weight_power`` (pos_weight = (neg/pos) ** power: 0.5 original, 0 none, 1 full);
    ``focal_gamma`` (> 0 multiplies the loss by (1 - p_t) ** gamma); ``train_partition`` (rows fitted, and the rows the
    positive rate is taken from); ``calibrate_on`` (Platt partition; default calibration, else validation);
    ``select_best`` (False keeps the last epoch: fine-tuning, where no target validation exists);
    ``init_state`` (start from these weights); ``state_out`` (a dict that receives the kept weights, on CPU)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import average_precision_score
    torch.manual_seed(seed)
    variant = layers is not None or residual or static
    static_x = R.static_matrix(frame) if static else None

    def make_batch(items):
        batch, rows = R.collate(items)  # module-global name, looked up per call (experiment harnesses swap it)
        if static_x is not None:
            batch['static'] = torch.from_numpy(static_x[np.asarray(rows, dtype=int)])
        return batch, rows
    if cache.get('encoding') != R.ENCODING:
        raise ValueError(f'graph cache encoding {cache.get("encoding")!r}, code expects {R.ENCODING!r}: rebuild the cache')
    graphs = cache['graphs']
    rtypes = {e['resource_id']: [float(e['resource_type'] == t) for t in R.RTYPES] for e in cache['registry']}
    data = frame[frame.eligible].reset_index(drop=True)
    by_graph = {}
    for i, row in enumerate(data[R.KEYS].itertuples(index=False)):
        by_graph.setdefault((row.run_id, row.decision_step), []).append((row.resource_id, rtypes[row.resource_id], i))
    parts = data.groupby(['run_id', 'decision_step']).partition.first().to_dict()
    keys = {p: [k for k in by_graph if parts[k] == p] for p in set(parts.values())}
    y = torch.tensor(np.nan_to_num(data[[f'y_{k}' for k in R.HORIZONS]].to_numpy(float)), dtype=torch.float32)
    known = torch.tensor(data[[f'y_{k}' for k in R.HORIZONS]].notna().to_numpy(), dtype=torch.float32)
    w = torch.tensor(1.0 / data.groupby('run_id').run_id.transform('size').to_numpy(), dtype=torch.float32).unsqueeze(1)
    pos = R.positive_rate(y, known, torch.tensor((data.partition == train_partition).to_numpy()))
    loss_fn = torch.nn.BCEWithLogitsLoss(reduction='none',
                                         pos_weight=torch.tensor(((1 - pos) / max(pos, 1e-3)) ** pos_weight_power))
    device = torch.device(device or ('cuda' if torch.cuda.is_available() else 'cpu'))
    print('device', device, flush=True)
    y, known, w = y.to(device), known.to(device), w.to(device)
    loss_fn.pos_weight = loss_fn.pos_weight.to(device)
    model = (R.RGCNVariant(layers=layers or 2, residual=residual, static_dim=0 if static_x is None else static_x.shape[1])
             if variant else R.RGCN()).to(device)
    if init_state is not None:
        model.load_state_dict(init_state)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)

    def logits_for(split):
        model.eval()
        out = np.zeros((len(data), len(R.HORIZONS)), np.float32)
        with torch.no_grad():
            for i in range(0, len(keys[split]), 256):
                chunk = keys[split][i:i + 256]
                batch, rows = make_batch([(graphs[r][s - 1], by_graph[(r, s)]) for r, s in chunk])
                out[rows] = model(R.to_device(batch, device)).cpu().numpy()
        return out

    best, best_state, started = -1, None, time.perf_counter()
    rng = np.random.default_rng(seed)
    fitted = keys[train_partition]
    for epoch in range(epochs):
        model.train()
        order = rng.permutation(len(fitted))
        for i in range(0, len(order), batch_size):
            chunk = [fitted[j] for j in order[i:i + batch_size]]
            batch, rows = make_batch([(graphs[r][s - 1], by_graph[(r, s)]) for r, s in chunk])
            rows = torch.tensor(rows, device=device)
            batch = R.to_device(batch, device)
            optimizer.zero_grad()
            mask = known[rows] * w[rows]
            logits = model(batch)
            losses = loss_fn(logits, y[rows])
            if focal_gamma:
                p = torch.sigmoid(logits)
                p_t = y[rows] * p + (1 - y[rows]) * (1 - p)
                losses = losses * (1 - p_t) ** focal_gamma
            loss = (losses * mask).sum() / mask.sum().clamp(min=1e-9)
            loss.backward()
            optimizer.step()
        sel = (data.partition == 'validation') & data.y_3.notna()
        if not select_best and data.y_3[sel].nunique() < 2:
            print(f'epoch {epoch + 1}: (no validation AP; last epoch kept)', flush=True)
            continue
        val = logits_for('validation')
        ap = average_precision_score(data.y_3[sel].astype(int), val[sel.to_numpy(), 1])
        print(f'epoch {epoch + 1}: validation AP(K=3) {ap:.3f}', flush=True)
        if select_best and ap > best:
            best, best_state = ap, {k: v.clone() for k, v in model.state_dict().items()}
        elif not select_best:
            best = ap  # the last epoch's validation AP, reported only
    if select_best:
        model.load_state_dict(best_state)
    if state_out is not None:
        state_out.update({k: v.detach().cpu().clone() for k, v in model.state_dict().items()})
    fit_seconds = time.perf_counter() - started
    logits = np.zeros((len(data), len(R.HORIZONS)), np.float32)
    t = time.perf_counter()
    for split in keys:
        part = logits_for(split)
        rows = (data.partition == split).to_numpy()
        logits[rows] = part[rows]
    batch_us = 1e6 * (time.perf_counter() - t) / len(data)
    scored = data[R.KEYS].copy()
    cal = (data.partition == (calibrate_on or ('calibration' if (data.partition == 'calibration').any()
                                               else 'validation'))).to_numpy()
    for j, k in enumerate(R.HORIZONS):
        sel = cal & data[f'y_{k}'].notna().to_numpy()
        platt = LogisticRegression(C=1e6, max_iter=1000).fit(logits[sel, j:j + 1], data[f'y_{k}'][sel].astype(int))
        scored[f'raw_{k}'] = platt.predict_proba(logits[:, j:j + 1])[:, 1]
    raw = scored[[f'raw_{k}' for k in R.HORIZONS]].to_numpy()
    projected = R.project(raw)
    for j, k in enumerate(R.HORIZONS):
        scored[f'p_{k}'] = projected[:, j]
    scored['method'], scored['model'] = 'C', 'R-GCN' if not variant else R.model_name(layers, residual, static)
    probe = keys['test'][0] if keys.get('test') else next(iter(by_graph))  # timing probe: first test graph
    one = R.to_device(make_batch([(graphs[probe[0]][probe[1] - 1], by_graph[probe])])[0], device)
    times = []
    model.eval()
    with torch.no_grad():
        for _ in range(100):
            t = time.perf_counter(); model(one); times.append(time.perf_counter() - t)
    params = sum(p.numel() for p in model.parameters())
    costs = {k: dict(fit_seconds=fit_seconds, model_bytes=4 * params, batch_inference_us_per_row=batch_us,
                     single_row_p50_ms=1e3 * float(np.median(times)), single_row_p95_ms=1e3 * float(np.quantile(times, .95)))
             for k in R.HORIZONS}
    options = dict(lr=lr, weight_decay=weight_decay, pos_weight_power=pos_weight_power, focal_gamma=focal_gamma,
                   train_partition=train_partition, calibrate_on=calibrate_on, select_best=select_best)
    changed = {k: v for k, v in options.items() if TRAIN_DEFAULTS[k] != v}
    if init_state is not None:
        changed['init_state'] = 'given'
    return scored, dict(raw_inconsistency=R.inconsistency_rate(raw), best_validation_ap_k3=best, parameters=params,
                        costs=costs, epochs=epochs, device=str(device), seed=seed, encoding=R.ENCODING,
                        model=dict(layers=layers or 2, residual=residual, static=static),
                        **(dict(train_options=changed) if changed else {}))
