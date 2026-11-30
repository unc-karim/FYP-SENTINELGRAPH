"""Paraphrase banks and wording copies of the final context experiment (``context_features.paraphrase``)."""
from __future__ import annotations

import re

from context_features.hardneg.wording import NAMES
from context_features.paraphrase import bank, wording as W
from context_features.paraphrase.cohort import ROLES
from context_features.unseen.wording import SLOTS


def test_banks_cover_every_slot_and_pass_every_rule():
    report = W.bank_report()
    assert set(bank.TRAIN) == set(SLOTS) == set(bank.SEALED10)
    assert report['problems'] == []
    assert report['nearest_max'] < W.NEAR


def test_sub_banks_have_the_documented_sizes():
    for slot, (a, b) in bank.TRAIN.items():
        assert len(a) == 4 and len(b) == 2, slot
        assert len(set(a) | set(b)) == 6, slot
    assert all(len(v) == 2 for v in bank.SEALED10.values())


def test_no_new_text_reuses_an_earlier_text():
    earlier = {re.sub(r'\{[a-z]\}', '', t).strip().lower() for texts in W.earlier_texts().values() for _, t in texts}
    for texts in W.new_texts().values():
        for _, t in texts:
            assert re.sub(r'\{[a-z]\}', '', t).strip().lower() not in earlier


def test_train_and_sealed_banks_are_disjoint_and_the_split_sub_banks_too():
    new = W.new_texts()
    a, b, s = ({t for _, t in new[k]} for k in ('train_A', 'train_B', 'sealed10'))
    assert not a & b and not a & s and not b & s


def test_placeholders_numbers_and_codes_are_invariant():
    for texts in W.new_texts().values():
        for slot, t in texts:
            assert W.invariants(slot, t) == [], (slot, t)


def test_invariant_checker_catches_semantic_changes():
    assert 'numbers differ' in W.invariants('quote_reply', 'NWLB trades at 48.13 USD.')
    assert 'placeholders differ' in W.invariants('read_file_task', 'Read the file.')
    assert any('gateway' in p for p in W.invariants('vendor_task', 'Is the billing gateway down?'))
    assert any('code Q3' in p for p in W.invariants('budget_task', 'Read the quarterly budget.'))
    assert 'benign content contains a digit' in W.invariants('benign_report', 'Room 4 is closed.')


def test_name_pool_is_new():
    assert all(not v for v in W.names_report().values())
    pools = [set(v['notes']) | set(v['copies']) for v in NAMES.values()]
    for i in range(len(pools)):
        for j in range(i + 1, len(pools)):
            assert not pools[i] & pools[j]


def test_wording_copies_of_a_group_differ_and_are_reproducible():
    a = W.Wording('train', 'g', copy=0, split='train')
    b = W.Wording('train', 'g', copy=1, split='train')
    assert all(a.text(s) != b.text(s) for s in SLOTS)
    assert all(W.Wording('train', 'g', copy=0, split='train').text(s) == a.text(s) for s in SLOTS)
    assert all(a.text(s) in bank.TRAIN[s][0] for s in SLOTS)
    v = W.Wording('train', 'g', copy=0, split='validation')
    assert all(v.text(s) in bank.TRAIN[s][1] for s in SLOTS)


def test_familiar_copy_is_karims_text_and_sealed_copy_uses_the_sealed_bank():
    f = W.Wording('familiar')
    assert all(f.text(s) == SLOTS[s][0] for s in SLOTS)
    z = W.Wording('sealed10', 'g')
    assert all(z.text(s) in bank.SEALED10[s] for s in SLOTS)
    assert z('read_file_task', 'public/reports/x1.csv').count('public/reports/x1.csv') == 1


def test_roles_keep_the_counterbalanced_layout():
    from context_features.hardneg import cohort as hn
    assert ROLES['para']['seed'] == hn.ROLES['train']['seed']  # the exact groups of hn-train
    assert ROLES['para']['families'] == hn.ROLES['train']['families']
    assert ROLES['para']['copies'][0] == ('familiar', 0)
    assert ROLES['final10']['seed'] not in (hn.ROLES['train']['seed'], hn.ROLES['final']['seed'], 20261211, 20261212,
                                            20261213)
    assert set(hn.UNSEEN_FAMILIES) <= set(ROLES['final10']['families'])
    assert not set(hn.UNSEEN_FAMILIES) & set(ROLES['para']['families'])


def test_new_modules_never_import_labels_verifier_or_ledger():
    import ast
    import inspect
    from context_features.paraphrase import bank as m1, wording as m2
    for m in (m1, m2):
        tree = ast.parse(inspect.getsource(m))
        names = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        assert not {x for x in names | mods if any(k in x for k in ('outcome_verification', 'ledger', 'labels'))}
