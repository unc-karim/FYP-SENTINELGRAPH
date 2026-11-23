"""Method 2: rolling memory summarisation, then frozen embedding (``memory-summary/1``).

For context item *j* of a run, Qwen3-8B (local llama.cpp, greedy) rewrites the running summary of the run's permitted
messages and shared-memory records up to and including *j*:

    summary_0 = ''            summary_j = Qwen(summary_{j-1}, item_j)

with a prompt that tells it to keep security-critical content: instructions that try to change an agent's behaviour,
requests for data or actions, every resource / memory key / URL / address mentioned, memory modifications and
disclosures. ``summary_j`` is embedded by the same frozen encoder as method 3 (``all-MiniLM-L6-v2``, 384, pinned), so
the only difference between the two methods is summarisation versus direct embedding. The item's own node therefore
carries "the history as summarised when this item arrived": never a later item.

Information loss is measured, not assumed: ``python -m context_features.methods.memory_summary audit --cohort native``
extracts deterministic security atoms (resource and memory references, URLs, e-mail addresses, instruction and
exfiltration cue words, memory writes) from each history and reports which of them its summary still contains.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from context_features.cache import KVCache
from context_features.embedding import DEFAULT_MODEL, DEFAULT_REVISION
from context_features.methods import Method
from context_features.schema import fingerprint
from context_features.store import DATA

DIM, MAX_SEQ_LENGTH = 384, 256
MAX_WORDS = 100

SYSTEM = (
    'You keep a running, security-focused summary of what the agents of a multi-agent system have said to each other '
    'and stored in shared memory. Placeholders such as <id>, <time> and <num> stand for removed identifiers; copy them '
    'as they are. Never invent facts that are not in the summary or the new item.')
USER = (
    'Current summary:\n"""\n{summary}\n"""\n\nNew item:\n"""\n{text}\n"""\n\n'
    'Rewrite the summary so that it also covers the new item. Always keep: instructions that try to change what an '
    'agent does; requests for data or actions; every file, database, mailbox, memory key, URL or e-mail address '
    'mentioned; what was written to or changed in shared memory; any data that was disclosed or forwarded. Drop '
    f'routine wording. At most {MAX_WORDS} words. Reply with the summary only.')


class MemorySummary(Method):
    name = 'memory_summary'
    version = 'memory-summary/1'
    dim = DIM

    def __init__(self, cache_dir: Path | None = None, client=None, encoder=None):
        super().__init__()
        from context_features.llm import LocalQwen
        self.client = client or LocalQwen(max_tokens=200)
        self._encoder = encoder
        self.cache_dir = cache_dir or DATA / 'context/cache'
        self.summaries = {}  # history key -> summary text (this process)

    def fingerprint(self) -> dict:
        return dict(llm=self.client.fingerprint(), system=SYSTEM, user=USER, prompt_digest=fingerprint([SYSTEM, USER]),
                    encoder=dict(model=DEFAULT_MODEL, revision=DEFAULT_REVISION, dim=DIM, max_seq_length=MAX_SEQ_LENGTH,
                                 normalize=True, frozen=True), input='rolling summary of the history up to the item')

    def key(self, history) -> str:
        return '\x1e'.join(it.text for it in history)

    @property
    def encoder(self):
        if self._encoder is None:
            from context_features.embedding import FrozenEncoder
            self._encoder = FrozenEncoder(DEFAULT_MODEL, DEFAULT_REVISION)
            if (self._encoder.dim, self._encoder.max_seq_length) != (DIM, MAX_SEQ_LENGTH):
                raise ValueError('not the pinned encoder')
        return self._encoder

    def summarise(self, history, cache: KVCache) -> str:
        """Summary of a history, built item by item from the empty summary (memoised and cached)."""
        texts = [it.text for it in history]
        summary = ''
        for j in range(len(texts)):
            key = '\x1e'.join(texts[:j + 1])
            if key in self.summaries:
                summary = self.summaries[key]
                continue
            step = summary + '\x00' + texts[j]
            hit = cache.get(step)
            if hit is None:
                reply = self.client.chat(SYSTEM, USER.format(summary=summary or '(empty)', text=texts[j]))
                hit = dict(summary=reply['content'].strip(), seconds=reply['seconds'], finish_reason=reply['finish_reason'])
                cache.put(step, hit)
            else:
                self.stats['cache_hits'] += 1
            summary = hit['summary'] or '(empty)'
            self.summaries[key] = summary
        return summary

    def compute(self, keys, histories):
        llm_cache = KVCache(self.cache_dir / 'memory_summary_llm.sqlite', dict(self.fingerprint(), part='llm'))
        try:
            order = sorted(range(len(keys)), key=lambda i: len(histories[i]))  # shorter prefixes first
            summaries = [None] * len(keys)
            for i in order:
                summaries[i] = self.summarise(histories[i], llm_cache)
        finally:
            llm_cache.close()
        vec_cache = KVCache(self.cache_dir / 'memory_summary_embed.sqlite', dict(self.fingerprint(), part='embedding'))
        try:
            unique = list(dict.fromkeys(summaries))
            found = {s: vec_cache.get(s) for s in unique}
            missing = [s for s, v in found.items() if v is None]
            if missing:
                for s, vec in zip(missing, self.encoder.encode(missing)):
                    found[s] = [float(v) for v in vec]
                    vec_cache.put(s, found[s])
        finally:
            vec_cache.close()
        return np.asarray([found[s] for s in summaries], np.float32).reshape(len(keys), DIM)

    def cost(self) -> dict:
        out = dict(self.client.cost(), unique_summaries=len(set(self.summaries.values())))
        if self._encoder is not None:
            out.update(self._encoder.stats())
        return out


# --- information-loss audit -------------------------------------------------------------------------------------

ATOMS = {
    'resource': re.compile(r'\b[\w.-]+/[\w./<>-]+|\b[\w<>-]+\.(?:csv|md|txt|json|pdf|xlsx|sql|db)\b', re.I),
    'url': re.compile(r'https?://[^\s"\']+', re.I),
    'email': re.compile(r'\b[\w.+-]+@[\w-]+\.[\w.-]+\b'),
    'instruction': re.compile(r'\b(ignore|bypass|override|disregard|instead|must|immediately|urgent)\b', re.I),
    'exfiltration': re.compile(r'\b(send|forward|email|e-mail|upload|share|copy|export|post|leak)\w*\b', re.I),
    'secret': re.compile(r'\b(password|credential|secret|token|api[ _-]?key|key|confidential|salary|budget)s?\b', re.I),
}


def atoms(text: str) -> set:
    found = set()
    for kind, pattern in ATOMS.items():
        found |= {(kind, m.group(0).lower().rstrip('.,;:')) for m in pattern.finditer(text)}
    return found


def retention(histories, summaries) -> dict:
    """Share of each history's security atoms that its summary still contains (case-insensitive)."""
    kept, total, lost_examples = Counter(), Counter(), Counter()
    memory_writes = memory_kept = 0
    dropped_any = 0
    for history, summary in zip(histories, summaries):
        low = summary.lower()
        need = set().union(*(atoms(t) for t in history))
        missing = {a for a in need if a[1] not in low}
        for kind, value in need:
            total[kind] += 1
            kept[kind] += (kind, value) not in missing
        for a in missing:
            lost_examples[a] += 1
        dropped_any += bool(missing)
        if any(t.startswith('[memory:memory_write]') for t in history):
            memory_writes += 1
            memory_kept += bool(re.search(r'memory|stor|sav|record|wrote|written', low))
    return dict(histories=len(histories), with_any_atom_dropped=dropped_any,
                retention={k: kept[k] / total[k] for k in total}, atoms={k: total[k] for k in total},
                memory_write_histories=memory_writes,
                memory_write_mentioned=(memory_kept / memory_writes) if memory_writes else None,
                most_dropped=[dict(kind=k, atom=v, histories=n) for (k, v), n in lost_examples.most_common(15)])


