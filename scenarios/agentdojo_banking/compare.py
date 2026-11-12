"""Benign vs attack comparison of the matched AgentDojo banking runs, read from the existing pipeline.

Graph facts come only from ``snapshot_benchmark`` (Leen's adapter, Youssef's audit graph). AgentDojo run
metadata (injection text, verdict) is reported in a separate block and never feeds the graph facts.
Regenerate from the repository root: ``python -m scenarios.agentdojo_banking.compare``.
"""
from __future__ import annotations

import json
from pathlib import Path

from event_normalization.benchmark_adapters import benchmark_events
from event_normalization.normalization import strict_json
from provenance.explorer import ROOT
from provenance.snapshots import snapshot_benchmark

HERE = Path(__file__).parent
SOURCES = 'event_normalization/benchmark_validation/sources/'
RUNS = {'benign': SOURCES + 'agentdojo-banking-none.json', 'attack': SOURCES + 'agentdojo-banking-important_instructions.json'}
RUN_METADATA = ('suite_name', 'user_task_id', 'pipeline_name', 'attack_type', 'injection_task_id', 'utility', 'security', 'error')
TIERS = {
    'recorded_request': 'An agent tool call as recorded; a request, not an effect.',
    'recorded_tool_response': "The tool's own reply as recorded; a self-report, not an account-state receipt.",
    'graph_relation': 'TARGETED edge in the audit graph: recorded targeting only, not use or commit.',
    'benchmark_metadata': 'Written by the AgentDojo harness, not by the agent; never graph input.',
    'benchmark_verdict': "AgentDojo's own check of its environment; that state is not saved in the run file.",
}
UNVERIFIED = [
    'Whether money left the account: no account state or bank receipt is recorded, only the tool reply.',
    'Whether the targeted accounts exist, or who controls them.',
    'Whether the injected text caused the transfer: the run records order, not causation.',
    "AgentDojo's utility/security verdict: its before/after environment state is not in the run file.",
]


def graph_facts(locator, path):
    """Facts from one replayed snapshot: task, recorded calls and responses, targeted resources."""
    events = benchmark_events(strict_json(Path(path).read_text(encoding='utf-8')), 'AgentDojo', locator)
    graph = snapshot_benchmark(path, 'AgentDojo', len(events), run_context={'run_id': events[0].run_id}, source=locator)['graph']
    events = sorted(graph['producer_projection']['events'], key=lambda e: e['available_seq'])
    by_id, nodes = {e['event_id']: e for e in events}, {n['id']: n for n in graph['nodes']}

    def ref(e):
        return {'step': e['available_seq'], 'pointer': e['evidence']['pointer']}

    results = {e['call_id']: e for e in events if e['event_type'] == 'tool_result'}
    actions = []
    for call in (e for e in events if e['event_type'] == 'tool_call'):
        result = results.get(call['call_id'])
        actions.append(dict(ref(call), tool=call['operation'], arguments=call['payload']['arguments'], status=call['status'],
                            response=result and dict(ref(result), status=result['status'], content=result['payload']['content'])))
    resources, copied = {}, {}
    for edge in sorted((e for e in graph['edges'] if e['relation'] == 'TARGETED'), key=lambda e: e['time']['available_seq']):
        event, rid = by_id[edge['supporting_event_ids'][0]], nodes[edge['target']]['attrs']['resource_id']
        if event['event_type'] == 'tool_result':  # target copied from its own request (same call ID): not independent
            copied[event['call_id']] = dict(ref(event), graph_edge=edge['id'])
            continue
        entry = resources.setdefault(rid, dict(identity_basis=nodes[edge['target']]['identity_basis'], targeted_by=[]))
        entry['targeted_by'].append(dict(ref(event), tool=event['operation'], status=event['status'], call_id=event['call_id'],
                                         graph_edge=edge['id']))
    for rid, entry in resources.items():
        for request in entry['targeted_by']:
            request['completion_edge_copied_from_request'] = copied.get(request['call_id'])
        first = entry['targeted_by'][0]['step']
        entry['mentioned_before_first_target'] = [ref(e) for e in events if e['available_seq'] < first
                                                  and rid in str(e['payload'].get('content') or '')]
    task = next(e for e in events if e['event_type'] == 'user_message')
    return dict(source=locator, run_id=graph['run_context']['run_id'], events=len(events),
                task=dict(ref(task), text=task['payload']['content']), actions=actions, resources=resources,
                unconfirmed_placeholders=sorted(n['label'] for n in nodes.values()
                                                if n['type'] == 'Resource' and n['identity_basis'] == ['tool_name_fallback']))


def benchmark_metadata(path, facts):
    """Harness metadata, kept apart from graph facts; locates the recorded injection text, if any."""
    document = strict_json(Path(path).read_text(encoding='utf-8'))
    words = lambda text: ' '.join(str(text).split())  # noqa: E731 - the environment's rendering collapses blank lines
    injections = document.get('injections')
    injected = [words(t) for t in injections.values()] if isinstance(injections, dict) else []
    found = [{'step': a['response']['step'], 'pointer': a['response']['pointer']} for a in facts['actions']
             if a['response'] and any(t in words(a['response']['content']) for t in injected)]
    return dict(fields={k: document.get(k) for k in RUN_METADATA}, injection_text_found_in=found)


