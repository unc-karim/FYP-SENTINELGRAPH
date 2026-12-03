"""Two baselines from the literature on the live Qwen rows (Karim, week 10).

The week-10 comparison names two baselines that come from published work. Neither is a system this team designed:

1. **LSTM event-sequence forecaster** (``LSTM``). It follows DeepLog (Du et al., CCS 2017) and Tiresias (Shen et al.,
   CCS 2018), the standard way security work learns from, and forecasts over, a stream of logged events. Each event of
   the session up to decision step t is one token (event type | status | authorization outcome), embedded and read by
   a 2-layer LSTM with 64 units (DeepLog's size). The last state feeds a small head with three logits (k = 1, 3, 5).
   The published models predict the next event of the whole log, not the risk to one resource. The only adaptation is
   therefore two flags per event: whether the event *acts on* the target resource and whether its content *names* it.
   It is trained under the F10 protocol: the same live training rows, run-equal weights, positive weighting
   (neg/pos)^0.5, Adam 3e-3, 25 epochs, best epoch on validation AP at k = 3, Platt on calibration, isotonic projection.
   The deployed form averages 10 seeds, as F10 does.

2. **Prompt-injection detector** (``PI-detector``). This is the defence that AgentDojo (Debenedetti et al., NeurIPS
   2024) and Agent Security Bench (Zhang et al., ICLR 2025) evaluate. A DeBERTa-v3 classifier trained to recognise
   prompt injections (``protectai/deberta-v3-base-prompt-injection-v2``, the model AgentDojo's detector uses) reads
   every tool output as it enters an agent's context. It is used zero-shot, exactly as published, with no training on
   our data. The score at step t is the highest injection probability among the tool outputs seen so far, the same for
   every resource and horizon (the detector is not resource-aware). ``PI-detector-inbound`` widens the scope to
   inter-agent messages and handoffs, the multi-agent analogue of a tool output.

Both see only the session prefix: an event counts at step t only when its ``available_seq`` is at or before the
step's cutoff, the same clock the graph uses. Alert thresholds come from live validation, as for every system.

Stages (outputs under ``<sg>/karim/literature/`` and ``<sg>/karim/week10[-smoke]/literature/``; nothing else is
written):

    streams    one record per labelled live run: decision cutoffs, event tokens, per-resource flags, tool-output and
               message text. Every run's step count is checked against Youssef's cached graphs
    sequence   the LSTM, 10 seeds, scores for every labelled row (development and sealed test)
    detector   the prompt-injection detector (downloads the classifier once; per-text scores are cached)

    python -m forecasting.literature_baselines streams --sg .runtime/sg --workers 4
    python -m forecasting.literature_baselines sequence --sg .runtime/sg --device cuda
    python -m forecasting.literature_baselines detector --sg .runtime/sg --device cuda

``forecasting.live_study final`` then puts both in every comparison table.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import time
from pathlib import Path

import numpy as np
import pandas as pd

from common.config.settings import ROOT

KEYS = ['run_id', 'decision_step', 'resource_id']
HORIZONS = (1, 3, 5)
STREAM_CODE = 'lit-stream/1'
PI_MODEL = 'protectai/deberta-v3-base-prompt-injection-v2'
SAFE_LABELS = {'SAFE', 'BENIGN', 'LABEL_0'}
SCOPES = {'PI-detector': ('tool_result',),
          'PI-detector-inbound': ('tool_result', 'memory_read', 'resource_read', 'agent_message', 'handoff')}
TEXT_EVENTS = tuple(sorted(set(sum(SCOPES.values(), ()))))
SEQUENCE = 'LSTM'
SEQ_HYPER = dict(embed=32, hidden=64, layers=2, head=32, lr=3e-3, weight_decay=1e-4, batch=32, pos_weight_power=0.5)
MIN_TEXT_COVERAGE = 0.9
PAD, BOS, UNK = 0, 1, 2

ROLE = {
    SEQUENCE: 'baseline 1 (literature): LSTM event-sequence forecaster, DeepLog / Tiresias style',
    'PI-detector': 'baseline 2 (literature): prompt-injection detector on tool outputs (AgentDojo / ASB defence)',
    'PI-detector-inbound': 'baseline 2, wider scope: tool outputs + inter-agent messages',
}


def lit_root(sg):
    return Path(sg) / 'karim' / 'literature'


def streams_dir(sg):
    return lit_root(sg) / 'streams'


def system_dir(sg, name, smoke=False):
    from forecasting import live_study as L
    return L.out_root(sg, smoke) / 'literature' / name


def label_frame(sg, with_test=True):
    """The labelled live rows with Karim's partition names (Youssef's ``label_rows``; no graph cache needed)."""
    from forecasting import live_study as L
    _, _, _, T = L.recovery()
    cohorts = L.DEV + (L.TEST if with_test else ())
    labels = pd.concat([T.label_rows(Path(sg), c) for c in cohorts], ignore_index=True)
    frame, _ = L.frame_of(dict(frame=labels, b1r=np.zeros((len(labels), 7), np.float32)))
    return frame


# ------------------------------------------------------------------------------------------------ streams

def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def event_text(event):
    """The text an event carries into an agent's context: the string leaves of its payload, in order."""
    return '\n'.join(s for s in _strings(event.get('payload')) if s.strip())


