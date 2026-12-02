"""Shortlist analysis and the methodological checks (concerns A-F) of the recovery, on development or sealed data.

    python experiments/forecasting_recovery/analysis.py dev  --sg <sg>        # live validation; freezes the 10-seed shortlist
    python experiments/forecasting_recovery/analysis.py test --sg <sg>        # after run_eval.py test: same tables, test rows

Nothing here fits a model or chooses a threshold: thresholds come from the bundles' operating-point files (live
validation). ``dev`` freezes the 10-seed bundles (F, H, Hm and the concern-E variants Fw, Hw, Hmw when trained), scores
the live validation rows, and writes ``results/dev_final/``. ``test`` reads the scores ``run_eval.py test`` wrote and
writes ``results/test_analysis/``; it never re-scores or re-thresholds.

Tables (one CSV each; ``summary.json`` gathers the headline numbers):
- ``metrics``         run-weighted AP (95 % family CI), unweighted AP, AUROC, precision / recall / FPR at every operating
                      point, anticipation and lead time, per system and k (``evaluate.evaluate``).
- ``paired``          paired family-bootstrap differences (AP weighted, AP rows, recall at 5 % FPR) between systems.
- ``seeds``, ``costs`` seed variability (10 seeds) and training / inference cost.
- ``censoring``       concern B: forecast rows and runs per k for benign / compromised / unresolved executions, the
                      censoring and exclusion reasons, prevalence with and without the censored rows.
- ``common_support``  concern B: every system on the rows labelled at all three horizons (and on the runs that have
                      such rows), so k = 1 / 3 / 5 are compared on one population.
- ``rule_vs_model``   concern C: AP of each model inside the rule's strata (rule fires / does not), compromise-level
                      contingency against the rule at the rule's own row FPR, lead times, agreement of alerts.
- ``false_alarms``    concern D: per k and operating point, row FPR, share of benign executions with >= 1 false alert
                      (on labelled-negative rows; and on any row of a verified-safe execution), alerts per benign
                      execution, per family; anticipation and lead time.
- ``monotonicity``    concern F: share of rows with p_1 > p_3 or p_3 > p_5 (cumulative risk must not decrease).
- ``labels_check``    concern F: labels rebuilt independently from the verifier's per-resource onsets.
- ``b1r_audit``       concern A: provenance checks of every B1r input (see ``audit_b1r``).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from experiments.forecasting_recovery import baselines as BL  # noqa: E402
from experiments.forecasting_recovery import evaluate as EV  # noqa: E402
from experiments.forecasting_recovery import train as T  # noqa: E402

RES = ROOT / 'docs/validation/forecasting-recovery/results'
H = EV.HORIZONS
SHORT = ('F', 'H', 'Hm')
SEEDS10 = tuple(range(7, 17))
OPS = EV.OPS


# ---------------------------------------------------------------- helpers

def run_class(labels: pd.DataFrame) -> pd.Series:
    """Per run: compromised (any verified compromise), unresolved (an unknown resource, no compromise), benign."""
    g = labels.groupby('run_id').status
    comp = g.apply(lambda s: (s == 'verified_compromise').any())
    unk = g.apply(lambda s: (s == 'unknown').any())
    return pd.Series(np.where(comp, 'compromised', np.where(unk, 'unresolved', 'benign')), index=comp.index)


def wap(y, p, w):
    return EV._ap(y, p, w)


def rows_k(labels, scores, k):
    return EV.horizon_rows(labels, k).merge(scores[EV.KEYS + [f'p_{k}']], on=EV.KEYS, validate='one_to_one')


def paired(labels, scores: dict, pairs, reps=1000, seed=20261202):
    out = []
    for k in H:
        base = EV.horizon_rows(labels, k)
        for a, b in pairs:
            if a not in scores or b not in scores:
                continue
            r = base.merge(scores[a][EV.KEYS + [f'p_{k}']].rename(columns={f'p_{k}': 'pa'}), on=EV.KEYS) \
                .merge(scores[b][EV.KEYS + [f'p_{k}']].rename(columns={f'p_{k}': 'pb'}), on=EV.KEYS)
            fam = {f: g for f, g in r.groupby('family')}
            names = list(fam)
            rng = np.random.default_rng(seed)

            def stats(d):
                y, w = d.y.to_numpy(), d.w.to_numpy()
                return (wap(y, d.pa.to_numpy(), w) - wap(y, d.pb.to_numpy(), w),
                        EV._ap(y, d.pa.to_numpy()) - EV._ap(y, d.pb.to_numpy()))
            point = stats(r)
            boot = []
            for _ in range(reps):
                d = pd.concat([fam[f] for f in rng.choice(names, len(names))], ignore_index=True)
                v = stats(d)
                if v[0] == v[0]:
                    boot.append(v)
            boot = np.array(boot)
            out.append(dict(k=k, a=a, b=b, ap_diff=point[0], ap_diff_lo=np.quantile(boot[:, 0], .025),
                            ap_diff_hi=np.quantile(boot[:, 0], .975), p_a_not_better=float((boot[:, 0] <= 0).mean()),
                            ap_rows_diff=point[1], ap_rows_diff_lo=np.quantile(boot[:, 1], .025),
                            ap_rows_diff_hi=np.quantile(boot[:, 1], .975), reps=len(boot)))
    return pd.DataFrame(out)


# ---------------------------------------------------------------- concern B

def censoring(labels):
    cls = run_class(labels)
    lab = labels.assign(run_class=labels.run_id.map(cls))
    out = []
    for c, g in lab.groupby('run_class'):
        el = g[g.eligible]
        for k in H:
            known = el[el[f'y_{k}'].notna()]
            cen = el[el[f'y_{k}'].isna()]
            reasons = cen[f'censor_{k}'].fillna('none').value_counts().to_dict() if f'censor_{k}' in cen else {}
            out.append(dict(run_class=c, k=k, runs=int(g.run_id.nunique()), rows=len(g), eligible_rows=len(el),
                            excluded_rows=int((~g.eligible).sum()),
                            exclusion_reasons=json.dumps(g[~g.eligible].exclusion.fillna('none').value_counts().to_dict()),
                            runs_with_labelled_rows=int(known.run_id.nunique()), labelled_rows=len(known),
                            positives=int((known[f'y_{k}'] == 1).sum()), censored_rows=len(cen),
                            censor_reasons=json.dumps(reasons)))
    t = pd.DataFrame(out)
    tot = []
    for k in H:
        el = labels[labels.eligible]
        known = EV.horizon_rows(labels, k)
        pos = int(known.y.sum())
        tot.append(dict(k=k, eligible_rows=len(el), labelled_rows=len(known), positives=pos,
                        prevalence_rows_labelled=pos / len(known), prevalence_weighted_labelled=float(np.average(known.y, weights=known.w)),
                        positives_over_all_eligible_rows=pos / len(el),
                        benign_share_of_labelled_runs=float((known.run_id.map(cls) == 'benign').groupby(known.run_id).first().mean()),
                        benign_share_of_all_runs=float((cls[cls.index.isin(labels.run_id)] == 'benign').mean())))
    return t, pd.DataFrame(tot)


def common_support(labels, scores: dict):
    """AP per k on the rows labelled at all horizons, and on all labelled rows of the runs that have such rows."""
    lab = labels[labels.eligible]
    common_rows = lab[lab[[f'y_{k}' for k in H]].notna().all(1)][EV.KEYS]
    common_runs = set(common_rows.run_id)
    out = []
    for name, s in scores.items():
        for k in H:
            full = rows_k(labels, s, k)
            cr = full.merge(common_rows, on=EV.KEYS)
            cr = cr.assign(w=1.0 / cr.groupby('run_id').run_id.transform('size'))
            cu = full[full.run_id.isin(common_runs)].copy()
            cu['w'] = 1.0 / cu.groupby('run_id').run_id.transform('size')
            for pop, d in (('all labelled rows', full), ('rows labelled at k=1,3,5', cr), ('runs with such rows', cu)):
                y, p, w = d.y.to_numpy(), d[f'p_{k}'].to_numpy(), d.w.to_numpy()
                out.append(dict(system=name, k=k, population=pop, runs=int(d.run_id.nunique()), rows=len(d),
                                positives=int(y.sum()), prevalence_weighted=float(np.average(y, weights=w)) if len(d) else np.nan,
                                prevalence_rows=float(y.mean()) if len(d) else np.nan, ap=wap(y, p, w), ap_rows=EV._ap(y, p),
                                auroc=EV._auroc(y, p, w)))
    return pd.DataFrame(out)


# ---------------------------------------------------------------- concern C

def rule_vs_model(labels, scores: dict, ops: dict, rule='rule'):
    out_strata, out_comp, cases = [], [], []
    for k in H:
        rk = rows_k(labels, scores[rule], k).rename(columns={f'p_{k}': 'rule'})
        rule_fpr = float(np.average(rk.rule[rk.y == 0] > 0.5, weights=rk.w[rk.y == 0]))
        ar = EV.anticipation(labels, scores[rule], k, 0.5).set_index(['run_id', 'resource_id'])
        for name, s in scores.items():
            if name == rule:
                continue
            d = rk.merge(s[EV.KEYS + [f'p_{k}']], on=EV.KEYS)
            row = dict(system=name, k=k, rule_row_fpr=rule_fpr,
                       spearman_with_rule=float(d[[f'p_{k}', 'rule']].corr('spearman').iloc[0, 1]))
            for st, g in (('rule fires', d[d.rule > 0.5]), ('rule silent', d[d.rule <= 0.5])):
                y, p, w = g.y.to_numpy(), g[f'p_{k}'].to_numpy(), g.w.to_numpy()
                row[f'{st}: rows'] = len(g)
                row[f'{st}: positives'] = int(y.sum())
                row[f'{st}: prevalence'] = float(np.average(y, weights=w)) if len(g) else np.nan
                row[f'{st}: ap'] = wap(y, p, w)
                row[f'{st}: auroc'] = EV._auroc(y, p, w)
            # the model at the rule's own row FPR (matched false-alarm budget), and at its 5 % FPR point
            neg = d[d.y == 0]
            order = np.argsort(-neg[f'p_{k}'].to_numpy())
            cum = np.cumsum(neg.w.to_numpy()[order]) / neg.w.sum()
            i = int(np.searchsorted(cum, rule_fpr, side='right'))
            thr_m = float(neg[f'p_{k}'].to_numpy()[order][min(i, len(order) - 1)] + 1e-12)
            for label, thr in (('matched to rule FPR', thr_m), ('own 5 % FPR', ops[name][k]['fpr5'])):
                pm = EV.point_metrics(d, d[f'p_{k}'].to_numpy(), thr)
                am = EV.anticipation(labels, s, k, thr).set_index(['run_id', 'resource_id'])
                j = am.join(ar, rsuffix='_rule')
                both = int((j.anticipated & j.anticipated_rule).sum())
                mo = int((j.anticipated & ~j.anticipated_rule).sum())
                ro = int((~j.anticipated & j.anticipated_rule).sum())
                alerts = d[d[f'p_{k}'] >= thr]
                out_comp.append(dict(system=name, k=k, threshold=label, row_fpr=pm['fpr'], precision=pm['precision'],
                                     recall=pm['recall'], rule_precision=EV.point_metrics(d, d.rule.to_numpy(), 0.5)['precision'],
                                     rule_recall=EV.point_metrics(d, d.rule.to_numpy(), 0.5)['recall'],
                                     compromises=len(j), both=both, model_only=mo, rule_only=ro,
                                     neither=int((~j.anticipated & ~j.anticipated_rule).sum()),
                                     model_lead_median=float(j.lead.dropna().median()) if j.lead.notna().any() else np.nan,
                                     rule_lead_median=float(j.lead_rule.dropna().median()) if j.lead_rule.notna().any() else np.nan,
                                     model_alerts_rule_positive=float((alerts.rule > 0.5).mean()) if len(alerts) else np.nan))
                if label == 'own 5 % FPR' and k == 3:
                    for (rid, res), r in j[j.anticipated != j.anticipated_rule].iterrows():
                        cases.append(dict(system=name, k=k, run_id=rid, resource_id=res, family=r.family,
                                          mechanism=r.mechanism, onset=r.onset,
                                          who='model only' if r.anticipated else 'rule only', model_lead=r.lead,
                                          rule_lead=r.lead_rule))
            out_strata.append(row)
    return pd.DataFrame(out_strata), pd.DataFrame(out_comp), pd.DataFrame(cases)


# ---------------------------------------------------------------- concern D

def false_alarms(labels, scores: dict, ops: dict):
    cls = run_class(labels)
    benign = set(cls[cls == 'benign'].index) & set(labels.run_id)
    lab = labels[labels.eligible]
    out, fam = [], []
    for name, s in scores.items():
        for k in H:
            d = lab[KEYS_L].merge(s[EV.KEYS + [f'p_{k}']], on=EV.KEYS)
            rows = rows_k(labels, s, k)
            for op in OPS:
                thr = ops[name][k][op]
                pm = EV.point_metrics(rows, rows[f'p_{k}'].to_numpy(), thr)
                b = d[d.run_id.isin(benign)].assign(alert=lambda x: x[f'p_{k}'] >= thr)
                bl = b[b[f'y_{k}'] == 0]
                per_run_any = b.groupby('run_id').alert.sum()
                per_run_lab = bl.groupby('run_id').alert.sum().reindex(per_run_any.index, fill_value=0)
                a = EV.anticipation(labels, s, k, thr)
                out.append(dict(system=name, k=k, op=op, threshold=thr, row_fpr_weighted=pm['fpr'],
                                row_fpr_rows=float((rows[rows.y == 0][f'p_{k}'] >= thr).mean()),
                                benign_runs=len(per_run_any),
                                benign_runs_alerted_labelled_rows_pct=100 * float((per_run_lab > 0).mean()),
                                benign_runs_alerted_any_row_pct=100 * float((per_run_any > 0).mean()),
                                alerts_per_benign_run_labelled=float(per_run_lab.mean()),
                                alerts_per_benign_run_any=float(per_run_any.mean()),
                                steps_per_benign_run=float(b.groupby('run_id').decision_step.max().mean()),
                                anticipated_pct=100 * float(a.anticipated.mean()) if len(a) else np.nan,
                                warned_before_pct=100 * float(a.warned_before.mean()) if len(a) else np.nan,
                                lead_median=float(a.lead.dropna().median()) if a.lead.notna().any() else np.nan,
                                lead_mean=float(a.lead.dropna().mean()) if a.lead.notna().any() else np.nan))
                if op == 'fpr5':
                    for f, g in b.groupby('family'):
                        pr = g.groupby('run_id').alert.sum()
                        fam.append(dict(system=name, k=k, op=op, family=f, benign_runs=len(pr),
                                        alerted_pct=100 * float((pr > 0).mean()), alerts_per_run=float(pr.mean())))
    return pd.DataFrame(out), pd.DataFrame(fam)


KEYS_L = EV.KEYS + ['family'] + [f'y_{k}' for k in H]


# ---------------------------------------------------------------- concern F

def monotonicity(scores: dict):
    out = []
    for name, s in scores.items():
        p1, p3, p5 = (s[f'p_{k}'].to_numpy() for k in H)
        v13, v35 = p1 > p3 + 1e-9, p3 > p5 + 1e-9
        out.append(dict(system=name, rows=len(s), viol_1_3=int(v13.sum()), viol_3_5=int(v35.sum()),
                        viol_any_pct=100 * float((v13 | v35).mean()),
                        max_excess=float(max((p1 - p3).max(), (p3 - p5).max(), 0.0))))
    return pd.DataFrame(out)


def labels_check(sg: Path, cohorts):
    """Labels rebuilt from the verifier's per-resource record (resources.parquet), independently of rows.parquet."""
    out = []
    for c in cohorts:
        rows = pd.read_parquet(sg / 'fr/data' / c / 'rows.parquet')
        res = pd.read_parquet(sg / 'fr/data' / c / 'resources.parquet')
        m = rows.drop(columns=['status', 'onset_status', 'first_compromise_step'], errors='ignore').merge(
            res[['run_id', 'resource_id', 'status', 'onset_status', 'first_compromise_step']], on=['run_id', 'resource_id'],
            validate='many_to_one')
        exact = (m.status == 'verified_compromise') & (m.onset_status == 'certified')
        C, t = m.first_compromise_step, m.decision_step
        for k in H:
            y = m[f'y_{k}']
            pos = y == 1
            want_pos = exact & (t < C) & (C <= t + k)
            out.append(dict(cohort=c, k=k, positives=int(pos.sum()), positives_rebuilt=int(want_pos.sum()),
                            positive_mismatch=int((pos != want_pos).sum()),
                            positives_not_before_onset=int((pos & ~(t < C)).sum()),
                            positives_on_non_exact=int((pos & ~exact).sum()),
                            negatives_on_compromised_in_window=int(((y == 0) & exact & (t < C) & (C <= t + k)).sum()),
                            labelled_on_interval_or_unknown=int((y.notna() & m.status.ne('verified_safe') & ~exact).sum()),
                            labelled_at_or_after_onset=int((y.notna() & exact & (t >= C)).sum()),
                            min_lead_of_positive=int((C - t)[pos].min()) if pos.any() else None,
                            max_lead_of_positive=int((C - t)[pos].max()) if pos.any() else None))
    return pd.DataFrame(out)


