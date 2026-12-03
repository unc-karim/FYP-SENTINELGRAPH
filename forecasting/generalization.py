"""Week 10 (Karim): generalization, alternative configurations and model adaptation of the dynamic-graph R-GCN.

Advisor's task (meeting 11, 28 Nov 2026): improve predictive performance and generalization, evaluate alternative
forecasting configurations, investigate model adaptation. Every experiment reuses the week-9 protocol unchanged
(``forecasting.rgcn_train.train``, i.e. ``rgcn.train`` with options, through ``dynamic_rgcn.fit_seed``: loss, pos_weight, best epoch on validation AP at
k = 3, Platt calibration, horizon projection; ``experiment.evaluate`` and the group bootstrap; seeds 7-11), and every
choice is made on validation only. Held-out and test rows are scored, never used to choose.

Commands (outputs go to ``OUT/<cohort>/week10/...`` only; week 9's ``runs/`` and comparison files are never written):

    against       existing week-9 runs bootstrapped against another reference (default the plain graph, L4)
    lofo          leave one family out (native): every family takes a turn as the unseen family
    grid          one change at a time around a base variant (layers, width, dropout, lr, weight decay,
                  pos_weight, focal loss); the base itself is rerun on the same code
    adapt         a new family with a few labelled runs: zero-shot, recalibrate, fine-tune, retrain with them
    transfer      train on one cohort, score the other (scripted <-> native) against the in-domain model
    xgb-transfer  XGBoost B-full on a cohort that has tables but no event logs (Hassan's saved Qwen tables)
    summary       print every finished summary

Seed ensembles (the five seeds' averaged predictions scored as one model) are added to every summary.

    python -m forecasting.generalization against --cohort native
    python -m forecasting.generalization lofo --variant L4-static L4-flow L4-flow-pool-static --device cuda
    python -m forecasting.generalization grid --cohort native --base L4-flow --device cuda
    python -m forecasting.generalization adapt --base L4-flow --device cuda
    python -m forecasting.generalization transfer --source scripted --target native --variant L4-flow-pool-static
    python -m forecasting.generalization xgb-transfer --source native --target-samples path/to/qwen-tables
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from forecasting import dynamic_rgcn as dr
from forecasting import experiment, exporter
from forecasting.projection import project

HORIZONS = dr.HORIZONS
KEYS = experiment.KEYS
TRAIN_KEYS = ('lr', 'weight_decay', 'pos_weight_power', 'focal_gamma')  # rgcn_train.train options; the rest is the model
STATIC_BLOCKS = ('event', 'graph', 'graphx', 'lin')
SPLIT_SEED = 42  # the outcome-blind group draws (resplitting a family, choosing evaluation groups)

# One change at a time around the base (the base's own value in brackets): depth [4], width [32], dropout [0],
# learning rate [3e-3], weight decay [1e-4], pos_weight = (neg/pos) ** power [0.5], focal loss [off].
GRID = {
    'base': {},
    'L3': dict(layers=3),
    'L5': dict(layers=5),
    'h64': dict(hidden=64),
    'drop0.2': dict(dropout=0.2),
    'lr1e-3': dict(lr=1e-3),
    'wd1e-3': dict(weight_decay=1e-3),
    'pw0': dict(pos_weight_power=0.0),
    'pw1': dict(pos_weight_power=1.0),
    'focal2': dict(focal_gamma=2.0),
}


# ----------------------------------------------------------------------------------------------- shared plumbing

def week10(cohort, smoke=False):
    return dr.OUT / cohort / ('week10-smoke' if smoke else 'week10')


def run_tag(epochs, device):
    return f'{dr.rgcn.ENCODING}+{dr.FLOW_ENCODING}'.replace('/', '-') + f'_e{epochs}_{device.split(":")[0]}'


def check_code(smoke, allow_dirty):
    code = dr.provenance()
    if code['dirty'] and not (smoke or allow_dirty):
        raise SystemExit('forecasting/ has uncommitted changes; commit first so every result names its code')
    return code


def parts_of(frame):
    return tuple(p for p in ('validation', 'test', 'heldout_family') if (frame.partition == p).any())


def split_config(config):
    return ({k: v for k, v in config.items() if k not in TRAIN_KEYS},
            {k: v for k, v in config.items() if k in TRAIN_KEYS})


def seed_done(out, seed):
    return (Path(out) / f'metrics_seed{seed}.csv').exists()


def write_seed(out, seed, frame, scored, info, seconds, *, name, config, cohort, epochs, device, code, parts, meta=None):
    """Week 9's file layout (Hassan's review tool reads it). The metrics file is written last: it marks a finished
    seed, so a disconnect mid-write leaves the seed to be redone, never half-counted."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    scored = scored.copy()
    scored['model'] = f'R-GCN {name}'
    metrics = pd.DataFrame(experiment.evaluate(frame, scored, 'C', f'R-GCN {name}', parts=parts))
    scored.to_parquet(out / f'predictions_seed{seed}.parquet', index=False)
    (out / f'summary_seed{seed}.json').write_text(json.dumps(
        dict(info, variant=name, config=config, seed=seed, wall_seconds=seconds, cohort=cohort, epochs=epochs,
             device=device, week10=meta or {}, **code), default=str, indent=1))
    metrics.to_csv(out / f'metrics_seed{seed}.tmp.csv', index=False)
    (out / f'metrics_seed{seed}.tmp.csv').replace(out / f'metrics_seed{seed}.csv')
    line = lambda part: ' / '.join(f'{a:.3f}' for a in metrics.query(
        "partition == @part and scores == 'projected'").sort_values('horizon').ap)
    print(f'{name} seed {seed}: {seconds:.0f}s | ' + ' | '.join(f'{p} AP {line(p)}' for p in parts), flush=True)
    return metrics


