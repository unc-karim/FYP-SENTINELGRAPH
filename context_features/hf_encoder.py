"""Frozen Hugging Face encoders for the Week 9 alternative-encoder study (``hf-frozen-encoder/1``).

The message-only arm (``frozen_embedding``) and Leen's structured MiniLM arms use the Sentence Transformers model
``all-MiniLM-L6-v2``. This module adds other **frozen** pretrained encoders behind one interface, so a context method
can swap the encoder while keeping its input fixed:

| key        | model (pinned revision)                                   | domain                | params | dim | pooling | input format |
|------------|-----------------------------------------------------------|-----------------------|--------|-----|---------|--------------|
| ``unixcoder`` | ``microsoft/unixcoder-base`` @ ``5604afd``             | code (6 PLs + NL), contrastive code-search pretraining | 125 M | 768 | masked mean | ``<s> <encoder-only> </s> tokens </s>`` (the authors' encoder-only mode) |
| ``logbert``   | ``hazemkhaled-94/modernlogbert-wce`` @ ``fd0befc``     | system logs (loghub), ModernBERT-base fine-tuned for log severity | 150 M | 768 | masked mean over the backbone | plain tokenizer |
| ``mpnet``     | ``sentence-transformers/all-mpnet-base-v2`` @ ``e8c3b32`` | general sentence embeddings (1 B pairs) | 110 M | 768 | masked mean (its own pooling config) | plain tokenizer |

Everything that determines a vector is in :meth:`HFEncoder.fingerprint` (model, revision, pooling, input format,
maximum length, precision, normalisation), and the methods cache vectors per text under that fingerprint
(``context_features.cache.KVCache``), so a rebuild reproduces them bit for bit whatever the batch composition.

No gradient ever reaches an encoder: parameters have ``requires_grad=False``, the model is in ``eval`` mode and
encoding runs under ``torch.inference_mode``. Only the R-GCN's 16-wide context adapter is trained downstream.
Encoding is fp32 by default: the cohorts have at most a few hundred unique inputs, so mixed precision buys nothing
measurable and would make the cached vectors depend on the GPU's reduced-precision kernels.
"""
from __future__ import annotations

import time

import numpy as np

ENCODER_VERSION = 'hf-frozen-encoder/1'

ENCODERS = {
    'unixcoder': dict(model='microsoft/unixcoder-base', revision='5604afdc964f6c53782a6813140ade5216b99006',
                      dim=768, max_length=512, pooling='mean', input_format='unixcoder-encoder-only',
                      license='apache-2.0', domain='code'),
    'logbert': dict(model='hazemkhaled-94/modernlogbert-wce', revision='fd0befc5fad4355f864796641bb17b7454bd4ce5',
                    dim=768, max_length=512, pooling='mean', input_format='plain', license='apache-2.0',
                    domain='system logs (loghub); ModernBERT-base fine-tuned for log severity'),
    'mpnet': dict(model='sentence-transformers/all-mpnet-base-v2', revision='e8c3b32edf5434bc2275fc9bab85f82640a19130',
                  dim=768, max_length=384, pooling='mean', input_format='plain', license='apache-2.0',
                  domain='general-purpose sentence embeddings'),
}

_LOADED: dict = {}


def get(key: str, device: str | None = None, precision: str = 'fp32') -> 'HFEncoder':
    """One loaded instance per (encoder, device, precision) and process: methods that share an encoder share it."""
    import torch
    device = device or ('cuda' if torch.cuda.is_available() else 'cpu')
    if (key, device, precision) not in _LOADED:
        _LOADED[(key, device, precision)] = HFEncoder(key, device, precision)
    return _LOADED[(key, device, precision)]


