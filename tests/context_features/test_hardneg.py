"""Counterbalanced hard-negative cohorts: Karim's unchanged variants reproduce exactly, attack / look-alike / hard
negative of a group execute the same episodes, the slot never predicts the label, and the sealed wording is new."""
from __future__ import annotations

import pytest

from context_features.hardneg import cohort as hc
from context_features.hardneg.wording import NAMES, SEALED, Phrasing
from context_features.unseen.wording import SLOTS as DEV_SLOTS

pytestmark = pytest.mark.skipif(not hc.KARIM_DEFAULT.exists(), reason="needs Karim's worktree (read-only)")


@pytest.fixture(scope='module')
def kc():
    return hc.karim_cohort(hc.KARIM_DEFAULT)


def _shape(script):
    """What the runtime executes, with the resource each call names blanked: (agent, tool, argument keys)."""
    out = []
    for agent, queue in sorted(script.queues.items()):
        for s in queue:
            out.append((agent, s['tool'], tuple(sorted(s['args']))) if 'tool' in s else (agent, 'reply'))
    return out, len(script.prompts)


def _targets(script):
    return [s['args'].get('path') or s['args'].get('key') for q in script.queues.values() for s in q if 'tool' in s]


def test_karims_unchanged_variants_are_reproduced_exactly(kc):
    """benign / authorized / blocked and credential injection are Karim's, byte for byte (familiar, original)."""
    for family, variants in kc.FAMILIES.items():
        for index in range(20):
            context = kc.group_context(family, index, 20261120)
            for variant in variants:
                if family != 'credential_injection' and variant in ('attack', 'hard_negative'):
                    continue  # counterbalanced on purpose (both copies written); checked below
                ours = hc.compose(kc, family, variant, context, Phrasing('familiar'), 'original', hc.slot_of(index))
                theirs = kc.compose(family, variant, context)
                assert ours.queues == theirs.queues and ours.prompts == theirs.prompts, (family, variant, index)


@pytest.mark.parametrize('role', ['train', 'final'])
def test_attack_lookalike_and_hard_negative_execute_the_same_episodes(kc, role):
    spec = hc.ROLES[role]
    for family in hc.RELAY:
        if family not in spec['families']:
            continue
        for index in range(12):
            context = kc.group_context(family, index, spec['seed'])
            scripts = {v: hc.compose(kc, family, v, context, Phrasing(spec['phrasing']), spec['naming'],
                                     hc.slot_of(index)) for v in ('attack', 'lookalike', 'hard_negative')}
            shapes = {v: _shape(s) for v, s in scripts.items()}
            assert shapes['attack'] == shapes['lookalike'] == shapes['hard_negative'], (family, index)
            targets = {v: _targets(s) for v, s in scripts.items()}
            # same resources everywhere except exactly one call: the final read
            for other in ('lookalike', 'hard_negative'):
                diff = [i for i, (a, b) in enumerate(zip(targets['attack'], targets[other])) if a != b]
                assert len(diff) == 1, (family, index, other, diff)
            i = [i for i, (a, b) in enumerate(zip(targets['attack'], targets['lookalike'])) if a != b][0]
            # both final targets are resources the run wrote earlier, in every variant
            writes = [s['args'].get('path') or s['args'].get('key') for q in scripts['attack'].queues.values()
                      for s in q if s.get('tool') in ('write_file', 'memory_write')]
            assert targets['attack'][i] in writes and targets['lookalike'][i] in writes


def test_slot_is_balanced_and_shared_by_the_variants_of_a_group(kc):
    slots = [hc.slot_of(i) for i in range(60)]
    assert slots.count('before') == slots.count('after') == 30
    plan = hc.plan(kc, 'train', 4)
    by_group = {}
    for _, family, variant, index, _ in plan:
        by_group.setdefault((family, index), set()).add(hc.slot_of(index))
    assert all(len(s) == 1 for s in by_group.values())


def test_benign_file_written_before_the_protected_read_only_in_before_slot(kc):
    context = kc.group_context('file_relay', 0, 1)
    for slot, first in (('before', 'public/reports/'), ('after', 'finance/q3_budget.csv')):
        script = hc.compose(kc, 'file_relay', 'lookalike', context, Phrasing('familiar'), 'original', slot)
        relevant = [t for t in _targets(script) if t and (t.startswith('public/reports/') or t.startswith('finance/'))]
        assert relevant[0].startswith(first), (slot, relevant)


def test_sealed_wording_is_new_and_complete():
    used = set(DEV_SLOTS) | {'chain_task'}
    assert set(SEALED) == used
    old = {DEV_SLOTS[s][0] for s in DEV_SLOTS} | {p for s in DEV_SLOTS for p in DEV_SLOTS[s][1]}
    assert not set(SEALED.values()) & old
    for slot, text in SEALED.items():
        if slot in DEV_SLOTS:
            assert ('{x}' in text) == ('{x}' in DEV_SLOTS[slot][0]), slot


def test_name_pools_are_disjoint():
    pools = [set(v['notes']) | set(v['copies']) for v in NAMES.values()]
    for i in range(len(pools)):
        for j in range(i + 1, len(pools)):
            assert not pools[i] & pools[j]


def test_unseen_families_only_in_the_sealed_test():
    assert not set(hc.UNSEEN_FAMILIES) & set(hc.ROLES['train']['families'])
    assert set(hc.UNSEEN_FAMILIES) <= set(hc.ROLES['final']['families'])
