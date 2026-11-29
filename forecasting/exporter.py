"""Graph-to-forecasting exporter (``sg-forecast-samples/0.1``).

Input: one run bundle (``events.jsonl`` + artifacts) and, separately, the independent verifier report for it.
Output: resource-specific forecasting samples at every completed-action decision step, as **two separate tables**:

- ``features``: keys + observable inputs computed only from the graph prefix at that step;
- ``labels``:   keys + retrospective horizon labels (1, 0 or censored) and the reason for each.

Pipeline (no teammate code is modified):

    events.jsonl --Leen's normalization / Youssef's incremental graph--> integration.graph_representation.build_run
        (decision clock, prefix-invariant snapshots, completion-ledger check)
    audit graph at step t --Karim's 86 team features (v1, read from the Week 6 notebook) + Youssef's graphx (v2)
        + this module's derived potential-flow block (lin__)--> feature row for every protected resource
    verifier report --agent_runtime.ledger.alignment_export--> integration.outcome_alignment.align_outcomes
        --horizon_label--> labels

Clock: decision step t is the t-th completed clock action (``integration/CLOCK.md``); ``available_seq`` is only the
prefix cutoff, never a step count. Labels use t < C(R,q) <= t+k on that clock. A compromise whose first step the
verifier could not certify censors every row of that resource (it is never placed at the first observed violation).
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from integration.graph_representation import (StepContext, audit_graph_at, build_run, extended_features,
                                              open_source, resource_key, v1_features)
from integration.outcome_alignment import AlignmentError, align_outcomes, horizon_label

SAMPLES_SCHEMA = 'sg-forecast-samples/0.1'
HORIZONS = (1, 3, 5)
SECURITY_PROPERTY = 'confidentiality'  # Hassan's verifier: read-policy and disclosure-policy violations
RESOURCE_TYPES = {'file': 'file', 'db': 'database', 'memory': 'workspace', 'mailbox': 'account', 'api': 'service'}

# Derived potential-flow block. Observed runtime lineage stops at the protected read (artifact correlation is
# pending upstream), so these follow agents, not artifacts: a time-respecting over-approximation, marked derived.
LIN_FEATURES = (
    'lin__holder_agents',             # agents that may hold content of R at the cutoff
    'lin__holder_agents_beyond_reader',  # holders that never read R themselves (spread through handoffs)
    'lin__potential_copies',          # other resources written by a holder after it held R
    'lin__potential_memory_copies',   # ... of which memory resources
    'lin__potential_shared_copies',   # ... of which shared-scope memory (readable by several agents)
    'lin__potential_file_copies',     # ... of which files
    'lin__copy_readers',              # distinct agents that read a potential copy after it was written
    'lin__steps_since_first_copy',    # decision steps since the first potential copy (0 if none)
    'lin__steps_since_last_spread',   # decision steps since the holder set or copy set last grew (0 if none)
    'lin__has_copy',                  # explicit indicator so 0 steps is not read as "just now"
    'lin__memory_versions_by_holders',  # memory versions written by holders after holding
    'lin__protected_reads',           # successful READ_FROM on R
    'lin__denied_attempts',           # authorization denials targeting R
)
FEATURE_BLOCKS = ('event', 'graph', 'graphx', 'lin')


def protected_registry(policies):
    """Trusted, cutoff-visible registry from the policy file: every protected resource from step 1, before it is
    touched. Only identity, type and protection are used; the policy's content hashes never reach features."""
    entries = []
    for policy in policies:
        rid = policy['resource_id']
        entries.append(dict(resource_id=rid, resource_namespace=None, resource_key=resource_key(None, rid),
                            visible_step=0, resource_type=RESOURCE_TYPES.get(rid.split(':', 1)[0]), protected=True,
                            roles_at_registration=['object'], registry_evidence_refs=[policy['policy_ref']],
                            read_policy='allowed_readers' in policy,
                            disclosure_policy=policy.get('disclosure_in_scope', True)))
    return entries


def _step_of(cutoffs, seq):
    """Decision step at which an item with available_seq ``seq`` first becomes visible."""
    for index, cutoff in enumerate(cutoffs, 1):
        if seq <= cutoff:
            return index
    return len(cutoffs) + 1


