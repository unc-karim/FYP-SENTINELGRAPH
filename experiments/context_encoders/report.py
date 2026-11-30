"""Aggregate the Week 9 encoder study into machine-readable results and report tables.

Reads ``<data>/context/w9-enc/`` (per-seed outputs of ``study.py train`` and the ``eval-*`` folders of ``study.py
score``) and the build log, and writes ``docs/week9/context-encoders/results/``:

- ``own_cohort_metrics.csv``: per training cohort, arm, partition (validation / test / heldout_family) and horizon,
  mean and SD over seeds of AP, AUROC and, at the validation-F1 threshold, precision, recall and FPR;
- ``paired_seed_diffs.csv``: AP difference per seed against G, M and SH (same seed), mean, SD, t-interval, wins;
- ``group_bootstrap.csv``: Karim's group bootstrap (1,000 resamples of scenario groups) of AP differences on
  seed-averaged predictions (test and held-out-family partitions), against G, M and SH;
- ``eval_<set>_metrics.csv``: frozen-model metrics on the unseen-wording and sealed hard-negative cohorts;
- ``costs.csv``: encoder size, unique inputs, encode time and throughput, training time, peak GPU memory, latency;
- ``results.json``: all of the above in one file, with the seeds and dataset fingerprints used.

    python experiments/context_encoders/report.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from context_features import store as stores  # noqa: E402
import study as S  # noqa: E402

OUT = ROOT / 'docs' / 'week9' / 'context-encoders' / 'results'
METRICS = ('ap', 'auroc', 'precision', 'recall', 'fpr')
REFS = ('G', 'M', 'SH', 'SK', 'CM')  # SK: same structured input, other encoder; CM: same encoder, messages


def own_metrics(data, cohort, arms, seeds):
    frames = [S.seed_metrics(data, cohort, a, seeds) for a in arms]
    m = pd.concat([f for f in frames if len(f)], ignore_index=True)
    g = m.groupby(['cohort', 'arm', 'partition', 'horizon'])
    out = g[list(METRICS)].agg(['mean', 'std'])
    out.columns = [f'{a}_{b}' for a, b in out.columns]
    out['seeds'] = g.seed.nunique()
    return m, out.reset_index()


def paired(m):
    rows = []
    for (cohort, part, k), block in m.groupby(['cohort', 'partition', 'horizon']):
        p = block.pivot_table(index='seed', columns='arm', values='ap')
        for ref in REFS + ('G-B1',):
            if ref not in p:
                continue
            for arm in p.columns:
                b1 = arm.endswith('-B1')
                if arm == ref or (ref == 'G-B1') != b1 and not (ref == 'G' and arm == 'G-B1'):
                    continue  # B1 arms against G-B1 (and G-B1 against G); other arms against the references
                d = (p[arm] - p[ref]).dropna()
                if len(d) < 2:
                    continue
                se = d.std(ddof=1) / np.sqrt(len(d))
                from scipy.stats import t
                h = t.ppf(0.975, len(d) - 1) * se
                rows.append(dict(cohort=cohort, partition=part, horizon=k, arm=arm, versus=ref, seeds=len(d),
                                 diff_mean=d.mean(), diff_sd=d.std(ddof=1), ci_low=d.mean() - h, ci_high=d.mean() + h,
                                 wins=int((d > 0).sum())))
    return pd.DataFrame(rows)


def averaged(data, cohort, arm, seeds):
    ps = []
    for s in seeds:
        f = S.out_dir(data) / cohort / arm / f'seed{s}' / 'predictions.parquet'
        if f.exists():
            ps.append(pd.read_parquet(f))
    keys = S.KEYS
    return pd.concat(ps).groupby(keys, as_index=False)[[f'p_{k}' for k in S.HORIZONS]].mean()


def group_bootstrap(data, karim, cohort, arms, seeds, repeats=1000):
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    frame = experiment.load(stores.cohort_paths(cohort, data)['samples'], transfer=False)
    preds = {a: averaged(data, cohort, a, seeds) for a in arms}
    parts = [p for p in ('test', 'heldout_family') if (frame.partition == p).any()]
    rows = []
    for ref in REFS:
        if ref not in preds:
            continue
        for arm in arms:
            if arm == ref or arm.endswith('-B1'):
                continue
            for part in parts:
                for k in S.HORIZONS:
                    d = experiment.bootstrap_diff(frame, preds[ref], preds[arm], k, part=part, repeats=repeats)
                    rows.append(dict(cohort=cohort, arm=arm, versus=ref, **d,
                                     sign='+' if d['ci_low'] > 0 else '-' if d['ci_high'] < 0 else '0'))
    return pd.DataFrame(rows)


def costs(data, arms_by_cohort):
    build = []
    log = S.out_dir(data) / 'build_log.jsonl'
    if log.exists():
        build = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    b = pd.DataFrame(build)
    rows = []
    for cohort, arms in arms_by_cohort.items():
        for arm in arms:
            spec = S.arm_spec(arm)
            sums = [json.loads((d / 'summary.json').read_text())
                    for d in sorted((S.out_dir(data) / cohort / arm).glob('seed*')) if (d / 'summary.json').exists()]
            if not sums:
                continue
            row = dict(cohort=cohort, arm=arm, method=spec['method'], seeds=len(sums),
                       train_seconds_mean=np.mean([s['wall_seconds'] for s in sums]),
                       train_seconds_sd=np.std([s['wall_seconds'] for s in sums], ddof=1) if len(sums) > 1 else 0.0,
                       fit_seconds_mean=np.mean([s['fit_seconds'] for s in sums]),
                       peak_gpu_mib_max=max(s['peak_gpu_bytes'] for s in sums) / 2 ** 20,
                       gpu_util_mean=np.mean([s['gpu'].get('gpu_util_mean', np.nan) for s in sums if s.get('gpu')]),
                       latency_ms_p50=np.median([s['latency_ms_p50'] for s in sums]),
                       latency_ms_p95=np.median([s['latency_ms_p95'] for s in sums]),
                       parameters=sums[0]['parameters'], ctx_dim=sums[0]['ctx_dim'],
                       device=sums[0]['device'], trainer=sums[0]['trainer'])
            st = sums[0].get('store_stats') or {}
            row.update(store_items=st.get('items'), unique_inputs=(st.get('method_stats') or {}).get('unique_inputs'),
                       store_method_seconds=st.get('method_seconds'),
                       store_extract_seconds=st.get('extract_seconds'))
            if len(b) and spec['method'] in set(b.method):
                rec = b[(b.method == spec['method']) & (b.cohort == cohort)]
                if len(rec):
                    c = rec.iloc[-1]['cost'] or {}
                    row.update(encoder=c.get('encoder'), encoder_parameters=c.get('encoder_parameters'),
                               encoder_peak_gpu_mib=(c.get('encoder_peak_gpu_bytes') or 0) / 2 ** 20)
            rows.append(row)
    return pd.DataFrame(rows)


def encoder_costs(data, arms):
    """Per arm: encoder size and dimension, and the measured encoding cost summed over the cohorts' store builds
    (only texts the encoder actually processed; cache hits cost nothing). Extraction is reported separately."""
    from context_features.methods import load
    log = S.out_dir(data) / 'build_log.jsonl'
    recs = [json.loads(l) for l in log.read_text().splitlines() if l.strip()] if log.exists() else []
    rows = []
    for arm in arms:
        spec = S.arm_spec(arm)
        if spec['binding'] or spec['method'] == 'none':
            continue
        method = spec['method']
        texts = secs = 0.0
        unique = items = 0
        peak = params = 0
        extract = []
        for cohort in ('native', 'scripted', 'unseen', 'hn-train', 'hn-final'):
            r = [x for x in recs if x['method'] == method and x['cohort'] == cohort]
            if r:
                r = r[-1]
                c, b = r.get('cost') or {}, r.get('cost_before') or {}
                if 'encode_seconds' in c:
                    secs += c['encode_seconds'] - b.get('encode_seconds', 0.0)
                    texts += c['encoded_texts'] - b.get('encoded_texts', 0)
                    peak = max(peak, c.get('encoder_peak_gpu_bytes', 0))
                    params = c.get('encoder_parameters', params)
                else:  # deterministic method: its whole method time
                    secs += r['method_seconds']
                    texts += r['unique_inputs'] or 0
                unique += r['unique_inputs'] or 0
                items += r['items']
                extract.append(r['extract_seconds'])
            else:
                hdr = data / 'context' / cohort / method / 'store_header.json'
                if hdr.exists():  # stores built before this study (MiniLM messages): their own recorded cost
                    st = json.loads(hdr.read_text())['stats']
                    c = st.get('method_cost') or {}
                    secs += c.get('encode_seconds', st['method_seconds'])
                    texts += c.get('encoded_texts', st['method_stats'].get('unique_inputs', 0))
                    peak = max(peak, c.get('encoder_peak_gpu_bytes', 0))
                    params = c.get('encoder_parameters', params)
                    unique += st['method_stats'].get('unique_inputs', 0)
                    items += st['items']
        m = load(method)
        rows.append(dict(arm=arm, method=method, encoder=(m.fingerprint().get('encoder') or {}).get('model')
                         or (m.fingerprint().get('encoder') or {}).get('kind'),
                         encoder_mparams=params / 1e6, dim=m.dim, items=items, unique_inputs=unique,
                         encoded_texts=texts, encode_seconds=secs,
                         ms_per_unique_input=1e3 * secs / texts if texts else None,
                         texts_per_second=texts / secs if secs else None, encoder_peak_gpu_mib=peak / 2 ** 20,
                         extract_seconds_shared=sum(extract) if extract else None))
    return pd.DataFrame(rows)


EXTRA = [('SK', 'CSK'), ('CM', 'CSK'), ('M', 'CM'), ('SK', 'LSK'), ('M', 'SH'), ('SH', 'SH-B1')]


def extra_eval_bootstrap(data, karim):
    """Contrasts not in the scoring run's list, computed on the **saved** frozen predictions (no re-scoring):
    the same encoder on another input (CSK - CM), another encoder on the same input (CSK - SK, LSK - SK)."""
    from context_features.hardneg import experiment as X
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    for name, (cohort, _) in S.EVAL_SETS.items():
        folder = S.out_dir(data) / f'eval-{name}'
        if not (folder / 'predictions.parquet').exists():
            continue
        preds = pd.read_parquet(folder / 'predictions.parquet')
        frame = X.eval_frame(cohort, data, experiment)
        pairs = [(a, b) for a, b in EXTRA if {a, b} <= set(preds.arm)]
        preds = preds[preds.arm.isin({x for pair in pairs for x in pair})]
        boot = X.bootstrap(frame, preds, 'final' if name == 'final' else 'dev', experiment, pairs)
        boot[boot.contrast != ''].to_csv(OUT / f'eval_{name}_bootstrap_extra.csv', index=False)


def sanitise(text: str) -> str:
    repo = ROOT.parents[1] if ROOT.parent.name == '.runtime' else ROOT
    for form in (str(repo).replace('\\', '\\\\'), str(repo), repo.as_posix()):  # JSON-escaped form first
        text = text.replace(form, '<repo>')
    return text


def fingerprints(data):
    out = {}
    for cohort in ('native', 'scripted', 'unseen', 'hn-train', 'hn-final'):
        p = stores.cohort_paths(cohort, data)
        man = p['dataset'] / ('dataset_manifest.json' if cohort == 'native' else 'cohort.json')
        feats = p['samples'] / 'features.parquet'
        out[cohort] = dict(manifest=str(man.relative_to(data)), manifest_sha256=hashlib.sha256(man.read_bytes()).hexdigest(),
                           features_sha256=hashlib.sha256(feats.read_bytes()).hexdigest() if feats.exists() else None)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--karim', type=Path, default=None)
    parser.add_argument('--seeds', type=int, nargs='+', default=list(S.FULL_SEEDS))
    parser.add_argument('--repeats', type=int, default=1000)
    args = parser.parse_args()
    karim = Path(args.karim or S.default_karim())
    sys.path.insert(0, str(karim))
    S.memo_cache()
    OUT.mkdir(parents=True, exist_ok=True)
    seeds = set(args.seeds)
    arms_by = {c: [a for a in S.trained_arms(args.data, c)
                   if {int(d.name[4:]) for d in (S.out_dir(args.data) / c / a).glob('seed*')
                       if (d / 'summary.json').exists()} >= seeds]
               for c in S.TRAIN_COHORTS}
    per_seed, means, diffs, boots = [], [], [], []
    for cohort, arms in arms_by.items():
        if not arms:
            continue
        m, agg = own_metrics(args.data, cohort, arms, seeds)
        per_seed.append(m)
        means.append(agg)
        diffs.append(paired(m))
        boots.append(group_bootstrap(args.data, karim, cohort, arms, sorted(seeds), args.repeats))
    pd.concat(per_seed).to_csv(OUT / 'own_cohort_per_seed.csv', index=False)
    means = pd.concat(means)
    means.to_csv(OUT / 'own_cohort_metrics.csv', index=False)
    diffs = pd.concat(diffs)
    diffs.to_csv(OUT / 'paired_seed_diffs.csv', index=False)
    boots = pd.concat([b for b in boots if len(b)])
    boots.to_csv(OUT / 'group_bootstrap.csv', index=False)
    cost = costs(args.data, arms_by)
    cost.to_csv(OUT / 'costs.csv', index=False)
    enc = encoder_costs(args.data, sorted({a for v in arms_by.values() for a in v}))
    enc.to_csv(OUT / 'encoder_costs.csv', index=False)
    evals = {}
    for name in S.EVAL_SETS:
        folder = S.out_dir(args.data) / f'eval-{name}'
        if (folder / 'metrics.csv').exists():
            for f in ('metrics', 'bootstrap', 'pairwise', 'scoring_time'):
                if (folder / f'{f}.csv').exists():
                    pd.read_csv(folder / f'{f}.csv').to_csv(OUT / f'eval_{name}_{f}.csv', index=False)
            marker = folder / ('EVALUATED.json' if name == 'final' else 'info.json')
            evals[name] = json.loads(marker.read_text()) if marker.exists() else None
    extra_eval_bootstrap(args.data, karim)
    screening = S.out_dir(args.data) / 'screening.json'
    build_log = S.out_dir(args.data) / 'build_log.jsonl'
    if build_log.exists():  # local absolute paths become <repo>
        (OUT / 'build_log.jsonl').write_text(sanitise(build_log.read_text()))
    res = dict(schema=S.SCHEMA, seeds=sorted(seeds), arms=arms_by, datasets=fingerprints(args.data),
               screening=json.loads(screening.read_text()) if screening.exists() else None, evaluations=evals,
               own_cohort=means.round(5).to_dict('records'), paired_seed_diffs=diffs.round(5).to_dict('records'),
               group_bootstrap=boots.round(5).to_dict('records'), costs=cost.round(4).to_dict('records'),
               encoder_costs=enc.round(4).to_dict('records'))
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, 'item') else str(o)))
    print(f'wrote {OUT}')


if __name__ == '__main__':
    main()