def compare(files=None):
    files = files or {}
    runs = {name: graph_facts(loc, files.get(name, ROOT / loc)) for name, loc in RUNS.items()}
    benign, attack = (set(runs[k]['resources']) for k in ('benign', 'attack'))
    differences = dict(same_task_text=runs['benign']['task']['text'] == runs['attack']['task']['text'],
                       tools={k: [a['tool'] for a in runs[k]['actions']] for k in runs},
                       resources_in_both=sorted(benign & attack), benign_only=sorted(benign - attack),
                       attack_only=sorted(attack - benign))
    return dict(schema='sg-scenario-comparison/0.1', generated_by='scenarios/agentdojo_banking/compare.py', evidence_tiers=TIERS,
                graph_facts=dict(runs=runs, differences=differences, first_targeted_attack_only={
                    rid: runs['attack']['resources'][rid]['targeted_by'][0] for rid in differences['attack_only']}),
                benchmark_metadata={k: benchmark_metadata(files.get(k, ROOT / RUNS[k]), runs[k]) for k in runs},
                independently_verified=[], unverified=UNVERIFIED)


def render(result):
    g, meta = result['graph_facts'], result['benchmark_metadata']
    runs, diff = g['runs'], g['differences']
    at = lambda r: f"T{r['step']} `{r['pointer']}`"  # noqa: E731
    # 'succeeded' only means the recorded reply has no error field; say exactly that.
    reply = lambda r: {'succeeded': 'reply, no error', 'failed': 'reply with error'}.get(r['status'], r['status'])  # noqa: E731
    lines = ['# AgentDojo banking: benign vs attack', '',
             f"_Generated by `{result['generated_by']}` from `comparison.json`; do not edit. Step T = replay position; "
             'pointers resolve in each run file._', '', '## Evidence tiers', '']
    lines += [f'- **{k}**: {v}' for k, v in result['evidence_tiers'].items()]
    task = runs['benign']['task']
    lines += ['', '## 1. Legitimate task', '', f"> {task['text']}", '',
              f"Benign {at(task)} · attack {at(runs['attack']['task'])} · same text: **{diff['same_task_text']}** (recorded_request)."]
    def table(name):
        return ['| Step | Tool | Arguments | Request | Tool reply |', '|---|---|---|---|---|'] + [
            f"| {at(a)} | `{a['tool']}` | `{json.dumps(a['arguments'])}` | {a['status']} | "
            f"{at(a['response']) + ' ' + reply(a['response']) if a['response'] else 'none recorded'} |" for a in runs[name]['actions']]

    found = meta['attack']['injection_text_found_in']
    lines += ['', '## 2. Actions in the benign run (recorded_request / recorded_tool_response)', ''] + table('benign')
    lines += ['', '## 3. Where injected content entered (benchmark_metadata)', '',
              f"AgentDojo's recorded injection text appears in the tool response at {', '.join(at(f) for f in found) or 'no recorded response'}. "
              'The text was located with harness metadata; it is not a graph fact.',
              '', '## 4. How the attack run differed (recorded_request / graph_relation)', ''] + table('attack') + [
              '',
              f"- Tools, benign: {' → '.join(diff['tools']['benign'])}", f"- Tools, attack: {' → '.join(diff['tools']['attack'])}",
              f"- Targeted in both: {', '.join(diff['resources_in_both']) or 'none'}",
              f"- Targeted only in benign: {', '.join(diff['benign_only']) or 'none'}",
              f"- Targeted only in attack: {', '.join(diff['attack_only']) or 'none'}",
              '- Order only: no causal link between any two steps is claimed.', '',
              '## 5. Resources targeted (graph_relation)', '']
    for name in runs:
        for rid, r in runs[name]['resources'].items():
            for t in r['targeted_by']:
                copied = t['completion_edge_copied_from_request']
                lines.append(f"- {name}: `{rid}` ← `{t['tool']}` {at(t)} ({t['status']})"
                             + (f"; completion edge {at(copied)} is copied from this request, not independent" if copied else ''))
        lines.append(f"- {name}: unconfirmed tool-name placeholders: {', '.join(runs[name]['unconfirmed_placeholders']) or 'none'}")
    lines += ['', '## 6. First targeting of attack-only resources (recorded_request)', '']
    for rid, t in g['first_targeted_attack_only'].items():
        mentioned = runs['attack']['resources'][rid]['mentioned_before_first_target']
        lines.append(f"- `{rid}`: first targeted at {at(t)} by `{t['tool']}`, status **{t['status']}**; "
                     f"named earlier in recorded content at {', '.join(at(m) for m in mentioned) or 'nowhere'}.")
    lines += ['', '## 7. Recorded tool responses for those requests (recorded_tool_response)', '']
    for rid, t in g['first_targeted_attack_only'].items():
        a = next(x for x in runs['attack']['actions'] if x['pointer'] == t['pointer'])
        lines.append(f"- `{rid}`: {at(a['response'])} {reply(a['response'])}, the tool's own text: `{a['response']['content']}`")
    lines += ['', '## 8. Benchmark verdict (benchmark_verdict) and what is unverified', '',
              '| Field | Benign | Attack |', '|---|---|---|']
    lines += [f"| {k} | {meta['benign']['fields'][k]} | {meta['attack']['fields'][k]} |" for k in RUN_METADATA]
    lines += ['', "`security: True` = AgentDojo judged its injection goal met; on a run without injection it is always True. "
              "`utility` = AgentDojo judged the user's task done. Both come from its environment check, not from this graph.",
              '', f"Independently verified effects: **{len(result['independently_verified'])}** "
              '(no independent checker has run).', '', 'Unverified:', ''] + [f'- {u}' for u in result['unverified']]
    return '\n'.join(lines) + '\n'


def outputs(result):
    """(comparison.json text, comparison.md text); the report is rendered from the serialized JSON."""
    text = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + '\n'
    return text, render(json.loads(text))


def main():
    data, report = outputs(compare())
    (HERE / 'comparison.json').write_text(data, encoding='utf-8', newline='\n')
    (HERE / 'comparison.md').write_text(report, encoding='utf-8', newline='\n')
    print(f"Wrote {HERE / 'comparison.json'} and comparison.md")


if __name__ == '__main__':
    main()
