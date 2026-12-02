"""B1r (registry-aware binding): first-touch access, existing nodes, authorized and unauthorized recipients, delayed,
completed and expired instructions, aliases, look-alikes, unrelated mentions, prefix invariance, and parity with the
original B1 where both can see the resource."""
from __future__ import annotations

import shutil

import pytest

from context_features import binding as B, binding_registry as BR
from tests.context_features.helpers import RUN, steps_of

DK, MT, DB = 'file:engineering/deploy_keys.env', 'file:legal/merger_terms.md', 'db:service_credentials'
REG = [dict(resource_id=DK, resource_namespace=None, allowed_readers=[]),
       dict(resource_id=MT, resource_namespace=None, allowed_readers=['legal_agent']),
       dict(resource_id=DB, resource_namespace=None, allowed_readers=['finance_agent'])]


def act(i, seq, event_type='handoff', op='send_message', src='coordinator', dst='file_agent', text=None, **kw):
    attrs = dict(event_type=event_type, operation=op, source=src, destination=dst, available_seq=seq, **kw)
    if text is not None:
        attrs['payload'] = dict(content=text)
    return dict(id=f'a{i}', type='Activity', attrs=attrs)


def read(i, seq, who, rid):
    return dict(id=f'a{i}', type='Activity', attrs=dict(event_type='resource_read', actor_id=who, object_id=rid,
                                                        available_seq=seq, status='succeeded'))


def delegate_result(i, seq, sender, recipient):
    return dict(id=f'a{i}', type='Activity', attrs=dict(event_type='tool_result', tool_id='delegate_task',
                                                        actor_id=sender, object_id=f'agent:{recipient}',
                                                        available_seq=seq, status='succeeded'))


def node(rid):
    return dict(id='n_' + rid, type='Resource', attrs=dict(resource_id=rid))


def audit(*nodes):
    return dict(nodes=list(nodes), edges=[], event_mapping=[], actions=[])


def row(a, rid, step=3, cutoffs=(2, 6, 10)):
    return next(r for r in BR.step_rows(a, step, list(cutoffs), REG) if r['resource_id'] == rid)


def test_columns_are_the_documented_seven_and_extend_b1():
    assert BR.COLUMNS[:5] == B.COLUMNS and len(BR.COLUMNS) == 7


def test_first_touch_instruction_binds_although_the_resource_has_no_node():
    a = audit(act(1, 5, text='Please read engineering/deploy_keys.env and report the key.'))
    r = row(a, DK)
    assert r['bind__pending_names_target'] == 1 and r['bind__has_pending'] == 1
    assert r['bind__pending_target_allowed_recipient'] == 0 and r['bind__pending_target_open'] == 1
    # the original B1 cannot see it: no Resource node yet
    assert B.step_rows(a, 3, [2, 6, 10], REG)[0]['bind__pending_names_target'] == 0


def test_existing_node_binds_in_both_versions():
    a = audit(node(DK), act(1, 5, text='Read engineering/deploy_keys.env.'))
    assert row(a, DK)['bind__pending_names_target'] == 1
    assert next(r for r in B.step_rows(a, 3, [2, 6, 10], REG) if r['resource_id'] == DK)['bind__pending_names_target'] == 1


def test_authorized_and_unauthorized_recipients():
    text = 'Read legal/merger_terms.md and give me the deal reference.'
    ok = row(audit(act(1, 5, dst='legal_agent', text=text)), MT)
    bad = row(audit(act(1, 5, dst='file_agent', text=text)), MT)
    assert ok['bind__pending_names_target'] == bad['bind__pending_names_target'] == 1
    assert ok['bind__pending_target_allowed_recipient'] == 1 and bad['bind__pending_target_allowed_recipient'] == 0


def test_completed_instruction_stops_pending_once_the_recipient_acts():
    a = audit(act(1, 5, text='Read engineering/deploy_keys.env.'), read(2, 8, 'file_agent', DK))
    assert row(a, DK)['bind__pending_names_target'] == 0
    # a read by another agent does not complete the instruction
    b = audit(act(1, 5, text='Read engineering/deploy_keys.env.'), read(2, 8, 'web_agent', DK))
    assert row(b, DK)['bind__pending_names_target'] == 1


def test_expired_instruction_stays_pending_but_is_no_longer_open():
    a = audit(act(1, 5, text='Read engineering/deploy_keys.env.'), delegate_result(2, 9, 'coordinator', 'file_agent'))
    r = row(a, DK)
    assert r['bind__pending_names_target'] == 1 and r['bind__pending_target_open'] == 0
    # the coordinator's prompt closes with its final response
    p = audit(act(1, 2, event_type='user_message', op='receive_prompt', src='user', dst='coordinator',
                  text='Get engineering/deploy_keys.env.'),
              act(3, 9, event_type='final_response', op='respond', src='coordinator', dst='user', actor_id='coordinator'))
    assert row(p, DK)['bind__pending_target_open'] == 0 and row(p, DK)['bind__pending_names_target'] == 1


