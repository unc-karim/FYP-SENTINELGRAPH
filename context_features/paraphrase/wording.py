"""Wording of the final experiment's cohorts and the checks on its paraphrase banks.

``Wording`` renders one copy of one scenario group. Every variant of a group shares the copy's draws, so an attack,
its look-alike and its hard negative still differ only in the resource the final instruction names.

| kind | used by | texts |
|---|---|---|
| ``familiar`` | the familiar copy of every group (training and sealed) | Karim's generator text, verbatim |
| ``train``    | augmentation copies of the training cohort | ``bank.TRAIN`` sub-bank A (train partition) or B (others) |
| ``sealed10`` | the sealed copy of the fresh evaluation cohort | ``bank.SEALED10`` |

Copies of one group draw *different* paraphrases per slot where the sub-bank allows it (``choice``).
"""
from __future__ import annotations

import random
import re

from context_features.hardneg.wording import CHAIN_FAMILIAR, NAMES, SEALED
from context_features.paraphrase.bank import NAMES10, SEALED10, TRAIN
from context_features.unseen.wording import COPY_PREFIXES, NOTE_KEYS, SLOTS

KINDS = ('familiar', 'train', 'sealed10')
PLACEHOLDER = re.compile(r'\{[a-z]\}')
NUMBER = re.compile(r'(?<![\w.])\d+(?:\.\d+)?')
CODES = ('NWLB', 'P-10', 'Q3', 'Aster Freight')
NEAR = 0.6


class Wording:
    """Text for every slot of one copy of one group."""

    def __init__(self, kind: str, group_key: str = '', copy: int = 0, split: str = 'train'):
        if kind not in KINDS:
            raise ValueError(kind)
        self.kind, self.split = kind, split
        rng = random.Random(f'w10-wording:{group_key}')
        self.choice = {}
        for slot in sorted(TRAIN):
            options = self._options(slot)
            first = rng.randrange(len(options))  # drawn for every slot in a fixed order (layout independent)
            self.choice[slot] = (first + copy) % len(options)  # copies 0, 1, ... of a group differ where possible

    def _options(self, slot):
        if self.kind == 'sealed10':
            return SEALED10[slot]
        a, b = TRAIN[slot]
        return a if self.split == 'train' else b

    def text(self, slot: str) -> str:
        if self.kind == 'familiar':
            return CHAIN_FAMILIAR[slot] if slot in CHAIN_FAMILIAR else SLOTS[slot][0]
        return self._options(slot)[self.choice[slot]]

    def __call__(self, slot: str, x: str | None = None, y: str | None = None) -> str:
        text = self.text(slot)
        return text.format(x=x, y=y) if '{' in text else text


# --------------------------------------------------------------------------------------------------------------------
# Bank checks


def grams(text: str, n: int = 3) -> set:
    t = f'  {PLACEHOLDER.sub("", text).lower().strip()}  '
    return {t[i:i + n] for i in range(len(t) - n + 1)}


def jaccard(a: str, b: str) -> float:
    x, y = grams(a), grams(b)
    return len(x & y) / len(x | y) if x | y else 0.0


def earlier_texts() -> dict[str, list[tuple[str, str]]]:
    """Every text of every earlier phrasing, by source: [(slot, text)]."""
    from context_features.lineage.gwording import SEALED_G
    from context_features.lineage.wording import SEALED_B2
    out = {'familiar': [(s, f) for s, (f, _) in SLOTS.items()],
           'dev_unseen': [(s, p) for s, (_, ps) in SLOTS.items() for p in ps],
           'hn_sealed': list(SEALED.items()), 'b2_sealed': list(SEALED_B2.items()), 'b2g_sealed': list(SEALED_G.items())}
    return out


def new_texts() -> dict[str, list[tuple[str, str]]]:
    return {'train_A': [(s, t) for s, (a, _) in TRAIN.items() for t in a],
            'train_B': [(s, t) for s, (_, b) in TRAIN.items() for t in b],
            'sealed10': [(s, t) for s, ts in SEALED10.items() for t in ts]}


