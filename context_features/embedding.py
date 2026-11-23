"""Frozen Sentence Transformers text encoder (no fine-tuning, no gradient, pinned revision).

Default: ``sentence-transformers/all-MiniLM-L6-v2`` (384 dimensions, English, 256 word-piece input limit). The
cohorts' message and memory text is English, short and templated, so a small English model fits; inputs longer
than the limit are truncated by the tokenizer, and the truncation rate is reported by :meth:`FrozenEncoder.stats`.
"""
from __future__ import annotations

import time

import numpy as np

DEFAULT_MODEL = 'sentence-transformers/all-MiniLM-L6-v2'
DEFAULT_REVISION = '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'


class FrozenEncoder:
    def __init__(self, model: str = DEFAULT_MODEL, revision: str = DEFAULT_REVISION, device: str | None = None,
                 batch_size: int = 64):
        import torch
        from sentence_transformers import SentenceTransformer
        self.torch = torch
        self.device = device or ('cuda' if torch.cuda.is_available() else 'cpu')
        self.name, self.revision, self.batch_size = model, revision, batch_size
        self.model = SentenceTransformer(model, revision=revision, device=self.device)
        self.model.eval()
        for p in self.model.parameters():
            p.requires_grad_(False)
        dim_of = getattr(self.model, "get_embedding_dimension", None) or self.model.get_sentence_embedding_dimension
        self.dim = int(dim_of())
        self.max_seq_length = int(self.model.max_seq_length)
        self.calls, self.texts, self.truncated, self.seconds = 0, 0, 0, 0.0
        self.parameters = sum(p.numel() for p in self.model.parameters())

    def fingerprint(self) -> dict:
        return dict(model=self.name, revision=self.revision, dim=self.dim, max_seq_length=self.max_seq_length,
                    normalize=True, pooling='model default', frozen=True)

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), np.float32)
        tokenizer = self.model.tokenizer
        self.truncated += sum(len(tokenizer(t, add_special_tokens=True)['input_ids']) > self.max_seq_length for t in texts)
        started = time.perf_counter()
        with self.torch.inference_mode():
            out = self.model.encode(texts, batch_size=self.batch_size, normalize_embeddings=True,
                                    convert_to_numpy=True, show_progress_bar=False)
        self.seconds += time.perf_counter() - started
        self.calls += 1
        self.texts += len(texts)
        return out.astype(np.float32)

    def stats(self) -> dict:
        peak = (self.torch.cuda.max_memory_allocated() if self.device == 'cuda' else 0)
        return dict(encoder=self.name, encoder_parameters=self.parameters, encoder_device=self.device,
                    encoded_texts=self.texts, truncated_texts=self.truncated, encode_seconds=self.seconds,
                    encoder_peak_gpu_bytes=int(peak))
