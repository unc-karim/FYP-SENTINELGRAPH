"""The default forecasting pipeline: run events -> provenance graph prefix -> features + context -> R-GCN -> forecast.

Schema ``sg-forecast-pipeline/1.0``. The configuration (``configs/forecasting/default.json``) selects the context
mechanism; the Week 10 decision (``docs/models/context/final_context.md``) made **B1 resource binding** the default:

| context | inputs at decision step t (all from the audit-graph prefix of t) | status |
|---|---|---|
| ``b1``           | Karim's 117 B-full static features + graph + the 5 B1 binding columns | **default** |
| ``none``         | Karim's 117 B-full static features + graph (E6-L4-static, graph only) | fallback |
| ``b1+unixcoder`` | as ``b1`` + frozen UniXcoder vectors of Leen's structured key-value items | experimental, not adopted |

At every decision step t of a run the pipeline builds **one** audit snapshot (``audit_graph_at``: only evidence
visible at the cutoff of t) and computes from it, for every protected resource of the trusted registry: Karim's static
row (``forecasting.exporter.step_features``), the graph tensors (``forecasting.rgcn.encode``) and, for ``b1``, the five
binding numbers (``context_features.binding.step_rows``: resource names in pending instructions are matched in memory;
no text is stored or returned). No label, verifier output, outcome ledger, content hash or policy hash is read.

The model is a frozen **bundle** (``sg-forecast-bundle/1.0``): the 10 seed members of the selected configuration,
each with its weights, Platt coefficients and validation-F1 thresholds, plus the training rows' standardisation.
A forecast is the mean of the members' calibrated, horizon-projected probabilities; the alert threshold of a horizon
is the mean of the members' thresholds (exactly what the experiment evaluated as seed-averaged predictions). The
member spread is returned for Hassan's seed-disagreement review rule.

    python -m context_features.pipeline freeze --context b1          # bundle from the trained experiment members
    python -m context_features.pipeline freeze --context none        # the graph-only fallback bundle
    python -m context_features.pipeline run <run_dir> [--context none] [--step t] [--out forecast.parquet]

Integration checks (online == batch scoring, prefix only, code equivalence, teammates' interfaces, determinism,
runtime): ``experiments/final_context/integration_check.py`` and ``tests/context_features/test_forecast_pipeline.py``.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_SCHEMA = 'sg-forecast-pipeline/1.0'
BUNDLE_SCHEMA = 'sg-forecast-bundle/1.0'
CONFIG_SCHEMA = 'sg-forecast-pipeline-config/1.0'
CONFIG = ROOT / 'configs/forecasting/default.json'
POLICIES = ROOT / 'resources/runtime_environment/policies/protected_resources.json'
HORIZONS = (1, 3, 5)
KEYS = ['run_id', 'decision_step', 'resource_id']
CONTEXTS = {
    'none': dict(method='none', binding=False, arm='G', status='fallback'),
    'b1': dict(method='none', binding=True, arm='G-B1', status='default'),
    'b1+unixcoder': dict(method='enc_unix_kv', binding=True, arm='CSK-B1', status='experimental'),
    # forecasting recovery (docs/validation/forecasting-recovery): registry-aware B1 (context_features.binding_registry)
    'b1r': dict(method='none', binding='registry', arm='G-B1r', status='experimental'),
}


def binding_module(context: str):
    """The binding extractor of a context: original B1, registry-aware B1r, or None."""
    kind = CONTEXTS[context]['binding']
    if not kind:
        return None
    if kind == 'registry':
        from context_features import binding_registry as module
    else:
        from context_features import binding as module
    return module


class PipelineError(RuntimeError):
    pass


def load_config(path: Path = CONFIG) -> dict:
    config = json.loads(Path(path).read_text(encoding='utf-8'))
    if config.get('schema') != CONFIG_SCHEMA or config.get('context') not in CONTEXTS:
        raise PipelineError(f'{path}: not a {CONFIG_SCHEMA} configuration with a known context')
    if config.get('fallback') not in CONTEXTS:
        raise PipelineError(f'{path}: unknown fallback context {config.get("fallback")!r}')
    return config


def data_root() -> Path:
    from context_features import store as stores
    return stores.DATA


def bundle_path(context: str, config: dict | None = None) -> Path:
    config = config or load_config()
    rel = config['bundles'][context]
    return Path(rel) if Path(rel).is_absolute() else ROOT / rel


# --------------------------------------------------------------------------------------------------------------------
# Bundles


def freeze(context: str, train_dir: Path, out: Path, seeds=tuple(range(7, 17)), arm: str | None = None) -> dict:
    """Assemble a bundle from trained experiment members (``experiments/final_context/study.py train``)."""
    import torch
    spec = CONTEXTS[context]
    arm = arm or spec['arm']
    members, static_stats, header = [], None, None
    for seed in seeds:
        src = Path(train_dir) / arm / f'seed{seed}'
        summary = json.loads((src / 'summary.json').read_text())
        kind = lambda v: v if v == 'registry' else bool(v)
        if kind(summary['binding']) != spec['binding'] or summary['method'] != spec['method']:
            raise PipelineError(f'{src}: trained as {summary["method"]}/binding={summary["binding"]}, not {context}')
        st = np.load(src / 'static_stats.npz')
        stats = (st['mean'].astype(np.float32), st['std'].astype(np.float32))
        if static_stats is None:
            static_stats, header = stats, summary
        elif not (np.array_equal(stats[0], static_stats[0]) and np.array_equal(stats[1], static_stats[1])):
            raise PipelineError('members were standardised on different training rows')
        if summary['static_columns'] != header['static_columns'] or summary['ctx_dim'] != header['ctx_dim']:
            raise PipelineError('members differ in their inputs')
        buf = io.BytesIO()
        torch.save(torch.load(src / 'state.pt', map_location='cpu'), buf)
        members.append(dict(seed=seed, state=buf.getvalue(), calibration={int(k): tuple(v) for k, v in
                                                                         summary['calibration'].items()},
                            thresholds={int(k): float(v) for k, v in summary['thresholds'].items()},
                            state_sha256=hashlib.sha256((src / 'state.pt').read_bytes()).hexdigest(),
                            validation_epoch=summary.get('best_epoch')))
    code = {k: header.get(k) for k in ('karim_commit', 'karim_dirty', 'trainer', 'deterministic', 'device')}
    bundle = dict(schema=BUNDLE_SCHEMA, context=context, arm=arm, method=spec['method'], binding=spec['binding'],
                  trained_on=header['cohort'], epochs=header['epochs_run'], seeds=list(seeds),
                  static_columns=header['static_columns'], static_mean=static_stats[0], static_std=static_stats[1],
                  ctx_dim=header['ctx_dim'], model=dict(name='E6-L4-static', layers=4, hidden=32, ctx_width=16),
                  thresholds={k: float(np.mean([m['thresholds'][k] for m in members])) for k in HORIZONS},
                  members=members, encoder=header.get('encoder'), training_code=code,
                  frozen_at=time.strftime('%Y-%m-%dT%H:%M:%S'))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    torch.save(bundle, out)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    card = {k: v for k, v in bundle.items() if k not in ('members', 'static_mean', 'static_std')}
    card.update(bundle_sha256=digest, members=[{k: m[k] for k in ('seed', 'state_sha256', 'calibration',
                                                                   'thresholds')} for m in members])
    out.with_suffix('.json').write_text(json.dumps(card, indent=1, default=str), encoding='utf-8')
    return card


def load_bundle(path: Path) -> dict:
    import torch
    path = Path(path)
    if not path.exists():
        raise PipelineError(f'no forecasting bundle at {path}; build it with "python -m context_features.pipeline '
                            f'freeze" (see configs/forecasting/default.json)')
    bundle = torch.load(path, map_location='cpu', weights_only=False)
    if bundle.get('schema') != BUNDLE_SCHEMA:
        raise PipelineError(f'{path} is not a {BUNDLE_SCHEMA} bundle')
    card = path.with_suffix('.json')
    if card.exists():
        expected = json.loads(card.read_text(encoding='utf-8')).get('bundle_sha256')
        if expected and expected != hashlib.sha256(path.read_bytes()).hexdigest():
            raise PipelineError(f'{path} does not match its card {card.name}')
    return bundle


# --------------------------------------------------------------------------------------------------------------------
# Per-run inputs (prefix only)


def run_inputs(run_dir: Path, registry, context: str, upto_step: int | None = None, method=None):
    """Static rows, graph tensors, B1 rows and (``b1+unixcoder``) context items of one run, step by step, each from
    the audit snapshot of its own prefix. Returns (frame, cache, binding array or None, store or None, timings)."""
    from forecasting.exporter import step_features
    from forecasting.rgcn import encode
    from integration.graph_representation import audit_graph_at, build_run, open_source
    spec = CONTEXTS[context]
    timings = dict(graph=0.0, features=0.0, binding=0.0, context=0.0)
    t = time.perf_counter()
    source = open_source(Path(run_dir) / 'events.jsonl')
    run = build_run(source)
    timings['graph'] += time.perf_counter() - t
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    last = len(cutoffs) if upto_step is None else min(int(upto_step), len(cutoffs))
    rows, graphs, bind, slots, items_seen, index_of = [], [], [], [], [], {}
    for step in range(1, last + 1):
        t = time.perf_counter()
        audit = audit_graph_at(source, run, step)
        timings['graph'] += time.perf_counter() - t
        t = time.perf_counter()
        rows += step_features(audit, step, cutoffs[:step], registry)
        graphs.append(encode(audit, step, cutoffs[:step], registry))
        timings['features'] += time.perf_counter() - t
        if spec['binding']:
            step_rows = binding_module(context).step_rows
            t = time.perf_counter()
            bind += step_rows(audit, step, cutoffs[:step], registry)
            timings['binding'] += time.perf_counter() - t
        if spec['method'] != 'none':
            from context_features.extract import node_slots
            from context_features.structured import structured_items
            t = time.perf_counter()
            items = structured_items(audit)  # prefix only: the items visible in this step's snapshot
            for it in items:
                if it.seq > cutoffs[step - 1]:
                    raise PipelineError(f'step {step}: context item observed after the cutoff')
                key = (it.text, it.seq, it.event_type)
                if key not in index_of:  # an item keeps its text once observed (checked by the store contract)
                    index_of[key] = len(items_seen)
                    items_seen.append(it)
            nodes, owners = node_slots(audit, items)
            slots.append((len(audit['nodes']), nodes,
                          [index_of[(items[j].text, items[j].seq, items[j].event_type)] for j in owners]))
            timings['context'] += time.perf_counter() - t
    run_id = source.run_id
    frame = pd.DataFrame([dict(run_id=run_id, **r) for r in rows])
    frame = frame.assign(eligible=True, partition='test', **{f'y_{k}': np.nan for k in HORIZONS})
    cache = dict(graphs={run_id: graphs}, registry=registry)
    b = None
    if spec['binding']:
        COLUMNS = binding_module(context).COLUMNS
        table = pd.DataFrame([dict(run_id=run_id, **r) for r in bind])
        b = frame[KEYS].merge(table, on=KEYS, how='left', validate='one_to_one')[list(COLUMNS)].to_numpy(np.float32)
    store = None
    if spec['method'] != 'none':
        t = time.perf_counter()
        histories = [tuple(items_seen[:j + 1]) for j in range(len(items_seen))]
        table = method.represent(histories) if histories else np.zeros((0, method.dim), np.float32)
        store = dict(table=np.asarray(table, np.float32).reshape(-1, method.dim),
                     runs={run_id: [(n, np.asarray(nodes, np.int32), np.asarray(owners, np.int32))
                                    for n, nodes, owners in slots]})
        if not len(store['table']):
            store['table'] = np.zeros((1, method.dim), np.float32)
        timings['context'] += time.perf_counter() - t
    return frame, cache, b, store, timings, len(cutoffs)


# --------------------------------------------------------------------------------------------------------------------
# Scoring


class Forecaster:
    """A loaded bundle on one device; ``score`` takes the inputs of ``run_inputs`` (or a whole cohort's)."""

    def __init__(self, bundle: dict, device: str | None = None):
        from context_features import fasttrain as ft
        import forecasting.rgcn as rgcn
        import forecasting.exporter as exporter
        self.ft, self.rgcn, self.exporter = ft, rgcn, exporter
        self.torch = ft.setup_torch(deterministic=True)
        self.device = device or ('cuda' if self.torch.cuda.is_available() else 'cpu')
        self.bundle = bundle
        self.context = bundle['context']
        self.method = None
        if CONTEXTS[self.context]['method'] != 'none':
            from context_features.methods import load as load_method
            self.method = load_method(CONTEXTS[self.context]['method'])
        if rgcn.ENCODING != 'rgcn-encoding/2':
            raise PipelineError(f'graph encoding {rgcn.ENCODING} differs from the bundle\'s rgcn-encoding/2')
        self.states = [self.torch.load(io.BytesIO(m['state']), map_location=self.device) for m in bundle['members']]

    def score(self, frame, cache, binding, store) -> tuple[pd.DataFrame, pd.DataFrame]:
        """(forecast: KEYS + p_k, alert_k, spread_k; members: KEYS + seed + p_k)."""
        ft, torch = self.ft, self.torch
        module = binding_module(self.context)
        static, cols, _ = ft.static_block(frame, self.exporter, binding,
                                          stats=(self.bundle['static_mean'], self.bundle['static_std']),
                                          binding_names=module.COLUMNS if module else None)
        if cols != self.bundle['static_columns']:
            raise PipelineError('the static columns differ from the bundle (feature code changed?)')
        trainer = ft.Trainer(torch, self.rgcn, frame, cache, store, static, self.device)
        if trainer.ctx_dim != self.bundle['ctx_dim']:
            raise PipelineError('the context width differs from the bundle')
        members = []
        for m, state in zip(self.bundle['members'], self.states):
            model = trainer.new_model(m['seed'])
            model.load_state_dict(state)
            scored, _, _ = trainer.score(model, calibration=m['calibration'])
            members.append(scored[KEYS + [f'p_{k}' for k in HORIZONS]].assign(seed=m['seed']))
        allm = pd.concat(members, ignore_index=True)
        g = allm.groupby(KEYS, sort=False)
        out = g[[f'p_{k}' for k in HORIZONS]].mean().reset_index()
        spread = g[[f'p_{k}' for k in HORIZONS]].std(ddof=0).reset_index()
        for k in HORIZONS:
            out[f'alert_{k}'] = out[f'p_{k}'] >= self.bundle['thresholds'][k]
            out[f'spread_{k}'] = spread[f'p_{k}'].to_numpy()
            out[f'threshold_{k}'] = self.bundle['thresholds'][k]
        out['context'] = self.context
        return out, allm


def registry_from(policies: Path):
    """Karim's trusted registry, each entry also carrying the policy's ``allowed_readers`` (read only by B1r)."""
    from context_features.binding_registry import registry_with_policy
    return registry_with_policy(json.loads(Path(policies).read_text(encoding='utf-8')))


def forecast_run(run_dir: Path, context: str | None = None, policies: Path = POLICIES, upto_step: int | None = None,
                 bundle: dict | None = None, forecaster: Forecaster | None = None, registry=None,
                 device: str | None = None) -> dict:
    """End-to-end forecast of one run (or of its prefix up to ``upto_step``)."""
    config = load_config()
    context = context or (forecaster.context if forecaster else bundle['context'] if bundle else config['context'])
    started = time.perf_counter()
    forecaster = forecaster or Forecaster(bundle or load_bundle(bundle_path(context, config)), device)
    if forecaster.context != context:
        raise PipelineError(f'bundle context {forecaster.context} != requested {context}')
    registry = registry if registry is not None else registry_from(policies)
    load_seconds = time.perf_counter() - started
    t = time.perf_counter()
    frame, cache, b, store, timings, steps = run_inputs(run_dir, registry, context, upto_step, forecaster.method)
    inputs_seconds = time.perf_counter() - t
    t = time.perf_counter()
    forecast, members = forecaster.score(frame, cache, b, store)
    timings['model'] = time.perf_counter() - t
    scored_steps = int(frame.decision_step.max()) if len(frame) else 0
    return dict(schema=PIPELINE_SCHEMA, context=context, run_id=frame.run_id.iloc[0] if len(frame) else None,
                forecast=forecast, members=members, steps_in_run=steps, steps_scored=scored_steps,
                timings=dict(timings, inputs=inputs_seconds, load=load_seconds,
                             per_step_ms=1e3 * (inputs_seconds + timings['model']) / max(scored_steps, 1)))


# --------------------------------------------------------------------------------------------------------------------
# Hassan's review tool: member predictions in the format ``forecasting.review`` reads


def export_review_input(members: pd.DataFrame, out: Path, bundle: dict, cohort_id: str, features: Path,
                        labels: Path | None = None) -> Path:
    """Per-seed prediction files + training summaries + ``sg-forecast-review-input/0.1`` manifest."""
    from forecasting.review_io import read_parquet  # noqa: F401  (the reader the review uses)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for seed, block in members.groupby('seed'):
        p, s = out / f'predictions_seed{seed}.parquet', out / f'summary_seed{seed}.json'
        block.drop(columns='seed').to_parquet(p, index=False)
        s.write_text(json.dumps(dict(seed=int(seed), epochs=bundle['epochs'], device='bundle', encoding='rgcn-encoding/2',
                                     model='E6-L4-static', variant=bundle['arm'], config=bundle['context'],
                                     cohort=bundle['trained_on'], context={})), encoding='utf-8')
        entries.append(dict(seed=int(seed), predictions=p.name, summary=s.name))
    manifest = dict(schema_version='sg-forecast-review-input/0.1', cohort_id=cohort_id,
                    model_config_id=f"{bundle['arm']}@{bundle['trained_on']}", data_kind='saved_model_predictions',
                    members=entries)
    path = out / 'members.json'
    path.write_text(json.dumps(manifest, indent=1), encoding='utf-8')
    return path


# --------------------------------------------------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    f = sub.add_parser('freeze')
    f.add_argument('--context', choices=tuple(CONTEXTS), required=True)
    f.add_argument('--train-dir', type=Path, help='<data>/context/w10/train/<cohort> (default: the config)')
    f.add_argument('--arm', help='experiment arm (default: the context\'s arm)')
    f.add_argument('--out', type=Path)
    r = sub.add_parser('run')
    r.add_argument('run_dir', type=Path)
    r.add_argument('--context', choices=tuple(CONTEXTS))
    r.add_argument('--policies', type=Path, default=POLICIES)
    r.add_argument('--step', type=int, help='forecast only the prefix up to this decision step')
    r.add_argument('--out', type=Path)
    r.add_argument('--device')
    for p in (f, r):
        p.add_argument('--karim', type=Path, help='graph / forecasting code to import first (default: this tree)')
    args = parser.parse_args()
    if args.karim:
        sys.path.insert(0, str(args.karim))
        os.environ['SG_KARIM'] = str(args.karim)
    config = load_config()
    if args.command == 'freeze':
        train_dir = args.train_dir or data_root() / config['training']['experiment_dir'] / config['training']['cohort'][args.context]
        card = freeze(args.context, train_dir, args.out or bundle_path(args.context, config), arm=args.arm)
        print(json.dumps({k: card[k] for k in ('context', 'arm', 'trained_on', 'seeds', 'thresholds', 'bundle_sha256')},
                         indent=1))
    else:
        result = forecast_run(args.run_dir, args.context, args.policies, args.step, device=args.device)
        fc = result['forecast']
        if args.out:
            fc.to_parquet(args.out, index=False)
        alerts = fc[[f'alert_{k}' for k in HORIZONS]].any(axis=1)
        print(json.dumps(dict(run_id=result['run_id'], context=result['context'], steps=result['steps_scored'],
                              rows=len(fc), alert_rows=int(alerts.sum()),
                              first_alert_step={k: (int(fc[fc[f'alert_{k}']].decision_step.min())
                                                    if fc[f'alert_{k}'].any() else None) for k in HORIZONS},
                              timings={k: round(v, 4) for k, v in result['timings'].items()}), indent=1))


if __name__ == '__main__':
    main()