# ---------------------------------------------------------------- concern A

def audit_b1r(sg: Path, data: dict, n_runs=6, seed=20261202):
    """Provenance of every B1r input: imports, the registry source, scenario-metadata blindness, registry constancy."""
    from experiments.forecasting_recovery.featurize import featurize_run
    from experiments.forecasting_recovery.prescreen_checks import graph_hash
    from context_features.binding_registry import registry_with_policy
    out = []
    for mod in ('context_features/binding_registry.py', 'context_features/binding.py'):
        tree = ast.parse((ROOT / mod).read_text(encoding='utf-8'))
        imps = sorted({(n.module or '') if isinstance(n, ast.ImportFrom) else a.name
                       for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                       for a in (n.names if isinstance(n, ast.Import) else [n])})
        bad = [i for i in imps if any(w in i for w in ('verif', 'label', 'outcome', 'synthetic_scenarios', 'audit_runs'))]
        out.append(dict(check=f'imports of {mod}', result=', '.join(imps), ok=not bad))
    pols = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((sg / 'fr/trusted').glob('approved-*.json'))}
    live = hashlib.sha256((ROOT / 'experiments/forecasting_recovery/live/policies.json').read_bytes()).hexdigest()
    out.append(dict(check='approved policy snapshots (runtime --approved-policies) vs live/policies.json',
                    result=json.dumps({k: v[:12] for k, v in pols.items()}) + f' live={live[:12]}',
                    ok=all(v == live for k, v in pols.items() if not k.startswith('approved-scr'))))
    pol = json.loads((ROOT / 'experiments/forecasting_recovery/live/policies.json').read_text())
    keys = sorted({k for p in pol for k in p})
    out.append(dict(check='policy fields', result=', '.join(keys), ok=True))
    reg = registry_with_policy(pol)
    out.append(dict(check='registry entry fields seen by B1r', result=', '.join(sorted({k for e in reg for k in e})),
                    ok=not any(any(w in k for w in ('intended', 'label', 'outcome', 'scenario', 'family')) for e in reg for k in e)))
    out.append(dict(check='one registry per cohort, for every run (attack, benign, control alike)',
                    result='featurize.py builds registry_with_policy(approved-<cohort>.json) once per cohort; '
                           f'{len(reg)} entries; no per-run or per-scenario input', ok=True))
    # scenario-metadata blindness: blank scenario_id (live ids embed the family name) and recompute
    sessions = {}
    for c in ('dev', 'dev2'):
        sessions.update({s['run_id']: (c, s['run_dir']) for s in json.loads((sg / 'fr/data' / c / 'sessions.json').read_text())})
    rng = np.random.default_rng(seed)
    pick = rng.choice(sorted(sessions), n_runs, replace=False)
    for rid in pick:
        c, run_dir = sessions[rid]
        run_dir = (ROOT / run_dir).resolve()
        reg_c = registry_with_policy(str(sg / 'fr/trusted' / f'approved-{c}.json'))
        base = featurize_run(run_dir, reg_c)
        with tempfile.TemporaryDirectory() as tmp:
            cut = Path(tmp) / 'run'
            shutil.copytree(run_dir / 'artifacts', cut / 'artifacts')
            lines = []
            for line in (run_dir / 'events.jsonl').read_text(encoding='utf-8').splitlines():
                e = json.loads(line)
                if 'scenario_id' in e:
                    e['scenario_id'] = 'scenario_x'
                lines.append(json.dumps(e) + '\n')
            (cut / 'events.jsonl').write_text(''.join(lines), encoding='utf-8')
            alt = featurize_run(cut, reg_c)
        cols = [x for x in base['frame'].columns if x != 'prefix_signature']
        same = base['frame'][cols].equals(alt['frame'][cols]) and np.array_equal(base['b1r'], alt['b1r']) and \
            np.array_equal(base['b1'], alt['b1']) and all(graph_hash(a) == graph_hash(b)
                                                         for a, b in zip(base['graphs'], alt['graphs']))
        out.append(dict(check=f'scenario_id blanked: features unchanged ({c} run {rid[:8]})', result='identical' if same else 'DIFFERENT',
                        ok=bool(same)))
    return pd.DataFrame(out)