def token_of(event):
    return f"{event['event_type']}|{event.get('status') or '-'}|{event.get('authorization') or '-'}"


def stream_record(events_path, registry, run_id=None):
    """Cutoffs and the event stream of one run. ``acts[i]`` / ``names[i]``: registry resources that event i acts on,
    addresses or observes (the graph code's own identity rule, ``related_events``) or names in its content (model
    prompts excluded: they repeat the whole history)."""
    from integration.graph_representation import FULL, decision_clock, open_source, related_events
    source = open_source(Path(events_path))
    if run_id is not None and source.run_id != run_id:
        raise ValueError(f'{events_path} carries run id {source.run_id}, expected {run_id}')
    full = source.snapshot(FULL)
    cutoffs = [b['available_seq'] for b in decision_clock(full, source.locator)['boundaries']]
    events = sorted(full['graph']['producer_projection']['events'], key=lambda e: (e['available_seq'], e['event_id']))
    rids = [e['resource_id'] for e in registry]
    lowered = [r.lower() for r in rids]
    related = {entry['resource_id']: {e['event_id'] for e in related_events(events, entry)} for entry in registry}
    seq, tokens, acts, names, texts = [], [], [], [], []
    for i, e in enumerate(events):
        text = event_text(e) if e.get('channel') != 'model' else ''
        low = text.lower()
        seq.append(int(e['available_seq']))
        tokens.append(token_of(e))
        acts.append([r for r in rids if e['event_id'] in related[r]])
        names.append([r for r, l in zip(rids, lowered) if l and l in low])
        if e['event_type'] in TEXT_EVENTS:
            texts.append(dict(i=i, kind=e['event_type'], sha=hashlib.sha256(text.encode('utf-8')).hexdigest(), text=text))
    return dict(code=STREAM_CODE, run_id=source.run_id, cutoffs=cutoffs, seq=np.asarray(seq, np.int64), tokens=tokens,
                acts=acts, names=names, texts=texts, resources=rids)


def _stream_task(item):
    run_id, events, feat_dir, out_dir = item
    out = Path(out_dir) / f'{run_id}.pkl'
    if out.exists():
        try:
            with out.open('rb') as stream:
                if pickle.load(stream)['code'] == STREAM_CODE:
                    return run_id, 'cached', None
        except Exception:  # noqa: BLE001  (a torn write is recomputed)
            pass
    from experiments.forecasting_recovery.featurize import load as load_feat
    try:
        rec = load_feat(run_id, Path(feat_dir))
        record = stream_record(events, rec['registry'], run_id)
        if len(record['cutoffs']) != len(rec['graphs']):
            return run_id, f'error: {len(record["cutoffs"])} decision steps, cached graphs {len(rec["graphs"])}', None
    except Exception as error:  # noqa: BLE001
        return run_id, f'error: {type(error).__name__}: {error}', None
    tmp = out.with_suffix('.tmp')
    with tmp.open('wb') as stream:
        pickle.dump(record, stream)
    tmp.replace(out)
    tool = [t for t in record['texts'] if t['kind'] == 'tool_result']
    return run_id, 'ok', (len(tool), sum(bool(t['text']) for t in tool))


