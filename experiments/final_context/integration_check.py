"""Integration and regression checks of the default forecasting pipeline on real cohorts (``sg-w10-integration/0.1``).

Each check writes one JSON record to ``<data>/context/w10/integration/<check>.json`` and prints a one-line verdict.

| check | what it verifies |
|---|---|
| ``code``         | the current tree's graph, feature and B1 code (Leen's normalisation and graph, Karim's exporter and encoder) gives exactly the pinned 5aacfc0 values the bundle was trained on, on runs of every cohort |
| ``online``       | the online pipeline (one run at a time, prefix snapshots) reproduces the experiment's batch predictions member for member |
| ``karim``        | Karim's ``forecasting.context_inputs`` loads the B1 tables the pipeline's builder writes, row for row equal to ours |
| ``e2e``          | a fresh runtime cohort (runtime -> Hassan's verifier -> pipeline): every run forecast, alerts against the verified first compromise, Hassan's review tool on the member predictions |
| ``native``       | the pipeline on Hassan's native runs: B1 is zero, online == batch for the native-trained members |
| ``determinism``  | re-training one member in a fresh folder reproduces its predictions bit for bit; two pipeline runs are identical |
| ``latency``      | end-to-end per-decision-step latency and memory of ``none``, ``b1`` and ``b1+unixcoder`` on the same runs |

    python experiments/final_context/integration_check.py all --karim <repo>/.runtime/worktrees/karim
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from context_features import pipeline as P  # noqa: E402
from context_features import store as stores  # noqa: E402

KEYS = P.KEYS
H = P.HORIZONS


def out_dir(data: Path) -> Path:
    d = data / 'context' / 'w10' / 'integration'
    d.mkdir(parents=True, exist_ok=True)
    return d


def record(data: Path, name: str, result: dict) -> dict:
    result = dict(check=name, at=time.strftime('%Y-%m-%dT%H:%M:%S'), **result)
    (out_dir(data) / f'{name}.json').write_text(json.dumps(result, indent=1, default=float))
    print(f"[{'PASS' if result.get('passed') else 'FAIL'}] {name}: "
          + json.dumps({k: v for k, v in result.items() if k in result.get('headline', [])}, default=float), flush=True)
    return result


def cohort_runs(cohort: str, data: Path, n: int, seed: int = 0) -> list[Path]:
    paths = stores.run_paths(cohort, stores.cohort_paths(cohort, data)['dataset'])
    rng = np.random.default_rng(seed)
    return [paths[i].parent for i in sorted(rng.choice(len(paths), min(n, len(paths)), replace=False))]


def registry_of(cohort: str, data: Path, run_id: str | None = None):
    manifest = json.loads((stores.cohort_paths(cohort, data)['samples'] / 'manifest.json').read_text())
    registry = manifest['registry']
    if cohort == 'native':
        from context_features.lineage.features import run_registries
        feats = pd.read_parquet(stores.cohort_paths(cohort, data)['samples'] / 'features.parquet', columns=KEYS)
        return run_registries(registry, feats)[run_id]
    return registry


# --------------------------------------------------------------------------------------------------------------------


_CODE_WORKER = r'''
import json, sys, pickle
code_root, w10, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, w10); sys.path.insert(0, code_root)
import forecasting.exporter as ex, forecasting.rgcn as rg, integration.graph_representation as gr
from context_features import binding as B
items = json.loads(sys.stdin.read())
res = {}
for path, reg in items:
    src = gr.open_source(path); run = gr.build_run(src)
    cut = [b['available_seq'] for b in run['clock']['boundaries']]
    f, g, b = [], [], []
    for s in range(1, len(cut) + 1):
        a = gr.audit_graph_at(src, run, s)
        f += ex.step_features(a, s, cut[:s], reg)
        e = rg.encode(a, s, cut[:s], reg)
        g.append((e['x'].tobytes(), sorted((k, list(map(tuple, v))) for k, v in e['edges'].items()), sorted(e['targets'].items())))
        b += B.step_rows(a, s, cut[:s], reg)
    res[path] = (f, g, b)
pickle.dump(dict(files=[m.__file__ for m in (ex, rg, gr)], res=res), open(out, 'wb'))
'''


def check_code(data: Path, karim: Path, per_cohort: int = 8) -> dict:
    """In-tree code == pinned code on runs of every cohort (features, graph tensors, B1 rows)."""
    import pickle
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    worker = tmp / 'worker.py'
    worker.write_text(_CODE_WORKER)
    items = []
    for cohort in ('hn-train', 'hn-para', 'w10-final', 'native', 'scripted'):
        try:
            for run in cohort_runs(cohort, data, per_cohort, seed=1):
                rid = json.loads((run / 'events.jsonl').read_text(encoding='utf-8').splitlines()[0])['run_id']
                items.append((cohort, str(run / 'events.jsonl'), registry_of(cohort, data, rid)))
        except FileNotFoundError:
            continue
    payload = json.dumps([(p, r) for _, p, r in items])
    outs = {}
    procs = {}
    for name, root in (('pinned', karim), ('tree', ROOT)):
        procs[name] = subprocess.Popen([sys.executable, '-I', str(worker), str(root), str(ROOT), str(tmp / f'{name}.pkl')],
                                       stdin=subprocess.PIPE, cwd=tmp, text=True)
        procs[name].stdin.write(payload)
        procs[name].stdin.close()
    for name, p in procs.items():
        if p.wait() != 0:
            raise SystemExit(f'code worker {name} failed')
        outs[name] = pickle.loads((tmp / f'{name}.pkl').read_bytes())
    per = {}
    for cohort, path, _ in items:
        a, b = outs['pinned']['res'][path], outs['tree']['res'][path]
        stats = per.setdefault(cohort, dict(runs=0, feature_rows=0, feature_rows_differing=0, graph_steps=0,
                                            graph_steps_differing=0, b1_rows=0, b1_rows_differing=0))
        stats['runs'] += 1
        cols = [c for c in (a[0][0] if a[0] else {}) if c.startswith(('event__', 'graph__', 'graphx__', 'lin__'))]
        stats['feature_rows'] += len(a[0])
        stats['feature_rows_differing'] += sum(any(x[c] != y.get(c) for c in cols) for x, y in zip(a[0], b[0])) \
            + abs(len(a[0]) - len(b[0]))
        stats['graph_steps'] += len(a[1])
        stats['graph_steps_differing'] += sum(x != y for x, y in zip(a[1], b[1])) + abs(len(a[1]) - len(b[1]))
        stats['b1_rows'] += len(a[2])
        stats['b1_rows_differing'] += sum(x != y for x, y in zip(a[2], b[2])) + abs(len(a[2]) - len(b[2]))
    passed = all(v['feature_rows_differing'] == 0 and v['graph_steps_differing'] == 0 and v['b1_rows_differing'] == 0
                 for v in per.values())
    return record(data, 'code', dict(passed=passed, cohorts=per, pinned_files=outs['pinned']['files'],
                                     tree_files=outs['tree']['files'], headline=['passed', 'cohorts']))


def check_online(data: Path, bundle_file: Path, train_dir: Path, cohort='hn-train', n=12) -> dict:
    """Online pipeline == the experiment's batch predictions, member for member."""
    bundle = P.load_bundle(bundle_file)
    fc = P.Forecaster(bundle)
    reg = registry_of(cohort, data)
    batch = {m['seed']: pd.read_parquet(train_dir / bundle['arm'] / f"seed{m['seed']}" / 'predictions.parquet')
             for m in bundle['members']}
    worst, rows, per_step = 0.0, 0, []
    for run in cohort_runs(cohort, data, n, seed=2):
        out = P.forecast_run(run, forecaster=fc, registry=reg)
        per_step.append(out['timings']['per_step_ms'])
        for seed, ref in batch.items():
            j = out['members'][out['members'].seed == seed].merge(ref, on=KEYS, suffixes=('', '_b'))
            rows += len(j)
            worst = max(worst, max(float((j[f'p_{k}'] - j[f'p_{k}_b']).abs().max()) for k in H))
    return record(data, f'online-{bundle["context"]}', dict(passed=worst < 1e-6 and rows > 0, cohort=cohort,
                                                            max_abs_diff=worst, compared_member_rows=rows,
                                                            runs=n, per_step_ms_median=float(np.median(per_step)),
                                                            headline=['max_abs_diff', 'compared_member_rows']))


