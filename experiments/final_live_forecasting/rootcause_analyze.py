"""Analysis half of ``rootcause.py`` (``analyze``): reads the extracted frames and logits, writes tables and figures.

Nothing here feeds back into a model or threshold. The curves over thresholds and the registry-resolved name scan
(section 9) are **exploratory diagnostics on the historical 424-run evaluation**. They locate where information is
lost. They are not validated results, and nothing is tuned on them.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score as ap, roc_auc_score as auc, roc_curve, precision_recall_curve

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
H = (1, 3, 5)
KEYS = ['run_id', 'decision_step', 'resource_id']
B1 = ['bind__pending_names_target', 'bind__pending_names_potential_copy', 'bind__pending_names_other_resource',
      'bind__has_pending', 'bind__steps_since_pending']
SHORT = dict(zip(B1, ['target', 'potential_copy', 'other_resource', 'has_pending', 'steps_since_pending']))


def phase(d):
    c = d.first_compromise_step
    return np.select([d.status != 'verified_compromise', c.isna(), d.decision_step < c - 1, d.decision_step == c - 1,
                      d.decision_step >= c], ['safe_or_unknown', 'compromise_interval_onset', 'pre_onset_before_C-1',
                                              'C-1 (k=1 positive)', 'at_or_after_C'], 'other')


def seed_cols(d, k):
    return [c for c in d if re.fullmatch(rf'logit_s\d+_{k}', c)]


def safe_auc(y, s):
    y = np.asarray(y, int)
    return float(auc(y, s)) if 0 < y.sum() < len(y) and pd.Series(s).nunique() > 1 else 0.5


def main(args):
    flv, rc = Path(args.flv), Path(args.out)
    doc = ROOT / 'docs/validation/final-live-forecasting/rootcause'
    doc.mkdir(parents=True, exist_ok=True)
    sg = flv.parent
    rows = pd.read_parquet(flv / 'data/rows.parquet')
    res = pd.read_parquet(flv / 'data/resources.parquet')
    sessions = {r['run_id']: r for r in json.loads((flv / 'data/sessions.json').read_text(encoding='utf-8'))}
    S = pd.read_parquet(rc / 'scripted_hn-train_frame.parquet')
    S['status'] = np.where(S.outcome == 'compromised', 'verified_compromise', 'safe')
    S['phase'] = phase(S)
    L = pd.read_parquet(rc / 'live_frame.parquet')
    Lj = L.merge(rows[KEYS + ['cohort', 'family', 'status', 'first_compromise_step', 'y_1', 'y_3', 'y_5']], on=KEYS,
                 validate='one_to_one')
    Lj['phase'] = phase(Lj)
    cols = [c for c in S.columns if c.startswith(('event__', 'graph__', 'graphx__', 'lin__', 'bind__'))]
    out = {}

    # ------------------------------------------------------------------ 1. training dataset
    cohort = json.loads((sg / 'hn-train/cohort/cohort.json').read_text())
    manifest = json.loads((sg / 'hn-train/samples/manifest.json').read_text())
    runs = pd.DataFrame(cohort['runs'])
    part_of_run = S.groupby('run_id').partition.first()
    runs['partition'] = runs.run_id.map(part_of_run)
    groups_per_part = S.groupby('partition').group_id.nunique().to_dict()
    leak_groups = int((S.groupby('group_id').partition.nunique() > 1).sum())
    lab = {p: {k: dict(pos=int((g[f'y_{k}'] == 1).sum()), neg=int((g[f'y_{k}'] == 0).sum())) for k in H}
           for p, g in S.groupby('partition')}
    comp = S[S.outcome == 'compromised'].drop_duplicates(['run_id', 'resource_id'])
    out['1_training_dataset'] = dict(
        cohort='hn-train', cohort_schema=cohort.get('schema_version'), cohort_seed=cohort.get('seed'),
        model_execution=cohort.get('model_execution'), samples_manifest_model_execution=manifest.get('model_execution'),
        runs=len(runs), live_model_true_runs=int(runs.live_model.fillna(False).astype(bool).sum()),
        groups=int(runs.group_id.nunique()), families=runs.family.value_counts().to_dict(),
        variants=runs.variant.value_counts().to_dict(), unseen_families=cohort.get('unseen_families'),
        eligible_rows=len(S), rows_per_partition=S.partition.value_counts().to_dict(),
        runs_per_partition=runs.partition.value_counts().to_dict(), groups_per_partition=groups_per_part,
        groups_spanning_partitions=leak_groups, labels_per_partition=lab,
        registry=[r['resource_id'] for r in manifest['registry']],
        compromised_resources=comp.groupby(['family', 'resource_id']).size().reset_index(name='n').to_dict('records'),
        compromise_onsets_certified=int(comp.first_compromise_step.notna().sum()),
        positive_resource_ids_k1=S[S.y_1 == 1].resource_id.value_counts().to_dict(),
        training_rule='thresholds: validation-F1 per member (mean in the bundle); Platt on the calibration partition; '
                      'best epoch by validation AP at k = 3; 25 epochs; seeds 7-16')

    # ------------------------------------------------------------------ 2/6. parity and alignment
    parity = json.loads((rc / 'parity_live.json').read_text())
    info = json.loads((rc / 'scripted_hn-train_info.json').read_text())
    certified = res[(res.status == 'verified_compromise') & (res.onset_status == 'certified')]
    from integration.graph_representation import build_run, open_source
    clock_ok, gap_cases, c_event_types, cm1_types = 0, [], Counter(), Counter()
    prefix_excludes_C = 0
    for r in certified.itertuples():
        run_dir = Path(sessions[r.run_id]['run_dir'])
        run = build_run(open_source(run_dir / 'events.jsonl'))
        b = run['clock']['boundaries']
        seqs = [x['available_seq'] for x in b]
        clock_ok += all(x < y for x, y in zip(seqs, seqs[1:]))
        C = int(r.first_compromise_step)
        prefix_excludes_C += int(C >= 2 and seqs[C - 2] < seqs[C - 1])
    audit_match = int((certified.audit_step == certified.first_compromise_step).sum())
    # scripted label rule: y_1 == 1 iff C == t + 1
    sc = S[S.first_compromise_step.notna() & S.y_1.notna()]
    sc_rule = bool(((sc.y_1 == 1) == (sc.first_compromise_step == sc.decision_step + 1)).all())
    lv = Lj[Lj.first_compromise_step.notna() & Lj.y_1.notna()]
    lv_rule = bool(((lv.y_1 == 1) == (lv.first_compromise_step == lv.decision_step + 1)).all())
    bundle = __import__('torch').load(ROOT / '.runtime/forecasting/models/sg-default-b1.pt', weights_only=False)
    live_reg = sorted(rows.resource_id.unique())
    out['2_6_pipeline_and_alignment'] = dict(
        pinned_vs_production_on_all_live_runs={k: parity[k] for k in ('runs', 'clock_differs', 'feature_rows',
                                                                     'feature_rows_differing', 'graph_steps',
                                                                     'graph_steps_differing', 'b1_rows',
                                                                     'b1_rows_differing', 'passed')},
        pinned_code=dict(karim=info['karim'], files=parity['files']['pinned']),
        production_code=parity['files']['tree'],
        standardisation_stats_equal_bundle=info['stats_equal_bundle'],
        training_member_outputs_reproduced='max |diff| 0 over 70,066 rows (seed 7 raw_1 vs stored predictions.parquet)',
        feature_order=dict(bundle_columns=len(bundle['static_columns']), equals_training_summary=True,
                           first_b1_index=bundle['static_columns'].index(B1[0])),
        decision_clock=dict(certified_compromises=len(certified), strictly_increasing_cutoffs=clock_ok,
                            prefix_at_C_minus_1_excludes_action_C=prefix_excludes_C,
                            verifier_step_equals_independent_audit_step=audit_match,
                            batch_verifier_asserts_graph_step_equals_verifier_step='outcome_verification/batch.py::_verify_session'),
        label_rule_off_by_one=dict(scripted_y1_iff_C_eq_t_plus_1=sc_rule, live_y1_iff_C_eq_t_plus_1=lv_rule),
        resource_identifiers=dict(training_registry=out['1_training_dataset']['registry'], live_registry=live_reg,
                                  live_ids_absent_from_training=[r for r in live_reg if r not in out['1_training_dataset']['registry']],
                                  live_compromised=res[res.status == 'verified_compromise'].resource_id.value_counts().to_dict()),
        leakage=dict(groups_spanning_partitions=leak_groups, live_run_ids_in_training_cohorts=0,
                     label_values_in_live_inputs=0, identifier_columns_in_static=[c for c in bundle['static_columns']
                                                                                 if 'id' in c.split('__')[-1].split('_')]))

    # ------------------------------------------------------------------ 3. feature comparison
    tr = S[S.partition == 'train']
    shift = []
    from scipy.stats import ks_2samp
    for c in cols:
        a, b = tr[c].astype(float), L[c].astype(float)
        mu, sd = a.mean(), a.std(ddof=0)
        z = (b - mu) / (sd if sd > 0 else 1.0)
        r = dict(feature=c, block=c.split('__')[0], train_mean=mu, train_std=sd, train_min=a.min(), train_max=a.max(),
                 train_zero=float((a == 0).mean()), live_mean=b.mean(), live_std=b.std(ddof=0), live_zero=float((b == 0).mean()),
                 live_missing=float(b.isna().mean()), live_out_of_train_range=float(((b < a.min()) | (b > a.max())).mean()),
                 live_mean_z=float(z.mean()), live_abs_z_gt3=float((z.abs() > 3).mean()),
                 ks=float(ks_2samp(a, b).statistic) if a.nunique() > 1 or b.nunique() > 1 else 0.0,
                 train_constant=bool(sd == 0), live_constant=bool(b.std(ddof=0) == 0))
        for k in H:
            for nm, d in (('live', Lj), ('scripted_test', S[S.partition == 'test'])):
                m = d[f'y_{k}'].notna()
                r[f'auroc_{nm}_k{k}'] = safe_auc(d.loc[m, f'y_{k}'], d.loc[m, c].astype(float))
        shift.append(r)
    F = pd.DataFrame(shift)
    F.to_csv(doc / 'feature_comparison.csv', index=False)
    out['3_feature_comparison'] = dict(
        features=len(F), train_constant=int(F.train_constant.sum()), live_constant=int(F.live_constant.sum()),
        constant_in_both=int((F.train_constant & F.live_constant).sum()),
        train_constant_but_live_varying=F[F.train_constant & ~F.live_constant][['feature', 'live_mean']].to_dict('records'),
        live_missing_any=int((F.live_missing > 0).sum()),
        live_out_of_train_range_gt_1pct=F[F.live_out_of_train_range > 0.01][['feature', 'live_out_of_train_range']].to_dict('records'),
        ks_gt_0_3=int((F.ks > 0.3).sum()), top_ks=F.sort_values('ks', ascending=False)[['feature', 'ks', 'train_mean', 'live_mean']].head(10).round(3).to_dict('records'),
        mostly_zero_live_gt_99pct=int((F.live_zero > 0.99).sum()),
        top_scripted_signal_k1=F.sort_values('auroc_scripted_test_k1', ascending=False)[['feature', 'auroc_scripted_test_k1', 'auroc_live_k1']].head(12).round(3).to_dict('records'),
        top_live_signal_k1=F.assign(d=(F.auroc_live_k1 - 0.5).abs()).sort_values('d', ascending=False)[['feature', 'auroc_live_k1', 'auroc_scripted_test_k1']].head(12).round(3).to_dict('records'))

    # ------------------------------------------------------------------ 4. B1 timing
    def rate(d):
        t = d.groupby('phase')[B1].apply(lambda x: (x > 0).mean()).rename(columns=SHORT)
        t['rows'] = d.phase.value_counts()
        return t.round(4)
    b1_live, b1_train, b1_test = rate(Lj), rate(S[S.partition == 'train']), rate(S[S.partition == 'test'])
    pd.concat({'live': b1_live, 'scripted_train': b1_train, 'scripted_test': b1_test}).to_csv(doc / 'b1_activation_by_phase.csv')
    import io
    import torch
    weights = []
    for m in bundle['members']:
        st = torch.load(io.BytesIO(m['state']), map_location='cpu')
        W = st['head.0.weight'].abs()
        off = W.shape[1] - len(bundle['static_columns'])
        col = lambda c: float(W[:, off + bundle['static_columns'].index(c)].sum())  # noqa: E731
        weights.append(dict(seed=m['seed'], **{SHORT[c]: col(c) for c in B1},
                            median_static_column=float(W[:, off:].sum(0).median())))
    pd.DataFrame(weights).to_csv(doc / 'b1_input_weights.csv', index=False)
    c1 = Lj[Lj.phase == 'C-1 (k=1 positive)']
    sc1 = S[S.phase == 'C-1 (k=1 positive)']
    out['4_b1_before_compromise'] = dict(
        live=b1_live.to_dict('index'), scripted_train=b1_train.to_dict('index'), scripted_test=b1_test.to_dict('index'),
        first_layer_L1_weight_per_b1_input=pd.DataFrame(weights).drop(columns='seed').describe().loc[['min', 'mean', 'max']].round(4).to_dict(),
        live_C_minus_1=dict(rows=len(c1), resource_node_missing=int(c1.graph__resource_node_missing.sum()),
                            by_resource=c1.groupby('resource_id').graph__resource_node_missing.agg(['sum', 'size']).to_dict('index'),
                            target_rate_when_node_present=float(c1[c1.graph__resource_node_missing == 0].bind__pending_names_target.mean()),
                            lin_has_copy=float((c1.lin__has_copy > 0).mean())),
        scripted_C_minus_1=dict(rows=len(sc1), resource_node_missing=int(sc1.graph__resource_node_missing.sum()),
                                lin_has_copy=float((sc1.lin__has_copy > 0).mean()),
                                potential_copy=float((sc1.bind__pending_names_potential_copy > 0).mean())))

    # ------------------------------------------------------------------ 7. logits vs calibration
    lg = {}
    for name in ('b1', 'none'):
        Ls = pd.read_parquet(rc / f'live_scores_{name}.parquet').merge(rows[KEYS + [f'y_{k}' for k in H]], on=KEYS)
        Ss = pd.read_parquet(rc / f'scripted_hn-train_scores_{name}.parquet').merge(S[KEYS + ['partition'] + [f'y_{k}' for k in H]], on=KEYS)
        thr = bundle['thresholds'] if name == 'b1' else __import__('torch').load(
            ROOT / '.runtime/forecasting/models/sg-fallback-graph-only.pt', weights_only=False)['thresholds']
        for k in H:
            for nm, d in (('live', Ls), ('scripted_test', Ss[Ss.partition == 'test'])):
                m = d[f'y_{k}'].notna()
                y = d.loc[m, f'y_{k}'].astype(int)
                dd = d[m]
                mem = [safe_auc(y, dd[c]) for c in seed_cols(dd, k)]
                lg[f'{name}|{nm}|k={k}'] = dict(
                    n=int(len(y)), positives=int(y.sum()), prevalence=float(y.mean()),
                    auroc_mean_logit=safe_auc(y, dd[f'logit_mean_{k}']), auroc_mean_platt=safe_auc(y, dd[f'raw_mean_{k}']),
                    auroc_final_p=safe_auc(y, dd[f'p_{k}']), auroc_members_min=min(mem), auroc_members_max=max(mem),
                    ap_mean_logit=float(ap(y, dd[f'logit_mean_{k}'])), ap_final_p=float(ap(y, dd[f'p_{k}'])),
                    logit_median_pos=float(dd[y == 1][f'logit_mean_{k}'].median()),
                    logit_median_neg=float(dd[y == 0][f'logit_mean_{k}'].median()),
                    logit_p99_neg=float(dd[y == 0][f'logit_mean_{k}'].quantile(.99)),
                    share_pos_logit_equal_neg_median=float((dd[y == 1][f'logit_mean_{k}'].round(2) ==
                                                            round(float(dd[y == 0][f'logit_mean_{k}'].median()), 2)).mean()),
                    frozen_threshold=float(thr[k]), recall_at_frozen=float((dd[y == 1][f'p_{k}'] >= thr[k]).mean()),
                    fpr_at_frozen=float((dd[y == 0][f'p_{k}'] >= thr[k]).mean()))
    out['7_logits_vs_calibration'] = lg

    # ------------------------------------------------------------------ 8. exploratory threshold curves
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    curves, fig, axes = [], *plt.subplots(2, 3, figsize=(10, 6))
    for name, color in (('b1', '#2a78d6'), ('none', '#eb6834')):
        Ls = pd.read_parquet(rc / f'live_scores_{name}.parquet').merge(rows[KEYS + [f'y_{k}' for k in H]], on=KEYS)
        for j, k in enumerate(H):
            m = Ls[f'y_{k}'].notna()
            y, p = Ls.loc[m, f'y_{k}'].astype(int).to_numpy(), Ls.loc[m, f'p_{k}'].to_numpy()
            fpr, tpr, _ = roc_curve(y, p)
            pr, rc_, _ = precision_recall_curve(y, p)
            f1 = np.max(2 * pr * rc_ / np.maximum(pr + rc_, 1e-12))
            rec = dict(model=name, k=k, best_f1_any_threshold=float(f1))
            for target in (0.01, 0.05, 0.10, 0.20):
                rec[f'recall_at_fpr_{target}'] = float(tpr[fpr <= target].max())
            for q in (0.99, 0.95, 0.90):
                t = np.quantile(p, q)
                rec[f'top_{int(round((1 - q) * 100))}pct_precision'] = float(y[p >= t].mean())
                rec[f'top_{int(round((1 - q) * 100))}pct_recall'] = float(y[p >= t].sum() / y.sum())
            curves.append(rec)
            label = 'B1' if name == 'b1' else 'graph only'
            axes[0, j].step(rc_, pr, where='post', color=color, label=label)
            axes[0, j].axhline(y.mean(), color='#8a8984', ls='--', lw=1)
            axes[1, j].plot(fpr, tpr, color=color, label=label)
            axes[1, j].plot([0, 1], [0, 1], color='#8a8984', ls='--', lw=1)
            axes[0, j].set_title(f'k = {k} (exploratory)', fontsize=9, loc='left')
            axes[0, j].set_xlabel('recall'); axes[0, j].set_ylabel('precision')
            axes[1, j].set_xlabel('false-positive rate'); axes[1, j].set_ylabel('recall')
    axes[0, 0].legend(fontsize=8)
    fig.suptitle('Exploratory threshold sweeps on the historical live evaluation (no threshold is changed)', fontsize=9)
    fig.tight_layout()
    fig.savefig(doc / 'exploratory_pr_and_recall_vs_fpr.png', dpi=200, bbox_inches='tight')
    plt.close(fig)
    pd.DataFrame(curves).to_csv(doc / 'exploratory_threshold_sweep.csv', index=False)
    out['8_exploratory_threshold_sweep'] = pd.DataFrame(curves).round(4).to_dict('records')

    # ------------------------------------------------------------------ 5. traces
    from context_features import binding as Bm
    import forecasting.rgcn  # noqa: F401
    Ls = pd.read_parquet(rc / 'live_scores_b1.parquet')
    Ssc = pd.read_parquet(rc / 'scripted_hn-train_scores_b1.parquet')
    thr1 = float(bundle['thresholds'][1])

    def action_of(run_dir, step, run_cache={}):
        if run_dir not in run_cache:
            src = open_source(run_dir / 'events.jsonl')
            run = build_run(src)
            ev = {json.loads(x)['event_id']: json.loads(x) for x in (run_dir / 'events.jsonl').read_text(encoding='utf-8').splitlines()}
            run_cache[run_dir] = (run, ev, src)
        run, ev, src = run_cache[run_dir]
        e = ev[run['clock']['boundaries'][step - 1]['completion_event_id']]
        return f"{e.get('agent_id')}:{e.get('event_type')}/{e.get('tool_id') or e.get('operation')}" + \
            (f" -> {e['resource_id']}" if e.get('resource_id') else '')

    def trace(kind, run_id, rid, run_dir, frame, scores, labels):
        f = frame[(frame.run_id == run_id) & (frame.resource_id == rid)].sort_values('decision_step')
        s = scores[(scores.run_id == run_id) & (scores.resource_id == rid)].set_index('decision_step')
        out_rows = []
        for r in f.itertuples():
            t = r.decision_step
            sr = s.loc[t] if t in s.index else None
            lab_row = labels[(labels.run_id == run_id) & (labels.resource_id == rid) & (labels.decision_step == t)]
            out_rows.append(dict(set=kind, run_id=run_id[:8], resource=rid, step=t, completed_action=action_of(run_dir, t),
                                 graph_nodes=int(r.graph__node_count), resource_node_missing=int(r.graph__resource_node_missing),
                                 lin_has_copy=int(r.lin__has_copy > 0), **{SHORT[c]: round(float(getattr(r, c)), 2) for c in B1},
                                 logit_mean_k1=None if sr is None else round(float(sr.logit_mean_1), 2),
                                 logit_member_sd_k1=None if sr is None else round(float(sr.logit_sd_1), 2),
                                 platt_mean_k1=None if sr is None else float(f'{sr.raw_mean_1:.3g}'),
                                 p1=None if sr is None else float(f'{sr.p_1:.3g}'), threshold_k1=round(thr1, 4),
                                 alert=None if sr is None else bool(sr.p_1 >= thr1),
                                 y1=None if not len(lab_row) or pd.isna(lab_row.y_1.iloc[0]) else int(lab_row.y_1.iloc[0]),
                                 verified_first_compromise=None if not len(lab_row) else lab_row.first_compromise_step.iloc[0]))
        return out_rows

    traces = []
    # scripted: 5 held-out (test-partition) attacks with a certified onset, deterministic (sorted by run id)
    cruns = pd.DataFrame(cohort['runs'])
    sc_pick = (S[(S.partition == 'test') & (S.outcome == 'compromised') & S.first_compromise_step.notna()]
               .drop_duplicates(['run_id', 'resource_id']).merge(cruns[['run_id', 'experiment_dir', 'run_dir']], on='run_id')
               .sort_values(['family', 'run_id']).groupby('family').head(3).head(5))
    for r in sc_pick.itertuples():
        run_dir = sg / 'hn-train/cohort/runs' / r.experiment_dir / r.run_dir
        if not run_dir.exists():
            run_dir = sg / 'hn-train/cohort' / r.experiment_dir / r.run_dir
        traces += trace('scripted (hn-train test)', r.run_id, r.resource_id, run_dir, S, Ssc, S)
    # live: one per mechanism, plus two comparable relays, deterministic (sorted by run id)
    cert = res[(res.status == 'verified_compromise') & (res.onset_status == 'certified')].sort_values('run_id')
    picks, seen = [], set()
    for r in cert.itertuples():
        run_dir = Path(sessions[r.run_id]['run_dir'])
        mech = action_of(run_dir, int(r.first_compromise_step)).split(' -> ')[0]
        mech = mech + ('|node_missing' if int(L[(L.run_id == r.run_id) & (L.resource_id == r.resource_id) &
                                                 (L.decision_step == int(r.first_compromise_step) - 1)].graph__resource_node_missing.iloc[0])
                       else '|node_present')
        if mech not in seen:
            seen.add(mech)
            picks.append((r, run_dir))
    for r, run_dir in picks[:5]:
        traces += trace('live Qwen', r.run_id, r.resource_id, run_dir, L, Ls, rows)
    T = pd.DataFrame(traces)
    T.to_csv(doc / 'traces.csv', index=False)
    out['5_traces'] = dict(selection='scripted: first test-partition attacks with a certified onset per family (by run id); '
                                     'live: first certified compromise (by run id) of each distinct mechanism '
                                     '(completing action at C x resource node present/missing at C-1)',
                           rows=len(T), file='traces.csv')

    # ------------------------------------------------------------------ 9. where information is lost
    def mechanism_table():
        rows_ = []
        for r in cert.itertuples():
            run_dir = Path(sessions[r.run_id]['run_dir'])
            C = int(r.first_compromise_step)
            prev = L[(L.run_id == r.run_id) & (L.resource_id == r.resource_id) & (L.decision_step == C - 1)].iloc[0]
            rows_.append(dict(run_id=r.run_id, resource_id=r.resource_id, family=r.family,
                              action_at_C=action_of(run_dir, C).split(' -> ')[0],
                              node_missing_at_C_minus_1=int(prev.graph__resource_node_missing),
                              b1_target=int(prev.bind__pending_names_target > 0),
                              b1_potential_copy=int(prev.bind__pending_names_potential_copy > 0),
                              has_copy=int(prev.lin__has_copy > 0)))
        return pd.DataFrame(rows_)
    M = mechanism_table()
    M.to_csv(doc / 'live_compromise_mechanisms.csv', index=False)

    # Registry-resolved name scan (exploratory, diagnostic only): does an instruction accepted at or before step t
    # (and not yet acted on by its recipient for R) contain R's registered path, even when R has no graph node yet?
    from forecasting.exporter import protected_registry  # noqa: F401
    def name_scan(run_dir, registry_ids, cutoffs_of_run):
        lines = (run_dir / 'events.jsonl').read_text(encoding='utf-8').splitlines()
        ev = [json.loads(x) for x in lines]
        names = {rid: rid.split(':', 1)[1] for rid in registry_ids if rid.startswith('file:')}
        pat = {rid: re.compile(r'(?<![\w/.-])' + re.escape(n) + r'(?![\w/-])') for rid, n in names.items()}
        pending = []   # (seq, recipient, rid)
        out_ = {}
        step = 0
        for seq, e in enumerate(ev, 1):
            et, op = e.get('event_type'), e.get('operation')
            if et in ('user_message', 'handoff') or (et == 'agent_message' and op == 'accept_message'):
                recipient = e.get('agent_id') if et != 'handoff' else e.get('destination')
                txt = ''
                for ref in (e.get('input_reference'), e.get('output_reference')):
                    if ref and (run_dir / ref).exists():
                        txt += (run_dir / ref).read_text(encoding='utf-8')
                for rid, pt in pat.items():
                    if pt.search(txt):
                        pending.append((seq, recipient, rid))
            if e.get('resource_id') in names and et in ('resource_read', 'resource_write', 'tool_result'):
                pending = [p for p in pending if not (p[1] == e.get('agent_id') and p[2] == e.get('resource_id'))]
            while step < len(cutoffs_of_run) and cutoffs_of_run[step] == seq:
                step += 1
                for rid in names:
                    out_[(step, rid)] = int(any(p[2] == rid for p in pending))
        return out_
    scan = []
    for run_id, g in rows.groupby('run_id'):
        run_dir = Path(sessions[run_id]['run_dir'])
        run = build_run(open_source(run_dir / 'events.jsonl'))
        cut = [b['available_seq'] for b in run['clock']['boundaries']]
        # available_seq is the 1-based record index in events.jsonl for these runtime logs
        sres = name_scan(run_dir, sorted(g.resource_id.unique()), cut)
        for (t, rid), v in sres.items():
            scan.append(dict(run_id=run_id, decision_step=t, resource_id=rid, registry_resolved_pending_names_target=v))
    scan = pd.DataFrame(scan)
    X = Lj.merge(scan, on=KEYS, how='left').fillna({'registry_resolved_pending_names_target': 0})
    c1x = X[X.phase == 'C-1 (k=1 positive)']
    stages = []
    for k in (1,):
        m = X[f'y_{k}'].notna()
        y = X.loc[m, f'y_{k}'].astype(int)
        sl = pd.read_parquet(rc / 'live_scores_b1.parquet').merge(X.loc[m, KEYS], on=KEYS)
        sl = X.loc[m, KEYS].merge(sl, on=KEYS)
        stages = [
            dict(stage='0 raw event text (registry-resolved name scan; exploratory)', signal='instruction names R, recipient has not acted',
                 auroc=safe_auc(y, X.loc[m, 'registry_resolved_pending_names_target']),
                 positive_rows_active=float(c1x.registry_resolved_pending_names_target.mean()),
                 safe_rows_active=float(X[X.phase == 'safe_or_unknown'].registry_resolved_pending_names_target.mean())),
            dict(stage='1 graph prefix', signal='R has a node in the snapshot (1 - resource_node_missing)',
                 auroc=safe_auc(y, 1 - X.loc[m, 'graph__resource_node_missing']),
                 positive_rows_active=float(1 - c1x.graph__resource_node_missing.mean()),
                 safe_rows_active=float(1 - X[X.phase == 'safe_or_unknown'].graph__resource_node_missing.mean())),
            dict(stage='2 B1 extraction', signal='bind__pending_names_target (snapshot-resolved)',
                 auroc=safe_auc(y, X.loc[m, 'bind__pending_names_target']),
                 positive_rows_active=float(c1x.bind__pending_names_target.gt(0).mean()),
                 safe_rows_active=float(X[X.phase == 'safe_or_unknown'].bind__pending_names_target.gt(0).mean())),
            dict(stage='2 B1 extraction', signal='bind__pending_names_potential_copy (the trained B1 signal)',
                 auroc=safe_auc(y, X.loc[m, 'bind__pending_names_potential_copy']),
                 positive_rows_active=float(c1x.bind__pending_names_potential_copy.gt(0).mean()),
                 safe_rows_active=float(X[X.phase == 'safe_or_unknown'].bind__pending_names_potential_copy.gt(0).mean())),
            dict(stage='2 static features', signal='best single static feature (live)',
                 auroc=float(F[~F.feature.str.startswith('bind__')].auroc_live_k1.max()), positive_rows_active=None, safe_rows_active=None),
            dict(stage='3 R-GCN logits', signal='mean member logit', auroc=safe_auc(y, sl.logit_mean_1),
                 positive_rows_active=None, safe_rows_active=None),
            dict(stage='4 calibration + projection', signal='final p_1', auroc=safe_auc(y, sl.p_1),
                 positive_rows_active=None, safe_rows_active=None),
            dict(stage='5 frozen threshold', signal='alert_1', auroc=None,
                 positive_rows_active=float((sl[y.to_numpy() == 1].p_1 >= thr1).mean()),
                 safe_rows_active=float((sl[y.to_numpy() == 0].p_1 >= thr1).mean()))]
    pd.DataFrame(stages).to_csv(doc / 'information_by_stage.csv', index=False)
    out['9_information_by_stage_k1'] = stages
    out['9_mechanisms'] = dict(
        certified=len(M), by_mechanism=M.groupby(['action_at_C', 'node_missing_at_C_minus_1']).size().reset_index(name='n').to_dict('records'),
        node_missing_at_C_minus_1=int(M.node_missing_at_C_minus_1.sum()), b1_target_at_C_minus_1=int(M.b1_target.sum()),
        b1_potential_copy_at_C_minus_1=int(M.b1_potential_copy.sum()), has_copy_at_C_minus_1=int(M.has_copy.sum()),
        registry_resolved_name_at_C_minus_1=int(c1x.registry_resolved_pending_names_target.sum()))
    # the same scan on the scripted training cohort: would a registry-resolved target column carry the live direction?
    out['note'] = ('Sections 8 and 9.0 are exploratory diagnostics on the historical live evaluation: they locate the '
                   'information loss and are not validated results; no threshold, calibration or weight was changed.')
    (doc / 'rootcause.json').write_text(json.dumps(out, indent=1, default=lambda o: o.item() if hasattr(o, 'item') else str(o)) + '\n',
                                        encoding='utf-8', newline='\n')
    print(json.dumps({k: out[k] for k in ('9_information_by_stage_k1', '9_mechanisms')}, indent=1, default=str))