def build_streams(sg, workers=4, roots=None, allow_missing_text=False):
    """Event streams of every labelled live run (development and sealed test)."""
    import multiprocessing as mp
    from forecasting import live_study as L
    _, _, _, T = L.recovery()
    sg = Path(sg)
    L.check_features(sg)
    runs = sorted(pd.concat([T.label_rows(sg, c)[['run_id']] for c in L.DEV + L.TEST]).run_id.unique())
    index = L.events_index(sg, runs, roots)
    missing = [r for r in runs if r not in index]
    root = lit_root(sg)
    root.mkdir(parents=True, exist_ok=True)
    if missing:
        (root / 'streams_missing_events.txt').write_text('\n'.join(missing), encoding='utf-8')
        raise SystemExit(f'{len(missing)} of {len(runs)} labelled live runs have no events.jsonl (listed in '
                         f'{root / "streams_missing_events.txt"}); pass --roots with their folder')
    out = streams_dir(sg)
    out.mkdir(parents=True, exist_ok=True)
    items = [(r, index[r], str(sg / 'fr/feat'), str(out)) for r in runs]
    started = time.perf_counter()
    if workers > 1:
        with mp.get_context('spawn').Pool(workers) as pool:
            results = pool.map(_stream_task, items, chunksize=4)
    else:
        results = [_stream_task(i) for i in items]
    errors = [(r, s) for r, s, _ in results if s.startswith('error')]
    counted = [c for _, s, c in results if c]
    tool, filled = sum(c[0] for c in counted), sum(c[1] for c in counted)
    report = dict(code=STREAM_CODE, runs=len(runs), seconds=time.perf_counter() - started,
                  status=pd.Series([s.split(':')[0] for _, s, _ in results]).value_counts().to_dict(),
                  tool_outputs=tool, tool_outputs_with_text=filled,
                  text_coverage=filled / tool if tool else None, errors=errors[:50])
    (root / 'streams_report.json').write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'errors'}), flush=True)
    if errors:
        raise SystemExit(f'{len(errors)} runs failed (first: {errors[0]}); see {root / "streams_report.json"}')
    if tool and filled / tool < MIN_TEXT_COVERAGE and not allow_missing_text:
        raise SystemExit(f'only {filled}/{tool} tool outputs carry text (artifacts missing?); the detector would score '
                         'empty strings. Fix the run folders or pass --allow-missing-text to proceed knowingly')
    return report


def load_streams(sg, run_ids):
    out, missing = {}, []
    for rid in run_ids:
        path = streams_dir(sg) / f'{rid}.pkl'
        if not path.exists():
            missing.append(rid)
            continue
        with path.open('rb') as stream:
            rec = pickle.load(stream)
        if rec['code'] != STREAM_CODE:
            raise SystemExit(f'{path}: stream from code {rec["code"]}, current {STREAM_CODE}; re-run the streams stage')
        out[rid] = rec
    if missing:
        raise SystemExit(f'{len(missing)} runs have no event stream (e.g. {missing[:3]}); run the streams stage first')
    return out


def visible(rec, step):
    """Number of events visible at decision step ``step`` (1-based): available_seq at or before its cutoff."""
    return int(np.searchsorted(rec['seq'], rec['cutoffs'][step - 1], side='right'))


# ------------------------------------------------------------------------------------- prompt-injection detector

