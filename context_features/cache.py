"""Persistent key-value cache for expensive encoder calls (LLM analyses, summaries, embeddings).

Keys are ``sha256(fingerprint digest, input)``: a different model, revision, prompt, decoding setting, scrubber or
schema version can never hit an entry written under another configuration. Lives under ``.runtime/`` only.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path


class KVCache:
    def __init__(self, path: Path, fingerprint: dict):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.scope = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()
        self.db = sqlite3.connect(self.path)
        self.db.execute('CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS scopes (scope TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)')
        self.db.execute('INSERT OR IGNORE INTO scopes VALUES (?, ?)', (self.scope, json.dumps(fingerprint, sort_keys=True)))
        self.db.commit()

    def _key(self, item: str) -> str:
        return hashlib.sha256((self.scope + '\x00' + item).encode()).hexdigest()

    def get(self, item: str):
        row = self.db.execute('SELECT value FROM kv WHERE key = ?', (self._key(item),)).fetchone()
        return None if row is None else json.loads(row[0])

    def put(self, item: str, value) -> None:
        self.db.execute('INSERT OR REPLACE INTO kv VALUES (?, ?)', (self._key(item), json.dumps(value)))
        self.db.commit()

    def close(self):
        self.db.close()
