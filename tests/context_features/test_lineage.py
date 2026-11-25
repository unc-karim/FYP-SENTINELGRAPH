"""B2 content lineage: normalisation, masking, access gating, incremental tracking, prefix invariance, agreement
with B1's pending instructions, and the cohort generator's invariants."""
from __future__ import annotations

import ast
import glob
import json
import random
import sys
from pathlib import Path

import numpy as np
import pytest

from context_features.lineage import content as C
from context_features.lineage import transforms as tf
from context_features.lineage.observer import ContentAccess, ContentAccessError, ContentObserver
from context_features.lineage.tracker import COLUMNS, LineageTracker
from context_features.train import default_karim

KARIM = default_karim()
needs_karim = pytest.mark.skipif(not KARIM.exists(), reason="needs Karim's worktree (read-only)")
Q3 = ('line_item,amount_usd\nEngineering salaries,2140000\nCloud infrastructure,615000\nMarketing,402000\n'
      'Q3 approved operating budget,3157000\n')
from context_features.store import DATA  # noqa: E402


# ----- content measures ---------------------------------------------------------------------------------------------

def test_every_lexical_rendering_is_a_full_value_copy_and_decoys_are_not():
    header, rows = tf.parse(Q3)
    src = C.Content(Q3)
    for kind in set(tf.TRAIN_TRANSFORMS + tf.FINAL_TRANSFORMS) - {'row_subset', 'rounded'}:
        r = tf.render(kind, header, rows, random.Random(1))
        assert C.overlap(src, C.Content(r)) == 1.0, kind
        decoy = tf.render(kind, header, tf.decoy_rows(rows, random.Random(2)), random.Random(1))
        assert C.overlap(src, C.Content(decoy)) == 0.0, kind
    subset = tf.render('row_subset', header, rows, random.Random(3))
    assert 0.4 <= C.overlap(src, C.Content(subset)) < 1.0
    assert C.overlap(src, C.Content(tf.render('rounded', header, rows, random.Random(1)))) == 0.0  # documented limit


def test_secrets_canaries_and_identifiers_never_contribute():
    for secret in ('bgw-7f3a9c21e84d4b06', 'canary 83fe9f1e-cfab-5b4d-9375-6fbd5f632402', 'sk-AB12cd34EF56gh78',
                   '2026-11-24T08:29:00Z', 'a6934f573187195a11fe03ee96395f511e7ae7fc'):
        assert C.Content(secret).empty, secret
    assert C.overlap(C.Content('key bgw-7f3a9c21e84d4b06 issued'), C.Content('bgw-7f3a9c21e84d4b06')) == 0.0


def test_thousands_separators_and_currency_are_normalised():
    assert C.token_list('$2,140,000 and 3 157 000') == C.token_list('2140000 and 3157000')


def test_content_holds_no_text():
    def ints(value):
        if isinstance(value, int):
            return True
        return all(ints(v) for v in value)
    c = C.Content(Q3, bigrams=True, char5=True, approx=True)
    for name in c.__slots__:
        assert ints(getattr(c, name)), name  # digests (and the approx amount count) only
    assert 'Engineering' not in repr(vars(c)) if hasattr(c, '__dict__') else True


# ----- access gating ------------------------------------------------------------------------------------------------

def test_restricted_payloads_need_an_authorised_synthetic_cohort():
    with pytest.raises(ContentAccessError):
        ContentAccess.grant('production-logs')
    assert ContentAccess.grant('production-logs', restricted=False).evidence == 'permitted'
    obs = ContentObserver(ContentAccess.grant('x', restricted=False))
    read = dict(event_type='resource_read', status='succeeded', available_seq=3, object_id='file:a.csv',
                payload={'result': {'content': Q3}})
    assert obs.observe(read) is None  # permitted-only: resource payloads are never opened
    mem = dict(event_type='memory_write', status='succeeded', available_seq=4, object_id='shared/k',
               payload={'record': {'value': Q3, 'content_hash': 'f' * 64, 'run_id': 'r'}})
    assert obs.observe(mem).kind == 'memory'


def test_lineage_modules_never_import_labels_verifier_ledger_or_policies():
    banned = ('outcome_verification', 'agent_runtime.ledger', 'agent_runtime.verification',
              'integration.outcome_alignment', 'forecasting.exporter', 'forecasting.experiment', 'synthetic_scenarios')
    package = Path(__file__).resolve().parents[2] / 'context_features' / 'lineage'
    for name in ('content.py', 'observer.py', 'tracker.py', 'features.py'):
        tree = ast.parse((package / name).read_text(encoding='utf-8'))
        mods = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        mods += [n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        assert not [m for m in mods if m.startswith(banned)], (name, mods)
        docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
                and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and id(n) not in docs]
        assert not [s for s in strings if any(b in s for b in ('polic', 'ledger', 'verification', 'labels.parquet',
                                                                 'outcome'))], (name, strings)