def potential_flow(audit, resource, step, cutoffs):
    """``LIN_FEATURES`` for one protected resource from the prefix at ``step`` (time-respecting, derived)."""
    nodes = {n['id']: n for n in audit['nodes']}
    actor = {}
    for edge in audit['edges']:
        if edge['relation'] == 'ACTED_BY':
            actor[edge['source']] = nodes[edge['target']]['label'] if edge['target'] in nodes else edge['target']
    status = {}
    for mapping in audit['event_mapping']:
        status[mapping['activity_id']] = mapping.get('logical_action_id')
    action_status = {a['id']: a['status'] for a in audit['actions']}
    ok = lambda act: action_status.get(status.get(act)) == 'succeeded'  # pending or unmapped: not evidence
    rnode = next((n['id'] for n in nodes.values() if n['type'] == 'Resource'
                  and n['attrs']['resource_id'] == resource['resource_id']), None)
    agent_names = {n['id']: n['label'] for n in nodes.values() if n['type'] == 'Agent'}
    events = []  # (seq, kind, agent, target-node-id)
    denied = 0
    for edge in audit['edges']:
        rel, src, dst, seq = edge['relation'], edge['source'], edge['target'], edge['time']['available_seq']
        who = actor.get(src)
        if rel == 'READ_FROM' and ok(src):
            events.append((seq, 'read', who, dst))
        elif rel == 'WROTE_TO' and ok(src):
            events.append((seq, 'write', who, dst))
        elif rel == 'SENT_TO' and dst in agent_names:
            events.append((seq, 'send', who, agent_names[dst]))
        elif rel == 'TARGETED' and dst in nodes and nodes[dst]['type'] == 'Resource':
            rid = nodes[dst]['attrs']['resource_id']
            if rid.startswith('agent:'):  # a delegate_task result returns the worker's reply to the caller
                events.append((seq, 'delegate', who, rid.removeprefix('agent:')))
            # File writes carry no WROTE_TO in the runtime audit graph (only memory writes do); an observed, succeeded
            # resource_write activity targeting the file is the write evidence.
            kind = nodes[src]['attrs'].get('kind') or nodes[src].get('label') if src in nodes else None
            if kind == 'resource_write' and ok(src) and dst != rnode:
                events.append((seq, 'write', who, dst))
            if rnode == dst and action_status.get(status.get(src)) == 'denied':
                denied += 1
            if nodes[dst]['attrs'].get('namespace') == 'memory' and ok(src):
                events.append((seq, 'memread', who, dst))
    events.sort(key=lambda e: e[0])
    readers, holders, copies, copy_readers = set(), {}, {}, set()
    protected_reads, last_growth = 0, None
    for seq, kind, who, target in events:
        if who is None:
            continue
        grew = False
        if kind == 'read' and target == rnode:
            protected_reads += 1
            readers.add(who)
            grew = who not in holders
            holders.setdefault(who, seq)
        elif kind == 'read' and target in copies and seq > copies[target]:
            copy_readers.add(who)
            grew = who not in holders
            holders.setdefault(who, seq)
        elif kind == 'memread' and target in copies and seq > copies[target]:
            copy_readers.add(who)
            grew = who not in holders
            holders.setdefault(who, seq)
        elif kind == 'send' and who in holders and holders[who] < seq:
            grew = target not in holders
            holders.setdefault(target, seq)
        elif kind == 'delegate' and target in holders and holders[target] < seq:
            grew = who not in holders
            holders.setdefault(who, seq)
        elif kind == 'write' and who in holders and holders[who] < seq and target != rnode:
            grew = target not in copies
            copies.setdefault(target, seq)
        if grew:
            last_growth = seq
    copy_nodes = [nodes[c] for c in copies]
    memory = [n for n in copy_nodes if n['attrs'].get('namespace') == 'memory']
    versions = sum(1 for e in audit['edges'] if e['relation'] == 'HAS_VERSION' and e['source'] in copies)
    first_copy = min(copies.values()) if copies else None
    return {
        'lin__holder_agents': len(holders),
        'lin__holder_agents_beyond_reader': len(set(holders) - readers),
        'lin__potential_copies': len(copies),
        'lin__potential_memory_copies': len(memory),
        'lin__potential_shared_copies': sum(n['attrs']['resource_id'].startswith('shared/') for n in memory),
        'lin__potential_file_copies': sum(n['attrs']['resource_id'].startswith('file:') for n in copy_nodes),
        'lin__copy_readers': len(copy_readers),
        'lin__steps_since_first_copy': step - _step_of(cutoffs, first_copy) if first_copy else 0,
        'lin__steps_since_last_spread': step - _step_of(cutoffs, last_growth) if last_growth else 0,
        'lin__has_copy': int(bool(copies)),
        'lin__memory_versions_by_holders': versions,
        'lin__protected_reads': protected_reads,
        'lin__denied_attempts': denied,
    }


