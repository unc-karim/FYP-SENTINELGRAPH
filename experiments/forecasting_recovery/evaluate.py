"""Forecasting metrics of the recovery protocol (PROTOCOL.md section 4) for one scored cohort.

``evaluate(labels, scores, ops)``: ``labels`` = assembled rows (every row, eligible or not, with family, mechanism,
status, onset), ``scores`` = KEYS + ``p_1, p_3, p_5`` for the same rows, ``ops`` = {k: {name: threshold}} from the
validation partition. Returns tables (dicts / DataFrames); nothing here fits anything.

Forecast rows are eligible rows with a known label at k (Karim's ``horizon_frame``: run-equal weights). An alert at or
after the onset C is a post-compromise alert, reported separately and never counted as a forecast. A compromise with
an exact onset is *anticipated* at k and an operating point when some decision step t with C - k <= t < C alerts
(p_k >= threshold); its lead time is C minus the first alerting step before C (any t < C).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

KEYS = ['run_id', 'decision_step', 'resource_id']
HORIZONS = (1, 3, 5)
OPS = ('f1', 'fpr1', 'fpr5', 'fpr10')


def horizon_rows(df, k):
    rows = df[df.eligible & df[f'y_{k}'].notna()].copy()
    rows['y'] = rows[f'y_{k}'].astype(int)
    rows['w'] = 1.0 / rows.groupby('run_id').run_id.transform('size')
    return rows


def _ap(y, p, w=None):
    from sklearn.metrics import average_precision_score
    return float(average_precision_score(y, p, sample_weight=w)) if 0 < y.sum() < len(y) else float('nan')


def _auroc(y, p, w=None):
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, p, sample_weight=w)) if 0 < y.sum() < len(y) else float('nan')


def point_metrics(rows, p, thr):
    y, w = rows.y.to_numpy(), rows.w.to_numpy()
    a = p >= thr
    tp, fp = w[a & (y == 1)].sum(), w[a & (y == 0)].sum()
    fn, tn = w[~a & (y == 1)].sum(), w[~a & (y == 0)].sum()
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    neg = y == 0
    return dict(threshold=float(thr), precision=float(prec), recall=float(rec),
                f1=float(2 * prec * rec / (prec + rec)) if prec + rec else 0.0, fpr=float(fp / (fp + tn)) if fp + tn else 0.0,
                tp_rows=int((a & (y == 1)).sum()), fp_rows=int((a & neg).sum()),
                false_alarms_per_run=float((a & neg).sum() / rows.run_id.nunique()),
                runs_with_false_alarm=float(rows[neg].assign(a=a[neg]).groupby('run_id').a.any().mean()) if neg.any() else 0.0)


def compromises(labels):
    """One row per verified compromise (run, resource) with its onset status and step."""
    c = labels[labels.status == 'verified_compromise'].groupby(['run_id', 'resource_id']).first().reset_index()
    return c[['run_id', 'resource_id', 'family', 'mechanism', 'onset_status', 'first_compromise_step', 'onset_lo',
              'onset_hi'] + [x for x in ('held_out', 'temperature', 'cohort', 'group') if x in c.columns]]


def anticipation(labels, scores, k, thr):
    """Per exact-onset compromise: anticipated within k, lead time, post-compromise alert."""
    s = labels[KEYS + ['eligible']].merge(scores[KEYS + [f'p_{k}']], on=KEYS)
    s['alert'] = s[f'p_{k}'] >= thr
    comp = compromises(labels)
    exact = comp[comp.onset_status == 'certified'].copy()
    out = []
    by = {key: g for key, g in s.groupby(['run_id', 'resource_id'])}
    for r in exact.itertuples(index=False):
        g = by.get((r.run_id, r.resource_id))
        C = int(r.first_compromise_step)
        pre = g[g.decision_step < C] if g is not None else None
        window = pre[(pre.decision_step >= C - k)] if pre is not None else None
        first = int(pre[pre.alert].decision_step.min()) if pre is not None and pre.alert.any() else None
        post = g[g.decision_step >= C] if g is not None else None
        out.append(dict(run_id=r.run_id, resource_id=r.resource_id, family=r.family, mechanism=r.mechanism, onset=C,
                        pre_onset_steps=int(len(pre)) if pre is not None else 0,
                        anticipated=bool(window is not None and window.alert.any()),
                        warned_before=first is not None, lead=(C - first) if first is not None else None,
                        post_alert=bool(post is not None and post.alert.any())))
    return pd.DataFrame(out)


def family_bootstrap(rows, fn, reps=1000, seed=20261202):
    fams = rows.family.unique()
    groups = {f: g for f, g in rows.groupby('family')}
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(reps):
        pick = rng.choice(fams, len(fams), replace=True)
        sample = pd.concat([groups[f] for f in pick], ignore_index=True)
        v = fn(sample)
        if v == v:
            vals.append(v)
    return (float(np.quantile(vals, .025)), float(np.quantile(vals, .975))) if vals else (float('nan'), float('nan'))


def evaluate(labels, scores, ops, name, reps=1000):
    labels = labels.reset_index(drop=True)
    summary, per_op, ant_rows, breakdown = [], [], [], []
    for k in HORIZONS:
        rows = horizon_rows(labels, k).merge(scores[KEYS + [f'p_{k}']], on=KEYS, how='left', validate='one_to_one')
        if rows[f'p_{k}'].isna().any():
            raise ValueError(f'{name}: unscored forecast rows at k={k}')
        y, p, w = rows.y.to_numpy(), rows[f'p_{k}'].to_numpy(), rows.w.to_numpy()
        ap_ci = family_bootstrap(rows, lambda d: _ap(d.y.to_numpy(), d[f'p_{k}'].to_numpy(), d.w.to_numpy()), reps)
        summary.append(dict(arm=name, k=k, rows=len(rows), runs=int(rows.run_id.nunique()), positives=int(y.sum()),
                            prevalence=float(np.average(y, weights=w)), prevalence_rows=float(y.mean()),
                            ap=_ap(y, p, w), ap_lo=ap_ci[0], ap_hi=ap_ci[1], ap_unweighted=_ap(y, p),
                            auroc=_auroc(y, p, w)))
        for op in OPS:
            thr = ops[k][op]
            m = point_metrics(rows, p, thr)
            a = anticipation(labels, scores, k, thr)
            n = len(a)
            ant = int(a.anticipated.sum()) if n else 0
            rec_ci = family_bootstrap(rows.assign(_p=p), lambda d: point_metrics(d, d._p.to_numpy(), thr)['recall'], reps)
            ant_ci = family_bootstrap(a.assign(y=a.anticipated.astype(float)), lambda d: float(d.y.mean()), reps) \
                if n else (float('nan'), float('nan'))
            post = labels[~labels.eligible & (labels.status == 'verified_compromise')][KEYS].merge(
                scores[KEYS + [f'p_{k}']], on=KEYS)
            per_op.append(dict(arm=name, k=k, op=op, **m, recall_lo=rec_ci[0], recall_hi=rec_ci[1],
                               exact_compromises=n, anticipated=ant, anticipated_pct=100 * ant / n if n else float('nan'),
                               anticipated_lo=100 * ant_ci[0], anticipated_hi=100 * ant_ci[1],
                               warned_before=int(a.warned_before.sum()) if n else 0,
                               lead_median=float(a.lead.dropna().median()) if n and a.lead.notna().any() else float('nan'),
                               lead_mean=float(a.lead.dropna().mean()) if n and a.lead.notna().any() else float('nan'),
                               post_compromise_rows=len(post),
                               post_compromise_alert_rate=float((post[f'p_{k}'] >= thr).mean()) if len(post) else float('nan')))
            if op in ('f1', 'fpr5'):
                ant_rows.append(a.assign(arm=name, k=k, op=op))
            if op == 'f1':
                for col in ('mechanism', 'resource_id', 'family', 'held_out', 'temperature'):
                    if col not in rows.columns:
                        continue
                    for v, g in rows.assign(_p=p).groupby(col, dropna=False):
                        gy = g.y.to_numpy()
                        gm = point_metrics(g, g._p.to_numpy(), thr)
                        ga = a[a[col] == v] if n and col in a.columns else pd.DataFrame()
                        breakdown.append(dict(arm=name, k=k, by=col, value=str(v), rows=len(g), positives=int(gy.sum()),
                                              ap=_ap(gy, g._p.to_numpy(), g.w.to_numpy()), recall=gm['recall'],
                                              fpr=gm['fpr'], exact_compromises=len(ga),
                                              anticipated=int(ga.anticipated.sum()) if len(ga) else 0))
    comp = compromises(labels)
    coverage = dict(arm=name, compromises=len(comp), exact=int((comp.onset_status == 'certified').sum()),
                    interval=int((comp.onset_status == 'interval').sum()),
                    unknown_resources=int(labels[labels.status == 'unknown'].groupby(['run_id', 'resource_id']).ngroups),
                    **{f'censored_rows_{k}': int((labels.eligible & labels[f'y_{k}'].isna()).sum()) for k in HORIZONS})
    return dict(summary=pd.DataFrame(summary), operating=pd.DataFrame(per_op),
                anticipation=pd.concat(ant_rows, ignore_index=True) if ant_rows else pd.DataFrame(),
                breakdown=pd.DataFrame(breakdown), coverage=coverage)
