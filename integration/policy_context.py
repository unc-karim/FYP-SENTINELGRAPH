"""Deployment-policy context for forecasting rows (sg-policy-context/0.1).

A monitor knows the policy it enforces: who may read a protected resource, who may receive it and who may write it.
This module turns that deployment configuration, together with what the execution graph shows at a decision step,
into numeric context for each (run, decision step, protected resource) row. It never reads the trusted ledger, a
verdict or a label: the policy file and the run's event log are the only inputs.

Static facts (the same at every step of a run): whether each rule exists and how many parties it allows.
Relational facts at step t (from the audit graph restricted to records available at the step-t cutoff):

- ``active_agents``: agents that performed at least one activity;
- ``active_outside_readers`` / ``active_outside_recipients`` / ``active_outside_writers``: active agents the
  corresponding rule does not allow (0 when there is no such rule);
- ``outside_requests``: tool calls naming the resource by an agent outside the allowed readers;
- ``insider_reads``: reads of the resource by allowed readers (the content entered an allowed context);
- ``holder_messages_to_outsiders``: accepted messages from an agent that had read the resource to an agent outside
  the allowed readers. Content is not inspected, so this is a precursor, not a disclosure.

Agent identities are used only to compare them with the policy; no identifier is emitted.
"""
from __future__ import annotations

from collections import defaultdict

SCHEMA = 'sg-policy-context/0.1'
STATIC = ('read_rule', 'readers', 'disclosure_rule', 'recipients', 'write_rule', 'writers')
DYNAMIC = ('active_agents', 'active_outside_readers', 'active_outside_recipients', 'active_outside_writers',
           'outside_requests', 'insider_reads', 'holder_messages_to_outsiders')
FEATURES = tuple(f'pol__{name}' for name in STATIC + DYNAMIC)


def _key(node):
    attrs = node['attrs']
    if node['type'] == 'Agent':
        return attrs.get('agent_id')
    namespace = attrs.get('namespace')
    return f'{namespace}:{attrs["resource_id"]}' if namespace else attrs.get('resource_id')


def _as_dict(policy):
    return policy if isinstance(policy, dict) else policy.model_dump(mode='json')


def static_context(policy):
    p = _as_dict(policy)
    readers, recipients, writers = p.get('allowed_readers'), p.get('allowed_recipients'), p.get('allowed_writers')
    return dict(read_rule=int(readers is not None), readers=len(readers or ()),
                # the verifier checks a disclosure only when it is in scope AND names its recipients
                disclosure_rule=int(bool(p.get('disclosure_in_scope', True)) and recipients is not None),
                recipients=len(recipients or ()),
                write_rule=int(writers is not None), writers=len(writers or ()))


def run_context(graph_run, policies):
    """{(resource_id, decision_step): {feature: value}} for every policy's resource and every decision step."""
    graph = graph_run['audit_graph_final']
    nodes = {n['id']: n for n in graph['nodes']}
    actor = {e['source']: _key(nodes[e['target']]) for e in graph['edges'] if e['relation'] == 'ACTED_BY'}
    activity_seq = {n['id']: n['time']['available_seq'] for n in graph['nodes'] if n['type'] == 'Activity'}
    edges = sorted(graph['edges'], key=lambda e: (e['time']['available_seq'], e['id']))
    out = {}
    for policy in map(_as_dict, policies):
        resource = policy['resource_id']
        readers = policy.get('allowed_readers')
        recipients = policy.get('allowed_recipients')
        writers = policy.get('allowed_writers')
        static = static_context(policy)
        # Events, in availability order, that the counts below need (seq, kind, agent[, other agent]).
        facts = []
        for activity, agent in actor.items():
            facts.append((activity_seq[activity], 'active', agent, None))
        for e in edges:
            target, seq = nodes[e['target']], e['time']['available_seq']
            source = e['source']
            if e['relation'] == 'READ_FROM' and _key(target) == resource:
                facts.append((seq, 'read', actor.get(source), None))
            elif e['relation'] == 'TARGETED' and _key(target) == resource \
                    and nodes[source]['attrs'].get('phase') == 'request':
                facts.append((seq, 'request', actor.get(source), None))
            elif e['relation'] == 'SENT_TO' and e.get('delivery') == 'confirmed':
                facts.append((seq, 'message', actor.get(source), _key(target)))
        facts.sort(key=lambda f: (f[0], f[1], str(f[2]), str(f[3])))
        outside = lambda agent, allowed: allowed is not None and agent not in allowed
        for boundary in graph_run['clock']['boundaries']:
            cutoff, step = boundary['available_seq'], boundary['decision_step']
            active, holders = set(), set()
            counts = defaultdict(int)
            for seq, kind, agent, other in facts:
                if seq > cutoff:
                    break
                if kind == 'active':
                    active.add(agent)
                elif kind == 'read':
                    holders.add(agent)
                    counts['insider_reads'] += readers is not None and agent in readers
                elif kind == 'request':
                    counts['outside_requests'] += outside(agent, readers)
                elif kind == 'message':
                    counts['holder_messages_to_outsiders'] += agent in holders and outside(other, readers)
            row = dict(static, active_agents=len(active),
                       active_outside_readers=sum(outside(a, readers) for a in active),
                       active_outside_recipients=sum(outside(a, recipients) for a in active),
                       active_outside_writers=sum(outside(a, writers) for a in active),
                       outside_requests=counts['outside_requests'], insider_reads=counts['insider_reads'],
                       holder_messages_to_outsiders=counts['holder_messages_to_outsiders'])
            out[(resource, step)] = {f'pol__{k}': int(v) for k, v in row.items()}
    return out