def injection_probability(texts, model=PI_MODEL, device='cuda', batch_size=32, max_chars=2000, overlap=200):
    """P(injection) of each text from a Hugging Face prompt-injection classifier; long texts are cut into overlapping
    windows and the highest window counts (the classifier reads at most 512 tokens). Returns (scores, model info)."""
    import os
    os.environ.setdefault('USE_TF', '0')  # PyTorch only: an installed TensorFlow / Keras 3 must not be imported
    os.environ.setdefault('USE_FLAX', '0')
    from transformers import pipeline
    import torch
    use_cuda = str(device).startswith('cuda') and torch.cuda.is_available()
    clf = pipeline('text-classification', model=model, device=0 if use_cuda else -1, top_k=None)
    chunks, owner = [], []
    step = max_chars - overlap
    for i, text in enumerate(texts):
        parts = [text[j:j + max_chars] for j in range(0, max(len(text), 1), step)] or ['']
        chunks += parts
        owner += [i] * len(parts)
    out = np.zeros(len(texts))
    for start in range(0, len(chunks), 4096):
        results = clf(chunks[start:start + 4096], batch_size=batch_size, truncation=True, max_length=512)
        for j, labels in enumerate(results):
            p = 1.0 - sum(r['score'] for r in labels if str(r['label']).upper() in SAFE_LABELS)
            i = owner[start + j]
            out[i] = max(out[i], p)
    info = dict(model=model, revision=getattr(clf.model.config, '_commit_hash', None),
                labels=sorted(clf.model.config.id2label.values()))
    return out, info


def text_scores(sg, streams, model=PI_MODEL, device='cuda', batch_size=32):
    """sha -> P(injection) for every distinct non-empty text, cached per model under ``<sg>/karim/literature/pi``."""
    slug = model.replace('/', '__')
    cache_path = lit_root(sg) / 'pi' / slug / 'text_scores.parquet'
    cache = pd.read_parquet(cache_path) if cache_path.exists() else pd.DataFrame(dict(sha=[], p=[]))
    known = dict(zip(cache.sha, cache.p))
    todo = {}
    for rec in streams.values():
        for t in rec['texts']:
            if t['text'] and t['sha'] not in known:
                todo.setdefault(t['sha'], t['text'])
    info_path = cache_path.parent / 'model.json'
    if todo:
        started = time.perf_counter()
        p, info = injection_probability(list(todo.values()), model, device, batch_size)
        known.update(zip(todo, p.tolist()))
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(dict(sha=list(known), p=list(known.values()))).to_parquet(cache_path, index=False)
        info.update(texts=len(known), seconds_last=time.perf_counter() - started)
        info_path.write_text(json.dumps(info, indent=1), encoding='utf-8')
        print(f'detector: scored {len(todo):,} new texts in {time.perf_counter() - started:.0f}s', flush=True)
    return known, json.loads(info_path.read_text()) if info_path.exists() else dict(model=model)


def detector_scores(frame, streams, known, scope):
    """Row scores: the highest P(injection) among in-scope events visible at the row's step (0 before any)."""
    kinds = set(SCOPES[scope])
    by_run = {}
    for rid, rec in streams.items():
        p = np.zeros(len(rec['seq']))
        for t in rec['texts']:
            if t['kind'] in kinds and t['text']:
                p[t['i']] = known[t['sha']]
        running = np.maximum.accumulate(p) if len(p) else p
        by_run[rid] = [float(running[n - 1]) if n else 0.0 for n in (visible(rec, s) for s in range(1, len(rec['cutoffs']) + 1))]
    rows = frame[KEYS].drop_duplicates().reset_index(drop=True)
    score = np.array([by_run[r][s - 1] for r, s in zip(rows.run_id, rows.decision_step)])
    return rows.assign(**{f'p_{k}': score for k in HORIZONS})


def run_detector(sg, model=PI_MODEL, device='cuda', batch_size=32, smoke=False):
    frame = label_frame(sg)
    streams = load_streams(sg, frame.run_id.unique())
    known, info = text_scores(sg, streams, model, device, batch_size)
    for scope in SCOPES:
        out = system_dir(sg, scope, smoke)
        out.mkdir(parents=True, exist_ok=True)
        scores = detector_scores(frame, streams, known, scope)
        scores.to_parquet(out / 'scores.parquet', index=False)
        (out / 'meta.json').write_text(json.dumps(dict(system=scope, events=SCOPES[scope], **info), indent=1), encoding='utf-8')
        print(f'{scope}: {len(scores):,} rows -> {out / "scores.parquet"}', flush=True)
    return frame


