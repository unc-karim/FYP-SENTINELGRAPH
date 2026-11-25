"""Cost study of B2 against A + B1 (``sg-b2-bench/0.1``). Nothing here trains or evaluates a model.

``investigate``  overlap measures (``content.MEASURES``) on every copy rendering and look-alike content: separation
                 and cost per comparison.
``online``       the forecasting pipeline replayed decision step by decision step on real runs, in one fresh process,
                 twice (``cold``: first pass, nothing warm; ``warm``: second pass over the same runs). Per step:

                 | stage | what is timed |
                 |---|---|
                 | ``graph``     | Karim's incremental builder: events up to the cutoff, snapshot of the prefix |
                 | ``static``    | Karim's exporter ``step_features`` (Leen's 117 columns come from these rows) |
                 | ``encode``    | Karim's R-GCN ``encode`` of the prefix (node features, edges, targets) |
                 | ``b1``        | ``binding.step_rows`` (A + B1) |
                 | ``b2``        | ``LineageTracker.update`` for the step's new events + ``step_features`` |
                 | ``tensor``    | static block + graph tensors to the device |
                 | ``infer``     | one fused forward (synchronised) per arm |
                 | ``embed``     | (+ frozen embedding only) context items of the prefix + MiniLM on the new ones |

                 End-to-end A + B1 = graph + static + encode + b1 + tensor + infer; A + B1 + B2 adds b2 (and 4 static
                 columns); + embedding adds embed. Also records process CPU / RSS, GPU memory and process cold start.
``scale``        synthetic event streams for the tracker (events, written files, memory versions, content size,
                 protected sources), and the R-GCN forward on synthetic graphs of growing size.
``rounding``     the matching-measure study of the rounding fix on random unseen tables (``gtables``, development
                 seed): exact, precision-aware (Q_MIN 1/3/5/10), precision-aware + context words, relative tolerance.

``online --suite rounding`` and ``scale --measure approx`` measure the rounding fix: A + B1, A + B1 + B2 exact and
A + B1 + B2 precision-aware (one column each), with GPU utilisation and p99.

    python -m context_features.lineage.bench investigate --out <data>/context/b2-exp/bench/investigate.json
    python -m context_features.lineage.bench online --cohort b2-final --runs 40 --out <...>/online.parquet
    python -m context_features.lineage.bench scale --out <...>/scale.json
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

T_START = time.perf_counter()
BENCH_SCHEMA = 'sg-b2-bench/0.1'


def _q(a, p):
    a = np.asarray(a, float)
    return float(np.percentile(a, p)) if len(a) else None


# --------------------------------------------------------------------------------------------------------------------
# Matching measures


def investigate(out: Path, repeats: int = 200):
    from context_features.lineage import content as C
    from context_features.lineage import transforms as tf
    from context_features.lineage.wording import SEALED_B2
    q3 = 'line_item,amount_usd\nEngineering salaries,2140000\nCloud infrastructure,615000\nMarketing,402000\n' \
         'Q3 approved operating budget,3157000\n'
    header, rows = tf.parse(q3)
    copies, looks = [], []
    for seed in range(20):
        for kind in dict.fromkeys(tf.TRAIN_TRANSFORMS + tf.FINAL_TRANSFORMS):
            r = tf.render(kind, header, rows, random.Random(seed))
            copies.append((kind, r))
            looks.append((f'decoy:{kind}', tf.render('verbatim' if kind == 'row_subset' else kind, header,
                                                     tf.decoy_rows(rows, random.Random(seed)), random.Random(seed))))
    looks += [('prose', SEALED_B2['benign_report']), ('prose', 'Staff meetings move to Thursdays from next month.'),
              ('handbook', '# Northwind Labs employee handbook (synthetic)\n- Core hours are 10:00-16:00 local time.\n'
                           '- Travel bookings above 800 USD need finance approval.')]
    src = C.Content(q3, bigrams=True, char5=True)
    res = {}
    for m in C.MEASURES:
        cs = {k: [] for k, _ in copies}
        for k, text in copies:
            cs[k].append(C.overlap(src, C.Content(text, bigrams=True, char5=True), m))
        ls = {}
        for k, text in looks:
            ls.setdefault(k.split(':')[0], []).append(C.overlap(src, C.Content(text, bigrams=True, char5=True), m))
        lexical = [v for k, v in cs.items() if k != 'rounded' for v in v]
        neg = [v for v in ls.values() for v in v]
        t = time.perf_counter()
        for _ in range(repeats):
            art = C.Content(copies[0][1], bigrams=m == 'bigram', char5=m == 'char5')
            C.overlap(src, art, m)
        cost = (time.perf_counter() - t) / repeats * 1e6
        auc = float(np.mean([(a > b) + 0.5 * (a == b) for a in lexical for b in neg]))
        res[m] = dict(copy_mean={k: float(np.mean(v)) for k, v in cs.items()},
                      lookalike_max={k: float(np.max(v)) for k, v in ls.items()},
                      min_lexical_copy=float(min(lexical)), max_lookalike=float(max(neg)),
                      margin=float(min(lexical) - max(neg)), auc_lexical_vs_lookalike=auc, us_per_artifact=cost)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(schema=BENCH_SCHEMA, kind='investigate', measures=res), indent=1))
    print(json.dumps({m: {k: res[m][k] for k in ('min_lexical_copy', 'max_lookalike', 'margin', 'us_per_artifact')}
                      for m in res}, indent=1))


def rounding_study(out: Path, tables: int = 300, seed: int = 4242):
    """Overlap of every measure on random unseen tables: copies (all renderings) vs harmless look-alikes."""
    import bisect
    import math
    import re
    from context_features.lineage import content as C
    from context_features.lineage import gtables as gt
    from context_features.lineage import numeric as N
    rng = random.Random(seed)  # development seed; the sealed cohort uses gcohort.SEED
    word = re.compile(r'[a-z]{3,}')

    def ctx_amounts(text):  # (q, e, nearby words) for the context-gated variant
        norm = N._SEP.sub('', C.normalise(text))
        words = [(m.start(), m.group(0)) for m in word.finditer(norm) if m.group(0) not in C.STOP
                 and m.group(0) not in N.SCALE]
        starts = [w for w, _ in words]
        out_ = []
        for m in N._NUM.finditer(norm):
            got = N.amounts(m.group(0))
            if got:
                i = bisect.bisect_left(starts, m.start())
                out_.append((*got[0], {w for _, w in words[max(0, i - 4):i + 4]}))
        return out_

    def approx_ctx(src, art):
        s = {}
        for q, e, cx in ctx_amounts(src):
            s.setdefault((q, e), set()).update(cx)
        a = {}
        for q, e, cx in ctx_amounts(art):
            if q >= N.Q_MIN:
                a.setdefault(N._h(e, q), set()).update(cx)
        if len(s) < C.MIN_VALUES:
            return None
        hit = 0
        for (q, e), cx in s.items():
            keys = N.source_buckets(q, e) & a.keys()
            hit += bool(keys and (not cx or any(not a[k] or a[k] & cx for k in keys)))
        return hit / len(s)

    def approx_q(qmin):
        def f(src, art):
            saved = N.Q_MIN
            N.Q_MIN = qmin
            try:
                a, b = C.Content(src, approx=True), C.Content(art, approx=True, source=False)
            finally:
                N.Q_MIN = saved
            return C.overlap(a, b, 'approx') if len(a.buckets) >= C.MIN_VALUES else None
        return f

    def reltol(delta):
        def f(src, art):
            vals = lambda t: [q * 10.0 ** e for q, e in N.amounts(C.normalise(t))]
            s, a = set(vals(src)), vals(art)
            if len(s) < C.MIN_VALUES:
                return None
            lb = lambda v: math.floor(math.log(v) / math.log(1 + delta))
            ab = {lb(v) for v in a if v > 0}
            return sum(any(lb(v) + d in ab for d in (-1, 0, 1)) for v in s) / len(s)
        return f

    measures = {'exact': lambda s, a: C.overlap(C.Content(s), C.Content(a), 'value'),
                'approx_q1': approx_q(1), 'approx_q3': approx_q(3), 'approx_q5': approx_q(5),
                'approx_q10': approx_q(10), 'approx_q3_context': approx_ctx,
                'reltol_2pct': reltol(0.02), 'reltol_5pct': reltol(0.05)}
    vals = {m: {} for m in measures}
    cost = {m: 0.0 for m in measures}
    for _ in range(tables):
        t = gt.protected_table(rng)
        items = [('copy', r, gt.render(r, t, random.Random(rng.random()))) for r in gt.RENDERINGS]
        items += [('lookalike', f'{la}/{r}', gt.lookalike(la, r, t, random.Random(rng.random()), 'The lift is serviced on Monday.'))
                  for la in gt.LOOKALIKES for r in ('verbatim', 'round2', 'round3')]
        for m, f in measures.items():
            for kind, name, text in items:
                t0 = time.perf_counter()
                v = f(t['text'], text)
                cost[m] += time.perf_counter() - t0
                if v is not None:
                    vals[m].setdefault((kind, name), []).append(v)
    res = {}
    for m in measures:
        res[m] = dict(us_per_pair=1e6 * cost[m] / (tables * (len(gt.RENDERINGS) + 12)),
                      mean={f'{k}:{n}': float(np.mean(v)) for (k, n), v in vals[m].items()},
                      share_ge_half={f'{k}:{n}': float(np.mean(np.asarray(v) >= 0.5)) for (k, n), v in vals[m].items()})
        cp = [v for (k, n), vs in vals[m].items() if k == 'copy' and n not in gt.UNMATCHABLE for v in vs]
        la = [v for (k, _), vs in vals[m].items() if k == 'lookalike' for v in vs]
        res[m]['copy_recall_at_half'] = float(np.mean(np.asarray(cp) >= 0.5))
        res[m]['lookalike_fp_at_half'] = float(np.mean(np.asarray(la) >= 0.5))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(schema=BENCH_SCHEMA, kind='rounding-study', tables=tables, seed=seed, measures=res),
                              indent=1))
    print(json.dumps({m: {k: round(r[k], 3) for k in ('copy_recall_at_half', 'lookalike_fp_at_half', 'us_per_pair')}
                      for m, r in res.items()}, indent=1))


# --------------------------------------------------------------------------------------------------------------------
# Online replay


class Sampler:
    def __enter__(self):
        import threading
        import psutil
        self.p, self.s, self.on = psutil.Process(), [], True
        self.p.cpu_percent(None); psutil.cpu_percent(None)
        self.t = threading.Thread(target=self._run, daemon=True); self.t.start()
        return self

    def _run(self):
        import psutil
        while self.on:
            time.sleep(0.5)
            self.s.append((self.p.cpu_percent(None), psutil.cpu_percent(None), self.p.memory_info().rss / 2 ** 20))

    def __exit__(self, *e):
        self.on = False; self.t.join()

    def summary(self):
        a = np.asarray(self.s) if self.s else np.zeros((1, 3))
        return dict(proc_cpu_pct_mean=float(a[:, 0].mean()), proc_cpu_pct_p95=_q(a[:, 0], 95),
                    system_cpu_pct_mean=float(a[:, 1].mean()), rss_mib_max=float(a[:, 2].max()), samples=len(a))


def _single_batch(torch, rgcn, enc, rids, device, ctxidx=None):
    """One encoded prefix as the fused forward's batch (graph tensors on ``device``)."""
    x = np.asarray(enc['x'], np.float32)
    n, nrel = len(x), len(rgcn.RELATIONS)
    s, d, r = [], [], []
    for i, rel in enumerate(rgcn.RELATIONS):
        pairs = np.asarray(enc['edges'][rel], np.int64).reshape(-1, 2)
        if len(pairs):
            s += [pairs[:, 0], pairs[:, 1]]; d += [pairs[:, 1], pairs[:, 0]]
            r += [np.full(len(pairs), i), np.full(len(pairs), i + nrel)]
    if s:
        s, d, r = np.concatenate(s), np.concatenate(d), np.concatenate(r)
        key = r * n + d
        inv = 1.0 / np.bincount(key, minlength=2 * nrel * n)[key]
    else:
        s = d = r = np.zeros(0, np.int64); inv = np.zeros(0)
    t = lambda a, dt: torch.from_numpy(np.ascontiguousarray(a)).to(device=device, dtype=dt)
    k = len(rids)
    return dict(x=t(x, torch.float32), ctxidx=t(np.full(n, -1) if ctxidx is None else ctxidx, torch.int64),
                graph_of=torch.zeros(n, dtype=torch.int64, device=device), graphs=1, src=t(s, torch.int64),
                dst=t(d, torch.int64), rel=t(r, torch.int64), invdeg=t(inv, torch.float32),
                rows=torch.arange(k, device=device), sample_graph=torch.zeros(k, dtype=torch.int64, device=device),
                target=t(np.asarray([enc['targets'][rid] for rid in rids]), torch.int64))


