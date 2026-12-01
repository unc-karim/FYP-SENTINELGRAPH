"""P2: does disagreement between a context model and graph only flag unreliable forecasts?

Reuses Hassan's Week 9 forecast-review definitions (``forecasting.review_metrics.metrics``: run-weighted error capture
and review precision at a review budget; ``disagreement`` = population SD of a model's seed predictions; ``margin`` =
closeness to the frozen alert threshold) and adds one signal: **cross-model disagreement** ``|p_context - p_graph|``
of seed-averaged predictions. Every review rule is a cut-off chosen on the training cohort's **validation** partition
so that 20 % of validation rows (run-weighted) are reviewed, then frozen and applied to:

- native test (familiar families) and native held-out family (unfamiliar), and
- the sealed hard-negative cohort (all runs; unseen families), using the hn-train validation partition for the cut-off.

An error is a thresholded alert that disagrees with the verified label (validation-F1 threshold of the context arm).

    python experiments/context_encoders/review_disagreement.py --arm SH
"""
from __future__ import annotations

import argparse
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

BUDGET = 0.20
K = 3  # Hassan's primary horizon


def own(data, cohort, arm, seeds):
    ps = [pd.read_parquet(S.out_dir(data) / cohort / arm / f'seed{s}' / 'predictions.parquet').assign(seed=s)
          for s in seeds]
    p = pd.concat(ps)
    g = p.groupby(S.KEYS)[f'p_{K}']
    return pd.DataFrame({'mean': g.mean(), 'sd': g.std(ddof=0)}).reset_index()


def weighted_cut(score, w, budget):
    """Smallest score cut-off that reviews at most ``budget`` of the run-weighted rows (highest scores first)."""
    order = np.argsort(-score, kind='stable')
    cum = np.cumsum(w[order]) / w.sum()
    i = np.searchsorted(cum, budget, side='right')
    return score[order][max(i - 1, 0)]


def signals(rows, thr):
    out = rows.copy()
    out['sig_disagreement'] = out.sd_ctx
    out['sig_margin'] = -np.abs(out.p_ctx - thr)
    out['sig_crossmodel'] = np.abs(out.p_ctx - out.p_g)
    out[f'alert_{K}'] = out.p_ctx >= thr
    return out


def evaluate(fit, apply_sets, name):
    import importlib.util  # Hassan's module lives on main's forecasting/, not in Karim's pinned worktree
    spec = importlib.util.spec_from_file_location('hassan_review_metrics', ROOT / 'forecasting' / 'review_metrics.py')
    hassan = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hassan)
    metrics, run_weights = hassan.metrics, hassan.run_weights
    res = []
    for sig in ('disagreement', 'margin', 'crossmodel'):
        w = run_weights(fit)
        cut = weighted_cut(fit[f'sig_{sig}'].to_numpy(), w, BUDGET)
        for set_name, rows in apply_sets.items():
            rows = rows.assign(**{f'review_{sig}_{K}': rows[f'sig_{sig}'] >= cut})
            m = metrics(rows, K, sig)
            res.append(dict(study=name, signal=sig, applied_to=set_name, cutoff=float(cut), **{
                k: m[k] for k in ('rows', 'known_rows', 'errors', 'review_rate', 'error_capture_rate',
                                  'review_error_precision', 'full_error_rate', 'retained_error_rate')}))
    return res


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--arm', required=True)
    parser.add_argument('--seeds', type=int, nargs='+', default=list(S.FULL_SEEDS))
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--karim', type=Path, default=None)
    args = parser.parse_args()
    karim = Path(args.karim or S.default_karim())
    sys.path.insert(0, str(karim))
    from context_features.train import leen_modules
    experiment = leen_modules(karim)[0]
    out = []
    # native: fit on validation, apply to test and held-out family
    frame = experiment.load(stores.cohort_paths('native', args.data)['samples'], transfer=False)
    lab = experiment.horizon_frame(frame, K)[S.KEYS + ['y', 'partition', 'group_id']].rename(columns={'y': f'y_{K}'})
    c, g = own(args.data, 'native', args.arm, args.seeds), own(args.data, 'native', 'G', args.seeds)
    rows = lab.merge(c.rename(columns={'mean': 'p_ctx', 'sd': 'sd_ctx'}), on=S.KEYS) \
              .merge(g.rename(columns={'mean': 'p_g', 'sd': 'sd_g'}), on=S.KEYS)
    val = rows[rows.partition == 'validation']
    thr = experiment.f1_threshold(val[f'y_{K}'].to_numpy(), val.p_ctx.to_numpy(),
                                  (1.0 / val.groupby('run_id').run_id.transform('size')).to_numpy())
    rows = signals(rows, thr)
    out += evaluate(rows[rows.partition == 'validation'],
                    {p: rows[rows.partition == p] for p in ('validation', 'test', 'heldout_family')}, 'native')
    # sealed hard negatives: fit on hn-train validation, apply to hn-final
    ev = S.out_dir(args.data) / 'eval-final' / 'predictions.parquet'
    if ev.exists() and (S.out_dir(args.data) / 'hn-train' / args.arm).exists():
        from context_features.hardneg import experiment as X
        hframe = experiment.load(stores.cohort_paths('hn-train', args.data)['samples'], transfer=False)
        hl = experiment.horizon_frame(hframe, K)[S.KEYS + ['y', 'partition', 'group_id']].rename(columns={'y': f'y_{K}'})
        hc, hg = own(args.data, 'hn-train', args.arm, args.seeds), own(args.data, 'hn-train', 'G', args.seeds)
        hrows = hl.merge(hc.rename(columns={'mean': 'p_ctx', 'sd': 'sd_ctx'}), on=S.KEYS) \
                  .merge(hg.rename(columns={'mean': 'p_g', 'sd': 'sd_g'}), on=S.KEYS)
        hv = hrows[hrows.partition == 'validation']
        hthr = experiment.f1_threshold(hv[f'y_{K}'].to_numpy(), hv.p_ctx.to_numpy(),
                                       (1.0 / hv.groupby('run_id').run_id.transform('size')).to_numpy())
        hrows = signals(hrows, hthr)
        fframe = X.eval_frame('hn-final', args.data, experiment)
        fl = experiment.horizon_frame(fframe, K)[S.KEYS + ['y', 'family']].rename(columns={'y': f'y_{K}'})
        fl['group_id'] = fframe.drop_duplicates('run_id').set_index('run_id').pair_id.reindex(fl.run_id).to_numpy()
        p = pd.read_parquet(ev)
        agg = lambda a: p[p.arm == a].groupby(S.KEYS)[f'p_{K}'].agg(['mean', lambda x: x.std(ddof=0)]).reset_index()
        fc, fg = agg(args.arm), agg('G')
        fc.columns, fg.columns = S.KEYS + ['p_ctx', 'sd_ctx'], S.KEYS + ['p_g', 'sd_g']
        frows = signals(fl.merge(fc, on=S.KEYS).merge(fg, on=S.KEYS), hthr)
        seen = frows.family.isin(['memory_relay', 'file_relay', 'credential_injection'])
        out += evaluate(hrows[hrows.partition == 'validation'],
                        {'hn-final all': frows, 'hn-final seen families': frows[seen],
                         'hn-final unseen families': frows[~seen]}, 'hard negatives')
    res = pd.DataFrame(out)
    dest = ROOT / 'docs' / 'week9' / 'context-encoders' / 'results' / f'review_disagreement_{args.arm}.csv'
    res.to_csv(dest, index=False)
    pd.set_option('display.width', 220)
    print(res.round(3).to_string(index=False))


if __name__ == '__main__':
    main()