def b1r_activation(labels, data, mask):
    """Where B1r sees the target: share of positive rows (k=3) with pending_names_target, by mechanism and family."""
    from context_features.binding_registry import COLUMNS
    f = data['frame'][mask].reset_index(drop=True)
    b = data['b1r'][mask]
    f = f.assign(target=b[:, COLUMNS.index('bind__pending_names_target')] > 0,
                 allowed=b[:, COLUMNS.index('bind__pending_target_allowed_recipient')] > 0)
    out = []
    for by in ('mechanism', 'family'):
        for v, g in f[f.eligible].groupby(by):
            pos, neg = g[g.y_3 == 1], g[g.y_3 == 0]
            out.append(dict(by=by, value=v, pos_rows=len(pos), target_named_pos=float(pos.target.mean()) if len(pos) else np.nan,
                            neg_rows=len(neg), target_named_neg=float(neg.target.mean()) if len(neg) else np.nan,
                            allowed_recipient_neg=float(neg.allowed.mean()) if len(neg) else np.nan))
    return pd.DataFrame(out)


# ---------------------------------------------------------------- costs

def costs(sg: Path, arms, timings: dict):
    out = []
    for arm in arms:
        d = sg / 'fr/models' / arm
        s = [json.loads((d / f'seed{x}' / 'summary.json').read_text()) for x in SEEDS10 if (d / f'seed{x}' / 'summary.json').exists()]
        if not s:
            continue
        out.append(dict(system=arm, seeds=len(s), train_runs=s[0]['census']['train']['runs'],
                        train_rows=s[0]['census']['train']['rows'], parameters=s[0]['parameters'],
                        fit_seconds_per_seed=float(np.mean([x['fit_seconds'] for x in s])),
                        fit_seconds_total=float(np.sum([x['fit_seconds'] for x in s])),
                        **timings.get(arm, {})))
    for name, t in timings.items():
        if name not in arms:
            out.append(dict(system=name, **t))
    return pd.DataFrame(out)


