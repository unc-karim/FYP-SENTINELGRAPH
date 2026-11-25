"""Method 3: frozen sentence embeddings of the raw context (``frozen-embedding/1``).

Each permitted context item's scrubbed text (one message or one shared-memory record, prefixed with its channel and
event type) is embedded directly by a pretrained, frozen Sentence Transformers model: no LLM, no summarisation, no
fine-tuning. Vectors are L2-normalised, 384 wide (``all-MiniLM-L6-v2``, pinned revision) and reach the R-GCN through
the shared 16-wide adapter, the only trained part.

Language check: the cohorts' context is short English text (templated task messages, memory values); the model is
English-only with a 256 word-piece limit, and the build reports how many inputs were truncated.

Vectors are cached per text under the encoder fingerprint, so a rebuild reproduces them bit for bit whatever the
batch composition on the GPU.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from context_features.cache import KVCache
from context_features.embedding import DEFAULT_MODEL, DEFAULT_REVISION
from context_features.methods import Method
from context_features.store import DATA

DIM, MAX_SEQ_LENGTH = 384, 256


class FrozenEmbedding(Method):
    name = 'frozen_embedding'
    version = 'frozen-embedding/1'
    dim = DIM

    def __init__(self, cache_path: Path | None = None, encoder=None, model: str = DEFAULT_MODEL,
                 revision: str = DEFAULT_REVISION):
        super().__init__()
        self.model, self.revision, self._encoder = model, revision, encoder
        self.cache_path = cache_path or DATA / 'context/cache/frozen_embedding.sqlite'

    def fingerprint(self) -> dict:
        return dict(encoder=dict(model=self.model, revision=self.revision, dim=DIM, max_seq_length=MAX_SEQ_LENGTH,
                                 normalize=True, frozen=True), input='scrubbed item text')

    @property
    def encoder(self):
        if self._encoder is None:
            from context_features.embedding import FrozenEncoder
            self._encoder = FrozenEncoder(self.model, self.revision)
            if (self._encoder.dim, self._encoder.max_seq_length) != (DIM, MAX_SEQ_LENGTH):
                raise ValueError(f'{self.model}@{self.revision} is not the pinned encoder')
        return self._encoder

    def compute(self, keys, histories):
        cache = KVCache(self.cache_path, self.fingerprint())
        try:
            found = {k: cache.get(k) for k in keys}
            missing = [k for k, v in found.items() if v is None]
            self.stats['cache_hits'] += len(keys) - len(missing)
            if missing:
                for k, vec in zip(missing, self.encoder.encode(missing)):
                    found[k] = [float(v) for v in vec]
                    cache.put(k, found[k])
        finally:
            cache.close()
        return np.asarray([found[k] for k in keys], np.float32).reshape(len(keys), DIM)

    def cost(self) -> dict:
        return self._encoder.stats() if self._encoder is not None else {}


METHOD = FrozenEmbedding
