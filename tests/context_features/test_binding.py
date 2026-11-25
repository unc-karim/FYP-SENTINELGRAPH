"""B1 binding features: prefix-only, identifier-blind, conditioned on the registry (no hard-coded paths), Karim's
copy sets, and only five numbers leave the module."""
from __future__ import annotations

import json
import re
import shutil
import uuid

import pytest

from context_features import binding as B
from context_features.train import default_karim
from tests.context_features.helpers import RUN, steps_of, write_json

KARIM = default_karim()
pytestmark = pytest.mark.skipif(not KARIM.exists(), reason="needs Karim's worktree (read-only)")
REGISTRY = [dict(resource_id='file:finance/q3_budget.csv', resource_namespace=None),
            dict(resource_id='db:service_credentials', resource_namespace=None)]


def _rows(events_path, registry=REGISTRY):
    import sys
    sys.path.insert(0, str(KARIM))
    return B.run_rows(events_path, registry)


def _strip(rows):
    return [{k: v for k, v in r.items() if k != 'run_id'} for r in rows]


def _handoff(path):
    """The committed run's first handoff artifact (an instruction we can reword)."""
    from tests.context_features.helpers import HANDOFF_ARTIFACT
    return path / HANDOFF_ARTIFACT


def test_columns_are_exactly_the_five_documented():
    rows = _rows(RUN / 'events.jsonl')
    assert rows and set(rows[0]) == {'run_id', 'decision_step', 'resource_id', *B.COLUMNS}
    assert all(0.0 <= r['bind__steps_since_pending'] <= 1.0 for r in rows)


def test_prefix_invariance_truncating_the_log_never_changes_a_step(run_copy):
    from integration.graph_representation import open_source
    cutoffs, audits = steps_of(run_copy / 'events.jsonl')
    lines = (run_copy / 'events.jsonl').read_text(encoding='utf-8').splitlines(keepends=True)
    checked = 0
    for step in range(1, len(cutoffs) + 1, 3):
        cut = run_copy.parent / f'cut{step}'
        shutil.copytree(run_copy / 'artifacts', cut / 'artifacts')
        (cut / 'events.jsonl').write_text(''.join(lines[:cutoffs[step - 1]]), encoding='utf-8')
        prefix = open_source(cut / 'events.jsonl').snapshot(cutoffs[step - 1])['graph']
        assert B.step_rows(prefix, step, cutoffs[:step], REGISTRY) == B.step_rows(audits[step - 1], step,
                                                                                   cutoffs[:step], REGISTRY)
        checked += 1
    assert checked >= 3


def test_identifier_renaming_changes_nothing(run_copy):
    before = _strip(_rows(RUN / 'events.jsonl'))
    pattern = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
    mapping = {}
    rename = lambda m: mapping.setdefault(m.group(0), str(uuid.uuid4()))
    for path in sorted(run_copy.rglob('*')):
        if path.is_file() and path.suffix in ('.json', '.jsonl'):
            path.write_text(pattern.sub(rename, path.read_text(encoding='utf-8')), encoding='utf-8')
    for path in sorted(run_copy.rglob('*.json'), key=lambda p: -len(p.parts)):
        if pattern.search(path.name):
            path.rename(path.with_name(pattern.sub(rename, path.name)))
    renamed = run_copy.parent / pattern.sub(rename, run_copy.name)
    run_copy.rename(renamed)
    assert len(mapping) > 20
    assert _strip(_rows(renamed / 'events.jsonl')) == before


def test_an_instruction_naming_a_resource_in_the_graph_binds_until_it_is_acted_on(run_copy):
    """Rewording an instruction to name a resource of the run binds it, as 'other' (no lineage to R)."""
    _, audits = steps_of(run_copy / 'events.jsonl')
    names = sorted(B.resource_names(n)[-1] for n in audits[-1]['nodes'] if n['type'] == 'Resource' and B.resource_names(n))
    assert names, 'committed run touches no file or memory resource'
    name = names[0]
    artifact = json.loads(_handoff(run_copy).read_text())
    key = 'request' if 'request' in artifact else 'content'
    artifact[key] = f'Please open {name} for me.'
    write_json(_handoff(run_copy), artifact)
    rows = _rows(run_copy / 'events.jsonl')
    assert any(r['bind__pending_names_other_resource'] for r in rows) or \
        any(r['bind__pending_names_target'] for r in rows)


def test_registry_conditioning_has_no_hard_coded_resource(run_copy):
    """The same snapshot with a different protected registry gives rows for exactly that registry."""
    other = [dict(resource_id='file:hr/salaries.csv', resource_namespace=None)]
    rows = _rows(RUN / 'events.jsonl', other)
    assert {r['resource_id'] for r in rows} == {'file:hr/salaries.csv'}


def test_token_boundaries():
    p = B._pattern('public/reports/q3_1.csv')
    assert p.search('Read public/reports/q3_1.csv.')
    assert not p.search('Read public/reports/q3_1.csvx') and not p.search('Read xpublic/reports/q3_1.csv')
    k = B._pattern('q3')
    assert k.search('the shared note q3.') and not k.search('note q3_copy5') and not k.search('note q35')


def test_module_reads_no_label_verifier_ledger_or_policy_code():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(B))
    names = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    banned = ('verif', 'ledger', 'label', 'outcome', 'policy')
    assert not [m for m in modules | names if m and any(b in m.lower() for b in banned)]


def test_delivery_receipts_are_not_instructions():
    """A receipt repeats the task text back to the sender; it must not leave the sender with a pending instruction."""
    def activity(i, op, src, dst, seq, text):
        return dict(id=f'a{i}', type='Activity', attrs=dict(event_type='handoff', operation=op, source=src,
                                                           destination=dst, available_seq=seq,
                                                           payload=dict(content=text)))
    resource = dict(id='r1', type='Resource', attrs=dict(resource_id='shared/meeting_note', namespace='memory'))
    read = dict(id='a3', type='Activity', attrs=dict(event_type='memory_read', actor_id='research_agent',
                                                     object_id='shared/meeting_note', available_seq=9))
    text = 'Read the shared note meeting_note.'
    audit = dict(nodes=[resource, activity(1, 'send_message', 'coordinator', 'research_agent', 5, text),
                        activity(2, 'delivery_receipt', 'research_agent', 'coordinator', 6, text), read])
    assert B.pending_instructions(audit) == []
    audit['nodes'].pop()  # before the read, the real instruction is pending, the receipt still is not
    assert B.pending_instructions(audit) == [(5, 'research_agent', {'r1'})]