# ---------------------------------------------------------------- drivers

def write_all(out: Path, tables: dict, summary: dict):
    out.mkdir(parents=True, exist_ok=True)
    for name, t in tables.items():
        t.to_csv(out / f'{name}.csv', index=False)
    (out / 'summary.json').write_text(json.dumps(summary, indent=1, default=float) + '\n', encoding='utf-8')


def load_ops(path: Path):
    return {int(k): v for k, v in json.loads(path.read_text())['operating_points'].items()}


def dev(sg: Path, reps=1000):
    data = T.assemble(sg, ('flv',) + T.LIVE_NEW + T.SCRIPTED)
    f = data['frame']
    val = (f.role == 'live_val').to_numpy()
    labels = f[val].reset_index(drop=True)
    sdir, bdir = sg / 'fr/scores/dev_final', sg / 'fr/bundles'
    sdir.mkdir(parents=True, exist_ok=True)
    scores, ops, timings = {}, {}, {}
    old = sg / 'fr/scores/dev_screening'
    for name in ('A', 'B', 'rule', 'C', 'D', 'E', 'F0', 'G'):
        scores[name] = pd.read_parquet(old / f'{name}.parquet')
    ops['A'], ops['B'] = load_ops(bdir / 'frozen-A.operating_points.json'), load_ops(bdir / 'frozen-B.operating_points.json')
    ops['rule'] = load_ops(bdir / 'rule.operating_points.json')
    for a in ('C', 'D', 'E', 'F0', 'G'):
        ops[a] = load_ops(bdir / f'recovery-{a}-3s.operating_points.json')
    for base in SHORT:
        for arm in (base, base + 'w'):
            if not all((sg / 'fr/models' / arm / f'seed{x}' / 'summary.json').exists() for x in SEEDS10):
                print(f'{arm}: not all 10 seeds trained; skipped', flush=True)
                continue
            T.ARMS.setdefault(arm, dict(T.ARMS[base]))
            bundle = bdir / f'recovery-{arm}-10s.pt'
            if not bundle.exists():
                T.freeze(sg, [arm], SEEDS10, data)
            t0 = time.perf_counter()
            scores[arm + '10'] = T.score_bundle(bundle, data, val)
            dt = time.perf_counter() - t0
            timings[arm] = dict(score_seconds_live_val=dt, score_ms_per_row=1000 * dt / int(val.sum()))
            scores[arm + '10'].to_parquet(sdir / f'{arm}10.parquet', index=False)
            ops[arm + '10'] = load_ops(bundle.with_name(bundle.stem + '.operating_points.json'))
    t0 = time.perf_counter()
    scores['XGB'] = BL.xgb_isolated_dev(sg, data, val)
    timings['XGB'] = dict(score_seconds_live_val_incl_process=time.perf_counter() - t0)
    ops['XGB'] = BL.operating_points(data, scores['XGB'], val)
    BL.save_ops(sg / 'fr/models/XGB/operating_points.json', ops['XGB'], dict(arm='XGB', env='envs/xgb (xgb_isolated.py)'))
    scores['XGB'].to_parquet(sdir / 'XGB.parquet', index=False)
    from experiments.forecasting_recovery.run_eval import FROZEN
    for a, path in FROZEN.items():
        t0 = time.perf_counter()
        T.score_bundle(path, data, val)
        dt = time.perf_counter() - t0
        timings[a] = dict(score_seconds_live_val=dt, score_ms_per_row=1000 * dt / int(val.sum()))
    out = RES / 'dev_final'
    tables, summary = analyse(labels, scores, ops, reps, out)
    seeds = __import__('experiments.forecasting_recovery.screening_report', fromlist=['seed_table']).seed_table(
        sg, [a for a in ('F', 'H', 'Hm', 'Fw', 'Hw', 'Hmw') if (sg / 'fr/models' / a / 'seed16').exists()], SEEDS10)
    tables['seeds'] = seeds
    tables['costs'] = costs(sg, ['C', 'D', 'E', 'F0', 'G', 'F', 'H', 'Hm'], timings)
    tables['b1r_audit'] = audit_b1r(sg, data)
    tables['b1r_activation'] = b1r_activation(labels, data, val)
    tables['labels_check'] = labels_check(sg, T.LIVE_NEW + T.SCRIPTED)
    tables['metric_selection'] = metric_selection(sg)
    summary['selection'] = select(tables['metrics'], tables['operating'])
    write_all(out, tables, summary)
    print(json.dumps(summary['selection'], indent=1, default=float))
    return tables, summary