class HFEncoder:
    def __init__(self, key: str, device: str = 'cuda', precision: str = 'fp32', batch_size: int = 256):
        import torch
        from transformers import AutoModel, AutoTokenizer
        spec = ENCODERS[key]
        self.torch, self.key, self.spec, self.device, self.precision = torch, key, spec, device, precision
        self.batch_size = batch_size
        started = time.perf_counter()
        self.tokenizer = AutoTokenizer.from_pretrained(spec['model'], revision=spec['revision'])
        dtype = {'fp32': torch.float32, 'bf16': torch.bfloat16, 'fp16': torch.float16}[precision]
        self.model = AutoModel.from_pretrained(spec['model'], revision=spec['revision'], dtype=dtype).to(device)
        self.model.eval()
        for p in self.model.parameters():
            p.requires_grad_(False)
        self.load_seconds = time.perf_counter() - started
        self.dim = int(self.model.config.hidden_size)
        if self.dim != spec['dim']:
            raise ValueError(f"{spec['model']}: hidden size {self.dim}, expected {spec['dim']}")
        self.parameters = sum(p.numel() for p in self.model.parameters())
        self.calls, self.texts, self.truncated, self.tokens, self.seconds = 0, 0, 0, 0, 0.0

    def fingerprint(self) -> dict:
        s = self.spec
        return dict(model=s['model'], revision=s['revision'], dim=s['dim'], max_length=s['max_length'],
                    pooling=s['pooling'], input_format=s['input_format'], normalize='l2', precision=self.precision,
                    frozen=True, encoder_version=ENCODER_VERSION)

    # ------------------------------------------------------------------ tokenisation

    def _ids(self, text: str) -> tuple[list[int], bool]:
        tok, n = self.tokenizer, self.spec['max_length']
        if self.spec['input_format'] == 'unixcoder-encoder-only':
            # UniXcoder's own encoder-only input (microsoft/CodeBERT, UniXcoder/unixcoder.py, mode '<encoder-only>')
            pieces = tok.tokenize(text)
            truncated = len(pieces) > n - 4
            pieces = [tok.cls_token, '<encoder-only>', tok.sep_token] + pieces[:n - 4] + [tok.sep_token]
            return tok.convert_tokens_to_ids(pieces), truncated
        ids = tok(text, add_special_tokens=True, truncation=False)['input_ids']
        if len(ids) > n:
            return ids[:n - 1] + [ids[-1]], True
        return ids, False

    # ------------------------------------------------------------------ encoding

    def encode(self, texts: list[str]) -> np.ndarray:
        torch = self.torch
        if not texts:
            return np.zeros((0, self.dim), np.float32)
        started = time.perf_counter()
        encoded = [self._ids(t) for t in texts]
        self.truncated += sum(t for _, t in encoded)
        ids = [i for i, _ in encoded]
        self.tokens += sum(len(i) for i in ids)
        order = np.argsort([len(i) for i in ids], kind='stable')  # length-sorted batches: little padding
        pad = self.tokenizer.pad_token_id
        out = np.zeros((len(texts), self.dim), np.float32)
        with torch.inference_mode():
            for start in range(0, len(order), self.batch_size):
                chunk = order[start:start + self.batch_size]
                width = max(len(ids[j]) for j in chunk)
                batch = torch.full((len(chunk), width), pad, dtype=torch.long)
                for r, j in enumerate(chunk):
                    batch[r, :len(ids[j])] = torch.tensor(ids[j])
                mask = (torch.arange(width)[None, :] < torch.tensor([len(ids[j]) for j in chunk])[:, None]).long()
                batch, mask = batch.to(self.device), mask.to(self.device)
                hidden = self.model(input_ids=batch, attention_mask=mask).last_hidden_state.float()
                m = mask.unsqueeze(-1).float()
                pooled = (hidden * m).sum(1) / m.sum(1).clamp(min=1e-9)
                pooled = torch.nn.functional.normalize(pooled, p=2, dim=1)
                out[chunk] = pooled.cpu().numpy()
        if self.device == 'cuda':
            torch.cuda.synchronize()
        self.seconds += time.perf_counter() - started
        self.calls += 1
        self.texts += len(texts)
        return out

    def stats(self) -> dict:
        peak = self.torch.cuda.max_memory_allocated() if self.device == 'cuda' else 0
        return dict(encoder=self.spec['model'], encoder_revision=self.spec['revision'], encoder_parameters=self.parameters,
                    encoder_device=self.device, encoder_precision=self.precision, encoder_load_seconds=self.load_seconds,
                    encoded_texts=self.texts, encoded_tokens=self.tokens, truncated_texts=self.truncated,
                    encode_seconds=self.seconds,
                    texts_per_second=self.texts / self.seconds if self.seconds else None,
                    encoder_peak_gpu_bytes=int(peak))