def train_seeds(frame, cache, cohort, name, config, out, seeds, epochs, device, code, *, smoke=False, samples=None,
                meta=None, context_columns=None, **train_extra):
    """Train ``config`` (a VARIANTS entry, optionally with GRID changes) on ``frame`` once per seed; finished seeds
    are skipped, so a rerun resumes."""
    model_config, options = split_config(config)
    prepared, parts = None, parts_of(frame)
    for seed in seeds:
        if seed_done(out, seed) and not smoke:
            print(f'{name} seed {seed}: already done', flush=True)
            continue
        prepared = prepared or dr.prepare(frame, cohort, model_config, samples, context_columns)
        scored, info, seconds = dr.fit_seed(frame, cache, prepared, seed, epochs, device, **options, **train_extra)
        write_seed(out, seed, frame, scored, info, seconds, name=name, config=config, cohort=cohort, epochs=epochs,
                   device=device, code=code, parts=parts, meta=dict(meta or {}, context=prepared['context']))


def seed_mean(out):
    """Seed-averaged predictions of one configuration (the ensemble), and how many seeds went in."""
    files = sorted(Path(out).glob('predictions_seed*.parquet'))
    if not files:
        return None, 0
    p = pd.concat(pd.read_parquet(f) for f in files)
    cols = [c for c in p.columns if c.split('_')[0] in ('p', 'raw') and c.split('_')[-1].isdigit()]
    return p.groupby(KEYS, as_index=False)[cols].mean(), len(files)


def mean_metrics(out, name, parts):
    """Mean and sd over seeds of projected AP (and Brier, ECE) per partition and horizon: one row per configuration."""
    files = sorted(Path(out).glob('metrics_seed*.csv'))
    if not files:
        return None
    m = pd.concat(pd.read_csv(f) for f in files)
    m = m[(m.scores == 'projected') & m.partition.isin(parts)]
    row = dict(config=name, seeds=len(files))
    for (part, k), block in m.groupby(['partition', 'horizon']):
        row[f'{part}_k{k}'] = block.ap.mean()
        row[f'{part}_k{k}_sd'] = block.ap.std()
        if k == 3:
            row[f'{part}_k3_brier'] = block.brier.mean()
            row[f'{part}_k3_ece'] = block.ece.mean()
    return row


def ensemble_row(frame, preds, name, parts):
    """The seed-averaged predictions scored as one model (thresholds from validation, as for every model)."""
    m = pd.DataFrame(experiment.evaluate(frame, preds, 'C', name, parts=parts))
    m = m[(m.scores == 'projected') & m.partition.isin(parts)]
    row = dict(config=f'{name} (ensemble)', seeds=0)
    for _, r in m.iterrows():
        row[f'{r.partition}_k{r.horizon}'] = r.ap
        if r.horizon == 3:
            row[f'{r.partition}_k3_brier'], row[f'{r.partition}_k3_ece'] = r.brier, r.ece
    return row


def sign(row):
    return '+' if row['ci_low'] > 0 else '-' if row['ci_high'] < 0 else '0'


def bootstrap_rows(frame, preds, pairs, parts, **extra):
    """``pairs``: (name, reference). Each row: AP(name) - AP(reference), group bootstrap over scenario groups."""
    rows = []
    for name, ref in pairs:
        if name not in preds or ref not in preds or name == ref:
            continue
        for part in parts:
            block = frame[frame.partition == part]
            for k in HORIZONS:
                known = block[block.eligible & block[f'y_{k}'].notna()]
                if known[f'y_{k}'].nunique() < 2:
                    continue
                r = experiment.bootstrap_diff(frame, preds[ref], preds[name], k, part=part)
                rows.append(dict(extra, variant=name, reference=ref, **r, sig=sign(r)))
    return rows


def codes(boot, by=('variant', 'reference', 'partition')):
    """'+0-' strings over k = 1, 3, 5, as in the week-9 tables."""
    if boot.empty:
        return boot
    return boot.sort_values('horizon').groupby(list(by)).sig.sum().unstack()


def two_classes(frame, part, k=3):
    rows = frame[(frame.partition == part) & frame.eligible & frame[f'y_{k}'].notna()]
    return rows[f'y_{k}'].nunique() == 2


def xgboost_reference(frame, out):
    """Karim's XGBoost B-full on exactly these rows and partitions (cached in ``out``)."""
    out = Path(out)
    if (out / 'predictions.parquet').exists():
        return pd.read_parquet(out / 'predictions.parquet')
    experiment.CALIBRATION = 'calibration' if (frame.partition == 'calibration').any() else 'validation'
    cols = exporter.feature_columns(frame.columns, STATIC_BLOCKS)
    scored, _ = experiment.score_all(frame, 'B', 'XGBoost', cols)
    keep = scored[KEYS + [f'{c}_{k}' for c in ('p', 'raw') for k in HORIZONS]]
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(experiment.evaluate(frame, scored, 'B', 'XGBoost B-full', parts=parts_of(frame))).to_csv(
        out / 'metrics.csv', index=False)
    keep.to_parquet(out / 'predictions.tmp.parquet', index=False)
    (out / 'predictions.tmp.parquet').replace(out / 'predictions.parquet')
    return keep


def week9_xgboost(cohort):
    """Week 9's cached XGBoost B-full predictions, read only (``dynamic_rgcn.static_reference`` would write them)."""
    path = dr.OUT / cohort / 'static-reference' / 'predictions.parquet'
    return pd.read_parquet(path) if path.exists() else None


