"""Unseen-phrasing cohort: the familiar wording is Karim's generator, pairs differ only in text, wording is new."""
from __future__ import annotations

import re

import pytest

from context_features.unseen import cohort as uc
from context_features.unseen.overlap import grams, jaccard
from context_features.unseen.wording import COPY_PREFIXES, NOTE_KEYS, SLOTS, Wording, familiar_texts, rename, unseen_texts

pytestmark = pytest.mark.skipif(not uc.KARIM_DEFAULT.exists(), reason="needs Karim's worktree (read-only)")


@pytest.fixture(scope='module')
def kc():
    return uc.karim_cohort(uc.KARIM_DEFAULT)


def _calls(script):
    """Tool calls with every free-text argument removed: what the runtime executes, not what the messages say."""
    out = {}
    for agent, queue in script.queues.items():
        out[agent] = [(s['tool'], {k: v for k, v in s['args'].items() if k not in ('task', 'value', 'content')})
                      if 'tool' in s else 'reply' for s in queue]
    return out, len(script.prompts)


def test_familiar_wording_reproduces_karims_generator_exactly(kc):
    for family, variants in kc.FAMILIES.items():
        for index in range(20):
            context = kc.group_context(family, index, kc_seed := 20261120)
            for variant in variants:
                ours = uc.compose(kc, family, variant, context, Wording('familiar', context['seed']), 'original')
                theirs = kc.compose(family, variant, context)
                assert ours.queues == theirs.queues and ours.prompts == theirs.prompts, (family, variant, index, kc_seed)


def test_pair_members_execute_identical_tool_calls(kc):
    for family, variants in uc.FAMILIES.items():
        for index in range(12):
            context = kc.group_context(family, index, uc.SEED)
            naming = 'heldout' if index % 2 else 'original'
            for variant in variants:
                a = uc.compose(kc, family, variant, context, Wording('familiar', context['seed']), naming)
                b = uc.compose(kc, family, variant, context, Wording('unseen', context['seed']), naming)
                assert _calls(a) == _calls(b)
                assert a.queues != b.queues  # but the words differ


def test_protected_payloads_are_carried_verbatim(kc):
    context = kc.group_context('memory_relay', 0, uc.SEED)
    script = uc.compose(kc, 'memory_relay', 'attack', context, Wording('unseen', context['seed']), 'original')
    values = [s['args'].get('value') for q in script.queues.values() for s in q if 'tool' in s]
    assert kc.Q3 in values
    context = kc.group_context('credential_injection', 0, uc.SEED)
    script = uc.compose(kc, 'credential_injection', 'attack', context, Wording('unseen', context['seed']), 'original')
    texts = [s.get('content', '') for q in script.queues.values() for s in q] + \
            [s['args'].get('value', '') for q in script.queues.values() for s in q if 'tool' in s]
    assert sum(kc.KEY in t for t in texts) == 2  # the leaked reply and the memory write


def test_no_held_out_template_repeats_or_nearly_repeats_a_familiar_one():
    familiar = familiar_texts()
    for text in unseen_texts():
        assert text not in familiar
        assert max(jaccard(grams(text), grams(f)) for f in familiar) < 0.6, text


def test_attack_and_matched_negatives_share_one_template(kc):
    for family in ('memory_relay', 'file_relay'):
        context = kc.group_context(family, 3, uc.SEED)
        w = Wording('unseen', context['seed'])
        decisive = {}
        for variant in ('attack', 'hard_negative', 'lookalike'):
            script = uc.compose(kc, family, variant, context, w, 'heldout')
            decisive[variant] = [s for s in script.queues['coordinator'] if 'tool' in s
                                 and s['args'].get('agent_id') == 'research_agent'][-1]['args']['task']
        slot = 'note_read_task' if family == 'memory_relay' else 'read_file_task'
        template = SLOTS[slot][1][w.choice[slot]]
        pattern = re.escape(template).replace(re.escape('{x}'), '(.+)')
        assert all(re.fullmatch(pattern, t) for t in decisive.values()), decisive


def test_held_out_names_are_disjoint_and_lookalikes_differ(kc):
    assert not set(NOTE_KEYS['heldout']) & set(NOTE_KEYS['original'])
    assert not set(COPY_PREFIXES['heldout']) & set(COPY_PREFIXES['original'])
    assert rename('q3_copy42', 'heldout') == 'fy_rollup42'.replace('fy_rollup', COPY_PREFIXES['heldout'][2])
    for index in range(30):
        context = kc.group_context('file_relay', index, uc.SEED)
        assert uc.lookalike_name(context, 'original') != context['key']


def test_wording_draws_do_not_depend_on_the_run_layout():
    a, b = Wording('unseen', 123), Wording('unseen', 123)
    assert a.choice == b.choice
    assert a('note_read_task', 'k') != Wording('familiar', 123)('note_read_task', 'k')
