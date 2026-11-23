"""Frozen-model inference: a run bundle (or a cutoff of it) -> per-resource P1/P3/P5 at every decision step.

    python -m forecasting.predict freeze                      # fit B-full XGBoost per horizon, save the bundle
    python -m forecasting.predict run <run_dir> [--policies p.json] [--step t]

The same exporter builds the features, so no manual feature table is involved. Without a policy registry, the
targets are the resources the graph has registered by each step (scored from their first visibility); that mode is
for replaying executions from other environments and has no verified labels.
"""
from __future__ import annotations

import argparse
import json
import pickle
import time
from pathlib import Path

import numpy as np
import pandas as pd

from common.config.settings import ROOT
from forecasting.exporter import HORIZONS, protected_registry, run_features
from forecasting.projection import project

MODEL_PATH = ROOT / '.runtime/forecasting/models/b_full_xgboost.pkl'
POLICIES = ROOT / 'resources/runtime_environment/policies/protected_resources.json'
FROZEN_SCHEMA = 'sg-forecast-model/0.1'


def freeze(samples: Path, out: Path = MODEL_PATH, method='B-full', model_name='XGBoost'):
    from forecasting.experiment import (KEYS, f1_threshold, fit_horizon, horizon_frame, load, representations)
    frame = load(samples, transfer=False)
    cols = representations(frame.columns)[method]
    scorers, thresholds = {}, {}
    for k in HORIZONS:
        rows = horizon_frame(frame, k)
        scorers[k], _ = fit_horizon(model_name, cols, rows)
    eligible = frame[frame.eligible]
    raw = np.column_stack([scorers[k](eligible[cols].to_numpy(float)) for k in HORIZONS])
    projected = pd.DataFrame(project(raw), columns=[f'p_{k}' for k in HORIZONS], index=eligible.index)
    for k in HORIZONS:
        rows = horizon_frame(frame, k)
        val = rows[rows.partition == 'validation']
        thresholds[k] = f1_threshold(val.y.to_numpy(), projected.loc[val.index, f'p_{k}'].to_numpy(), val.w.to_numpy())
    clean = eligible.assign(p5=projected.p_5)[eligible.first_compromise_step.isna() & (eligible.partition == 'validation')]
    budget = float(np.quantile(clean.groupby('run_id').p5.max(), 0.8))  # <=20% of clean validation runs alarm
    bundle = dict(schema_version=FROZEN_SCHEMA, method=method, model=model_name, columns=cols, scorers=scorers,
                  thresholds_f1=thresholds, alert_threshold_p5_budget20=budget,
                  trained_on=str(samples), mode='controlled synthetic evaluation (scripted runtime)')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(pickle.dumps(bundle))
    return bundle


def load_model(path: Path = MODEL_PATH):
    bundle = pickle.loads(Path(path).read_bytes())
    if bundle.get('schema_version') != FROZEN_SCHEMA:
        raise ValueError('not a forecasting model bundle')
    return bundle


def graph_registry(run):
    """Fallback targets: registered non-agent, non-memory resources, each from its first visible step."""
    return [dict(e, visible_step=e['visible_step'], resource_type=None, protected=None)
            for e in run['resources'] if e['resource_namespace'] is None and not e['resource_id'].startswith('agent:')
            and not e['resource_id'].endswith('_agent')]


def predict_run(run_dir: Path, bundle, policies: Path | None = POLICIES, step: int | None = None):
    started = time.perf_counter()
    if policies:
        registry = protected_registry(json.loads(Path(policies).read_text(encoding='utf-8')))
        run, rows = run_features(run_dir, registry)
    else:
        from integration.graph_representation import build_run, open_source
        source = open_source(Path(run_dir) / 'events.jsonl')
        run = build_run(source)
        run, rows = run_features(run_dir, graph_registry(run), run=run, source=source)
        rows = [r for r in rows if r['decision_step'] >= next(e['visible_step'] for e in graph_registry(run)
                                                                if e['resource_id'] == r['resource_id'])]
    frame = pd.DataFrame(rows)
    if step is not None:
        frame = frame[frame.decision_step == step]
    feature_seconds = time.perf_counter() - started
    x = frame.reindex(columns=bundle['columns'], fill_value=0).to_numpy(float)
    t = time.perf_counter()
    raw = np.column_stack([bundle['scorers'][k](x) for k in HORIZONS])
    probs = project(raw)
    inference_seconds = time.perf_counter() - t
    out = frame[['decision_step', 'resource_id']].reset_index(drop=True)
    for i, k in enumerate(HORIZONS):
        out[f'P{k}'] = probs[:, i]
    out['alert'] = out.P5 >= bundle['alert_threshold_p5_budget20']
    return out, dict(run_id=run['run_id'], decision_steps=run['completed_actions'],
                     feature_seconds=feature_seconds, inference_seconds=inference_seconds)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    f = sub.add_parser('freeze')
    f.add_argument('--samples', type=Path, default=ROOT / '.runtime/forecasting/samples')
    r = sub.add_parser('run')
    r.add_argument('run_dir', type=Path)
    r.add_argument('--policies', type=Path, default=POLICIES)
    r.add_argument('--no-policies', action='store_true', help='score graph-registered resources (replay mode)')
    r.add_argument('--step', type=int)
    args = parser.parse_args()
    if args.command == 'freeze':
        bundle = freeze(args.samples)
        print(f"saved {MODEL_PATH} thresholds={bundle['thresholds_f1']} alert(P5)={bundle['alert_threshold_p5_budget20']:.3f}")
        return
    table, info = predict_run(args.run_dir, load_model(), None if args.no_policies else args.policies, args.step)
    pd.set_option('display.width', 160)
    print(json.dumps(info))
    print(table.to_string(index=False, float_format=lambda v: f'{v:.3f}'))


if __name__ == '__main__':
    main()