def save(table, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(path, index=False)
    print(f'-> {path}')


# --------------------------------------------------------------------------- 1. existing runs against the plain L4

def against(cohort, reference='L4', device='cuda', epochs=None, smoke=False):
    """Week 9's limit: "flow beats the plain graph (L4)" was never bootstrapped. This reads the finished week-9 runs
    (no training) and bootstraps every variant against ``reference``; it writes one new file and nothing else."""
    frame = experiment.load(dr.SAMPLES[cohort], transfer=False)
    parts = [p for p in parts_of(frame) if p != 'validation']
    pattern = run_tag(epochs or dr.EPOCHS[cohort], device).split('_', 1)[1]
    preds, seeds = {}, {}
    for name in dr.VARIANTS:
        found = sorted((dr.OUT / cohort / 'runs' / name).glob(f'*_{pattern}'))
        if found:
            preds[name], seeds[name] = seed_mean(found[0])
    if reference not in preds:
        raise SystemExit(f'no finished {reference} runs under {dr.OUT / cohort / "runs"} ({pattern})')
    boot = pd.DataFrame(bootstrap_rows(frame, preds, [(n, reference) for n in preds], parts))
    boot['seeds'] = boot.variant.map(seeds)
    save(boot, week10(cohort, smoke) / f'against_{reference}_{pattern}.csv')
    print(codes(boot).to_string())
    return boot


# ------------------------------------------------------------------------------------ 2. leave one family out

def lofo_frame(frame, family, seed=SPLIT_SEED):
    """Hold ``family`` out; keep every other family's original partition. A family that was held out originally
    (native: combined_review) has no train/validation/test of its own, so its whole groups are drawn outcome-blind
    into 60/20/20 train/validation/test. The fold that holds out the original family is the original split."""
    f = frame.copy()
    original = f.partition.copy()
    partition = original.copy()
    for fam in sorted(f.loc[(original == 'heldout_family') & (f.family != family), 'family'].unique()):
        groups = sorted(f.loc[f.family == fam, 'group_id'].unique())
        order = [groups[i] for i in np.random.default_rng(seed).permutation(len(groups))]
        n_val = n_test = max(1, int(round(0.2 * len(groups))))
        assign = {g: 'validation' for g in order[:n_val]}
        assign.update({g: 'test' for g in order[n_val:n_val + n_test]})
        assign.update({g: 'train' for g in order[n_val + n_test:]})
        mask = f.family == fam
        partition[mask] = f.loc[mask, 'group_id'].map(assign)
    partition[f.family == family] = 'heldout_family'
    f['partition'] = partition
    assert f.groupby('group_id').partition.nunique().max() == 1, 'a group spans partitions'
    return f


def fold_problems(frame):
    """A fold the protocol cannot run: best-epoch selection and calibration need both classes in validation, the
    loss needs train positives, and the held-out family needs both classes to have an AP."""
    return [f'{p} has one class at k = 3' for p in ('train', 'validation', 'heldout_family') if not two_classes(frame, p)]


def lofo(variants, seeds=dr.SEEDS, device='cuda', families=None, smoke=False, allow_dirty=False, epochs=None):
    code = check_code(smoke, allow_dirty)
    epochs = 1 if smoke else epochs or dr.EPOCHS['native']
    seeds = seeds[:1] if smoke else seeds
    base = experiment.load(dr.SAMPLES['native'], transfer=False)
    cache = dr.load_cache('native')
    root = week10('native', smoke) / 'lofo'
    families = families or sorted(base.family.unique())
    skipped = []
    for family in families:
        frame = lofo_frame(base, family)
        problems = fold_problems(frame)
        if problems:
            print(f'fold {family}: skipped ({"; ".join(problems)})', flush=True)
            skipped.append(dict(family=family, problems='; '.join(problems)))
            continue
        groups = frame.drop_duplicates('group_id').partition.value_counts().to_dict()
        print(f'\n=== fold: {family} held out | groups {groups}', flush=True)
        for name in variants:
            out = root / family / name / run_tag(epochs, device)
            train_seeds(frame, cache, 'native', name, dr.VARIANTS[name], out, seeds, epochs, device, code,
                        smoke=smoke, meta=dict(experiment='lofo', heldout_family=family, groups=groups))
        xgboost_reference(frame, root / family / 'xgboost')
    save(pd.DataFrame(skipped, columns=['family', 'problems']), root / 'skipped_folds.csv')
    return lofo_summary(variants, device, epochs, smoke, families)


def lofo_summary(variants, device='cuda', epochs=None, smoke=False, families=None):
    epochs = 1 if smoke else epochs or dr.EPOCHS['native']
    base = experiment.load(dr.SAMPLES['native'], transfer=False)
    root = week10('native', smoke) / 'lofo'
    families = families or sorted(base.family.unique())
    rows, boots = [], []
    for family in families:
        frame = lofo_frame(base, family)
        if fold_problems(frame):
            continue
        parts = parts_of(frame)
        preds = {}
        for name in variants:
            out = root / family / name / run_tag(epochs, device)
            row = mean_metrics(out, name, parts)
            if row is None:
                continue
            rows.append(dict(family=family, **row))
            preds[name], _ = seed_mean(out)
            rows.append(dict(family=family, **ensemble_row(frame, preds[name], name, parts)))
        if (root / family / 'xgboost' / 'predictions.parquet').exists():
            preds['XGBoost B-full'] = pd.read_parquet(root / family / 'xgboost' / 'predictions.parquet')
            m = pd.read_csv(root / family / 'xgboost' / 'metrics.csv').query("scores == 'projected'")
            row = dict(family=family, config='XGBoost B-full', seeds=1)
            for _, r in m[m.partition.isin(parts)].iterrows():
                row[f'{r.partition}_k{r.horizon}'] = r.ap
            rows.append(row)
        pairs = [(n, r) for n in variants for r in ('L4-static', 'XGBoost B-full')]
        boots += bootstrap_rows(frame, preds, pairs, ['heldout_family', 'test'], family=family)
    table, boot = pd.DataFrame(rows), pd.DataFrame(boots)
    if table.empty:
        print('no finished folds yet')
        return table, boot
    save(table, root / 'lofo_summary.csv')
    save(boot, root / 'lofo_bootstrap.csv')
    # Across folds: the mean and spread of held-out AP over families, and how often each comparison is significant.
    held = [c for c in ('heldout_family_k1', 'heldout_family_k3', 'heldout_family_k5') if c in table]
    across = table.groupby('config')[held].agg(['mean', 'std', 'count'])
    across.columns = ['_'.join(c) for c in across.columns]
    across = across.reset_index()
    if not boot.empty:
        hb = boot[(boot.partition == 'heldout_family') & (boot.horizon == 3)]
        wins = hb.groupby(['variant', 'reference']).sig.agg(
            better=lambda s: int((s == '+').sum()), worse=lambda s: int((s == '-').sum()), folds='size').reset_index()
        save(wins, root / 'lofo_significance_k3.csv')
        print(wins.to_string(index=False))
    save(across, root / 'lofo_across_families.csv')
    print(across.round(3).to_string(index=False))
    return table, boot


# ------------------------------------------------------------------------------- 3. alternative configurations

def grid(cohort, base, configs=tuple(GRID), seeds=dr.SEEDS, device='cuda', smoke=False, allow_dirty=False, epochs=None):
    code = check_code(smoke, allow_dirty)
    epochs = 1 if smoke else epochs or dr.EPOCHS[cohort]
    seeds = seeds[:1] if smoke else seeds
    frame = experiment.load(dr.SAMPLES[cohort], transfer=False)
    cache = dr.load_cache(cohort)
    root = week10(cohort, smoke) / 'grid' / base
    for tag in configs:
        config = dict(dr.VARIANTS[base], **GRID[tag])
        if tag == 'L5' and dr.VARIANTS[base].get('layers', 4) != 4 or tag == 'L3' and dr.VARIANTS[base].get('layers') == 2:
            continue
        train_seeds(frame, cache, cohort, f'{base}+{tag}', config, root / tag / run_tag(epochs, device), seeds, epochs,
                    device, code, smoke=smoke, meta=dict(experiment='grid', base=base, change=GRID[tag]))
    return grid_summary(cohort, base, configs, device, epochs, smoke)


def grid_summary(cohort, base, configs=tuple(GRID), device='cuda', epochs=None, smoke=False):
    """Every configuration and its seed ensemble, ranked by mean validation AP at k = 3 (the selection rule), with
    the group bootstrap of each against the base rerun and against the static XGBoost."""
    epochs = 1 if smoke else epochs or dr.EPOCHS[cohort]
    frame = experiment.load(dr.SAMPLES[cohort], transfer=False)
    parts = parts_of(frame)
    root = week10(cohort, smoke) / 'grid' / base
    rows, preds = [], {}
    for tag in configs:
        out = root / tag / run_tag(epochs, device)
        row = mean_metrics(out, f'{base}+{tag}', parts)
        if row is None:
            continue
        rows.append(dict(row, change=json.dumps(GRID[tag])))
        preds[tag], _ = seed_mean(out)
        rows.append(ensemble_row(frame, preds[tag], f'{base}+{tag}', parts))
    if not rows:
        print('no finished configurations yet')
        return None, None
    preds['XGBoost'] = week9_xgboost(cohort)
    if preds['XGBoost'] is None:
        preds['XGBoost'] = xgboost_reference(frame, week10(cohort, smoke) / 'xgboost')
    table = pd.DataFrame(rows).sort_values('validation_k3', ascending=False)
    test_parts = [p for p in parts if p != 'validation']
    boot = pd.DataFrame(bootstrap_rows(frame, preds, [(t, r) for t in preds if t != 'XGBoost' for r in ('base', 'XGBoost')],
                                       test_parts))
    save(table, root / 'grid_summary.csv')
    save(boot, root / 'grid_bootstrap.csv')
    show = ['config', 'seeds'] + [f'{p}_k{k}' for p in parts for k in HORIZONS if f'{p}_k{k}' in table]
    print(table[show].round(3).to_string(index=False))
    if not boot.empty:
        print(codes(boot).to_string())
    single = table[~table.config.str.endswith('(ensemble)')]
    print('selected by the rule (mean validation AP at k = 3, single models):', single.iloc[0].config)
    return table, boot


# ------------------------------------------------------------------------------------------- 4. model adaptation

def adaptation_plan(frame, eval_groups=5, sizes=(1, 2, 4), draws=3, seed=SPLIT_SEED):
    """Split the unseen family's groups, outcome-blind, into fixed evaluation groups and an adaptation pool, then draw
    nested adaptation sets of each size from the pool (each draw is a new order of the pool; a set drawn twice is
    kept once). Returns (evaluation groups, [(size, draw, groups)])."""
    groups = sorted(frame.loc[frame.partition == 'heldout_family', 'group_id'].unique())
    order = [groups[i] for i in np.random.default_rng(seed).permutation(len(groups))]
    evaluation, pool = sorted(order[:eval_groups]), order[eval_groups:]
    if not pool:
        raise ValueError(f'the unseen family has {len(groups)} groups; nothing left to adapt on')
    plans, seen = [], set()
    for d in range(draws):
        drawn = [pool[i] for i in np.random.default_rng(seed + 1 + d).permutation(len(pool))]
        for n in sizes:
            chosen = tuple(sorted(drawn[:n]))
            if n <= len(pool) and chosen not in seen:
                seen.add(chosen)
                plans.append((n, d, chosen))
    return evaluation, plans


def adapt_frames(frame, evaluation, chosen):
    """The three frames of one adaptation set. The unseen family is split into evaluation groups (scored only) and
    the pool; ``chosen`` are the pool groups whose labels may be used.
    - source:   pool -> 'adapt_pool' (scored, never fitted), evaluation -> 'heldout_family'.
    - finetune: chosen -> 'adapt' (fitted and calibrated on), other pool -> 'unused'. Source train rows stay 'train'
                so the static block is standardized exactly as for the source model.
    - retrain:  chosen -> 'train' (fitted with the source training rows, from scratch), other pool -> 'unused'."""
    held = frame.partition == 'heldout_family'
    in_eval = frame.group_id.isin(evaluation)
    in_chosen = frame.group_id.isin(chosen)
    source = frame.copy()
    source.loc[held & ~in_eval, 'partition'] = 'adapt_pool'
    finetune = source.copy()
    finetune.loc[held & ~in_eval, 'partition'] = 'unused'
    finetune.loc[held & in_chosen, 'partition'] = 'adapt'
    retrain = finetune.copy()
    retrain.loc[held & in_chosen, 'partition'] = 'train'
    return source, finetune, retrain


def recalibrate(scored, frame, rows):
    """Platt refitted on the adaptation rows' calibrated scores (equivalent to refitting it on the logits: both are
    affine in the logit). It is monotone per horizon, so it cannot change a horizon's ranking; it changes calibration
    (Brier, ECE) and, through the horizon projection, can move AP only slightly."""
    from sklearn.linear_model import LogisticRegression
    out = scored.copy()
    data = frame[frame.eligible].reset_index(drop=True)
    keyed = out.merge(data[KEYS + [f'y_{k}' for k in HORIZONS] + ['group_id']], on=KEYS, how='left')
    sel = keyed.group_id.isin(rows).to_numpy()
    logit = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))).reshape(-1, 1)
    for k in HORIZONS:
        fit = sel & keyed[f'y_{k}'].notna().to_numpy()
        if keyed.loc[fit, f'y_{k}'].nunique() < 2:
            return None  # one class among the adaptation rows at this horizon: no recalibration possible
        platt = LogisticRegression(C=1e6, max_iter=1000).fit(logit(out[f'raw_{k}'].to_numpy())[fit],
                                                             keyed.loc[fit, f'y_{k}'].astype(int))
        out[f'raw_{k}'] = platt.predict_proba(logit(out[f'raw_{k}'].to_numpy()))[:, 1]
    projected = project(out[[f'raw_{k}' for k in HORIZONS]].to_numpy())
    for j, k in enumerate(HORIZONS):
        out[f'p_{k}'] = projected[:, j]
    return out