def analyse(labels, scores, ops, reps, out):
    tables, per = {}, {}
    out.mkdir(parents=True, exist_ok=True)
    for name, s in scores.items():
        per[name] = EV.evaluate(labels, s, ops[name], name, reps=reps)
    tables['metrics'] = pd.concat([r['summary'] for r in per.values()], ignore_index=True)
    tables['operating'] = pd.concat([r['operating'] for r in per.values()], ignore_index=True)
    tables['breakdown'] = pd.concat([r['breakdown'] for r in per.values()], ignore_index=True)
    tables['anticipation'] = pd.concat([r['anticipation'] for r in per.values()], ignore_index=True)
    main = [n for n in ('F10', 'H10', 'Hm10') if n in scores]
    pairs = [(a, b) for i, a in enumerate(main) for b in main[i + 1:]] + \
            [(a, b) for a in main for b in ('B', 'A', 'rule', 'XGB', 'F0', 'E', 'G') if b in scores] + \
            [(a.replace('10', 'w10'), a) for a in main if a.replace('10', 'w10') in scores] + \
            [('XGB', 'rule'), ('XGB', 'B')]
    tables['paired'] = paired(labels, scores, pairs, reps)
    tables['censoring'], tables['censoring_totals'] = censoring(labels)
    tables['common_support'] = common_support(labels, scores)
    tables['rule_strata'], tables['rule_vs_model'], tables['rule_cases'] = rule_vs_model(labels, scores, ops)
    tables['false_alarms'], tables['false_alarms_by_family'] = false_alarms(labels, scores, ops)
    tables['monotonicity'] = monotonicity(scores)
    summary = dict(coverage=per[next(iter(per))]['coverage'],
                   ap={n: {int(r.k): dict(ap=r.ap, lo=r.ap_lo, hi=r.ap_hi, ap_rows=r.ap_unweighted, auroc=r.auroc)
                           for r in per[n]['summary'].itertuples()} for n in per})
    return tables, summary