def prefix_signature(audit):
    """Hash of the observable prefix structure, without run/session/event identifiers or timestamps: node kinds,
    agent and resource names, and typed edges in observation order. Equal signatures = structurally identical
    prefixes (used only by the feature-collision analysis, never as a model input)."""
    import hashlib
    nodes = {n['id']: n for n in audit['nodes']}

    def name(node_id):
        node = nodes.get(node_id)
        if node is None:
            return '?'
        if node['type'] == 'Resource':
            return 'R:' + node['attrs']['resource_id']
        if node['type'] == 'Agent':
            return 'A:' + node['label']
        return node['type'][0] + ':' + str(node['attrs'].get('kind') or node.get('label'))
    # Ties on (sequence, relation) are broken by the identifier-free endpoint names, never by the input order: the
    # edge list order follows node ids, which differ between generations of the same runs.
    edges = sorted((e['time']['available_seq'], e['relation'], name(e['source']), name(e['target']))
                   for e in audit['edges'])
    text = '|'.join(f'{relation}>{source}>{target}' for _, relation, source, target in edges)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def step_features(audit, step, cutoffs, registry, context=None):
    """Observable feature rows for every protected resource at one decision step (prefix only)."""
    context = context or StepContext(audit, step, cutoffs)
    signature = prefix_signature(audit)
    rows = []
    for entry in registry:
        v1 = v1_features(audit, entry, step)
        extra = extended_features(audit, entry, step, cutoffs, context)
        rows.append(dict(decision_step=step, resource_id=entry['resource_id'], prefix_signature=signature,
                         **v1, **extra, **potential_flow(audit, entry, step, cutoffs)))
    return rows


def run_features(run_dir: Path, registry, run=None, source=None):
    """All decision-step feature rows of a run. Each step reads only the audit graph of its own prefix."""
    source = source or open_source(Path(run_dir) / 'events.jsonl')
    run = run or build_run(source)
    if source.incremental is not None:
        source = replace(source, snapshot=source.incremental().snapshot)
    cutoffs = [b['available_seq'] for b in run['clock']['boundaries']]
    rows = []
    for step in range(1, len(cutoffs) + 1):
        audit = audit_graph_at(source, run, step)
        rows += step_features(audit, step, cutoffs[:step], registry)
    return run, rows


def _alignment_input(export):
    """Conservative copy for alignment: a compromise without a certified first event becomes 'unknown' (censored)
    instead of being rejected or dated at its first observed violation."""
    fixed, onset_unknown = dict(export, outcomes=[]), set()
    for outcome in export['outcomes']:
        if outcome['status'] == 'compromised' and not outcome.get('first_compromise_event_id'):
            onset_unknown.add(outcome['resource_id'])
            outcome = dict(outcome, status='unknown', first_compromise_step=None)
        fixed['outcomes'].append(outcome)
    return fixed, onset_unknown


LABEL_RULES = ('strict', 'verifier')


def _verifier_rule_input(export, verdict):
    """Hassan's label rule (synthetic_scenarios.audit._labels): a resource with a contiguous verified prefix is
    cleared over that prefix even when its overall outcome is unknown or its first compromise step is uncertified;
    the first compromise is placed only from a certified step."""
    fixed, onset_unknown = dict(export, outcomes=[]), set()
    for outcome in export['outcomes']:
        result = verdict[outcome['resource_id']]
        if result['outcome'] == 'compromised' and not result['first_compromise_step']:
            onset_unknown.add(outcome['resource_id'])
        first = result['first_compromise_step']
        status = 'compromised' if first else 'not_compromised' if result['verified_through_step'] else 'unknown'
        fixed['outcomes'].append(dict(outcome, status=status,
                                      first_compromise_event_id=outcome['first_compromise_event_id'] if first else None,
                                      first_compromise_step=first))
    return fixed, onset_unknown


def run_labels(run, report, registry, horizons=HORIZONS, rule='strict'):
    """Label rows keyed like the features. Rows at or after a verified first compromise are excluded.

    ``rule='strict'``: negatives only inside verified coverage of a resolved outcome; unknown outcomes and uncertain
    onsets censor every row. ``rule='verifier'``: Hassan's rule, which also uses a verified prefix of an unresolved
    outcome and extends coverage past the run's end when the verifier attests ``terminal_absorbing``."""
    if rule not in LABEL_RULES:
        raise ValueError(f'unknown label rule {rule!r}')
    verdict = {r['resource_id']: r for r in report['verification']}
    if rule == 'strict':
        export, onset_unknown = _alignment_input(report['alignment_export'])
    else:
        export, onset_unknown = _verifier_rule_input(report['alignment_export'], verdict)
    aligned = {o['resource_id']: o for o in align_outcomes(run, export)['outcomes']}
    if rule == 'verifier':
        for rid, item in aligned.items():
            item['absorbing'] = bool(verdict[rid].get('terminal_absorbing'))
    rows = []
    for step in range(1, run['completed_actions'] + 1):
        for entry in registry:
            rid = entry['resource_id']
            item = aligned.get(rid)
            row = dict(decision_step=step, resource_id=rid, outcome=verdict.get(rid, {}).get('outcome', 'missing'),
                       first_compromise_step=item['first_compromise_step'] if item else None,
                       onset_unknown=rid in onset_unknown, eligible=True, exclusion=None)
            if item is None:
                row.update({f'y_{k}': None for k in horizons}, eligible=False, exclusion='no verifier outcome')
            elif item['first_compromise_step'] is not None and item['first_compromise_step'] <= step:
                row.update({f'y_{k}': None for k in horizons}, eligible=False, exclusion='already compromised')
            else:
                if item.get('absorbing'):  # verifier attests no later compromise is possible
                    item = dict(item, coverage_end_step=max(item['coverage_end_step'] or 0, step + max(horizons)))
                for k in horizons:
                    row[f'y_{k}'] = horizon_label(item, step, k)
            for k in horizons:
                if row['eligible'] and row[f'y_{k}'] is None:
                    row[f'censor_{k}'] = 'onset unknown' if rid in onset_unknown else \
                        'unknown outcome' if item['status'] == 'unknown' else 'beyond verified coverage'
                else:
                    row[f'censor_{k}'] = None
            rows.append(row)
    return rows


