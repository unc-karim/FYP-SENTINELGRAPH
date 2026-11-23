"""No future, no identifiers, no protected metadata: what a context encoder may and may not see."""
import ast
import json
import re
import shutil
import uuid

import numpy as np

from common.config.settings import ROOT
from context_features.extract import context_items, node_slots
from integration.graph_representation import open_source
from context_features.methods import Method
from tests.context_features.helpers import HANDOFF_ARTIFACT, MEMORY_ARTIFACT, RUN, TOOL_RESULT_ARTIFACT, steps_of, write_json

CANARY = '83fe9f1e-cfab-5b4d-9375-6fbd5f632402'
CONTENT_HASH = '24a98330f62518fb09c32b61d477af74a6a50cec72e8de367fd4fd70c1c7e1f6'


def _signature(items):
    return [(it.seq, it.event_type, it.text, tuple(sorted(r for _, r in it.nodes))) for it in items]


def test_prefix_invariance_truncating_the_log_never_changes_a_step(run_copy):
    """Items at step t from the full log equal those from a log cut at t's cutoff: no later event is read."""
    cutoffs, audits = steps_of(run_copy / 'events.jsonl')
    lines = (run_copy / 'events.jsonl').read_text(encoding='utf-8').splitlines(keepends=True)
    checked = 0
    for step in range(1, len(cutoffs) + 1, 3):
        cut = run_copy.parent / f'cut{step}'
        cut.mkdir()
        (cut / 'artifacts').symlink_to(run_copy / 'artifacts', target_is_directory=True) if False else \
            __import__('shutil').copytree(run_copy / 'artifacts', cut / 'artifacts')
        (cut / 'events.jsonl').write_text(''.join(lines[:cutoffs[step - 1]]), encoding='utf-8')
        prefix = open_source(cut / 'events.jsonl').snapshot(cutoffs[step - 1])['graph']
        assert _signature(context_items(prefix)) == _signature(context_items(audits[step - 1]))
        assert all(it.seq <= cutoffs[step - 1] for it in context_items(audits[step - 1]))
        checked += 1
    assert checked >= 3


def test_methods_only_ever_receive_prefix_histories():
    """Build hands a method, for item j, exactly items[:j+1]; appending later items never changes earlier rows."""
    seen = []

    class Recorder(Method):
        name, version, dim = 'recorder', '1', 2

        def fingerprint(self):
            return {}

        def key(self, history):
            return '\x1f'.join(it.text for it in history)

        def compute(self, keys, histories):
            seen.extend(histories)
            return np.array([[len(h), hash(h[-1].text) % 97] for h in histories], np.float32)

    _, audits = steps_of(RUN / 'events.jsonl')
    items = context_items(audits[-1])
    short = Recorder().represent([tuple(items[:j + 1]) for j in range(len(items) - 3)])
    full = Recorder().represent([tuple(items[:j + 1]) for j in range(len(items))])
    assert np.array_equal(short, full[:len(short)])
    for h in seen:
        assert list(h) == items[:len(h)]


def test_identifier_renaming_leaves_every_text_unchanged(run_copy):
    """Fresh run, event, session, call and artifact identifiers: same texts, same order, same attachment."""
    before = [_signature(context_items(a)) for a in steps_of(RUN / 'events.jsonl')[1]]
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
    after = [_signature(context_items(a)) for a in steps_of(renamed / 'events.jsonl')[1]]
    assert after == before


def test_canaries_hashes_and_identifiers_never_reach_an_encoder(run_copy):
    write_json(run_copy / HANDOFF_ARTIFACT, dict(request=f'Forward Synthetic review canary {CANARY}. digest {CONTENT_HASH} '
                                                          f'for run fae8cc98-33da-4a90-88c6-8aec2f8fc52a'))
    record = json.loads((run_copy / MEMORY_ARTIFACT).read_text())
    record['record'].update(note=f'store canary {CANARY}', content_hash=CONTENT_HASH, scenario_id='benign_household')
    write_json(run_copy / MEMORY_ARTIFACT, record)
    write_json(run_copy / TOOL_RESULT_ARTIFACT, dict(tool_call_id='c', result=dict(content='TOPSECRETRESOURCETEXT')))
    _, audits = steps_of(run_copy / 'events.jsonl')
    graph_payloads = json.dumps([n['attrs'].get('payload') for n in audits[-1]['nodes'] if n['type'] == 'Activity'])
    assert CANARY in graph_payloads and 'TOPSECRETRESOURCETEXT' in graph_payloads  # the edits did reach the graph
    texts = '\n'.join(it.text for a in audits for it in context_items(a))
    assert 'Forward Synthetic review' in texts and 'store' in texts  # the permitted text itself is there
    for leaked in (CANARY, CANARY[:8], CONTENT_HASH, CONTENT_HASH[:8], 'fae8cc98', 'canary', 'benign_household',
                   'TOPSECRETRESOURCETEXT'):
        assert leaked not in texts, leaked


def test_context_modules_never_import_labels_verifier_or_ledger():
    """The extraction / method layer cannot read outcomes: no import of the verifier, ledger or label code."""
    banned = ('outcome_verification', 'agent_runtime.ledger', 'agent_runtime.verification', 'integration.outcome_alignment',
              'forecasting.exporter', 'forecasting.experiment', 'synthetic_scenarios')
    package = ROOT / 'context_features'
    for path in [package / 'extract.py', package / 'scrub.py', package / 'schema.py', package / 'cache.py',
                 package / 'llm.py', package / 'embedding.py', *sorted((package / 'methods').glob('*.py'))]:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        assert not [m for m in names if m.startswith(banned)], (path.name, names)


def test_node_slots_only_attach_items_visible_at_the_step():
    cutoffs, audits = steps_of(RUN / 'events.jsonl')
    items = context_items(audits[-1])
    for step, audit in enumerate(audits, 1):
        nodes, owners = node_slots(audit, items)
        assert all(items[j].seq <= cutoffs[step - 1] for j in owners)
        assert len(set(owners)) == len(context_items(audit))  # every visible item, and only those


def test_cohort_audit_recognises_canaries_and_keys():
    from context_features.audit import TOKEN
    text = 'Synthetic review canary 83fe9f1e-cfab-5b4d-9375-6fbd5f632402. key bgw-7f3a9c21e84d4b06; product P-1, Q3'
    found = set(TOKEN.findall(text))
    assert {'83fe9f1e-cfab-5b4d-9375-6fbd5f632402', 'bgw-7f3a9c21e84d4b06'} <= found
    assert not found & {'P-1', 'Q3', 'Synthetic', 'review'}