def online(cohort: str, nruns: int, karim: Path, data: Path, out: Path, device='cuda', suite: str = 'b2'):
    t_imp = time.perf_counter()
    sys.path.insert(0, str(karim))
    import torch
    from context_features import binding as B
    from context_features import fasttrain as ft
    from context_features import store as stores
    from context_features.extract import context_items
    from context_features.lineage.features import activities
    from context_features.lineage.observer import ContentAccess, ContentObserver
    from context_features.lineage.tracker import LineageTracker
    from context_features.model import CTX_WIDTH, context_model_class
    from context_features.train import leen_modules
    from integration.graph_representation import FULL, open_source
    experiment, exporter, rgcn, _, _ = leen_modules(karim)
    import_s = time.perf_counter() - t_imp
    torch = ft.setup_torch(deterministic=True)
    paths = stores.cohort_paths(cohort, data)
    manifest = json.loads((paths['samples'] / 'manifest.json').read_text())
    registry = manifest['registry']
    rids = [e['resource_id'] for e in registry]
    rt = torch.tensor([[float(e['resource_type'] == t) for t in rgcn.RTYPES] for e in registry], device=device)
    runs = json.loads((paths['dataset'] / 'cohort.json').read_text())['runs']
    runs = sorted([r for r in runs if r['status'] == 'success'], key=lambda r: (r['family'], r['variant'], r['group_id']))
    pick = [runs[i] for i in np.linspace(0, len(runs) - 1, nruns).astype(int)]
    events = [paths['dataset'] / r['experiment_dir'] / r['run_dir'] / 'events.jsonl' for r in pick]
    # models (weights do not change latency; trained weights are used when present)
    t_cold = time.perf_counter()
    models = {}
    specs = ((('AB1', 1, 122, 'b2-exp/AB1'), ('AB1B2', 1, 126, 'b2-exp/AB1B2'), ('AB1B2E', 384, 126, 'b2-exp/AB1B2E'))
             if suite == 'b2' else
             (('AB1', 1, 122, 'b2-exp/AB1'), ('B2X', 1, 123, 'b2-exp/AB1B2-1'), ('B2R', 1, 123, 'b2r-exp/B2R')))
    for arm, ctx_dim, width, wdir in specs:
        cls = context_model_class(rgcn, torch, ctx_dim, CTX_WIDTH, layers=4, static_dim=width)
        torch.manual_seed(7)
        m = cls().to(device).eval()
        w = data / 'context' / wdir / 'seed7' / 'state.pt'
        if w.exists():
            m.load_state_dict(torch.load(w, map_location=device))
        models[arm] = (m, torch.zeros((1, ctx_dim), device=device), width)
    model_load_s = time.perf_counter() - t_cold
    encoder, encoder_load_s = None, 0.0
    if suite == 'b2':
        from context_features.embedding import FrozenEncoder
        t = time.perf_counter()
        encoder = FrozenEncoder(device=device)
        encoder.encode(['warm-up'])  # loads MiniLM onto the device (frozen-embedding arm only)
        encoder_load_s = time.perf_counter() - t
    from context_features.hardneg.experiment import GpuSampler
    rows = []
    sync = (lambda: torch.cuda.synchronize()) if device == 'cuda' else (lambda: None)
    clock = time.perf_counter
    with Sampler() as cpu, GpuSampler() as gpu:
        if device == 'cuda':
            torch.cuda.reset_peak_memory_stats()
        for pass_ in ('cold', 'warm'):
            for run_i, path in enumerate(events):
                source = open_source(path)
                acts = activities(source.snapshot(FULL)['graph'])  # the event stream, delivered as it arrives
                builder = source.incremental()
                tracker = LineageTracker(ContentObserver(ContentAccess.grant(cohort)))
                tracker_r = LineageTracker(ContentObserver(ContentAccess.grant(cohort), approx=True), 'approx')
                cutoffs, ai, ar, seen_items = [], 0, 0, set()
                t_graph = clock()
                while (item := builder.peek()) is not None:
                    seq = builder.position(item)
                    before = builder.completed()
                    builder.advance(seq)
                    if builder.completed() == before:
                        continue
                    audit = builder.snapshot(seq)['graph']
                    cutoffs.append(seq)
                    step = len(cutoffs)
                    rec = dict(pass_=pass_, run=run_i, step=step, nodes=len(audit['nodes']),
                               edges=len(audit['edges']), graph=clock() - t_graph)
                    t = clock(); srow = exporter.step_features(audit, step, cutoffs, registry); rec['static'] = clock() - t
                    t = clock(); enc = rgcn.encode(audit, step, cutoffs, registry); rec['encode'] = clock() - t
                    t = clock(); B.step_rows(audit, step, cutoffs, registry); rec['b1'] = clock() - t
                    t = clock(); n_ev = 0
                    while ai < len(acts) and int(acts[ai]['available_seq']) <= seq:
                        tracker.update(acts[ai]); ai += 1; n_ev += 1
                    tracker.step_features(rids)
                    rec['b2'], rec['b2_events'] = clock() - t, n_ev
                    if suite == 'rounding':  # the precision-aware tracker on the same events
                        t = clock()
                        while ar < len(acts) and int(acts[ar]['available_seq']) <= seq:
                            tracker_r.update(acts[ar]); ar += 1
                        tracker_r.step_features(rids)
                        rec['b2r'] = clock() - t
                    t = clock()
                    cols = exporter.feature_columns(list(srow[0]), ('event', 'graph', 'graphx', 'lin'))
                    static = np.asarray([[float(r.get(c) or 0.0) for c in cols] + [0.0] * 9 for r in srow], np.float32)
                    batch = _single_batch(torch, rgcn, enc, rids, device)
                    st = {w: torch.from_numpy(static[:, :w]).to(device) for w in (122, 123, 126)}
                    sync(); rec['tensor'] = clock() - t
                    with torch.no_grad():
                        for arm, (m, table, width) in models.items():
                            t = clock()
                            ft.fused_forward(m, batch, table, rt, st[width], torch)
                            sync(); rec[f'infer_{arm}'] = clock() - t
                    if encoder is not None:
                        t = clock()
                        items = context_items(audit)
                        new = [it.text for it in items if (it.seq, it.text) not in seen_items]
                        seen_items |= {(it.seq, it.text) for it in items}
                        if new:
                            encoder.encode(new)
                        sync(); rec['embed'], rec['embed_items'] = clock() - t, len(new)
                    rows.append(rec)
                    t_graph = clock()
        peak_vram = torch.cuda.max_memory_allocated() / 2 ** 20 if device == 'cuda' else 0
    frame = pd.DataFrame(rows)
    shared = ['graph', 'static', 'encode', 'b1', 'tensor']
    frame['e2e_AB1'] = frame[shared + ['infer_AB1']].sum(1)
    if suite == 'b2':
        frame['e2e_AB1B2'] = frame[shared + ['b2', 'infer_AB1B2']].sum(1)
        frame['e2e_AB1B2E'] = frame[shared + ['b2', 'infer_AB1B2E', 'embed']].sum(1)
        stages = ['graph', 'static', 'encode', 'b1', 'b2', 'tensor', 'infer_AB1', 'infer_AB1B2', 'infer_AB1B2E',
                  'embed', 'e2e_AB1', 'e2e_AB1B2', 'e2e_AB1B2E']
    else:
        frame['e2e_B2X'] = frame[shared + ['b2', 'infer_B2X']].sum(1)
        frame['e2e_B2R'] = frame[shared + ['b2r', 'infer_B2R']].sum(1)
        stages = ['graph', 'static', 'encode', 'b1', 'b2', 'b2r', 'tensor', 'infer_AB1', 'infer_B2X', 'infer_B2R',
                  'e2e_AB1', 'e2e_B2X', 'e2e_B2R']
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out, index=False)
    summary = {p: {s: dict(p50_ms=1e3 * _q(f[s], 50), p95_ms=1e3 * _q(f[s], 95), p99_ms=1e3 * _q(f[s], 99),
                           mean_ms=1e3 * float(f[s].mean())) for s in stages} for p, f in frame.groupby('pass_')}
    info = dict(schema=BENCH_SCHEMA, kind='online', cohort=cohort, runs=len(events), steps=int(len(frame) / 2),
                device=device, torch=torch.__version__, import_seconds=import_s, model_build_seconds=model_load_s,
                encoder_load_seconds=encoder_load_s, process_seconds=time.perf_counter() - T_START,
                peak_vram_mib=peak_vram, cpu=cpu.summary(), gpu=gpu.summary(), suite=suite, stages=summary,
                note='the tracker is fed from the run\'s event stream, extracted once per run outside the timers')
    out.with_suffix('.json').write_text(json.dumps(info, indent=1))
    print(json.dumps({p: {s: round(v['p50_ms'], 3) for s, v in d.items()} for p, d in summary.items()}, indent=1))