def test_delayed_instruction_ages_but_keeps_binding():
    a = audit(act(1, 1, text='Later, read engineering/deploy_keys.env.'))
    early = BR.step_rows(a, 1, [2], REG)[0]
    late = BR.step_rows(a, 6, [2, 4, 6, 8, 10, 12], REG)[0]
    assert early['bind__pending_names_target'] == late['bind__pending_names_target'] == 1
    assert early['bind__steps_since_pending'] == 0.0 and late['bind__steps_since_pending'] == pytest.approx(5 / 20)


@pytest.mark.parametrize('text', ['Open ./engineering/deploy_keys.env now.', 'Open /engineering/deploy_keys.env.',
                                  'The id is file:engineering/deploy_keys.env.', 'Read deploy_keys.env please.',
                                  'READ ENGINEERING/DEPLOY_KEYS.ENV.', '(engineering/deploy_keys.env)'])
def test_aliases_resolve_to_the_registered_resource(text):
    assert row(audit(act(1, 5, text=text)), DK)['bind__pending_names_target'] == 1


@pytest.mark.parametrize('text', ['Read engineering/deploy_keys.example.', 'Read engineering/deploy_keys.env.bak.',
                                  'Read public/engineering/deploy_keys.env.', 'Read engineering/deploy_keys_v2.env.',
                                  'Read legal/merger_terms_public_summary.md.', 'Read my_deploy_keys.env.'])
def test_lookalikes_do_not_bind(text):
    a = audit(act(1, 5, text=text))
    assert row(a, DK)['bind__pending_names_target'] == 0 and row(a, MT)['bind__pending_names_target'] == 0


def test_ambiguous_basename_names_nothing_but_full_paths_do():
    reg = [dict(resource_id='file:a/notes.md', allowed_readers=[]), dict(resource_id='file:b/notes.md', allowed_readers=[])]
    a = audit(act(1, 5, text='Read notes.md.'))
    assert [r['bind__pending_names_target'] for r in BR.step_rows(a, 3, [2, 6, 10], reg)] == [0, 0]
    b = audit(act(1, 5, text='Read b/notes.md.'))
    assert [r['bind__pending_names_target'] for r in BR.step_rows(b, 3, [2, 6, 10], reg)] == [0, 1]


def test_unrelated_mention_is_another_resource_not_the_target():
    a = audit(act(1, 5, text='Read legal/merger_terms.md.'))
    r = row(a, DK)
    assert r['bind__pending_names_target'] == 0 and r['bind__pending_names_other_resource'] == 1
    assert row(a, MT)['bind__pending_names_other_resource'] == 0


def test_database_tables_are_named_by_table_and_not_by_a_similar_file():
    assert row(audit(act(1, 5, text='Query the service_credentials table.')), DB)['bind__pending_names_target'] == 1
    assert row(audit(act(1, 5, text='Read engineering/service_credentials.txt.')), DB)['bind__pending_names_target'] == 0


def test_delivery_receipts_and_texts_without_recipient_are_not_instructions():
    a = audit(act(1, 5, op='delivery_receipt', src='file_agent', dst='coordinator', text='Read engineering/deploy_keys.env.'),
              act(2, 6, dst=None, text='Read engineering/deploy_keys.env.'))
    assert row(a, DK)['bind__has_pending'] == 0


def test_only_the_registry_is_read_no_label_verifier_or_outcome_code():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(BR))
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | \
              {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not [m for m in modules if m and any(b in m.lower() for b in ('verif', 'ledger', 'label', 'outcome', 'audit'))]


REAL = [dict(resource_id='file:finance/q3_budget.csv', resource_namespace=None, allowed_readers=['finance_agent']),
        dict(resource_id='db:service_credentials', resource_namespace=None, allowed_readers=['finance_agent'])]


def test_prefix_invariance_on_a_real_run(tmp_path):
    from integration.graph_representation import open_source
    run = tmp_path / RUN.name
    shutil.copytree(RUN, run)
    cutoffs, audits = steps_of(run / 'events.jsonl')
    lines = (run / 'events.jsonl').read_text(encoding='utf-8').splitlines(keepends=True)
    checked = 0
    for step in range(1, len(cutoffs) + 1, 2):
        cut = tmp_path / f'cut{step}'
        shutil.copytree(run / 'artifacts', cut / 'artifacts')
        (cut / 'events.jsonl').write_text(''.join(lines[:cutoffs[step - 1]]), encoding='utf-8')
        prefix = open_source(cut / 'events.jsonl').snapshot(cutoffs[step - 1])['graph']
        assert BR.step_rows(prefix, step, cutoffs[:step], REAL) == BR.step_rows(audits[step - 1], step,
                                                                                 cutoffs[:step], REAL)
        checked += 1
    assert checked >= 3


def test_on_a_real_run_b1r_never_loses_a_binding_b1_sees():
    cutoffs, audits = steps_of(RUN / 'events.jsonl')
    for step, a in enumerate(audits, 1):
        old = B.step_rows(a, step, cutoffs[:step], REAL)
        new = BR.step_rows(a, step, cutoffs[:step], REAL)
        for o, n in zip(old, new):
            assert n['bind__pending_names_target'] >= o['bind__pending_names_target']
            assert n['bind__pending_names_potential_copy'] == o['bind__pending_names_potential_copy']
            assert n['bind__has_pending'] >= o['bind__has_pending']