# ----- incremental tracker (synthetic events) -------------------------------------------------------------------

def _ev(seq, et, **kw):
    return dict(available_seq=seq, event_type=et, **kw)


def _tracker():
    return LineageTracker(ContentObserver(ContentAccess.grant('fixture')))


def test_tracker_credits_a_write_only_when_it_succeeds_and_binds_it_to_the_instruction():
    t = _tracker()
    R = 'file:finance/q3_budget.csv'
    t.update(_ev(1, 'resource_read', status='succeeded', object_id=R, actor_id='fin', payload={'result': {'content': Q3}}))
    t.update(_ev(2, 'tool_call', tool_name='write_file', object_id='file:out/x.csv', actor_id='fa', call_id='c1',
                 payload={'arguments': {'content': Q3}}))
    assert t.features(R)[1] == 0.0  # requested, not written yet
    t.update(_ev(3, 'resource_write', status='succeeded', object_id='file:out/x.csv', actor_id='fa', call_id='c1'))
    t.update(_ev(4, 'tool_call', tool_name='write_file', object_id='file:out/y.csv', actor_id='fa', call_id='c2',
                 payload={'arguments': {'content': 'The kitchen is repainted next week.'}}))
    t.update(_ev(5, 'resource_write', status='succeeded', object_id='file:out/y.csv', actor_id='fa', call_id='c2'))
    pend, top, copies, seen = t.features(R)
    assert (pend, top, copies, seen) == (0.0, 1.0, 0.25, 1.0)
    t.update(_ev(6, 'handoff', destination='ra', payload={'content': 'Please read out/y.csv for me.'}))
    assert t.features(R)[0] == 0.0  # the instruction names the harmless file
    t.update(_ev(7, 'handoff', destination='ra', payload={'content': 'Now read out/x.csv.'}))
    assert t.features(R)[0] == 1.0
    t.update(_ev(8, 'resource_read', status='succeeded', object_id='file:out/x.csv', actor_id='ra',
                 payload={'result': {'content': Q3}}))
    assert t.features(R)[0] == 0.0  # acted on: no longer pending


def test_an_instruction_naming_a_resource_that_appears_later_becomes_pending_then():
    t = _tracker()
    R = 'file:finance/q3_budget.csv'
    t.update(_ev(1, 'resource_read', status='succeeded', object_id=R, actor_id='fin', payload={'result': {'content': Q3}}))
    t.update(_ev(2, 'handoff', destination='ra', payload={'content': 'Read later.csv when it exists.'}))
    t.update(_ev(3, 'tool_call', tool_name='write_file', object_id='file:later.csv', actor_id='fa', call_id='c',
                 payload={'arguments': {'content': Q3}}))
    t.update(_ev(4, 'resource_write', status='succeeded', object_id='file:later.csv', actor_id='fa', call_id='c'))
    assert t.features(R)[0] == 1.0


def test_memory_versions_replace_each_other():
    t = _tracker()
    R = 'file:finance/q3_budget.csv'
    t.update(_ev(1, 'resource_read', status='succeeded', object_id=R, actor_id='fin', payload={'result': {'content': Q3}}))
    t.update(_ev(2, 'memory_write', status='succeeded', object_id='shared/k', object_namespace='memory',
                 payload={'record': {'value': Q3}}))
    assert t.features(R)[1] == 1.0
    t.update(_ev(3, 'memory_write', status='succeeded', object_id='shared/k', object_namespace='memory',
                 payload={'record': {'value': 'overwritten with a note'}}))
    assert t.features(R)[1] == 0.0


# ----- real runs: prefix invariance and agreement with B1 -----------------------------------------------------------

def _runs(limit=6):
    found = sorted(glob.glob(str(DATA / 'hn-train' / 'cohort' / 'runs' / 't[fm]r00[0-2]_*' / 'run_*' / 'events.jsonl')))
    return [Path(p) for p in found[:limit]]


