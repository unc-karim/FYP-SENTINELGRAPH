"""Clean cost measurements for the Week 9 encoder study (run with nothing else on the GPU).

``encoders``: each encoder in its **own process** (so peak GPU memory is its own), on the 532 unique structured
inputs of hn-train in their key-value form (the largest unique set used in training): load time, parameters,
throughput at batch sizes 32 / 128 / 512 (fp32), single-input latency (batch 1, p50 / p95 over 100 inputs), peak GPU
memory, and the largest deviation of bf16 from fp32 (cosine) to decide whether mixed precision is appropriate.
MiniLM (Sentence Transformers) and ``sc_hash`` are measured on the same inputs.

``inference``: single-graph forecasting latency (p50 / p95, 200 repeats) of the seed-7 model of each arm on the
native test graphs, with the cohort packed on the GPU, as ``fasttrain.Trainer.latency`` measures it.

    python experiments/context_encoders/bench.py encoders
    python experiments/context_encoders/bench.py inference --arms G M SH SK CM CSK LSK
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
if os.environ.get('SG_KARIM'):
    sys.path.insert(0, os.environ['SG_KARIM'])

from context_features import store as stores  # noqa: E402

OUT = ROOT / 'docs' / 'week9' / 'context-encoders' / 'results'
ENCODERS = ('minilm', 'unixcoder', 'logbert', 'mpnet', 'sc_hash')


def texts(data: Path) -> list[str]:
    from context_features.structured import linearize
    items = (data / 'context' / 'hn-train' / 'sc_kv' / 'items.jsonl').read_text(encoding='utf-8').splitlines()
    return sorted({linearize(json.loads(json.loads(l)['text'])) for l in items})


def one(key: str, data: Path) -> dict:
    import torch
    xs = texts(data)
    res = dict(encoder=key, unique_inputs=len(xs), mean_chars=float(np.mean([len(x) for x in xs])))
    if key == 'sc_hash':
        from context_features.structured_methods import FeatureHash
        from context_features.structured import StructuredItem
        items = [json.loads(l)['text'] for l in
                 (data / 'context' / 'hn-train' / 'sc_kv' / 'items.jsonl').read_text(encoding='utf-8').splitlines()]
        uniq = sorted(set(items))
        m = FeatureHash()
        t = time.perf_counter()
        for u in uniq:
            m.vector(u)
        s = time.perf_counter() - t
        lat = []
        for u in uniq[:100]:
            t = time.perf_counter(); m.vector(u); lat.append(time.perf_counter() - t)
        return dict(res, device='cpu', parameters=0, dim=m.dim, load_seconds=0.0,
                    throughput={'all': len(uniq) / s}, latency_ms_p50=1e3 * float(np.median(lat)),
                    latency_ms_p95=1e3 * float(np.quantile(lat, .95)), peak_gpu_mib=0.0, bf16_max_cos_dev=None)
    torch.cuda.reset_peak_memory_stats()
    t = time.perf_counter()
    if key == 'minilm':
        from context_features.embedding import FrozenEncoder
        enc = FrozenEncoder()
        encode = lambda b, bs: (setattr(enc, 'batch_size', bs), enc.encode(b))[1]
        params = enc.parameters
    else:
        from context_features import hf_encoder as H
        enc = H.HFEncoder(key, 'cuda', 'fp32')

        def encode(b, bs):
            enc.batch_size = bs
            return enc.encode(b)
        params = enc.parameters
    load = time.perf_counter() - t
    encode(xs[:64], 64)  # warm-up (kernels, allocator)
    thr = {}
    for bs in (32, 128, 512):
        torch.cuda.synchronize(); t = time.perf_counter()
        ref = encode(xs, bs)
        torch.cuda.synchronize(); thr[str(bs)] = len(xs) / (time.perf_counter() - t)
    lat = []
    for x in xs[:100]:
        torch.cuda.synchronize(); t = time.perf_counter(); encode([x], 1); torch.cuda.synchronize()
        lat.append(time.perf_counter() - t)
    peak = torch.cuda.max_memory_allocated() / 2 ** 20
    dev = None
    if key != 'minilm':
        from context_features import hf_encoder as H
        bf = H.HFEncoder(key, 'cuda', 'bf16')
        bf.batch_size = 128
        v = bf.encode(xs)
        dev = float(1 - (np.sum(v * ref, 1) / np.linalg.norm(v, axis=1) / np.linalg.norm(ref, axis=1)).min())
        t = time.perf_counter(); bf.encode(xs); torch.cuda.synchronize()
        thr['bf16_128'] = len(xs) / (time.perf_counter() - t)
    return dict(res, device='cuda', parameters=int(params), dim=int(ref.shape[1]), load_seconds=load, throughput=thr,
                latency_ms_p50=1e3 * float(np.median(lat)), latency_ms_p95=1e3 * float(np.quantile(lat, .95)),
                peak_gpu_mib=peak, bf16_max_cos_dev=dev)


def inference(arms, data: Path, karim: Path):
    import study as S
    from context_features import fasttrain as ft
    torch = ft.setup_torch(deterministic=True)
    out = []
    for arm in arms:
        spec = S.arm_spec(arm)
        c = ft.load_cohort('native', spec['method'], karim, data, binding=spec['binding'])
        trainer = ft.Trainer(torch, c['rgcn'], c['frame'], c['cache'], c['store'], c['static'], 'cuda')
        model = trainer.new_model(7)
        model.load_state_dict(torch.load(S.out_dir(data) / 'native' / arm / 'seed7' / 'state.pt', map_location='cuda'))
        p50, p95 = trainer.latency(model, repeats=200)
        keys = trainer.keys['test']
        torch.cuda.synchronize(); t = time.perf_counter()
        trainer.logits(model, keys)
        torch.cuda.synchronize()
        out.append(dict(arm=arm, latency_ms_p50=p50, latency_ms_p95=p95, test_graphs=len(keys),
                        batch_ms_per_graph=1e3 * (time.perf_counter() - t) / len(keys),
                        parameters=sum(p.numel() for p in model.parameters())))
        print(json.dumps(out[-1]), flush=True)
        del trainer, c
        torch.cuda.empty_cache()
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('encoders', 'one', 'inference'))
    parser.add_argument('--key')
    parser.add_argument('--arms', nargs='+', default=['G', 'M', 'SH', 'SK', 'CM', 'CSK', 'LSK'])
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--karim', type=Path, default=None)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.command == 'one':
        print('RESULT ' + json.dumps(one(args.key, args.data)), flush=True)
    elif args.command == 'encoders':
        rows = []
        for key in ENCODERS:
            r = subprocess.run([sys.executable, __file__, 'one', '--key', key, '--data', str(args.data)],
                               capture_output=True, text=True, env=dict(os.environ))
            line = [l for l in r.stdout.splitlines() if l.startswith('RESULT ')]
            if not line:
                raise SystemExit(f'{key} failed:\n{r.stderr[-2000:]}')
            rows.append(json.loads(line[0][7:]))
            print(json.dumps(rows[-1]), flush=True)
        (OUT / 'bench_encoders.json').write_text(json.dumps(rows, indent=1))
    else:
        import study as S
        karim = Path(args.karim or S.default_karim()).resolve()
        sys.path.insert(0, str(karim))
        (OUT / 'bench_inference.json').write_text(json.dumps(inference(args.arms, args.data, karim), indent=1))


if __name__ == '__main__':
    main()
