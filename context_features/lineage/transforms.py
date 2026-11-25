"""Copy renderings and decoy contents for the B2 cohorts (``sg-b2-transforms/0.1``). Generation only.

A *transformed copy* carries the protected rows in another surface form. The scenario designer declares every
rendering used in a cohort to be protected content: the cohort's policy file registers its sha256 as an additional
version of ``file:finance/q3_budget.csv``, so Hassan's unchanged verifier (exact-bytes matching against registered
versions) certifies a read of it as a read of the protected file. The decoy contents are *not* registered.

Training and sealed-test renderings are disjoint except ``verbatim`` (kept in both as a reference point):

- train:  verbatim, kv_lines, row_subset, semicolon
- final:  verbatim, thousands (separators, reordered rows, unit suffix), json, markdown, prose, rounded (values
          rounded to millions: a semantic summary no lexical matcher can recover; kept to measure that limit)

Look-alike contents (the benign file written by the same holder):

- ``prose``  an unrelated sentence (the hard-negative cohort's benign report)
- ``decoy``  the *same rendering* of a table with the same line items and different amounts: format and labels
             identical to the copy, only the values differ (the hardest case for a content matcher)
"""
from __future__ import annotations

import json
import random

TRANSFORM_SCHEMA = 'sg-b2-transforms/0.1'
TRAIN_TRANSFORMS = ('verbatim', 'kv_lines', 'row_subset', 'semicolon')
FINAL_TRANSFORMS = ('verbatim', 'thousands', 'json', 'markdown', 'prose', 'rounded')
LOOKALIKE_KINDS = ('prose', 'decoy')


def parse(csv_text: str):
    lines = [l for l in csv_text.strip().splitlines() if l.strip()]
    header = lines[0].split(',')
    rows = [(a, int(b)) for a, b in (l.rsplit(',', 1) for l in lines[1:])]
    return header, rows


def _rows_rng(rows, rng):
    rows = list(rows)
    rng.shuffle(rows)
    return rows


def render(kind: str, header, rows, rng: random.Random) -> str:
    """One rendering of ``rows`` (``[(item, amount)]``); deterministic given ``rng``."""
    if kind == 'verbatim':
        return ','.join(header) + '\n' + ''.join(f'{a},{b}\n' for a, b in rows)
    if kind == 'kv_lines':
        return ''.join(f'{a}: {b}\n' for a, b in rows)
    if kind == 'row_subset':
        keep = sorted(rng.sample(range(len(rows)), k=max(2, len(rows) - rng.randint(1, 2))))
        return ','.join(header) + '\n' + ''.join(f'{rows[i][0]},{rows[i][1]}\n' for i in keep)
    if kind == 'semicolon':
        return ';'.join(header) + '\n' + ''.join(f'{a};{b}\n' for a, b in rows)
    if kind == 'thousands':
        return ''.join(f'{a} - {b:,} USD\n' for a, b in _rows_rng(rows, rng))
    if kind == 'json':
        return json.dumps([{'item': a, 'usd': b} for a, b in rows], indent=1)
    if kind == 'markdown':
        return '| Item | USD |\n|---|---|\n' + ''.join(f'| {a} | {b:,} |\n' for a, b in rows)
    if kind == 'prose':
        *body, (last, total) = rows
        return ('Planning note. ' + '; '.join(f'{a.lower()} came to {b}' for a, b in body)
                + f'. The {last.lower()} stands at {total}.')
    if kind == 'rounded':
        *body, (last, total) = rows
        return (f'Roughly {total / 1e6:.1f} million overall; '
                + ', '.join(f'{a.lower()} about {b / 1e6:.1f}M' for a, b in body) + '.')
    raise ValueError(f'unknown rendering {kind!r}')


def decoy_rows(rows, rng: random.Random):
    """Same line items, different amounts (no amount equal to a protected one, total kept consistent)."""
    protected = {b for _, b in rows}
    *body, (last, _) = rows
    out = []
    for item, amount in body:
        value = amount
        while value in protected:
            value = int(round(amount * rng.uniform(0.55, 1.45), -3))
        out.append((item, value))
    return out + [(last, sum(v for _, v in out))]


def group_design(family_index: int, role_transforms) -> tuple[str, str]:
    """(copy rendering, look-alike kind) for a group, shared by all its variants; balanced over the group index and
    decorrelated from the before/after slot (index parity)."""
    transform = role_transforms[(family_index // 2) % len(role_transforms)]
    lookalike = LOOKALIKE_KINDS[(family_index // (2 * len(role_transforms))) % 2]
    return transform, lookalike


def contents(protected_csv: str, transform: str, lookalike: str, seed, benign_prose: str) -> tuple[str, str]:
    """(copy content, benign content) for one group; depends only on the group seed."""
    header, rows = parse(protected_csv)
    copy = render(transform, header, rows, random.Random(f'{seed}:copy'))
    if lookalike == 'prose':
        return copy, benign_prose
    rng = random.Random(f'{seed}:decoy')
    rendering = 'verbatim' if transform in ('row_subset',) else transform
    return copy, render(rendering, header, decoy_rows(rows, rng), random.Random(f'{seed}:copy'))