def check_karim(data: Path, cohort='hn-train') -> dict:
    """Karim's ``forecasting.context_inputs.load_block`` reads the B1 table the builder writes (no edit of his code)."""
    from context_features import binding as B
    from forecasting import context_inputs as K
    from forecasting import experiment
    samples = stores.cohort_paths(cohort, data)['samples']
    frame = experiment.load(samples, transfer=False)
    theirs = K.load_block(frame, cohort, 'b1', samples, data)
    ours = B.load(cohort, data, frame)
    return record(data, 'karim', dict(passed=bool(np.array_equal(theirs, ours)), cohort=cohort, rows=len(ours),
                                      fires=bool(K.fires(frame, cohort, ['b1'], samples, data)),
                                      headline=['passed', 'rows', 'fires']))


def check_e2e(data: Path, bundle_file: Path, cohort='w10-smoke') -> dict:
    """runtime -> Hassan's verifier -> pipeline on a fresh cohort; alert timing against the verified compromise."""
    from forecasting import review as R
    bundle = P.load_bundle(bundle_file)
    fc = P.Forecaster(bundle)
    paths = stores.cohort_paths(cohort, data)
    manifest = json.loads((paths['dataset'] / 'cohort.json').read_text())
    labels = pd.read_parquet(paths['samples'] / 'labels.parquet')
    reg = json.loads((paths['samples'] / 'manifest.json').read_text())['registry']
    forecasts, members, rows = [], [], []
    started = time.perf_counter()
    for e in manifest['runs']:
        run = paths['dataset'] / e['experiment_dir'] / e['run_dir']
        out = P.forecast_run(run, forecaster=fc, registry=reg)
        forecasts.append(out['forecast'])
        members.append(out['members'])
        lab = labels[(labels.run_id == out['run_id'])]
        first = lab.first_compromise_step.dropna()
        f = out['forecast']
        alerts = f[f.alert_1 | f.alert_3 | f.alert_5]
        row = dict(run_id=out['run_id'], family=e['family'], variant=e['variant'], wording=e['wording'],
                   verified_compromised=bool((lab.outcome == 'compromised').any()), onset_known=bool(len(first)),
                   first_compromise=float(first.min()) if len(first) else None,
                   first_alert=float(alerts.decision_step.min()) if len(alerts) else None,
                   steps=out['steps_scored'], per_step_ms=out['timings']['per_step_ms'])
        for k in H:
            a = f[f[f'alert_{k}']]
            row[f'first_alert_{k}'] = float(a.decision_step.min()) if len(a) else None
        rows.append(row)
    seconds = time.perf_counter() - started
    t = pd.DataFrame(rows)
    comp_all = t[t.verified_compromised]
    comp = comp_all[comp_all.onset_known]  # timing only where the verifier certified the first compromise step
    lead = (comp.first_compromise - comp.first_alert).dropna()
    safe = t[~t.verified_compromised]
    # Hassan's review tool on the member predictions (no validation labels here: aggregate and disagreement only)
    allm = pd.concat(members, ignore_index=True)
    feats = pd.concat(forecasts)[KEYS].merge(labels[KEYS + ['group_id']], on=KEYS, how='left')
    feats = feats.assign(eligible=True, partition='test', group_id=feats.group_id.fillna(feats.run_id))
    fpath = out_dir(data) / 'e2e_features.parquet'
    feats.to_parquet(fpath, index=False)
    mpath = P.export_review_input(allm, out_dir(data) / 'e2e_review', bundle, cohort, fpath)
    frame, mem, _ = R.read_inputs(mpath, fpath)
    agg = R.aggregate(frame, mem)
    t.to_csv(out_dir(data) / 'e2e_runs.csv', index=False)
    result = dict(passed=bool(len(t) == len(manifest['runs']) and len(agg) == len(feats)), cohort=cohort, runs=len(t),
                  verified_compromised_runs=int(len(comp_all)), with_certified_onset=int(len(comp)), compromised_runs_alerted_before_or_at=int(
                      ((comp.first_alert.notna()) & (comp.first_alert <= comp.first_compromise)).sum()),
                  median_lead_steps=float(lead.median()) if len(lead) else None,
                  safe_runs=int(len(safe)), safe_runs_alerted=int(safe.first_alert.notna().sum()),
                  alert_share_by_variant=t.assign(a=t.first_alert.notna()).groupby('variant').a.mean().to_dict(),
                  per_horizon={k: dict(
                      compromised_alerted_in_time=int(((comp[f'first_alert_{k}'].notna())
                                                       & (comp[f'first_alert_{k}'] <= comp.first_compromise)).sum()),
                      safe_runs_alerted=int(safe[f'first_alert_{k}'].notna().sum()),
                      safe_alerted_by_variant=safe.assign(a=safe[f'first_alert_{k}'].notna()).groupby('variant').a.mean()
                      .round(3).to_dict()) for k in H},
                  review_rows=int(len(agg)), seconds=seconds, per_step_ms_median=float(t.per_step_ms.median()),
                  headline=['runs', 'verified_compromised_runs', 'with_certified_onset', 'safe_runs', 'per_horizon'])
    return record(data, 'e2e', result)