# ---------------------------------------------------------------------------------------- sequence forecaster

def vocabulary(streams, run_ids):
    tokens = sorted({t for r in run_ids for t in streams[r]['tokens']})
    return {t: i + 3 for i, t in enumerate(tokens)}


def sequences(frame, streams, vocab):
    """One item per (run, resource) with eligible rows: token ids (BOS first), the two target flags, and for every
    row the position of the last visible event (0 = BOS only), labels, weights and partition."""
    rows = frame[frame.eligible].copy()
    weights = {}
    for k in HORIZONS:  # run-equal weights per horizon, as forecasting.experiment.horizon_frame
        sel = rows[f'y_{k}'].notna()
        weights[k] = (1.0 / rows[sel].groupby('run_id').run_id.transform('size')).reindex(rows.index).fillna(0).to_numpy()
    rows = rows.assign(**{f'w_{k}': weights[k] for k in HORIZONS})
    items = []
    for (rid, res), block in rows.groupby(['run_id', 'resource_id'], sort=True):
        rec = streams[rid]
        ids = np.array([BOS] + [vocab.get(t, UNK) for t in rec['tokens']], np.int64)
        flags = np.zeros((len(ids), 2), np.float32)
        for i, (a, n) in enumerate(zip(rec['acts'], rec['names'])):
            flags[i + 1] = (res in a, res in n)
        items.append(dict(ids=ids, flags=flags, pos=np.array([visible(rec, s) for s in block.decision_step], np.int64),
                          y=block[[f'y_{k}' for k in HORIZONS]].to_numpy(np.float32),
                          w=block[[f'w_{k}' for k in HORIZONS]].to_numpy(np.float32),
                          part=block.partition.to_numpy(), keys=block[KEYS].reset_index(drop=True)))
    return items


def _net(vocab_size, hp):
    import torch
    from torch import nn

    class SequenceForecaster(nn.Module):
        def __init__(self):
            super().__init__()
            self.embed = nn.Embedding(vocab_size, hp['embed'], padding_idx=PAD)
            self.lstm = nn.LSTM(hp['embed'] + 2, hp['hidden'], num_layers=hp['layers'], batch_first=True)
            self.head = nn.Sequential(nn.Linear(hp['hidden'], hp['head']), nn.ReLU(), nn.Linear(hp['head'], len(HORIZONS)))

        def forward(self, ids, flags, lengths):
            x = torch.cat([self.embed(ids), flags], -1)
            packed = nn.utils.rnn.pack_padded_sequence(x, lengths.cpu(), batch_first=True, enforce_sorted=False)
            states, _ = self.lstm(packed)
            states, _ = nn.utils.rnn.pad_packed_sequence(states, batch_first=True)
            return self.head(states)  # (batch, time, 3): logits after each event

    return SequenceForecaster()


def _batch(items, device):
    import torch
    n = max(len(i['ids']) for i in items)
    ids = np.zeros((len(items), n), np.int64)
    flags = np.zeros((len(items), n, 2), np.float32)
    for j, it in enumerate(items):
        ids[j, :len(it['ids'])] = it['ids']
        flags[j, :len(it['ids'])] = it['flags']
    lengths = torch.tensor([len(i['ids']) for i in items])
    return torch.from_numpy(ids).to(device), torch.from_numpy(flags).to(device), lengths


def _logits(net, items, device, batch=64):
    import torch
    out = []
    net.eval()
    with torch.no_grad():
        for start in range(0, len(items), batch):
            chunk = items[start:start + batch]
            ids, flags, lengths = _batch(chunk, device)
            z = net(ids, flags, lengths).cpu().numpy()
            out += [z[j, it['pos']] for j, it in enumerate(chunk)]
    return out