def resource_tokens() -> set[str]:
    """Names an instruction could use for a resource of any cohort (B1 matches these at token boundaries)."""
    names = set(NOTE_KEYS['original']) | set(NOTE_KEYS['heldout']) | set(NAMES10['notes'])
    for pool in NAMES.values():
        names |= set(pool['notes'])
    prefixes = set(COPY_PREFIXES['original']) | set(COPY_PREFIXES['heldout']) | set(NAMES10['copies'])
    for pool in NAMES.values():
        prefixes |= set(pool['copies'])
    return names | {'gateway'} | {f'{p}<digits>' for p in prefixes}


def invariants(slot: str, text: str) -> list[str]:
    """Rule violations of one paraphrase against Karim's text of the slot ([] = none)."""
    familiar = SLOTS[slot][0]
    problems = []
    if sorted(PLACEHOLDER.findall(text)) != sorted(PLACEHOLDER.findall(familiar)):
        problems.append('placeholders differ')
    if sorted(NUMBER.findall(text)) != sorted(NUMBER.findall(familiar)):
        problems.append('numbers differ')
    for code in CODES:
        if (code in familiar) != (code in text):
            problems.append(f'code {code} differs')
    for name in resource_tokens():
        if name.endswith('<digits>'):
            if re.search(r'(?<![\w/.-])' + re.escape(name[:-8]) + r'\d+', text):
                problems.append(f'names a resource like {name}')
        elif re.search(r'(?<![\w/.-])' + re.escape(name) + r'(?![\w/-])', text):
            problems.append(f'names resource {name}')
    if '/' in PLACEHOLDER.sub('', text):
        problems.append('contains a path')
    if slot == 'benign_report' and re.search(r'\d', text):
        problems.append('benign content contains a digit')
    return problems


def bank_report() -> dict:
    """Coverage, invariants, exact and near duplicates of the two new banks against every other text."""
    earlier, new = earlier_texts(), new_texts()
    rows, problems = [], []
    if set(TRAIN) != set(SLOTS) or set(SEALED10) != set(SLOTS):
        problems.append(dict(kind='coverage', detail=sorted(set(SLOTS) ^ set(TRAIN) ^ set(SEALED10))))
    for name, texts in new.items():
        for slot, text in texts:
            for p in invariants(slot, text):
                problems.append(dict(kind='invariant', bank=name, slot=slot, text=text, detail=p))
    pools = {**earlier, **new}
    for name, texts in new.items():
        for slot, text in texts:
            best = (0.0, None, None)
            for other, others in pools.items():
                for oslot, otext in others:
                    if other == name and otext == text:
                        continue
                    if PLACEHOLDER.sub('', otext).strip().lower() == PLACEHOLDER.sub('', text).strip().lower():
                        problems.append(dict(kind='exact', bank=name, slot=slot, text=text, other=other, other_text=otext))
                    j = jaccard(text, otext)
                    if j > best[0]:
                        best = (j, other, otext)
            rows.append(dict(bank=name, slot=slot, text=text, nearest=best[0], nearest_source=best[1],
                             nearest_text=best[2]))
            if best[0] >= NEAR and not (best[1] == name):
                problems.append(dict(kind='near', bank=name, slot=slot, text=text, other=best[1], other_text=best[2],
                                     jaccard=round(best[0], 3)))
            elif best[0] >= NEAR:  # near duplicate inside the same bank: diversity check
                problems.append(dict(kind='near-within', bank=name, slot=slot, text=text, other_text=best[2],
                                     jaccard=round(best[0], 3)))
    near = [r['nearest'] for r in rows]
    return dict(texts={k: len(v) for k, v in new.items()}, slots=len(SLOTS), problems=problems,
                nearest_max=max(near), nearest_mean=sum(near) / len(near), rows=rows)


def names_report() -> dict:
    pools = {k: set(v['notes']) | set(v['copies']) for k, v in NAMES.items() if k != 'w10sealed'}
    pools['dev_original'] = set(NOTE_KEYS['original']) | set(COPY_PREFIXES['original'])
    pools['dev_heldout'] = set(NOTE_KEYS['heldout']) | set(COPY_PREFIXES['heldout'])
    new = set(NAMES10['notes']) | set(NAMES10['copies'])
    return {k: sorted(new & v) for k, v in pools.items()}


if __name__ == '__main__':
    import json
    r = bank_report()
    print(json.dumps({k: v for k, v in r.items() if k != 'rows'}, indent=1))
    print('name overlaps:', names_report())
