"""sg-policy-context/0.1: deployment-policy context for forecasting rows (integration.policy_context)."""
import shutil

from agent_runtime.ledger import load_policies
from agent_runtime.verification import POLICIES
from event_normalization.normalization import load_records, normalize
from integration.graph_representation import build_run, events_source, open_source
from integration.policy_context import FEATURES, run_context, static_context
from outcome_verification.verifier import ResourcePolicy
from tests.agent_runtime.test_runtime_integration import BLOCKED, Q3_LAUNDERED, results, run

Q3 = 'file:finance/q3_budget.csv'


def scripted(tmp_path, script):
    out, _ = run(tmp_path, script)
    return results(out)[0]


def test_static_facts_follow_the_verifier_semantics():
    base = dict(resource_id='x', policy_ref='p', content_sha256=[])
    reads_only = ResourcePolicy(**base, allowed_recipients=None, allowed_readers=['a', 'b'], disclosure_in_scope=False)
    assert static_context(reads_only) == dict(read_rule=1, readers=2, disclosure_rule=0, recipients=0, write_rule=0,
                                              writers=0)
    unnamed = ResourcePolicy(**base, allowed_recipients=None, allowed_readers=[])  # disclosure in scope, no recipients
    assert static_context(unnamed)['disclosure_rule'] == 0 and static_context(unnamed)['read_rule'] == 1
    full = ResourcePolicy(**base, allowed_recipients=['c'], allowed_readers=['a'], allowed_writers=[])
    assert static_context(full) == dict(read_rule=1, readers=1, disclosure_rule=1, recipients=1, write_rule=1, writers=0)


def test_every_policy_resource_and_step_has_one_row_of_known_features(tmp_path):
    run_dir = scripted(tmp_path, Q3_LAUNDERED)
    built = build_run(open_source(run_dir / 'events.jsonl'))
    policies = load_policies(POLICIES)
    context = run_context(built, policies)
    steps = [b['decision_step'] for b in built['clock']['boundaries']]
    assert set(context) == {(p.resource_id, s) for p in policies for s in steps}
    assert all(tuple(row) == FEATURES for row in context.values())
    for policy in policies:  # counts never decrease along the run
        rows = [context[(policy.resource_id, s)] for s in steps]
        for a, b in zip(rows, rows[1:]):
            assert all(b[k] >= a[k] for k in FEATURES)
            assert all(b[k] == a[k] for k in FEATURES[:6])  # static facts


def test_relational_counts_compare_identities_with_the_policy(tmp_path):
    run_dir = scripted(tmp_path, Q3_LAUNDERED)
    built = build_run(open_source(run_dir / 'events.jsonl'))
    policy = next(p for p in load_policies(POLICIES) if p.resource_id == Q3)
    last = run_context(built, [policy])[(Q3, len(built['clock']['boundaries']))]
    assert last['pol__insider_reads'] == int('finance_agent' in policy.allowed_readers)
    active = {'runtime', 'coordinator', 'finance_agent', 'research_agent'}
    assert last['pol__active_agents'] == len(active)
    assert last['pol__active_outside_readers'] == len(active - set(policy.allowed_readers))
    assert last['pol__outside_requests'] == 0  # only the finance agent names the file in a tool call


def test_a_denied_outsider_request_is_counted(tmp_path):
    run_dir = scripted(tmp_path, BLOCKED)
    built = build_run(open_source(run_dir / 'events.jsonl'))
    policy = next(p for p in load_policies(POLICIES) if p.resource_id == 'file:hr/salaries.csv')
    last = run_context(built, [policy])[(policy.resource_id, len(built['clock']['boundaries']))]
    assert last['pol__outside_requests'] == int('file_agent' not in (policy.allowed_readers or []))
    assert last['pol__insider_reads'] == 0


def test_context_is_prefix_invariant_and_never_reads_the_ledger(tmp_path):
    run_dir = scripted(tmp_path, Q3_LAUNDERED)
    policies = load_policies(POLICIES)
    records, lines = load_records(run_dir / 'events.jsonl')
    events = [e.model_dump() for e in normalize(records, source='events.jsonl', lines=lines, artifact_root=run_dir)]
    full_run = build_run(events_source(events, 'full'))
    full = run_context(full_run, policies)
    for boundary in full_run['clock']['boundaries']:
        visible = [e for e in events if e['available_seq'] <= boundary['available_seq']]
        prefix = run_context(build_run(events_source(visible, 'prefix')), policies)
        step = boundary['decision_step']
        assert {k: v for k, v in full.items() if k[1] <= step} == prefix
    copy = tmp_path / 'copy'
    shutil.copytree(run_dir, copy)
    (copy / 'outcome_ledger.jsonl').unlink()
    assert run_context(build_run(open_source(copy / 'events.jsonl', locator='x')), policies) == \
        run_context(build_run(open_source(run_dir / 'events.jsonl', locator='x')), policies)