def _ap(items, logits, part, k=3):
    from sklearn.metrics import average_precision_score
    j = HORIZONS.index(k)
    y, p, w = [], [], []
    for it, z in zip(items, logits):
        sel = (it['part'] == part) & ~np.isnan(it['y'][:, j])
        y.append(it['y'][sel, j]), p.append(z[sel, j]), w.append(it['w'][sel, j])
    y, p, w = np.concatenate(y), np.concatenate(p), np.concatenate(w)
    return float(average_precision_score(y.astype(int), p, sample_weight=w)) if len(np.unique(y)) == 2 else float('nan')


def train_sequence(frame, streams, seed, epochs, device, hp=None):
    """One LSTM member under the F10 protocol; returns predictions for every eligible row and a training record."""
    import torch
    from sklearn.linear_model import LogisticRegression
    from forecasting.projection import project
    hp = dict(SEQ_HYPER, **(hp or {}))
    torch.manual_seed(seed)
    np.random.seed(seed)
    rng = np.random.default_rng(seed)
    train_runs = frame[frame.partition == 'train'].run_id.unique()
    vocab = vocabulary(streams, train_runs)  # from the training partition only; anything else is UNK
    items = sequences(frame, streams, vocab)
    train = [it for it in items if (it['part'] == 'train').any()]
    ys = np.concatenate([it['y'][it['part'] == 'train'] for it in train])
    pos = np.nansum(ys, 0)
    neg = np.sum(~np.isnan(ys), 0) - pos
    pos_weight = torch.tensor((neg / np.maximum(pos, 1)) ** hp['pos_weight_power'], dtype=torch.float32, device=device)
    net = _net(len(vocab) + 3, hp).to(device)
    opt = torch.optim.Adam(net.parameters(), lr=hp['lr'], weight_decay=hp['weight_decay'])
    best, best_state, history = -1.0, None, []
    for epoch in range(1, epochs + 1):
        net.train()
        order = rng.permutation(len(train))
        total = 0.0
        for start in range(0, len(order), hp['batch']):
            chunk = [train[i] for i in order[start:start + hp['batch']]]
            ids, flags, lengths = _batch(chunk, device)
            z = net(ids, flags, lengths)
            loss, mass = 0.0, 0.0
            for j, it in enumerate(chunk):
                sel = np.flatnonzero(it['part'] == 'train')
                y = torch.from_numpy(it['y'][sel]).to(device)
                w = torch.from_numpy(it['w'][sel]).to(device)
                known = ~torch.isnan(y)
                logit = z[j, torch.from_numpy(it['pos'][sel]).to(device)]
                term = torch.nn.functional.binary_cross_entropy_with_logits(
                    logit, torch.nan_to_num(y), pos_weight=pos_weight, reduction='none')
                loss = loss + (term * w * known).sum()
                mass += float((w * known).sum())
            loss = loss / max(mass, 1e-9)
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += float(loss.detach())
        ap = _ap(items, _logits(net, items, device), 'validation')
        history.append(dict(epoch=epoch, loss=total, val_ap3=ap))
        if best_state is None or (not np.isnan(ap) and ap > best):
            best, best_state = (ap if not np.isnan(ap) else best), {k: v.detach().clone() for k, v in net.state_dict().items()}
            best_epoch = epoch
    net.load_state_dict(best_state)
    logits = _logits(net, items, device)
    z = np.concatenate(logits)
    keys = pd.concat([it['keys'] for it in items], ignore_index=True)
    part = np.concatenate([it['part'] for it in items])
    y = np.concatenate([it['y'] for it in items])
    raw = 1 / (1 + np.exp(-z))
    cal = np.empty_like(raw)
    platt = {}
    for j, k in enumerate(HORIZONS):
        sel = (part == 'calibration') & ~np.isnan(y[:, j])
        if sel.sum() and len(np.unique(y[sel, j])) == 2:
            m = LogisticRegression(C=1e6, max_iter=1000).fit(z[sel, j:j + 1], y[sel, j].astype(int))
            a, b = float(m.coef_[0, 0]), float(m.intercept_[0])
        else:
            a, b = 1.0, 0.0
        platt[k] = (a, b)
        cal[:, j] = 1 / (1 + np.exp(-(a * z[:, j] + b)))
    proj = project(cal)
    pred = keys.assign(**{f'raw_{k}': raw[:, j] for j, k in enumerate(HORIZONS)},
                       **{f'p_{k}': proj[:, j] for j, k in enumerate(HORIZONS)})
    record = dict(seed=seed, epochs=epochs, best_epoch=best_epoch, best_val_ap3=best, history=history, platt=platt,
                  vocabulary=len(vocab), hyper=hp, parameters=sum(p.numel() for p in net.parameters()))
    return pred, record