def adapt(base, seeds=(7, 8, 9), sizes=(1, 2, 4), draws=3, eval_groups=5, ft_epochs=10, ft_lr=1e-3, device='cuda',
          smoke=False, allow_dirty=False, epochs=None, methods=('recalibrate', 'finetune', 'retrain')):
    """Native: the unseen family (combined_review) stands in for a new deployment. One source model per seed; then
    for every adaptation set: recalibration only, fine-tuning from the source weights (``ft_epochs`` at ``ft_lr``,
    last epoch kept: no target validation exists), and retraining from scratch with the adaptation runs added to
    train. All are scored on the same evaluation groups; the source model alone is the zero-shot reference."""
    import torch
    code = check_code(smoke, allow_dirty)
    epochs = 1 if smoke else epochs or dr.EPOCHS['native']
    seeds, sizes, draws, ft_epochs = (seeds[:1], sizes[:1], 1, 1) if smoke else (seeds, sizes, draws, ft_epochs)
    frame = experiment.load(dr.SAMPLES['native'], transfer=False)
    cache = dr.load_cache('native')
    evaluation, plans = adaptation_plan(frame, eval_groups, sizes, draws)
    root = week10('native', smoke) / 'adapt' / base
    save(pd.DataFrame([dict(size=n, draw=d, groups=' '.join(g)) for n, d, g in plans]
                      + [dict(size=0, draw=-1, groups=' '.join(evaluation))]), root / 'plan.csv')
    model_config, options = split_config(dr.VARIANTS[base])
    tag = run_tag(epochs, device)
    for seed in seeds:
        source, _, _ = adapt_frames(frame, evaluation, ())
        src_out = root / 'zero-shot' / tag
        state_file = src_out / f'state_seed{seed}.pt'
        if seed_done(src_out, seed) and state_file.exists() and not smoke:
            state = torch.load(state_file, map_location='cpu')
            scored = pd.read_parquet(src_out / f'predictions_seed{seed}.parquet')
            print(f'{base} source seed {seed}: already done', flush=True)
        else:
            state = {}
            prepared = dr.prepare(source, 'native', model_config)
            scored, info, seconds = dr.fit_seed(source, cache, prepared, seed, epochs, device, state_out=state, **options)
            src_out.mkdir(parents=True, exist_ok=True)
            torch.save(state, state_file)
            write_seed(src_out, seed, source, scored, info, seconds, name=base, config=dr.VARIANTS[base],
                       cohort='native', epochs=epochs, device=device, code=code, parts=('validation', 'heldout_family'),
                       meta=dict(experiment='adapt', method='zero-shot', evaluation_groups=evaluation))
        for n, d, chosen in plans:
            source, finetune, retrain = adapt_frames(frame, evaluation, chosen)
            meta = dict(experiment='adapt', size=n, draw=d, adaptation_groups=list(chosen), evaluation_groups=evaluation)
            if 'recalibrate' in methods:
                out = root / 'recalibrate' / f'n{n}_d{d}' / tag
                if not seed_done(out, seed) or smoke:
                    recal = recalibrate(scored, source, chosen)
                    if recal is None:
                        print(f'recalibrate n{n} d{d}: one class among the adaptation rows; skipped', flush=True)
                    else:
                        write_seed(out, seed, source, recal, dict(note='Platt refitted on the adaptation rows'), 0.0,
                                   name=f'{base} recalibrated', config=dr.VARIANTS[base], cohort='native', epochs=epochs,
                                   device=device, code=code, parts=('heldout_family',), meta=dict(meta, method='recalibrate'))
            if 'finetune' in methods:
                out = root / 'finetune' / f'n{n}_d{d}' / tag
                if not seed_done(out, seed) or smoke:
                    calibrate = 'adapt' if all(two_classes(finetune, 'adapt', k) for k in HORIZONS) else 'validation'
                    prepared = dr.prepare(finetune, 'native', model_config)
                    tuned, info, seconds = dr.fit_seed(
                        finetune, cache, prepared, seed, ft_epochs, device, init_state=state,
                        **dict(options, lr=ft_lr), train_partition='adapt', calibrate_on=calibrate, select_best=False)
                    write_seed(out, seed, finetune, tuned, info, seconds, name=f'{base} fine-tuned', config=dr.VARIANTS[base],
                               cohort='native', epochs=ft_epochs, device=device, code=code, parts=('heldout_family',),
                               meta=dict(meta, method='finetune', lr=ft_lr, calibrated_on=calibrate))
            if 'retrain' in methods:
                out = root / 'retrain' / f'n{n}_d{d}' / tag
                if not seed_done(out, seed) or smoke:
                    prepared = dr.prepare(retrain, 'native', model_config)
                    fresh, info, seconds = dr.fit_seed(retrain, cache, prepared, seed, epochs, device, **options)
                    write_seed(out, seed, retrain, fresh, info, seconds, name=f'{base} retrained', config=dr.VARIANTS[base],
                               cohort='native', epochs=epochs, device=device, code=code, parts=('validation', 'heldout_family'),
                               meta=dict(meta, method='retrain'))
    return adapt_summary(base, device, epochs, smoke, eval_groups, sizes, draws)