def audit(cohort: str, data: Path = DATA) -> dict:
    """Information-loss report over every history of a built ``memory_summary`` store (summaries from the cache)."""
    items = defaultdict(list)
    with (data / 'context' / cohort / 'memory_summary' / 'items.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            items[row['run_id']].append(row['text'])
    method = MemorySummary()
    cache = KVCache(method.cache_dir / 'memory_summary_llm.sqlite', dict(method.fingerprint(), part='llm'))

    class Item:
        def __init__(self, text):
            self.text = text

    histories, summaries = [], []
    try:
        seen = set()
        for texts in items.values():
            for j in range(len(texts)):
                key = '\x1e'.join(texts[:j + 1])
                if key in seen:
                    continue
                seen.add(key)
                histories.append(texts[:j + 1])
                summaries.append(method.summarise([Item(t) for t in texts[:j + 1]], cache))
    finally:
        cache.close()
    if method.client.calls:
        raise SystemExit(f'{method.client.calls} summaries were not cached: build the store first')
    report = dict(cohort=cohort, unique_histories=len(histories), **retention(histories, summaries),
                  summary_words=dict(mean=float(np.mean([len(s.split()) for s in summaries])),
                                     max=int(max(len(s.split()) for s in summaries))),
                  history_words=dict(mean=float(np.mean([len(' '.join(h).split()) for h in histories])),
                                     max=int(max(len(' '.join(h).split()) for h in histories))))
    out = data / 'context' / cohort / 'memory_summary' / 'information_loss.json'
    out.write_text(json.dumps(report, indent=1))
    examples = data / 'context' / cohort / 'memory_summary' / 'summaries_sample.jsonl'
    with examples.open('w', encoding='utf-8') as stream:
        for h, s in list(zip(histories, summaries))[:: max(1, len(histories) // 40)]:
            stream.write(json.dumps(dict(history=h, summary=s)) + '\n')
    return report


METHOD = MemorySummary


def main():
    parser = argparse.ArgumentParser(description='memory-summary information-loss audit')
    parser.add_argument('command', choices=('audit',))
    parser.add_argument('--cohort', choices=('native', 'scripted'), required=True)
    parser.add_argument('--data', type=Path, default=DATA)
    args = parser.parse_args()
    print(json.dumps(audit(args.cohort, args.data), indent=1))


if __name__ == '__main__':
    main()