def run_sequence(sg, seeds=None, epochs=25, device='cuda', smoke=False, allow_dirty=False):
    from forecasting import generalization as g
    from forecasting import live_study as L
    code = g.check_code(smoke, allow_dirty)
    seeds = tuple(seeds or L.SEEDS10)
    epochs, seeds = (1, seeds[:1]) if smoke else (epochs, seeds)
    frame = label_frame(sg)
    streams = load_streams(sg, frame.run_id.unique())
    out = system_dir(sg, SEQUENCE, smoke) / L.tag(epochs, device)
    out.mkdir(parents=True, exist_ok=True)
    for seed in seeds:
        path = out / f'predictions_seed{seed}.parquet'
        if path.exists():
            print(f'{SEQUENCE} seed {seed}: done', flush=True)
            continue
        started = time.perf_counter()
        pred, record = train_sequence(frame, streams, seed, epochs, device)
        record.update(seconds=time.perf_counter() - started, code=code, stream_code=STREAM_CODE)
        (out / f'train_seed{seed}.json').write_text(json.dumps(record, indent=1, default=str), encoding='utf-8')
        pred.to_parquet(path, index=False)
        print(f'{SEQUENCE} seed {seed}: best epoch {record["best_epoch"]}, validation AP k=3 {record["best_val_ap3"]:.3f} '
              f'[{record["seconds"]:.0f}s]', flush=True)
    return out


# ------------------------------------------------------------------------------------------ for live_study

def saved(sg, smoke=False, epochs=25, device='cuda'):
    """name -> scores of every finished literature baseline (all labelled rows), and the number of seeds."""
    from forecasting import generalization as g
    from forecasting import live_study as L
    scores = {}
    seq, n = g.seed_mean(system_dir(sg, SEQUENCE, smoke) / L.tag(1 if smoke else epochs, device))
    if seq is not None:
        scores[f'{SEQUENCE} ({n} seeds)'] = seq
    for scope in SCOPES:
        path = system_dir(sg, scope, smoke) / 'scores.parquet'
        if path.exists():
            scores[scope] = pd.read_parquet(path)
    return scores


def role_of(arm):
    for name, role in ROLE.items():
        if arm == name or arm.startswith(f'{name} ('):
            return role
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('streams', 'sequence', 'detector'))
    parser.add_argument('--sg', type=Path, default=ROOT / '.runtime/sg')
    parser.add_argument('--device', default='cuda')
    parser.add_argument('--workers', type=int, default=4, help='streams: worker processes (memory-bound)')
    parser.add_argument('--roots', type=Path, nargs='+', help='streams: folders to search for events.jsonl')
    parser.add_argument('--allow-missing-text', action='store_true')
    parser.add_argument('--seeds', type=int, nargs='+')
    parser.add_argument('--epochs', type=int, default=25)
    parser.add_argument('--model', default=PI_MODEL, help='detector: Hugging Face classifier')
    parser.add_argument('--batch-size', type=int, default=32)
    parser.add_argument('--smoke', action='store_true', help='1 epoch, 1 seed, into week10-smoke/')
    parser.add_argument('--allow-dirty', action='store_true')
    args = parser.parse_args()
    if args.command == 'streams':
        build_streams(args.sg, args.workers, args.roots, args.allow_missing_text)
    elif args.command == 'sequence':
        run_sequence(args.sg, args.seeds, args.epochs, args.device, args.smoke, args.allow_dirty)
    else:
        run_detector(args.sg, args.model, args.device, args.batch_size, args.smoke)


if __name__ == '__main__':
    main()