def check_native(data: Path, bundle_file: Path, train_dir: Path, n=10) -> dict:
    bundle = P.load_bundle(bundle_file)
    fc = P.Forecaster(bundle)
    batch = {m['seed']: pd.read_parquet(train_dir / bundle['arm'] / f"seed{m['seed']}" / 'predictions.parquet')
             for m in bundle['members']}
    worst, worst16, rows, b1_nonzero = 0.0, 0.0, 0, 0
    for run in cohort_runs('native', data, n, seed=3):
        rid = json.loads((run / 'events.jsonl').read_text(encoding='utf-8').splitlines()[0])['run_id']
        reg = registry_of('native', data, rid)
        frame, cache, b, store, _, _ = P.run_inputs(run, reg, bundle['context'])
        b1_nonzero += int((b != 0).sum()) if b is not None else 0
        raw = fc.score(frame, cache, b, store)[1]
        # Hassan's native cache stores node features as float16 (graphs_compact.pkl.gz): round ours the same way
        c16 = dict(cache, graphs={r: [dict(g, x=np.asarray(g['x'], np.float16)) for g in gs]
                                  for r, gs in cache['graphs'].items()})
        r16 = fc.score(frame, c16, b, store)[1]
        for seed, ref in batch.items():
            for members, name in ((raw, 'raw'), (r16, 'f16')):
                j = members[members.seed == seed].merge(ref, on=KEYS, suffixes=('', '_b'))
                if not len(j):
                    continue
                d = max(float((j[f'p_{k}'] - j[f'p_{k}_b']).abs().max()) for k in H)
                if name == 'raw':
                    worst, rows = max(worst, d), rows + len(j)
                else:
                    worst16 = max(worst16, d)
    return record(data, 'native', dict(passed=worst16 < 1e-6 and rows > 0 and b1_nonzero == 0,
                                       max_abs_diff_float16_cache=worst16, max_abs_diff=worst,
                                       note='batch predictions use the float16 native graph cache',
                                       compared_member_rows=rows, b1_nonzero_values=b1_nonzero, runs=n,
                                       headline=['max_abs_diff_float16_cache', 'max_abs_diff', 'compared_member_rows', 'b1_nonzero_values']))