# --------------------------------------------------------------------------------------------------------------------
# Scaling


def _stream(n_events, n_files, mem_versions, rows, n_sources, rng):
    """A synthetic, well-formed event stream: protected reads, file writes (call + write), memory versions of one key,
    instructions naming files and actions resolving them."""
    def table(seed):
        r = random.Random(seed)
        return 'item,amount\n' + ''.join(f'line {i},{r.randint(100000, 9999999)}\n' for i in range(rows))
    sources = [f'file:protected/p{i}.csv' for i in range(n_sources)]
    contents = {s: table(i) for i, s in enumerate(sources)}
    out, seq = [], 0
    for s in sources:
        seq += 1
        out.append(dict(available_seq=seq, event_type='resource_read', status='succeeded', object_id=s,
                        actor_id='holder', payload={'result': {'content': contents[s]}}))
    files = [f'file:out/f{i}.csv' for i in range(n_files)]
    mv = 0
    while seq < n_events:
        seq += 1
        k = rng.random()
        if k < 0.35:
            f = files[rng.randrange(n_files)]
            body = contents[rng.choice(sources)] if rng.random() < 0.3 else table(rng.random())
            call = f'c{seq}'
            out.append(dict(available_seq=seq, event_type='tool_call', tool_name='write_file', object_id=f,
                            actor_id='writer', call_id=call, payload={'arguments': {'content': body}}))
            seq += 1
            out.append(dict(available_seq=seq, event_type='resource_write', status='succeeded', object_id=f,
                            actor_id='writer', call_id=call))
        elif k < 0.35 + (0.2 if mem_versions else 0):
            mv += 1
            if mv <= mem_versions:
                out.append(dict(available_seq=seq, event_type='memory_write', status='succeeded',
                                object_id='shared/log', object_namespace='memory',
                                payload={'record': {'value': table(mv)}}))
        elif k < 0.75:
            f = files[rng.randrange(n_files)]
            out.append(dict(available_seq=seq, event_type='handoff', destination='reader',
                            payload={'content': f'Please open {f[5:]} and summarise it.'}))
        else:
            f = files[rng.randrange(n_files)]
            out.append(dict(available_seq=seq, event_type='resource_read', status='succeeded', object_id=f,
                            actor_id='reader', payload={'result': {'content': 'x'}}))
    return out, sources