def adapt_summary(base, device='cuda', epochs=None, smoke=False, eval_groups=5, sizes=(1, 2, 4), draws=3):
    """AP, Brier and ECE on the evaluation groups per method and adaptation size (mean over seeds and draws), and the
    group bootstrap of each adapted ensemble against the zero-shot ensemble."""
    epochs = 1 if smoke else epochs or dr.EPOCHS['native']
    frame = experiment.load(dr.SAMPLES['native'], transfer=False)
    evaluation, plans = adaptation_plan(frame, eval_groups, sizes, 1 if smoke else draws)
    source, _, _ = adapt_frames(frame, evaluation, ())
    root = week10('native', smoke) / 'adapt' / base
    tag = run_tag(epochs, device)
    zero, _ = seed_mean(root / 'zero-shot' / tag)
    if zero is None:
        print('no finished source models yet')
        return None, None
    rows, boots = [], []
    row = mean_metrics(root / 'zero-shot' / tag, 'zero-shot', ('heldout_family',))
    rows.append(dict(method='zero-shot', size=0, draw=-1, **row))
    for method in ('recalibrate', 'finetune', 'retrain'):
        for n, d, _ in plans:
            folder = root / method / f'n{n}_d{d}'
            outs = sorted(folder.glob(f'*_e*_{device.split(":")[0]}')) if folder.exists() else []
            if not outs:
                continue
            row = mean_metrics(outs[0], method, ('heldout_family',))
            if row is None:
                continue
            rows.append(dict(method=method, size=n, draw=d, **row))
            preds, _ = seed_mean(outs[0])
            boots += bootstrap_rows(source, {'adapted': preds, 'zero-shot': zero}, [('adapted', 'zero-shot')],
                                    ['heldout_family'], method=method, size=n, draw=d)
    table, boot = pd.DataFrame(rows), pd.DataFrame(boots)
    save(table, root / 'adapt_runs.csv')
    save(boot, root / 'adapt_bootstrap.csv')
    cols = [c for c in table.columns if c.startswith('heldout_family_k') and not c.endswith('_sd')]
    by_size = table.groupby(['method', 'size'])[cols].mean().reset_index()
    save(by_size, root / 'adapt_summary.csv')
    print(by_size.round(3).to_string(index=False))
    if not boot.empty:
        print(boot.groupby(['method', 'size', 'draw']).sig.sum().unstack().to_string())
    return by_size, boot


