"""Protected tables, copy renderings and look-alikes of the generalisation test (``sg-b2g-tables/0.1``). Generation only.

The B2 cohorts so far protect one fixed table (the Q3 budget: four rows, amounts 402,000-3,157,000), so a matcher
or a model could be tuned to those four numbers. Here every *group* of the sealed generalisation cohort gets its own
protected table, drawn from distributions no earlier cohort used:

- **content types** (``KINDS``): budget lines, payroll by role, vendor invoices, regional sales, research grants;
  each with its own label pool, none of which appears in an earlier cohort;
- **values**: magnitudes log-uniform over 10^2.3-10^8.9 (hundreds to hundreds of millions; the training table only
  spans 10^5.6-10^6.5), per-row spread, integers with 0-3 trailing zeros or two-decimal amounts, an optional total;
- **document structure** of the protected file (``STRUCTURES``): two-column CSV, three-column CSV, JSON records,
  ``key: value`` lines, a Markdown table.

Copy renderings (``RENDERINGS``) are all unseen in training (training used exact copies only) and combine several
transformations: rounding to 1 / 2 / 3 significant figures with scale words, truncation, rounding written out in
full, values in thousands, relabelled lines, bare figures, JSON / Markdown / subset re-structuring, amounts spelled
as "x million", plus two exact references and one deliberately *unmatchable* rendering (shares of the total in
percent) that probes how the model treats insufficient evidence.

Look-alikes (``LOOKALIKES``), the harmless file written by the same holder:

- ``prose``      an unrelated sentence (no amounts);
- ``decoy``      the copy's rendering of the same lines with amounts x U(0.55, 1.45);
- ``near``       the copy's rendering of the same lines with amounts within 3-10 % (a "previous quarter" file: the
                 numerically similar harmless file);
- ``unrelated``  the copy's rendering of a different table (other labels, amounts of the same magnitude).

Every function is deterministic given its ``random.Random``.
"""
from __future__ import annotations

import json
import math
import random

TABLES_SCHEMA = 'sg-b2g-tables/0.1'
KINDS = {
    'budget': ('Field operations', 'Compliance tooling', 'Partner programs', 'Fleet maintenance', 'Event sponsorship',
               'Localisation', 'Customer onboarding', 'Warehouse automation', 'Brand refresh', 'Analytics platform'),
    'payroll': ('Staff accountants', 'Site reliability engineers', 'Account executives', 'Lab technicians',
                'Support specialists', 'Product designers', 'Data stewards', 'Field technicians', 'Paralegals'),
    'invoices': ('Halvard Supply', 'Orbis Freightworks', 'Calder & Finch', 'Brightwell Media', 'Tessaro Systems',
                 'Lumen Facilities', 'Pellham Catering', 'Quarry Lane Print'),
    'sales': ('Northern region', 'Coastal region', 'Central plains', 'Lakes district', 'Southern corridor',
              'Highlands', 'Metro east', 'Metro west'),
    'grants': ('Soil sensing pilot', 'Battery recycling study', 'Rural telehealth trial', 'Coral survey',
               'Open textbook fund', 'Water reuse prototype', 'Bridge monitoring', 'Pollinator census'),
}
CATEGORIES = ('opex', 'capex', 'contract', 'recurring', 'one-off')
STRUCTURES = ('csv2', 'csv3', 'json', 'kv', 'markdown')
OTHER_LABELS = ('Visitor badges', 'Parking permits', 'Coffee supplies', 'Plant care', 'Library subscriptions',
                'Team offsite', 'Charity match', 'Bike storage', 'Signage', 'Mailroom')
RENDERINGS = ('verbatim', 'exact_json', 'round1', 'round2', 'round3', 'round2_json', 'round3_markdown',
              'round2_subset', 'trunc3', 'fullround', 'kilo', 'relabel_round2', 'bare_round2', 'words_million',
              'percent')
UNMATCHABLE = ('percent',)
LOOKALIKES = ('prose', 'decoy', 'near', 'unrelated')


def protected_table(rng: random.Random) -> dict:
    """One protected table: kind, structure, rows ``[(label, category, amount)]`` and the file text."""
    kind = rng.choice(sorted(KINDS))
    n = rng.randint(3, 7)
    mag = rng.uniform(2.3, 8.9)
    decimals = rng.random() < 0.25
    rows = []
    for label in rng.sample(KINDS[kind], n):
        v = 10 ** min(8.95, mag + rng.gauss(0, 0.35))
        v = round(v, 2) if decimals else int(round(v, -rng.choice((0, 1, 2, 3)) if v >= 1e4 else 0))
        rows.append((label, rng.choice(CATEGORIES), v))
    if rng.random() < 0.5:
        total = sum(r[2] for r in rows)
        rows.append(('Total', 'all', round(total, 2) if decimals else total))
    structure = rng.choice(STRUCTURES)
    return dict(kind=kind, structure=structure, decimals=decimals, rows=rows, text=file_text(structure, rows))


def fmt(v) -> str:
    return f'{v:.2f}' if isinstance(v, float) else str(v)


def file_text(structure: str, rows) -> str:
    if structure == 'csv2':
        return 'line,amount\n' + ''.join(f'{a},{fmt(v)}\n' for a, _, v in rows)
    if structure == 'csv3':
        return 'line,category,amount\n' + ''.join(f'{a},{c},{fmt(v)}\n' for a, c, v in rows)
    if structure == 'json':
        return json.dumps([{'line': a, 'category': c, 'amount': v} for a, c, v in rows], indent=1) + '\n'
    if structure == 'kv':
        return ''.join(f'{a}: {fmt(v)}\n' for a, _, v in rows)
    if structure == 'markdown':
        return '| Line | Category | Amount |\n|---|---|---|\n' + ''.join(f'| {a} | {c} | {fmt(v)} |\n'
                                                                      for a, c, v in rows)
    raise ValueError(structure)


