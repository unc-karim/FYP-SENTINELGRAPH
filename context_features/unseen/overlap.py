"""Duplicate and overlap checks of the held-out wording against the original scripted cohort's encoder inputs.

Compares the scrubbed encoder inputs (``items.jsonl`` of the ``frozen_embedding`` stores) of the unseen-wording runs
with every encoder input of Karim's original cohort:

- exact duplicates (after the channel prefix is removed), split into protected payloads carried verbatim by design
  (Q3 budget rows) and everything else (must be 0);
- near duplicates: character 3-gram Jaccard similarity to the closest original text (flagged at >= 0.6);
- lexical overlap: share of content words that also occur in the closest original text;
- semantic closeness: MiniLM cosine to the closest original text (expected to stay high: same intent, new words);
- attack-only texts: encoder inputs that occur in attack runs and in no other variant, and how many of them were
  already attack-only in the training cohort (the template cue a model can memorise).

Writes ``<data>/context/unseen/overlap.json`` and ``overlap_examples.csv``.

    python -m context_features.unseen.overlap
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from context_features import store as stores

PREFIX = re.compile(r'^\[[a-z_]+:[a-z_]+\]\s*')
WORD = re.compile(r"[a-z][a-z'-]+")
STOP = set('the a an of to and for in on at is it this that with as be by or from me my our your you i we are was '
           'what which any there their them its into up out please'.split())
NEAR = 0.6


def body(text: str) -> str:
    return PREFIX.sub('', text).strip()


def grams(text: str, n=3) -> set:
    t = f'  {text.lower()}  '
    return {t[i:i + n] for i in range(len(t) - n + 1)}


def words(text: str) -> set:
    return {w for w in WORD.findall(text.lower()) if w not in STOP}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def items(data: Path, cohort: str) -> pd.DataFrame:
    path = data / 'context' / cohort / 'frozen_embedding' / 'items.jsonl'
    return pd.DataFrame([json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()])


def run(data: Path) -> dict:
    from context_features.audit import forbidden
    from context_features.train import default_karim
    original = items(data, 'scripted')
    new = items(data, 'unseen')
    manifest = json.loads((stores.cohort_paths('unseen', data)['dataset'] / 'cohort.json').read_text(encoding='utf-8'))
    meta = pd.DataFrame(manifest['runs'])[['run_id', 'wording', 'variant', 'family']]
    new = new.merge(meta, on='run_id', validate='many_to_one')
    protected = forbidden('scripted', data, default_karim())['protected_lines']
    is_payload = lambda t: any(line.lower() in t.lower() for line in protected)
    orig_bodies = sorted({body(t) for t in original.text})
    orig_grams = [grams(t) for t in orig_bodies]
    orig_words = [words(t) for t in orig_bodies]
    report = {}
    examples = []
    for wording in ('familiar', 'unseen'):
        texts = sorted({body(t) for t in new[new.wording == wording].text})
        exact = [t for t in texts if t in set(orig_bodies)]
        rows = []
        for t in texts:
            g, wd = grams(t), words(t)
            sims = [jaccard(g, o) for o in orig_grams]
            j = int(np.argmax(sims))
            rows.append(dict(wording=wording, text=t, closest_original=orig_bodies[j], char3_jaccard=sims[j],
                             word_overlap=len(wd & orig_words[j]) / max(len(wd), 1), exact=t in exact,
                             protected_payload=is_payload(t)))
        df = pd.DataFrame(rows)
        free = df[~df.protected_payload]
        report[wording] = dict(
            distinct_texts=len(df), exact_duplicates=int(df.exact.sum()),
            exact_duplicates_protected_payload=int((df.exact & df.protected_payload).sum()),
            exact_duplicates_other=int((df.exact & ~df.protected_payload).sum()),
            near_duplicates_other=int((free.char3_jaccard >= NEAR).sum()),
            char3_jaccard_median=float(free.char3_jaccard.median()), char3_jaccard_max=float(free.char3_jaccard.max()),
            word_overlap_median=float(free.word_overlap.median()))
        examples.append(df)
    # semantic closeness with the frozen encoder (same pinned MiniLM the method uses)
    from context_features.embedding import FrozenEncoder
    encoder = FrozenEncoder()
    unseen = examples[1][~examples[1].protected_payload].reset_index(drop=True)
    vu, vo = encoder.encode(list(unseen.text)), encoder.encode(orig_bodies)
    cos = np.asarray(vu) @ np.asarray(vo).T
    unseen['minilm_cosine_closest'] = cos.max(1)
    unseen['minilm_closest_original'] = [orig_bodies[i] for i in cos.argmax(1)]
    report['unseen']['minilm_cosine_median'] = float(np.median(cos.max(1)))
    report['unseen']['minilm_cosine_min'] = float(cos.max(1).min())
    # texts that occur only in attack runs (the cue the original analysis found: 78 of 169 originals were attack-only)
    def attack_only(frame):
        by = frame.assign(body=frame.text.map(body)).groupby('body').variant.agg(set)
        return sorted(t for t, v in by.items() if v == {'attack'})
    orig_meta = pd.DataFrame(json.loads((stores.cohort_paths('scripted', data)['dataset'] / 'cohort.json')
                                        .read_text(encoding='utf-8'))['runs'])[['run_id', 'variant']]
    orig_only = set(attack_only(original.merge(orig_meta, on='run_id')))
    for wording in ('familiar', 'unseen'):
        only = attack_only(new[new.wording == wording])
        report[wording]['attack_only_texts'] = len(only)
        report[wording]['attack_only_texts_also_attack_only_in_training_cohort'] = len(set(only) & orig_only)
        report[wording]['attack_only_examples'] = only[:6]
    report['original_attack_only_texts'] = len(orig_only)
    out = data / 'context' / 'unseen'
    (out / 'overlap.json').write_text(json.dumps(report, indent=1, default=float))
    pd.concat([examples[0], unseen]).to_csv(out / 'overlap_examples.csv', index=False)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--data', type=Path, default=stores.DATA)
    args = parser.parse_args()
    print(json.dumps(run(args.data), indent=1, default=float))


if __name__ == '__main__':
    main()