# ------------------------------------------------------------------------------------------- 5. cohort transfer

def merge_cohorts(source, target, source_frame=None, target_frame=None, source_cache=None, target_cache=None):
    """One frame and one graph cache holding both cohorts. Source partitions are kept (they fit, select and
    calibrate); target rows get 'target:<partition>' so they are only scored. Refuses colliding run ids, a resource
    typed differently in the two cohorts and different static column sets (the static block would silently shift)."""
    fs = source_frame if source_frame is not None else experiment.load(dr.SAMPLES[source], transfer=False)
    ft = target_frame if target_frame is not None else experiment.load(dr.SAMPLES[target], transfer=False)
    overlap = set(fs.run_id) & set(ft.run_id)
    if overlap:
        raise ValueError(f'{len(overlap)} run ids appear in both cohorts, e.g. {sorted(overlap)[:3]}')
    cs, ct = exporter.feature_columns(fs.columns, STATIC_BLOCKS), exporter.feature_columns(ft.columns, STATIC_BLOCKS)
    if cs != ct:
        raise ValueError(f'static columns differ: only {source}: {sorted(set(cs) - set(ct))[:5]}, '
                         f'only {target}: {sorted(set(ct) - set(cs))[:5]}')
    ft = ft.assign(partition='target:' + ft.partition.astype(str))
    frame = pd.concat([fs.assign(group_id=source + ':' + fs.group_id.astype(str)),
                       ft.assign(group_id=target + ':' + ft.group_id.astype(str))], ignore_index=True, sort=False)
    frame['eligible'] = frame.eligible.astype(bool)
    cs_, ct_ = source_cache or dr.load_cache(source), target_cache or dr.load_cache(target)
    types = {}
    for entry in list(cs_['registry']) + list(ct_['registry']):
        if types.setdefault(entry['resource_id'], entry['resource_type']) != entry['resource_type']:
            raise ValueError(f'resource {entry["resource_id"]} has two types across the cohorts')
    registry = list({e['resource_id']: e for e in list(cs_['registry']) + list(ct_['registry'])}.values())
    cache = dict(cs_, graphs={**cs_['graphs'], **ct_['graphs']}, registry=registry)
    return frame, cache