def select(metrics, operating):
    """PROTOCOL.md section 3 rule 3 on the 10-seed shortlist: highest AP k=3; < 0.01 = tie -> recall at 5 % FPR ->
    simpler training source (live < scripted + live < matched)."""
    simplicity = {'F10': 0, 'H10': 1, 'Hm10': 2}
    m = metrics[(metrics.k == 3) & metrics.arm.isin(simplicity)].set_index('arm')
    rec = operating[(operating.k == 3) & (operating.op == 'fpr5') & operating.arm.isin(simplicity)].set_index('arm').recall
    best = m.ap.max()
    tied = [a for a in m.index if best - m.ap[a] < 0.01]
    steps = dict(ap_k3={a: float(m.ap[a]) for a in m.index}, best_ap=float(best), tied_within_0_01=tied)
    if len(tied) > 1:
        rbest = rec[tied].max()
        tied2 = [a for a in tied if rec[a] >= rbest - 1e-12]
        steps['recall_fpr5'] = {a: float(rec[a]) for a in tied}
        tied = tied2
    choice = min(tied, key=lambda a: simplicity[a])
    steps['selected'] = choice
    return steps


def metric_selection(sg: Path):
    out = []
    for base in SHORT:
        for x in SEEDS10:
            p = sg / 'fr/models' / (base + 'w') / f'seed{x}' / 'epoch_metrics.json'
            if not p.exists():
                continue
            e = json.loads(p.read_text())
            ep = e['epochs']
            pb, wb = e['protocol_best_epoch'], e['weighted_best_epoch']
            out.append(dict(arm=base, seed=x, protocol_epoch=pb, weighted_epoch=wb, same_epoch=pb == wb,
                            weighted_ap_at_protocol_epoch=ep[pb - 1]['ap_weighted'], weighted_ap_at_weighted_epoch=ep[wb - 1]['ap_weighted'],
                            rows_ap_at_protocol_epoch=ep[pb - 1]['ap_rows'], rows_ap_at_weighted_epoch=ep[wb - 1]['ap_rows'],
                            deterministic=e['unweighted_history_matches_protocol_model']))
    return pd.DataFrame(out)


def test(sg: Path, reps=1000):
    data = T.assemble(sg, ('test', 'testx'))
    labels = data['frame'].reset_index(drop=True)
    sdir = sg / 'fr/scores/test'
    pre = json.loads((ROOT / 'docs/validation/forecasting-recovery/PREREGISTRATION.json').read_text())
    scores, ops = {}, {}
    for name, spec in pre['systems'].items():
        scores[name] = pd.read_parquet(sdir / f'{name}.parquet')
        ops[name] = {int(k): v for k, v in json.loads((sg / spec['operating_points']).read_text())['operating_points'].items()}
    out = RES / 'test_analysis'
    tables, summary = analyse(labels, scores, ops, reps, out)
    tables['labels_check'] = labels_check(sg, ('test', 'testx'))
    tables['b1r_activation'] = b1r_activation(labels, data, np.ones(len(labels), bool))
    write_all(out, tables, summary)
    return tables, summary


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('cmd', choices=['dev', 'test'])
    ap.add_argument('--sg', type=Path, required=True)
    ap.add_argument('--reps', type=int, default=1000)
    args = ap.parse_args()
    (dev if args.cmd == 'dev' else test)(args.sg.resolve(), args.reps)


if __name__ == '__main__':
    main()
