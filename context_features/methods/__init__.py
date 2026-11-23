"""Context methods. Each experiment branch adds exactly one module here; ``none`` is the graph-only control.

A method turns *histories* into vectors: ``represent(histories)`` gets, for every context item to encode, the tuple of
permitted items of the same run observed up to and including that item (``history[-1]`` is the item itself), and
returns one row per history. Methods that look at one item only use ``history[-1]``. Because a history never contains
a later item, a method cannot see the future by construction.
"""
from __future__ import annotations

import importlib
import time

import numpy as np


class Method:
    name = 'abstract'
    version = '0'
    dim = 0

    def __init__(self):
        self.stats = dict(items=0, unique_inputs=0, cache_hits=0, seconds=0.0)

    def fingerprint(self) -> dict:
        """Everything that determines the vectors (model id, revision, prompt, decoding settings, dimension)."""
        raise NotImplementedError

    def key(self, history) -> str:
        """Cache key of a history: the inputs the method actually reads."""
        return history[-1].text

    def compute(self, keys: list[str], histories: list) -> np.ndarray:
        raise NotImplementedError

    def represent(self, histories: list) -> np.ndarray:
        started = time.perf_counter()
        keys = [self.key(h) for h in histories]
        unique = {}
        for k, h in zip(keys, histories):
            unique.setdefault(k, h)
        self.stats['items'] += len(histories)
        self.stats['unique_inputs'] += len(unique)
        table = self.compute(list(unique), list(unique.values())) if unique else np.zeros((0, self.dim), np.float32)
        row = {k: i for i, k in enumerate(unique)}
        out = np.asarray(table, np.float32)[[row[k] for k in keys]] if keys else np.zeros((0, self.dim), np.float32)
        self.stats['seconds'] += time.perf_counter() - started
        return out


class NoContext(Method):
    """Graph-only control: no context item is attached to any node (mask 0 everywhere)."""
    name = 'none'
    version = '1'
    dim = 1
    attaches = False

    def fingerprint(self):
        return dict(method='none')

    def compute(self, keys, histories):
        return np.zeros((len(keys), 1), np.float32)


def load(name: str, **options) -> Method:
    if name == 'none':
        return NoContext()
    module = importlib.import_module(f'context_features.methods.{name}')
    return module.METHOD(**options)