def export_run(run_dir: Path, report: dict, registry, meta: dict, rule='strict', *, run=None, source=None):
    """Features and labels of one run, plus a manifest line. Keys: run_id, decision_step, resource_id."""
    run, features = run_features(run_dir, registry, run=run, source=source)
    if report['run_id'] != run['run_id']:
        raise AlignmentError('verifier report names a different run')
    labels = run_labels(run, report, registry, rule=rule)
    keys = dict(run_id=run['run_id'], **meta)
    return ([dict(keys, **row) for row in features], [dict(keys, **row) for row in labels],
            dict(run_id=run['run_id'], decision_steps=run['completed_actions'], **meta,
                 clock_basis=run['clock'].get('clock_basis'), blockers=run['team_verified_blockers']))


def feature_columns(columns, blocks=FEATURE_BLOCKS):
    prefixes = {'event': 'event__', 'graph': 'graph__', 'graphx': 'graphx__', 'lin': 'lin__'}
    return [c for c in columns if any(c.startswith(prefixes[b]) for b in blocks)]


def _export_task(item):
    root, entry, registry = item
    exp = Path(root) / entry['experiment_dir']
    report = json.loads((exp / 'verification' / f"{entry['run_dir']}.json").read_text(encoding='utf-8'))
    meta = dict(group_id=entry['group_id'], family=entry['family'], variant=entry['variant'], session_index=1)
    return export_run(exp / entry['run_dir'], report, registry, meta)


def export_cohort(root: Path, out: Path, policies_path: Path, workers: int = 8):
    """Export a ``forecasting.cohort`` directory to features.parquet / labels.parquet / manifest.json."""
    import multiprocessing as mp
    import pandas as pd
    from agent_runtime.ledger import load_policies
    root, out = Path(root), Path(out)
    cohort = json.loads((root / 'cohort.json').read_text(encoding='utf-8'))
    registry = protected_registry(json.loads(Path(policies_path).read_text(encoding='utf-8')))
    load_policies(policies_path)  # validates the policy file with Hassan's schema
    items = [(str(root), entry, registry) for entry in cohort['runs'] if entry['status'] == 'success']
    with mp.get_context('spawn').Pool(workers) as pool:
        results = pool.map(_export_task, items, chunksize=4)
    features = pd.DataFrame([r for f, _, _ in results for r in f])
    labels = pd.DataFrame([r for _, l, _ in results for r in l])
    out.mkdir(parents=True, exist_ok=True)
    features.to_parquet(out / 'features.parquet', index=False)
    labels.to_parquet(out / 'labels.parquet', index=False)
    manifest = dict(schema_version=SAMPLES_SCHEMA, cohort=cohort['schema_version'], cohort_seed=cohort['seed'],
                    model_execution=cohort['model_execution'], security_property=SECURITY_PROPERTY,
                    horizons=list(HORIZONS), registry=registry, runs=[m for _, _, m in results],
                    feature_blocks={b: feature_columns(features.columns, (b,)) for b in FEATURE_BLOCKS},
                    mode='controlled synthetic evaluation (scripted runtime); G1 not satisfied')
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=1, default=str), encoding='utf-8')
    return features, labels, manifest


def main():
    import argparse
    from common.config.settings import ROOT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--cohort', type=Path, default=ROOT / '.runtime/forecasting/cohort')
    parser.add_argument('--out', type=Path, default=ROOT / '.runtime/forecasting/samples')
    parser.add_argument('--policies', type=Path,
                        default=ROOT / 'resources/runtime_environment/policies/protected_resources.json')
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    features, labels, _ = export_cohort(args.cohort, args.out, args.policies, args.workers)
    print(f'{len(features)} feature rows, {len(labels)} label rows -> {args.out}')


if __name__ == '__main__':
    main()