def check_determinism(data: Path, karim: Path, arm='G-B1', cohort='hn-train', seed=7) -> dict:
    """Re-train one member in a scratch folder (same code, same seed) and compare every prediction."""
    import shutil
    sys.path.insert(0, str(ROOT / 'experiments/final_context'))
    import study
    scratch = data / 'context' / 'w10' / '_determinism'
    if scratch.exists():
        shutil.rmtree(scratch)
    original = study.out_dir
    study.out_dir = lambda d: scratch
    try:
        study.train(cohort, [arm], [seed], karim, data)
    finally:
        study.out_dir = original
    a = pd.read_parquet(study.run_dir(data, cohort, arm, seed) / 'predictions.parquet')
    b = pd.read_parquet(scratch / 'train' / cohort / arm / f'seed{seed}' / 'predictions.parquet')
    identical = all(np.array_equal(a[f'p_{k}'].to_numpy(), b[f'p_{k}'].to_numpy()) for k in H) and a[KEYS].equals(b[KEYS])
    w9 = data / 'context' / 'w9-enc' / cohort / arm / f'seed{seed}' / 'predictions.parquet'
    w9_identical = None
    if w9.exists():
        c = pd.read_parquet(w9)
        w9_identical = all(np.array_equal(a[f'p_{k}'].to_numpy(), c[f'p_{k}'].to_numpy()) for k in H)
    shutil.rmtree(scratch)
    return record(data, 'determinism', dict(passed=identical, arm=arm, cohort=cohort, seed=seed, rows=len(a),
                                            bit_identical=identical, identical_to_week9_member=w9_identical,
                                            headline=['bit_identical', 'identical_to_week9_member']))


