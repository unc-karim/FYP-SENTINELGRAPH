"""Week 9: alternative frozen encoders over the existing context inputs (``enc-embedding/1``).

The question is whether an encoder built for **code** or for **execution logs** reads the agents' context better than
the general-purpose sentence encoder (MiniLM) or Leen's deterministic structured hashing (``sc_hash``). To keep the
comparison about the encoder, every method here reads an input that an existing method already reads, byte for byte:

| method            | input (identical to)                                            | encoder (``hf_encoder``)  | arm  |
|-------------------|-----------------------------------------------------------------|---------------------------|------|
| ``enc_unix_msg``  | scrubbed message / memory text (``frozen_embedding``)           | UniXcoder (code)          | C-M  |
| ``enc_unix_json`` | canonical structured JSON (``sc_json``)                         | UniXcoder (code)          | C-S  |
| ``enc_unix_kv``   | key-value linearisation of the structure (``sc_kv``)            | UniXcoder (code)          | C-S  |
| ``enc_log_json``  | canonical structured JSON (``sc_json``)                         | ModernLogBERT (logs)      | L-S  |
| ``enc_log_kv``    | key-value linearisation (``sc_kv``)                             | ModernLogBERT (logs)      | L-S  |
| ``enc_mpnet_kv``  | key-value linearisation (``sc_kv``)                             | all-mpnet-base-v2 (general, larger) | P-S |

So ``enc_unix_msg`` vs ``frozen_embedding`` isolates the encoder on message input; ``enc_*_kv`` vs ``sc_kv`` isolates
the encoder on structured input; ``enc_unix_kv`` vs ``enc_unix_msg`` isolates the input for a fixed encoder. The
structured items come from Leen's extractor (``context-extract/1+structured/3``) unchanged, so the leakage audit of
her stores applies to the same inputs (and is re-run on every store built here).

Vectors are cached per input text under the encoder fingerprint in ``<data>/context/cache/enc_<encoder>.sqlite``.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from context_features import hf_encoder
from context_features.cache import KVCache
from context_features.methods import Method
from context_features.store import DATA
from context_features.structured import linearize

INPUTS = {
    'messages': ('messages', 'scrubbed item text (identical to frozen_embedding)'),
    'json': ('structured', 'sanitised structured JSON, canonical (identical to sc_json)'),
    'kv': ('structured', 'key-value linearisation of the canonical structure (identical to sc_kv)'),
}


class EncoderEmbedding(Method):
    encoder_key = 'abstract'
    input = 'messages'
    version = 'enc-embedding/1'

    def __init__(self, cache_path: Path | None = None, device: str | None = None, precision: str = 'fp32'):
        super().__init__()
        self.scope = INPUTS[self.input][0]
        self.dim = hf_encoder.ENCODERS[self.encoder_key]['dim']
        self.device, self.precision, self._encoder = device, precision, None
        self.cache_path = cache_path or DATA / 'context' / 'cache' / f'enc_{self.encoder_key}.sqlite'

    def fingerprint(self) -> dict:
        s = hf_encoder.ENCODERS[self.encoder_key]
        return dict(encoder=dict(model=s['model'], revision=s['revision'], dim=s['dim'], max_length=s['max_length'],
                                 pooling=s['pooling'], input_format=s['input_format'], normalize='l2',
                                 precision=self.precision, frozen=True, encoder_version=hf_encoder.ENCODER_VERSION),
                    input=INPUTS[self.input][1])

    def key(self, history) -> str:
        item = history[-1]
        if self.input == 'kv':
            return linearize(json.loads(item.text))
        return item.text  # messages: the scrubbed text; json: the canonical JSON

    @property
    def encoder(self):
        if self._encoder is None:
            self._encoder = hf_encoder.get(self.encoder_key, self.device, self.precision)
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
        return np.asarray([found[k] for k in keys], np.float32).reshape(len(keys), self.dim)

    def cost(self) -> dict:
        return self._encoder.stats() if self._encoder is not None else {}


def _method(name: str, encoder_key: str, input_: str):
    return type(name, (EncoderEmbedding,), dict(name=name, encoder_key=encoder_key, input=input_))


UnixMessages = _method('enc_unix_msg', 'unixcoder', 'messages')
UnixJson = _method('enc_unix_json', 'unixcoder', 'json')
UnixKV = _method('enc_unix_kv', 'unixcoder', 'kv')
LogJson = _method('enc_log_json', 'logbert', 'json')
LogKV = _method('enc_log_kv', 'logbert', 'kv')
MpnetKV = _method('enc_mpnet_kv', 'mpnet', 'kv')

METHODS = {m.name: m for m in (UnixMessages, UnixJson, UnixKV, LogJson, LogKV, MpnetKV)}

__all__ = ['EncoderEmbedding', 'METHODS', 'INPUTS']