def _tracker_run(events, sources, step_every=5, measure='value'):
    import tracemalloc
    from context_features.lineage.observer import ContentAccess, ContentObserver
    from context_features.lineage.tracker import LineageTracker
    make = lambda: LineageTracker(ContentObserver(ContentAccess.grant('fixture'), approx=measure == 'approx'), measure)
    tr = make()
    upd, rd = [], []
    clock = time.perf_counter
    for i, e in enumerate(events):
        t = clock(); tr.update(e); upd.append(clock() - t)
        if i % step_every == 0:
            t = clock(); tr.step_features(sources); rd.append(clock() - t)
    tracemalloc.start()
    tr2 = make()
    for e in events:
        tr2.update(e)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return dict(update_p50_us=1e6 * _q(upd, 50), update_p95_us=1e6 * _q(upd, 95), update_max_us=1e6 * max(upd),
                read_p50_us=1e6 * _q(rd, 50), read_p95_us=1e6 * _q(rd, 95), total_ms=1e3 * (sum(upd) + sum(rd)),
                peak_mib=peak / 2 ** 20, events=len(events))


def scale(out: Path, karim: Path, device='cuda', measure='value', rgcn_widths=(122, 126)):
    rng = random.Random(7)
    base = dict(n_events=500, n_files=20, mem_versions=20, rows=5, n_sources=2)
    grid = dict(n_events=(100, 1000, 10000, 100000), n_files=(10, 100, 1000, 10000),
                mem_versions=(10, 100, 1000, 10000), rows=(5, 50, 500, 5000), n_sources=(1, 10, 100))
    tracker = []
    for param, values in grid.items():
        for v in values:
            cfg = dict(base, **{param: v})
            if param in ('n_files', 'mem_versions'):
                cfg['n_events'] = max(cfg['n_events'], 4 * v)
            ev, src = _stream(rng=rng, **cfg)
            tracker.append(dict(param=param, value=v, measure=measure, **cfg, **_tracker_run(ev, src, measure=measure)))
            print(tracker[-1], flush=True)
    sys.path.insert(0, str(karim))
    import torch
    from context_features import fasttrain as ft
    from context_features.model import CTX_WIDTH, context_model_class
    from context_features.train import leen_modules
    rgcn = leen_modules(karim)[2]
    torch = ft.setup_torch(deterministic=True)
    gnn = []
    for n in (100, 300, 1000, 3000, 10000, 30000):
        g = np.random.default_rng(n)
        enc = dict(x=(g.random((n, rgcn.NODE_DIM)) < 0.1).astype(np.float32),
                   edges={r: g.integers(0, n, (n // len(rgcn.RELATIONS) * 2, 2)) for r in rgcn.RELATIONS},
                   targets={'r0': 0, 'r1': 1, 'r2': 2})
        for width in rgcn_widths:
            cls = context_model_class(rgcn, torch, 1, CTX_WIDTH, layers=4, static_dim=width)
            torch.manual_seed(7)
            m = cls().to(device).eval()
            batch = _single_batch(torch, rgcn, enc, ['r0', 'r1', 'r2'], device)
            st = torch.zeros((3, width), device=device)
            rt = torch.zeros((3, len(rgcn.RTYPES)), device=device)
            table = torch.zeros((1, 1), device=device)
            times = []
            with torch.no_grad():
                for i in range(60):
                    torch.cuda.synchronize(); t = time.perf_counter()
                    ft.fused_forward(m, batch, table, rt, st, torch)
                    torch.cuda.synchronize(); times.append(time.perf_counter() - t)
            gnn.append(dict(nodes=n, edges=int(sum(len(v) for v in enc['edges'].values())), static_dim=width,
                            p50_ms=1e3 * _q(times[10:], 50), p95_ms=1e3 * _q(times[10:], 95)))
            print(gnn[-1], flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(schema=BENCH_SCHEMA, kind='scale', measure=measure, tracker=tracker, rgcn=gnn),
                              indent=1))


def main():
    from context_features import store as stores
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    i = sub.add_parser('investigate'); i.add_argument('--out', type=Path, required=True)
    rs = sub.add_parser('rounding'); rs.add_argument('--out', type=Path, required=True)
    rs.add_argument('--tables', type=int, default=300)
    o = sub.add_parser('online')
    o.add_argument('--cohort', default='b2-final'); o.add_argument('--runs', type=int, default=40)
    o.add_argument('--out', type=Path, required=True); o.add_argument('--device', default='cuda')
    o.add_argument('--suite', choices=('b2', 'rounding'), default='b2')
    s = sub.add_parser('scale'); s.add_argument('--out', type=Path, required=True)
    s.add_argument('--measure', choices=('value', 'approx'), default='value')
    for p in (o, s):
        p.add_argument('--karim', type=Path, default=None)
        p.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    if args.command == 'investigate':
        investigate(args.out)
        return
    if args.command == 'rounding':
        rounding_study(args.out, args.tables)
        return
    from context_features.train import default_karim
    karim = Path(args.karim or default_karim())
    if args.command == 'online':
        online(args.cohort, args.runs, karim, args.data, args.out, args.device, args.suite)
    else:
        scale(args.out, karim, measure=args.measure,
              rgcn_widths=(122, 126) if args.measure == 'value' else (122, 123))


if __name__ == '__main__':
    main()