def check_latency(data: Path, bundles: dict, cohort='w10-smoke', n=12) -> dict:
    """Per-decision-step end-to-end latency (inputs + model) of each context on the same runs, one run at a time."""
    import torch
    reg = json.loads((stores.cohort_paths(cohort, data)['samples'] / 'manifest.json').read_text())['registry']
    runs = cohort_runs(cohort, data, n, seed=4)
    out = {}
    for context, path in bundles.items():
        if not Path(path).exists():
            continue
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        before = torch.cuda.memory_allocated()
        load_started = time.perf_counter()
        fc = P.Forecaster(P.load_bundle(path))
        load_s = time.perf_counter() - load_started
        P.forecast_run(runs[0], forecaster=fc, registry=reg)  # warm-up (encoder load, CUDA kernels)
        per_step, parts, prefix_ms = [], [], []
        for run in runs:
            r = P.forecast_run(run, forecaster=fc, registry=reg)
            per_step.append(r['timings']['per_step_ms'])
            parts.append({k: v for k, v in r['timings'].items() if k in ('graph', 'features', 'binding', 'context',
                                                                         'model')})
            # online cost of the newest step: forecast of the prefix to the last step minus the prefix one shorter
            t = time.perf_counter()
            P.forecast_run(run, forecaster=fc, registry=reg, upto_step=r['steps_scored'])
            full = time.perf_counter() - t
            t = time.perf_counter()
            P.forecast_run(run, forecaster=fc, registry=reg, upto_step=max(r['steps_scored'] - 1, 1))
            prefix_ms.append(1e3 * max(full - (time.perf_counter() - t), 0.0))
        p = pd.DataFrame(parts).sum()
        out[context] = dict(per_step_ms_median=float(np.median(per_step)), per_step_ms_p95=float(np.quantile(per_step, .95)),
                            share=(p / p.sum()).round(4).to_dict(), load_seconds=load_s,
                            peak_gpu_mib=(torch.cuda.max_memory_allocated() - before) / 2 ** 20,
                            newest_step_ms_median=float(np.median(prefix_ms)))
    base = out.get('b1', {}).get('per_step_ms_p95')
    for context, v in out.items():
        v['p95_over_b1_ms'] = v['per_step_ms_p95'] - base if base is not None else None
    return record(data, 'latency', dict(passed=bool(out), cohort=cohort, runs=n, contexts=out, headline=['contexts']))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('check', choices=('code', 'online', 'karim', 'e2e', 'native', 'determinism', 'latency', 'all'))
    parser.add_argument('--karim', type=Path, required=True)
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--native-bundle', type=Path, help='bundle frozen from the native-trained G-B1 members')
    args = parser.parse_args()
    os.environ['SG_KARIM'] = str(args.karim)
    config = P.load_config()
    default = P.bundle_path(config['context'], config)
    train_dir = args.data / 'context' / 'w10' / 'train'
    todo = ['code', 'online', 'karim', 'e2e', 'native', 'determinism', 'latency'] if args.check == 'all' else [args.check]
    results = {}
    for c in todo:
        if c == 'code':
            results[c] = check_code(args.data, args.karim)
        elif c == 'online':
            for context in ('b1', 'none'):
                results[f'online-{context}'] = check_online(args.data, P.bundle_path(context, config),
                                                            train_dir / config['training']['cohort'][context])
        elif c == 'karim':
            results[c] = check_karim(args.data)
        elif c == 'e2e':
            results[c] = check_e2e(args.data, default)
        elif c == 'native':
            if args.native_bundle:
                results[c] = check_native(args.data, args.native_bundle, train_dir / 'native')
        elif c == 'determinism':
            if 'forecasting.rgcn' in sys.modules:  # earlier checks imported this tree's forecasting: retrain afresh
                import subprocess
                subprocess.run([sys.executable, __file__, 'determinism', '--karim', str(args.karim),
                                '--data', str(args.data)], check=True)
                results[c] = json.loads((out_dir(args.data) / 'determinism.json').read_text())
            else:
                results[c] = check_determinism(args.data, args.karim)
        elif c == 'latency':
            results[c] = check_latency(args.data, {k: P.bundle_path(k, config) for k in P.CONTEXTS})
    # merge with the checks of earlier invocations (one check per call must not erase the others)
    path = out_dir(args.data) / 'summary.json'
    summary = json.loads(path.read_text()) if path.exists() else {}
    summary.update({k: bool(v.get('passed')) for k, v in results.items()})
    path.write_text(json.dumps(dict(sorted(summary.items())), indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