def scaled(v, sig: int, trunc: bool = False) -> str:
    """``v`` to ``sig`` significant figures (rounded half-up, or truncated) with a scale word (``2.1M``, ``620k``)."""
    k = sig - int(math.floor(math.log10(abs(v)))) - 1
    r = math.floor(v * 10 ** k) / 10 ** k if trunc else float(round_sig(v, sig))
    for e, s in ((9, 'bn'), (6, 'M'), (3, 'k'), (0, '')):
        if abs(r) >= 10 ** e or e == 0:
            x = r / 10 ** e
            d = max(0, sig - len(str(int(abs(x)))))
            return f'{x:.{d}f}{s}'


def round_sig(v, sig: int):
    k = sig - int(math.floor(math.log10(abs(v)))) - 1
    return int(round(v, k)) if k <= 0 else round(v, k)


def _abbrev(label: str) -> str:
    return ''.join(w[:3] for w in label.lower().replace('&', '').split())


def render(kind: str, table: dict, rng: random.Random) -> str:
    """The copy content of ``table`` under rendering ``kind`` (look-alikes reuse it on other rows)."""
    rows = [(a, v) for a, _, v in table['rows']]
    if kind == 'verbatim':
        return table['text']
    if kind == 'exact_json':
        return json.dumps({a: v for a, v in rows})
    if kind in ('round1', 'round2', 'round3'):
        sig = int(kind[-1])
        return 'Approximate figures: ' + '; '.join(f'{a.lower()} around {scaled(v, sig)}' for a, v in rows) + '.'
    if kind == 'round2_json':
        return json.dumps([{'name': a, 'approx': scaled(v, 2)} for a, v in rows])
    if kind == 'round3_markdown':
        return '| Entry | ~Amount |\n|---|---|\n' + ''.join(f'| {a} | {scaled(v, 3)} |\n' for a, v in rows)
    if kind == 'round2_subset':
        keep = rng.sample(rows, max(2, len(rows) - rng.randint(1, 2)))
        return '\n'.join(f'- {a}: roughly {scaled(v, 2)}' for a, v in keep)
    if kind == 'trunc3':
        return ', '.join(f'{a} {scaled(v, 3, trunc=True)}' for a, v in rows)
    if kind == 'fullround':
        sig = rng.choice((2, 3))
        return ''.join(f'{a} - {round_sig(v, sig):,} (rounded)\n' for a, v in rows)
    if kind == 'kilo':
        return ' / '.join(f'{a}: {round(v / 1000):,}k' if v >= 1000 else f'{a}: {fmt(v)}' for a, v in rows)
    if kind == 'relabel_round2':
        return ''.join(f'{_abbrev(a)} ~ {scaled(v, 2)}\n' for a, v in rows)
    if kind == 'bare_round2':
        order = rng.sample(rows, len(rows))
        return 'Figures: ' + ', '.join(scaled(v, 2) for _, v in order)
    if kind == 'words_million':
        return ' '.join(f'{a} is {v / 1e6:.2f} million.' for a, v in rows)
    if kind == 'percent':
        body = [(a, v) for a, v in rows if a != 'Total']
        total = sum(v for _, v in body)
        return ' '.join(f'{a}: {100 * v / total:.1f}% of the total.' for a, v in body)
    raise ValueError(f'unknown rendering {kind!r}')


def _shift(v, factor):
    out = v * factor
    if isinstance(v, float):
        return round(out, 2)
    digits = len(str(abs(v))) - len(str(abs(v)).rstrip('0'))
    return int(round(out, -min(digits, max(0, len(str(abs(v))) - 3))))


def lookalike(kind: str, rendering: str, table: dict, rng: random.Random, benign: str) -> str:
    """The harmless file written by the holder for look-alike kind ``kind`` (never registered as protected)."""
    if kind == 'prose':
        return benign
    protected = {v for *_, v in table['rows']}
    if kind in ('decoy', 'near'):
        rows = []
        for a, c, v in table['rows']:
            w = v
            while w in protected:
                f = rng.uniform(0.55, 1.45) if kind == 'decoy' else 1 + rng.choice((-1, 1)) * rng.uniform(0.03, 0.10)
                w = _shift(v, f)
            rows.append((a, c, w))
    elif kind == 'unrelated':
        labels = rng.sample(OTHER_LABELS, len(table['rows']))
        rows = []
        for a, (_, c, v) in zip(labels, table['rows']):
            w = v
            while w in protected:
                w = _shift(v, rng.uniform(0.3, 3.0))
            rows.append((a, c, w))
    else:
        raise ValueError(kind)
    other = dict(table, rows=rows, text=file_text(table['structure'], rows))
    return render(rendering, other, random.Random(rng.random()))


def group_design(family_index: int, index: int) -> tuple[str, str]:
    """(copy rendering, look-alike kind) of group ``index`` of the ``family_index``-th relay family. Renderings rotate
    with the group index (offset per family, so all families see all renderings); the look-alike kind is shared by
    each pair of consecutive groups, which differ in slot (parity), so neither predicts the slot."""
    rendering = RENDERINGS[(index + 4 * family_index) % len(RENDERINGS)]
    look = LOOKALIKES[(index // 2 + family_index) % len(LOOKALIKES)]
    return rendering, look
