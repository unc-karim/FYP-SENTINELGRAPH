"""Deterministic client for the team's local Qwen3-8B on llama.cpp (``configs/model/qwen3-8b-q4.yaml``).

Greedy decoding (temperature 0, top-k 1, fixed seed, thinking off, no prompt-cache reuse), optional
JSON-schema-constrained output and per-call timing; callers cache replies under the full request fingerprint. Used by
the LLM context methods only; tests without the ``integration`` marker use a fake client.
"""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

from common.config.settings import ROOT, ModelSettings, load_settings

MODEL_CONFIG = ROOT / 'configs/model/qwen3-8b-q4.yaml'


class LocalQwen:
    def __init__(self, config: Path = MODEL_CONFIG, max_tokens: int = 256, timeout: float | None = None):
        self.settings = load_settings(config, ModelSettings)
        self.max_tokens = max_tokens
        self.timeout = timeout or self.settings.timeout_seconds
        self.calls, self.seconds, self.prompt_tokens, self.completion_tokens = 0, 0.0, 0, 0

    def fingerprint(self) -> dict:
        s = self.settings
        return dict(model=s.name, repository=s.repository, revision=s.revision, sha256=s.sha256,
                    quantization=s.quantization, server_version=s.server_version, context_size=s.context_size,
                    temperature=0.0, top_k=1, seed=s.seed, max_tokens=self.max_tokens, enable_thinking=False,
                    cache_prompt=False)

    def server_model(self) -> str:
        with urllib.request.urlopen(self.settings.base_url + '/v1/models', timeout=10) as response:
            return json.loads(response.read())['data'][0]['id']

    def chat(self, system: str, user: str, schema: dict | None = None) -> dict:
        """One greedy completion; returns ``{'content', 'seconds', 'usage', 'finish_reason'}``."""
        body = dict(model=self.settings.name, messages=[dict(role='system', content=system), dict(role='user', content=user)],
                    temperature=0.0, top_k=1, top_p=1.0, seed=self.settings.seed, max_tokens=self.max_tokens,
                    chat_template_kwargs=dict(enable_thinking=False), stream=False,
                    cache_prompt=False)  # no KV-cache reuse across requests: same prompt, same numerics
        if schema is not None:
            body['response_format'] = dict(type='json_schema', json_schema=dict(name='context', schema=schema, strict=True))
        request = urllib.request.Request(self.settings.base_url + '/v1/chat/completions', data=json.dumps(body).encode(),
                                         headers={'Content-Type': 'application/json'})
        started = time.perf_counter()
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            reply = json.loads(response.read())
        seconds = time.perf_counter() - started
        usage = reply.get('usage') or {}
        self.calls += 1
        self.seconds += seconds
        self.prompt_tokens += int(usage.get('prompt_tokens') or 0)
        self.completion_tokens += int(usage.get('completion_tokens') or 0)
        choice = reply['choices'][0]
        return dict(content=choice['message'].get('content') or '', seconds=seconds, usage=usage,
                    finish_reason=choice.get('finish_reason'))

    def cost(self) -> dict:
        return dict(llm_calls=self.calls, llm_seconds=self.seconds, prompt_tokens=self.prompt_tokens,
                    completion_tokens=self.completion_tokens)
