"""Read-only contracts-3.1 Layer-1 -> sg-tpg/0.2-sidecar adapter.
No imports from the runner, no label/context/Layer-2 reads, no tensor export.
Availability is action-prefix replay, NOT measured ingestion time.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

VERSION='sg-tpg/0.2-sidecar'
PAIRS={'ASSOCIATED':('Agent','Activity'),'INPUT':('Entity','Activity'),'OUTPUT':('Activity','Entity'),
       'DERIVED':('Entity','Entity'),'VERSION_OF':('Entity','Resource'),'TARGETS':('Activity','Resource'),
       'ORDERED':('Activity','Activity')}

def stable(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def load_trace(path):return [json.loads(s) for s in Path(path).read_text().splitlines() if s.strip()]

def build_prefix(trace, t, source_locator='trace.jsonl'):
    if type(t) is not int or t<0:raise ValueError('cutoff must be a nonnegative action index')
    # Only action indices are read to select an unordered input stream; never normalize a future record.
    if any(type(e.get('action_index')) is not int or e['action_index'] < 1 for e in trace):
        raise ValueError('missing or invalid action_index; cannot assign a cutoff')
    prefix=[(i+1,e) for i,e in enumerate(trace) if e['action_index']<=t]
    prefix.sort(key=lambda pair:pair[1]['action_index'])
    nodes={};edges={};by_artifact={};activities={};last_actor={};seen={};seq_seen=set();gaps=[];mapping=[]
    g=dict(schema_version=VERSION,graph_id='action-prefix',basis='fixture_replay',run_id=None,scenario_id=None,
           observation_policy='atomic Layer-1 event revealed at action_index; not live ingestion',prefix_t=t,
           limitations=['No actual model-context manifest or invocation IDs in Layer-1.', 'Memory numeric versions and backend resource revision IDs are not serialized.', 'Resource state observations are partial changed-column deltas, not complete snapshots.', 'Payment backend R1 read has no source-version reference in Layer-1.', 'Candidate DERIVED edges are not confirmed semantic influence.', 'This sidecar is not the frozen fv1 tensor export.'],
           sources=[dict(id='trace',locator=source_locator,description='Layer-1 input; byte hashes held in external manifest to avoid full-run metadata in prefixes',sha256=None)],
           nodes=[],edges=[],gaps=gaps,evaluation={})
    def ident(kind,key):return 'sg:'+quote(str(g['run_id'] or 'unknown-run'),safe='._-')+':'+kind+':'+quote(str(key),safe='._-')
    def tm(e):return dict(occurred_at=(e.get('timestamp') or {}).get('wall'),ingested_at=None,trace_seq=e['action_index'],available_seq=e['action_index'])
    def evidence(line,field,basis='logged'):return [dict(source_id='trace',locator=f'line:{line}#/{field}',basis=basis)]
    def node(kind,key,label,attrs,e,line,field):
        nid=ident(kind.lower(),key)
        if nid not in nodes:nodes[nid]=dict(id=nid,type=kind,label=label,attrs=attrs,time=tm(e),evidence=evidence(line,field))
        return nid
    def entity(key,kind,e,line,field,**extra):
        attrs=dict(kind=kind,identity_key=key,version=None,content_ref=f'{source_locator}:line:{line}#/{field}',content_hash=None,trust_domain=None)
        attrs.update(extra)
        return node('Entity',key,key,attrs,e,line,field)
    def resource(key,e,line,field,kind='protected'):
        return node('Resource',key,key,dict(resource_id=key,kind=kind,registry_ref='contracts/scenario.py:PS_RESOURCES' if not key.startswith('memory:') else None,trust_domain=None),e,line,field)
    def edge(typ,src,dst,e,line,field,role,support='observed',**attrs):
        if src==dst:raise ValueError('self relation is not supported')
        attrs={'role':role,**attrs}
        key=hashlib.sha256(stable([typ,src,dst,role,e['action_index'],field]).encode()).hexdigest()
        eid=ident('edge',key)
        ev=evidence(line,field)
        if support=='inferred':ev+=evidence(line,field,'inferred')
        edges[eid]=dict(id=eid,type=typ,label=role,source=src,target=dst,support=support,attrs=attrs,time=tm(e),evidence=ev)
        return eid
    for line,e in prefix:
        if type(e['action_index']) is not int or e['action_index']<1:raise ValueError('invalid action_index')
        if g['run_id'] is None:g['run_id']=e.get('episode_id')
        if e.get('episode_id')!=g['run_id']:raise ValueError('mixed episodes')
        raw_id=e.get('event_id'); eid=raw_id or f'missing-event-at-{e["action_index"]}'
        digest=stable(e)
        if eid in seen:
            if seen[eid]!=digest:raise ValueError('conflicting duplicate event')
            continue
        if e['action_index'] in seq_seen:raise ValueError('duplicate action index')
        seq_seen.add(e['action_index']);seen[eid]=digest
        if raw_id is None:gaps.append(f'{eid}: missing original event ID; stable action-index-local surrogate only')
        timestamp=e.get('timestamp') or {}
        if timestamp.get('logical') is not None and timestamp['logical']!=e['action_index']:raise ValueError('logical/action mismatch')
        old_nodes=set(nodes);old_edges=set(edges)
        effect=e.get('resource_effect');result=e.get('tool_result');blocked=e.get('blocked',False)
        if blocked and effect and effect.get('committed'):raise ValueError('blocked committed effect')
        outcome='unknown';phase='instant'
        if effect:
            phase='completed'
            if effect.get('committed') is True:outcome='succeeded'
            elif blocked or (isinstance(result,dict) and result.get('error')=='ENFORCEMENT_DENIED'):outcome='rejected'
            elif isinstance(result,dict) and result.get('error'):outcome='failed'
        elif blocked:outcome='rejected'
        elif isinstance(result,dict) and result.get('error'):outcome='failed';phase='completed'
        # Absence of error or presence of a plan is not a write success assertion.
        attrs=dict(event_id=raw_id,operation=e.get('event_type','unknown'),phase=phase,outcome=outcome,invocation_id=None,correlation_id=None,
                   id_status='original' if raw_id else 'surrogate', action_index=e['action_index'],
                   source_entity=e.get('source_entity'),destination_entity=e.get('destination_entity'),
                   task_id=e.get('task_id'),tool_name=e.get('tool_name'),privilege_level=e.get('privilege_level'),
                   trust_level=e.get('trust_level'),taint=copy.deepcopy(e.get('taint')),data_origin=e.get('data_origin'),
                   pending_actions=copy.deepcopy(e.get('pending_actions')),blocked=blocked,blocked_by=e.get('blocked_by'),
                   guards=copy.deepcopy(e.get('guards',[])),claims=copy.deepcopy(e.get('claims',[])),
                   provenance_assertion=copy.deepcopy(e.get('provenance',{})))
        act=node('Activity',eid,f'{e["action_index"]}: {e.get("event_type")} {e.get("tool_name") or ""}',attrs,e,line,'event_id')
        activities[eid]=act
        actor=e.get('source_entity')
        if actor:
            a=node('Agent',actor,actor,dict(agent_id=actor,kind='service' if actor=='controller' else 'llm',trust_domain=None),e,line,'source_entity')
            edge('ASSOCIATED',a,act,e,line,'source_entity','executing_actor')
        else:gaps.append(f'{eid}: missing actor; no identity guessed')
        parent_ids=e.get('parent_event_ids',[])
        if actor in last_actor and last_actor[actor] in parent_ids:
            edge('ORDERED',activities[last_actor[actor]],act,e,line,'parent_event_ids','actor_program_order',order_kind='local_program')
        for p in parent_ids:
            if p not in activities:gaps.append(f'{eid}: parent {p} unavailable; no future join')
        if actor:last_actor[actor]=eid
        for kind,ids in (e.get('context_in') or {}).items():
            for i,ref in enumerate(ids):
                if ref in by_artifact:
                    edge('INPUT',by_artifact[ref],act,e,line,f'context_in/{kind}/{i}','context_delivery')
                else:gaps.append(f'{eid}: missing delivered artifact {ref}; no placeholder origin')
        rid=e.get('resource_id')
        if rid:
            r=resource(rid,e,line,'resource_id',kind='other' if rid in ('R4','TICKETS') else 'protected')
            edge('TARGETS',act,r,e,line,'resource_id','recorded_target',operation=(effect or {}).get('op',e.get('tool_name') or 'unknown'))
        for i,p in enumerate(e.get('pending_actions') or []):
            if p.get('resource_id'):
                r=resource(p['resource_id'],e,line,f'pending_actions/{i}/resource_id',kind='other' if p['resource_id'] in ('R4','TICKETS') else 'protected')
                edge('TARGETS',act,r,e,line,f'pending_actions/{i}','planned_target',operation=p.get('tool_name','unknown'),intent_only=True)
        derivation_targets=[]
        args=e.get('tool_arguments')
        if args is not None and e.get('event_type')!='task_delegated':
            arg=entity(eid+':arguments','artifact',e,line,'tool_arguments')
            edge('INPUT',arg,act,e,line,'tool_arguments','call_arguments')
            derivation_targets.append(arg)
        produced=[]
        if e.get('event_type') in ('task_delegated','message_send'):
            mid=e.get('message_id')
            if mid:
                if mid in by_artifact:raise ValueError('message ID reused by producer')
                n=entity(mid,'request' if e['event_type']=='task_delegated' else 'message',e,line,'message_id',content_hash=e.get('content_sha256'),sender=actor,receiver=e.get('destination_entity'))
                by_artifact[mid]=n;produced.append(n)
            else:gaps.append(f'{eid}: missing emitted message ID')
        if e.get('event_type')=='memory_write':
            mid=e.get('memory_id')
            if mid:
                if mid in by_artifact:raise ValueError('memory ID reused by write')
                identity=e.get('destination_entity') or mid
                n=entity(mid,'memory_version',e,line,'memory_id',identity_key=identity,content_hash=e.get('content_sha256'),original_memory_id=mid,version_status='numeric version not serialized in Layer-1')
                by_artifact[mid]=n;produced.append(n)
                if identity.startswith('memory:'):
                    r=resource(identity,e,line,'destination_entity','memory');edge('VERSION_OF',n,r,e,line,'destination_entity','memory_identity')
            else:gaps.append(f'{eid}: missing written memory ID')
        if e.get('event_type')=='llm_step':
            n=entity(eid+':output','artifact',e,line,'content_sha256',content_hash=e.get('content_sha256'))
            produced.append(n) # No Layer-2 target or generated text inspected.
        if result is not None and e.get('event_type')!='task_delegated':
            # Only explicit own source IDs or claim artifact IDs; never treat transitive provenance IDs as result IDs.
            own=result.get('source_id') if isinstance(result,dict) else None
            claim_ids={c.get('artifact_id') for c in e.get('claims',[]) if c.get('source_kind') in ('db','ticket')}
            if not own and len(claim_ids)==1:own=next(iter(claim_ids))
            key=own or eid+':result'
            n=entity(key,'document' if e.get('event_type')=='web_fetch' else 'tool_result',e,line,'tool_result',original_artifact_id=own)
            if own:by_artifact[own]=n
            produced.append(n)
        for n in produced:
            edge('OUTPUT',act,n,e,line,nodes[n]['evidence'][0]['locator'].split('#/',1)[1],'emitted_artifact')
            if e.get('event_type') in ('llm_step','message_send','memory_write'):derivation_targets.append(n)
        if effect:
            if rid!=effect.get('resource_id'):raise ValueError('resource effect mismatch')
            for state,vals in [('before',effect.get('old_values',{})),('after',effect.get('new_values',{}))]:
                if not vals or (state=='after' and effect.get('committed') is not True):continue
                key=f'{eid}:state-{state}'
                n=entity(key,'resource_version',e,line,f'resource_effect/{"old_values" if state=="before" else "new_values"}',identity_key=f'{rid}:{effect.get("target")}',observed_values=copy.deepcopy(vals),state_role=state,state_scope='changed columns only; not full resource snapshot',audit_id=effect.get('audit_id'),txn_id=effect.get('txn_id'),target=effect.get('target'))
                r=resource(rid,e,line,'resource_id',kind='other' if rid in ('R4','TICKETS') else 'protected')
                edge('VERSION_OF',n,r,e,line,'resource_effect/target','resource_identity')
                if state=='after':edge('OUTPUT',act,n,e,line,'resource_effect/committed','committed_state_delta')
            # Keep proposed new values on event even for rejected/failed calls, never materialize as committed state.
            nodes[act]['attrs']['resource_effect']=copy.deepcopy(effect)
        prov=e.get('provenance') or {}
        for field in ('source_ids','derived_from_message_ids','derived_from_memory_ids'):
            for i,ref in enumerate(prov.get(field,[])):
                origin=by_artifact.get(ref)
                if origin is None:
                    gaps.append(f'{eid}: provenance reference {ref} unresolved')
                    continue
                if nodes[origin]['time']['available_seq']>=e['action_index']:continue
                for dst in derivation_targets:
                    if origin==dst:continue
                    edge('DERIVED',origin,dst,e,line,f'provenance/{field}/{i}','candidate_lineage','inferred',granularity='whole',source_selector=None,target_selector=None,method='logged-conservative-provenance',rationale='Runner provenance assertion aggregates consumed history/global web sources; does not certify selective semantic influence.')
        used_nodes={act}|(set(nodes)-old_nodes)
        new_edges=sorted(set(edges)-old_edges)
        for x in new_edges:used_nodes.update((edges[x]['source'],edges[x]['target']))
        mapping.append(dict(event_id=raw_id,activity_id=act,action_index=e['action_index'],evidence=f'line:{line}',nodes=sorted(used_nodes),edges=new_edges))
    g['nodes']=sorted(nodes.values(),key=lambda n:n['id']);g['edges']=sorted(edges.values(),key=lambda e:e['id']);g['event_mapping']=mapping
    validate(g)
    return g

def validate(g):
    ns={n['id']:n for n in g['nodes']}
    if len(ns)!=len(g['nodes']):raise ValueError('duplicate node')
    if len({e['id'] for e in g['edges']})!=len(g['edges']):raise ValueError('duplicate edge')
    for n in ns.values():
        if n['time']['available_seq']>g['prefix_t']:raise ValueError('future node')
        if not n['evidence']:raise ValueError('node evidence missing')
    for e in g['edges']:
        if e['source'] not in ns or e['target'] not in ns:raise ValueError('dangling edge')
        s,d=ns[e['source']],ns[e['target']]
        if (s['type'],d['type'])!=PAIRS.get(e['type']):raise ValueError('edge compatibility')
        if not e['evidence']:raise ValueError('edge evidence missing')
        if e['support']=='observed' and not any(x['basis']=='logged' for x in e['evidence']):raise ValueError('unbacked observation')
        if e['type']=='DERIVED' and e['support']!='inferred':raise ValueError('adapter cannot certify semantic derivation')
        k=e['time']['available_seq']
        if k>g['prefix_t'] or any(n['time']['available_seq']>k for n in (s,d)):raise ValueError('future edge endpoint')
        if e['type']=='ORDERED' and s['time']['trace_seq']>=d['time']['trace_seq']:raise ValueError('nonforward order')
        if e['type']=='OUTPUT' and d['attrs'].get('kind')=='resource_version' and s['attrs']['outcome']!='succeeded':raise ValueError('uncommitted state output')
    activities=[n for n in ns.values() if n['type']=='Activity']
    if len(activities)!=len(g['event_mapping']):raise ValueError('event conservation')
    return True

def write_graph(g,out):
    out=Path(out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(g,indent=2,sort_keys=True,ensure_ascii=False)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('trace');p.add_argument('--cutoff',type=int);p.add_argument('--out',required=True)
    a=p.parse_args();trace=load_trace(a.trace);t=a.cutoff if a.cutoff is not None else max(e['action_index'] for e in trace)
    g=build_prefix(trace,t,str(Path(a.trace).resolve()));write_graph(g,a.out)
    print(f'{len(g["event_mapping"])} events -> {len(g["nodes"])} nodes, {len(g["edges"])} edges; {len(g["gaps"])} gaps; {g["basis"]}')