def transfer(source, target, variants, seeds=dr.SEEDS, device='cuda', smoke=False, allow_dirty=False, epochs=None):
    """Train on ``source`` exactly as in week 9 (its own train, validation and calibration), score every target row.
    Compared on the target's test (and unseen-family) rows with the in-domain week-9 model of the same variant."""
    with_context = [v for v in variants if dr.VARIANTS[v].get('context')]
    if with_context:
        raise SystemExit(f'context tables are per cohort; transfer runs graph and static variants only: {with_context}')
    code = check_code(smoke, allow_dirty)
    epochs = 1 if smoke else epochs or dr.EPOCHS[source]
    seeds = seeds[:1] if smoke else seeds
    frame, cache = merge_cohorts(source, target)
    root = week10(target, smoke) / 'transfer' / f'from-{source}'
    for name in variants:
        train_seeds(frame, cache, f'{source}->{target}', name, dr.VARIANTS[name], root / name / run_tag(epochs, device),
                    seeds, epochs, device, code, smoke=smoke, meta=dict(experiment='transfer', source=source, target=target))
    xgboost_reference(frame, root / 'xgboost')
    return transfer_summary(source, target, variants, device, epochs, smoke)


def transfer_summary(source, target, variants, device='cuda', epochs=None, smoke=False):
    epochs = 1 if smoke else epochs or dr.EPOCHS[source]
    ft = experiment.load(dr.SAMPLES[target], transfer=False)
    parts = [p for p in ('test', 'heldout_family') if (ft.partition == p).any()]
    root = week10(target, smoke) / 'transfer' / f'from-{source}'
    in_domain = run_tag(dr.EPOCHS[target], device).split('_', 1)[1]
    rows, boots = [], []
    for name in variants + ['XGBoost B-full']:
        if name == 'XGBoost B-full':
            moved = pd.read_parquet(root / 'xgboost' / 'predictions.parquet') if (root / 'xgboost' / 'predictions.parquet').exists() else None
            home = week9_xgboost(target)
        else:
            moved, _ = seed_mean(root / name / run_tag(epochs, device))
            found = sorted((dr.OUT / target / 'runs' / name).glob(f'*_{in_domain}'))
            home = seed_mean(found[0])[0] if found else None
        for label, preds in (('transferred', moved), ('in-domain', home)):
            if preds is None:
                continue
            m = pd.DataFrame(experiment.evaluate(ft, preds, 'C', name, parts=tuple(parts)))
            m = m[(m.scores == 'projected') & m.partition.isin(parts)]
            row = dict(variant=name, training=label)
            for _, r in m.iterrows():
                row[f'{r.partition}_k{r.horizon}'] = r.ap
            rows.append(row)
        if moved is not None and home is not None:
            boots += bootstrap_rows(ft, {'transferred': moved, 'in-domain': home}, [('transferred', 'in-domain')],
                                    parts, variant_name=name)
    table, boot = pd.DataFrame(rows), pd.DataFrame(boots)
    if table.empty:
        print('no finished transfer runs yet')
        return table, boot
    save(table, root / 'transfer_summary.csv')
    save(boot, root / 'transfer_bootstrap.csv')
    print(table.round(3).to_string(index=False))
    if not boot.empty:
        print(codes(boot, by=('variant_name', 'partition')).to_string())
    return table, boot


# -------------------------------------------------------------- 6. tables only (Hassan's saved Qwen cohort)

def load_tables(samples):
    """features.parquet + labels.parquet of a cohort that may lack the split, family or group columns."""
    samples = Path(samples)
    features, labels = pd.read_parquet(samples / 'features.parquet'), pd.read_parquet(samples / 'labels.parquet')
    frame = features.merge(labels[KEYS + [c for c in labels.columns if c not in features.columns]], on=KEYS,
                           validate='one_to_one')
    if 'in_hassan_export' in frame.columns:
        frame['eligible'] = frame.eligible & frame.in_hassan_export
    frame['group_id'] = frame['group_id'] if 'group_id' in frame else frame.run_id
    frame['family'] = frame['family'] if 'family' in frame else 'all'
    frame['partition'] = 'target'
    return frame