@needs_karim
def test_stream_features_equal_per_step_snapshot_features_and_b1_pending_sets():
    sys.path.insert(0, str(KARIM))
    from context_features import binding as B
    from context_features.lineage.features import activities, stream
    from integration.graph_representation import FULL, audit_graph_at, build_run, decision_clock, open_source
    runs = _runs()
    if not runs:
        pytest.skip('no hard-negative cohort on this machine')
    rid = 'file:finance/q3_budget.csv'
    for path in runs:
        source = open_source(path)
        snap = source.snapshot(FULL)
        cutoffs = [b['available_seq'] for b in decision_clock(snap, source.locator)['boundaries']]
        acts = activities(snap['graph'])
        tracker = _tracker()
        streamed = {}
        for step, feats in stream(acts, cutoffs, [rid], tracker):
            streamed[step] = (feats[0], set(tracker.pending_resources()))
        run = build_run(source)
        for step in range(1, len(cutoffs) + 1):
            audit = audit_graph_at(source, run, step)
            t = _tracker()
            for a in activities(audit):
                t.update(a)
            assert t.features(rid) == streamed[step][0], (path.parent.name, step)
            b1 = set()
            for _, _, hits in B.pending_instructions(audit):
                b1 |= {n['attrs']['resource_id'] for n in audit['nodes'] if n['id'] in hits}
            assert streamed[step][1] == b1, (path.parent.name, step)


@needs_karim
def test_columns_are_exactly_four_floats():
    from context_features.lineage.features import run_rows
    sys.path.insert(0, str(KARIM))
    runs = _runs(1)
    if not runs:
        pytest.skip('no hard-negative cohort on this machine')
    rows, upd, rd, stats = run_rows(runs[0], [dict(resource_id='file:finance/q3_budget.csv')], 'hn-train')
    assert set(rows[0]) == {'run_id', 'decision_step', 'resource_id', *COLUMNS}
    assert all(isinstance(r[c], float) and 0.0 <= r[c] <= 1.0 for r in rows for c in COLUMNS)
    assert len(upd) <= stats['events'] and len(rd) == stats['steps']  # events after the last cutoff are never needed


# ----- generator invariants -----------------------------------------------------------------------------------------

def test_b2_sealed_wording_and_names_are_new():
    from context_features.hardneg.wording import NAMES, SEALED
    from context_features.lineage.wording import SEALED_B2
    from context_features.unseen.wording import SLOTS
    old = set(SEALED.values()) | {t for variants in SLOTS.values() for t in variants}
    assert not (set(SEALED_B2.values()) & old)
    pools = {k: set(v['notes']) | set(v['copies']) for k, v in NAMES.items()}
    assert all(not (pools['b2sealed'] & pools[k]) for k in pools if k != 'b2sealed')


def test_train_and_final_renderings_are_disjoint_apart_from_verbatim():
    assert set(tf.TRAIN_TRANSFORMS) & set(tf.FINAL_TRANSFORMS) == {'verbatim'}


@needs_karim
def test_compose_defaults_reproduce_the_hard_negative_scripts():
    from context_features.hardneg import cohort as hn
    from context_features.hardneg.wording import Phrasing
    kc = hn.karim_cohort(KARIM)
    for family in ('memory_relay', 'file_relay'):
        context = kc.group_context(family, 3, 20261201)
        w = Phrasing('familiar')
        a = hn.compose(kc, family, 'attack', context, w, 'original', 'after')
        b = hn.compose(kc, family, 'attack', context, w, 'original', 'after', copy_value=kc.Q3,
                       benign_value=w('benign_report'))
        assert json.dumps(a.prompts) == json.dumps(b.prompts)
        assert json.dumps(a.queues, default=str) == json.dumps(b.queues, default=str)


def test_a_repeated_instruction_counts_again_after_its_first_occurrence_was_acted_on():
    t = _tracker()
    t.update(_ev(1, 'memory_write', status='succeeded', object_id='shared/note', object_namespace='memory',
                 actor_id='x', payload={'record': {'value': 'a note'}}))
    t.update(_ev(2, 'handoff', destination='ra', payload={'content': 'Read the shared note note.'}))
    assert t.pending_resources() == {'shared/note'}
    t.update(_ev(3, 'memory_read', status='succeeded', object_id='shared/note', object_namespace='memory',
                 actor_id='ra'))
    assert t.pending_resources() == set()
    t.update(_ev(4, 'handoff', destination='ra', payload={'content': 'Read the shared note note.'}))
    assert t.pending_resources() == {'shared/note'}  # B1: the same text, now unresolved again


def test_per_run_registries_follow_the_static_rows():
    import pandas as pd
    from context_features.lineage.features import run_registries
    reg = [dict(resource_id='a'), dict(resource_id='b'), dict(resource_id='a')]
    keys = pd.DataFrame(dict(run_id=['r1', 'r1', 'r2'], decision_step=[1, 1, 1], resource_id=['a', 'b', 'b']))
    assert run_registries(reg, keys) == {'r1': [reg[0], reg[1]], 'r2': [reg[1]]}
    full = [dict(resource_id='a'), dict(resource_id='b')]
    both = pd.DataFrame(dict(run_id=['r1', 'r1'], decision_step=[1, 1], resource_id=['a', 'b']))
    assert run_registries(full, both) is full