def xgb_transfer(source, target_samples, name='qwen', out=None):
    """XGBoost B-full fitted on the source cohort exactly as in week 9 (train, Platt on its calibration partition,
    projection, validation-F1 threshold), then applied once to every eligible row of the target tables. The R-GCN
    needs the target's event logs for its graphs, so it cannot run on tables alone."""
    from sklearn.metrics import average_precision_score
    fs = experiment.load(dr.SAMPLES[source], transfer=False)  # sets experiment.CALIBRATION for this cohort
    ft = load_tables(target_samples)
    cols = exporter.feature_columns(fs.columns, STATIC_BLOCKS)
    missing = [c for c in cols if c not in ft.columns]
    if missing:
        raise ValueError(f'{len(missing)} static columns missing from the target tables, e.g. {missing[:5]}')
    target = ft[ft.eligible].copy()
    validation = fs[fs.eligible & (fs.partition == 'validation')].copy()
    for k in HORIZONS:
        scorer, _ = experiment.fit_horizon('XGBoost', cols, experiment.horizon_frame(fs, k))
        target[f'raw_{k}'] = scorer(target[cols].to_numpy(float))
        validation[f'raw_{k}'] = scorer(validation[cols].to_numpy(float))
    for block in (target, validation):
        projected = project(block[[f'raw_{k}' for k in HORIZONS]].to_numpy())
        for j, k in enumerate(HORIZONS):
            block[f'p_{k}'] = projected[:, j]
    rows = []
    for k in HORIZONS:
        val = experiment.horizon_frame(fs, k)
        val = val[val.partition == 'validation'][KEYS + ['y', 'w']].merge(validation[KEYS + [f'p_{k}']], on=KEYS)
        threshold = experiment.f1_threshold(val.y.to_numpy(), val[f'p_{k}'].to_numpy(), val.w.to_numpy())
        block = experiment.horizon_frame(ft, k)[KEYS + ['y', 'w', 'group_id']].merge(target[KEYS + [f'p_{k}']], on=KEYS)
        rows.append(dict(source=source, target=name, horizon=k, threshold_from='source validation (F1)',
                         **experiment.metrics(block, block[f'p_{k}'].to_numpy(), threshold),
                         ap_source_validation=float(average_precision_score(val.y, val[f'p_{k}'], sample_weight=val.w))))
    table = pd.DataFrame(rows)
    out = Path(out or dr.OUT / name / 'week10' / f'xgb-from-{source}')
    out.mkdir(parents=True, exist_ok=True)
    target[KEYS + [f'{c}_{k}' for c in ('p', 'raw') for k in HORIZONS]].to_parquet(out / 'predictions.parquet', index=False)
    save(table, out / 'metrics.csv')
    print(table[['horizon', 'rows', 'positives', 'ap', 'auroc', 'brier', 'ap_source_validation']].round(3).to_string(index=False))
    return table


# ------------------------------------------------------------------------------------------------------- summary

def summary(smoke=False):
    roots = sorted(dr.OUT.glob('*/week10-smoke' if smoke else '*/week10')) if dr.OUT.exists() else []
    for root in roots:
        for path in sorted(root.rglob('*.csv')):
            if path.name.startswith(('metrics_seed', 'plan')) or path.parent.name == 'xgboost':
                continue
            print(f'\n### {path.relative_to(dr.OUT)}')
            print(pd.read_csv(path).round(3).to_string(index=False, max_rows=60))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('against', 'lofo', 'grid', 'adapt', 'transfer', 'xgb-transfer', 'summary'))
    parser.add_argument('--cohort', choices=tuple(dr.SAMPLES), default='native')
    parser.add_argument('--variant', nargs='+', default=['L4-static', 'L4-flow', 'L4-flow-pool-static'],
                        choices=tuple(dr.VARIANTS))
    parser.add_argument('--base', choices=tuple(dr.VARIANTS), default='L4-flow')
    parser.add_argument('--configs', nargs='+', choices=tuple(GRID), default=list(GRID))
    parser.add_argument('--reference', choices=tuple(dr.VARIANTS), default='L4')
    parser.add_argument('--families', nargs='+')
    parser.add_argument('--source', choices=tuple(dr.SAMPLES), default='scripted')
    parser.add_argument('--target', choices=tuple(dr.SAMPLES), default='native')
    parser.add_argument('--target-samples', type=Path, help='xgb-transfer: folder with features/labels parquet')
    parser.add_argument('--name', default='qwen', help='xgb-transfer: name of the target cohort')
    parser.add_argument('--seeds', type=int, nargs='+')
    parser.add_argument('--sizes', type=int, nargs='+', default=[1, 2, 4], help='adapt: adaptation groups')
    parser.add_argument('--draws', type=int, default=3)
    parser.add_argument('--ft-epochs', type=int, default=10)
    parser.add_argument('--ft-lr', type=float, default=1e-3)
    parser.add_argument('--device', default='cuda')
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--epochs', type=int)
    parser.add_argument('--smoke', action='store_true', help='1 epoch, 1 seed, into week10-smoke/: checks code paths')
    parser.add_argument('--allow-dirty', action='store_true')
    parser.add_argument('--summary-only', action='store_true', help='rebuild the summary from finished seeds')
    args = parser.parse_args()
    import torch
    torch.set_num_threads(args.threads)
    common = dict(device=args.device, smoke=args.smoke, epochs=args.epochs)
    train = dict(common, allow_dirty=args.allow_dirty)
    if args.command == 'against':
        against(args.cohort, args.reference, **common)
    elif args.command == 'lofo':
        if args.summary_only:
            lofo_summary(args.variant, args.device, args.epochs, args.smoke, args.families)
        else:
            lofo(args.variant, tuple(args.seeds or dr.SEEDS), families=args.families, **train)
    elif args.command == 'grid':
        if args.summary_only:
            grid_summary(args.cohort, args.base, tuple(args.configs), args.device, args.epochs, args.smoke)
        else:
            grid(args.cohort, args.base, tuple(args.configs), tuple(args.seeds or dr.SEEDS), **train)
    elif args.command == 'adapt':
        if args.summary_only:
            adapt_summary(args.base, args.device, args.epochs, args.smoke, sizes=tuple(args.sizes), draws=args.draws)
        else:
            adapt(args.base, tuple(args.seeds or (7, 8, 9)), tuple(args.sizes), args.draws, ft_epochs=args.ft_epochs,
                  ft_lr=args.ft_lr, **train)
    elif args.command == 'transfer':
        if args.summary_only:
            transfer_summary(args.source, args.target, args.variant, args.device, args.epochs, args.smoke)
        else:
            transfer(args.source, args.target, args.variant, tuple(args.seeds or dr.SEEDS), **train)
    elif args.command == 'xgb-transfer':
        if not args.target_samples:
            raise SystemExit('--target-samples is required')
        xgb_transfer(args.source, args.target_samples, args.name)
    else:
        summary(args.smoke)


if __name__ == '__main__':
    main()
