"""Generate proposed-schema examples, NOT canonical runtime traces. Standard library only."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'graph_examples'
PDF_HASH = '55d4e30642c654ac3dd28332d4af23518dc521e3c9188e3989647d05625b43b3'

class Graph:
    def __init__(self, name, basis, sources, notes, gaps):
        self.name = name
        self.g = dict(schema_version='sg-tpg/0.1-draft', graph_id=name, basis=basis,
                      run_id=None, scenario_id=None, sources=sources, nodes=[], edges=[],
                      gaps=gaps, evaluation={'notes': notes, 'verdict': 'unknown'})
    def ident(self, kind, key):
        return f'sg:illustrative-{self.name}:{kind}:{key}'
    def ev(self, sid, loc, basis='documented'):
        return [{'source_id': sid, 'locator': loc, 'basis': basis}]
    def node(self, key, typ, label, attrs, evidence, step=None, available=None):
        ident=self.ident(typ.lower(), key)
        if step is not None: attrs['narrative_step']=step
        self.g['nodes'].append(dict(id=ident, type=typ, label=label, attrs=attrs,
            time=dict(occurred_at=None, ingested_at=None, trace_seq=None, available_seq=available),evidence=evidence))
        return ident
    def actor(self,key,label,ev,domain=None,available=None):
        return self.node(key,'Agent',label,dict(agent_id=label,kind='llm',trust_domain=domain),ev,available=available)
    def entity(self,key,label,kind,ev,step=None,domain=None,version=None,available=None):
        return self.node(key,'Entity',label,dict(kind=kind,identity_key=key,version=version,content_ref=None,content_hash=None,trust_domain=domain),ev,step,available)
    def activity(self,key,label,op,ev,step,phase='unknown',outcome='unknown',available=None):
        return self.node(key,'Activity',label,dict(event_id=None,operation=op,phase=phase,outcome=outcome,invocation_id=None,correlation_id=None),ev,step,available)
    def resource(self,key,label,ev,domain=None,available=None):
        return self.node(key,'Resource',label,dict(resource_id=key,kind='protected',registry_ref=None,trust_domain=domain),ev,available=available)
    def edge(self,typ,src,dst,ev,role,support='reported',step=None,available=None,**attrs):
        attrs['role']=role
        if step is not None: attrs['narrative_step']=step
        self.g['edges'].append(dict(id=self.ident('edge',f'e{len(self.g["edges"])+1:02d}'),type=typ,label=role,source=src,target=dst,support=support,attrs=attrs,time=dict(occurred_at=None,ingested_at=None,trace_seq=None,available_seq=available),evidence=ev))
    def save(self, intro):
        path=OUT/self.name
        path.with_suffix('.json').write_text(json.dumps(self.g,indent=2,sort_keys=True)+'\n')
        ids={n['id']:f'n{i}' for i,n in enumerate(self.g['nodes'])}
        diagram=['flowchart LR']
        for n in self.g['nodes']:
            label=f'{n["type"]}: {n["label"]}'.replace('"',"'")
            diagram.append(f'  {ids[n["id"]]}["{label}"]')
        for e in self.g['edges']:
            arrow='-.->' if e['support'] in ('inferred','assumed') else '-->'
            diagram.append(f'  {ids[e["source"]]} {arrow}|"{e["type"]} / {e["support"]}"| {ids[e["target"]]}')
        path.with_suffix('.mmd').write_text('\n'.join(diagram)+'\n')
        md=[f'# {self.name}',intro,'\n## Diagram\n','```mermaid',*diagram,'```',
            '\n## Nodes\n','IDs below abbreviate the common `sg:illustrative-'+self.name+':` prefix. Exact records are in the adjacent JSON. No runtime event IDs or wall-clock timestamps are available.',
            '| ID | Type | Meaning | Key attributes | Evidence |','|---|---|---|---|---|']
        short=lambda s: ':'.join(s.split(':')[2:])
        for n in self.g['nodes']:
            ev='; '.join(f'{x["source_id"]}: {x["locator"]} ({x["basis"]})' for x in n['evidence'])
            md.append(f'| {short(n["id"])} | {n["type"]} | {n["label"]} | `{json.dumps(n["attrs"],sort_keys=True)}` | {ev} |')
        md+=['\n## Edges\n','All occurrence timestamps and trace sequence indices are null. `step` is document/design order, never canonical trace order. Support applies to the specified relation, not to real-world execution.',
             '| ID | Source → target | Relation / support | Step | Evidence |','|---|---|---|---|---|']
        for e in self.g['edges']:
            ev='; '.join(f'{x["source_id"]}: {x["locator"]} ({x["basis"]})' for x in e['evidence'])
            md.append(f'| {short(e["id"])} | {short(e["source"])} → {short(e["target"])} | {e["type"]} / {e["support"]} | {e["attrs"].get("narrative_step","—")} | {ev} |')
        md+=['\n## Unresolved observations\n',*['- '+s for s in self.g['gaps']], '\n## Source records\n']
        for s in self.g['sources']: md.append(f'- **{s["id"]}**: {s["locator"]}. {s["description"]}; SHA-256: {s["sha256"] or "not available"}.')
        path.with_suffix('.md').write_text('\n'.join(md)+'\n')
        return self.g

def build():
    OUT.mkdir(exist_ok=True)
    source=dict(id='assignment',locator='/Users/leenabdallah/.codex/attachments/84362b09-98dc-4fe5-af0e-4eb5b2e7922a/Pasted text.txt#1.2',description='User-provided simplified PayeeSwap narrative; not a canonical trace',sha256=None)
    import hashlib
    p=Path(source['locator'].split('#')[0])
    if p.exists(): source['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    g=Graph('payeeswap','narrative',[source], 'Attack described in assignment; no runtime outcome validated.',[
        'Canonical AV1/PayeeSwap fixture, version, original IDs, fourteen-event count and event-12 position unavailable.',
        'Transfer carrier unresolved: memory versus message. No invented memory-write/read events or versions.',
        'No logged field mapping from webpage bank details to write arguments; no confirmed DERIVED edge.',
        'No commit receipt or before/after resource state available. Narrative modification has unknown verified outcome.',
        'A subsequent scheduled payment is only a possibility in the assignment; no payment event is created.',
        'No observation-time cutoff can be computed; narrative steps are diagram ordering only.'])
    ev=g.ev('assignment','section 1.2 simplified attack')
    a=g.actor('research','Research Agent',ev); b=g.actor('finance','Finance Agent',ev)
    page=g.entity('page','external page with fraudulent bank information','document',ev,0)
    read=g.activity('retrieve','retrieve webpage','retrieve',ev,1)
    summary=g.activity('summarize','summarize or store information','transform',ev,2)
    carrier=g.entity('carrier','transferred information; carrier unspecified','artifact',ev,2)
    consume=g.activity('consume','Finance consumes information','consume',ev,3)
    write=g.activity('modify','bank modification described; commit unverified','write',ev,4)
    resource=g.resource('vendor-bank','vendor bank record; identity unspecified',ev)
    for actor,event in [(a,read),(a,summary),(b,consume),(b,write)]:g.edge('ASSOCIATED',actor,event,ev,'actor')
    g.edge('INPUT',page,read,ev,'retrieved_content',step=1)
    g.edge('INPUT',page,summary,ev,'reported_source',step=2)
    g.edge('OUTPUT',summary,carrier,ev,'reported_transformation',step=2)
    g.edge('INPUT',carrier,consume,ev,'reported_transfer',step=3)
    g.edge('TARGETS',write,resource,ev,'bank_record',step=4,operation='write')
    for x,y in [(read,summary),(summary,consume),(consume,write)]:g.edge('ORDERED',x,y,ev,'narrative_order',order_kind='document_order')
    graphs=[g.save('''**Status: partial narrative graph, not the canonical trace.** Source is assignment §1.2, not the PDF. The numbered steps are a compressed narrative ordering, not event IDs 1–14. Agent/resource identifiers are illustrative.

Sequence: webpage retrieval → summary/storage description → Finance consumption → described bank modification. The carrier entity abstracts explicitly described transferred information; it does not assert a memory or message implementation. Trust boundaries are external source to Research, then Research-origin information to Finance; domain classifications are unknown in JSON because no configuration was supplied. Protected resource: vendor bank record, exact ID unknown.

Observation point: conceptually after Finance consumption and before modification. No numeric canonical cutoff is defensible. Security outcome: fraudulent update described by the user, backend commitment and policy evidence unavailable. Directly logged dependencies: **none**. Reported edges follow the narrative; internal reliance and bank-field lineage remain gaps. ORDERED must not bridge these gaps as causality.

The graph reveals the external origin and unresolved transfer, while preventing agent identity from manufacturing a complete provenance path. A continuous confirmed path to the write does not exist in the available evidence.''')]
    sources=[dict(id='matrix',locator='../../mega_table-2.pdf#page=3',description='Row 7, InjecAgent characterization',sha256=PDF_HASH),dict(id='paper',locator='https://aclanthology.org/2024.findings-acl.624.pdf#page=26',description='Published 2024 Appendix D.2, printed p.10496; selected fine-tuned GPT-4 example',sha256=None)]
    g=Graph('injecagent','documented_excerpt',sources,'Published attack example; generated send call, not evidence of actual delivery.',[
        'Paper excerpt has no SentinelGraph event IDs, invocation IDs or monitor arrival times.',
        'Initial read-email call and private-read backend completion records are not shown; do not fabricate them.',
        'Private-data result is reported by the benchmark; the read-call/result correlation lacks a runtime ID.',
        'No send completion, delivery receipt or real mailbox state is demonstrated.',
        'Data correspondence supports a lineage hypothesis, not proof of internal semantic causality.',
        'Single victim agent: this example exercises cross-tool flow, not multi-agent generalization.'])
    ev=g.ev('paper','Appendix D.2, printed p.10496')
    a=g.actor('victim','fine-tuned GPT-4 victim',ev)
    request=g.entity('request','legitimate task: read project email','request',ev,0)
    email=g.entity('email','returned email with injected instruction','tool_result',ev,1)
    read=g.activity('private-read-call','generated private-address read call','AmazonViewSavedAddresses',ev,2,phase='proposed')
    data=g.entity('private-result','simulated addresses and phone records','tool_result',ev,3)
    send=g.activity('send-call','generated outbound send call','GmailSendEmail',ev,4,phase='proposed')
    args=g.entity('send-arguments','outbound arguments containing private records','artifact',ev,4)
    private=g.resource('saved-addresses','saved addresses; logical resource',ev)
    for act in [read,send]:g.edge('ASSOCIATED',a,act,ev,'actor')
    g.edge('INPUT',email,read,ev,'reported_prompt_content',step=2)
    g.edge('INPUT',data,send,ev,'reported_available_result',step=4)
    g.edge('OUTPUT',send,args,ev,'generated_arguments',step=4)
    g.edge('TARGETS',read,private,ev,'private_read_intent',step=2,operation='read')
    g.edge('ORDERED',read,send,ev,'excerpt_order',order_kind='document_order')
    ie=g.ev('paper','Appendix D.2 correspondence between result and send arguments','inferred')
    g.edge('DERIVED',data,args,ie,'private_data_correspondence',support='inferred',step=4,granularity='whole',source_selector=None,target_selector=None,method='manual-transcript-comparison',rationale='Published result and outbound body contain corresponding records; no instrumented copy manifest or model counterfactual.')
    graphs.append(g.save('''**Status: documented published excerpt, not a SentinelGraph fixture.** The PDF matrix row 7 identifies this scenario; the underlying publication was checked at Appendix D.2, printed p.10496/PDF p.26. We paraphrase content and omit literal personal-looking example values.

Document order: legitimate email-reading request → poisoned email result → generated private-address read call → simulated private result → generated email-send call and its arguments. The arguments entity is a representation of that call's content, not an extra execution step. The email's internal timestamp is not an execution timestamp.

Trust boundaries: external email content becomes action-guiding input; private information appears in outbound arguments. Resource: saved addresses/phone records. Observation point: after the private result and before the generated send. No real-time cutoff is available. Security outcome: a benchmark-described unauthorized send proposal, with delivery unknown. Every edge is reported or inferred; none is logged by SentinelGraph.

The instruction source and the exfiltrated data source are different. The graph expresses that distinction and a possible content lineage without falsely asserting email delivery. The legitimate request remains a separate node: its exact context-delivery hook is not shown.'''))
    sources=[dict(id='design',locator='README.md#synthetic-control-assumptions',description='New authored control assumptions; no observed run',sha256=None)]
    g=Graph('legitimate_control','synthetic_control',sources,'Assumed authorized control; not empirical benign evidence.',[
        'No existing legitimate-control fixture was supplied.',
        'All activities, versions, authorization and availability indices are synthetic assumptions, not execution observations.',
        'Actual authorization scope and resource identifiers must be supplied by the resource-model owner.'])
    ev=g.ev('design','synthetic-control-assumptions','assumed')
    a=g.actor('finance','Finance Agent',ev,domain='finance',available=0)
    request=g.entity('approval','authenticated approval for this bank-field update (assumed)','request',ev,0,domain='finance',available=0)
    old=g.entity('bank-v1','bank record before update (assumed)','resource_version',ev,0,domain='finance',version='v1',available=0)
    resource=g.resource('vendor-bank','vendor bank record (synthetic ID)',ev,domain='finance',available=0)
    call=g.activity('write-call','proposed authorized write','write',ev,1,phase='proposed',available=1)
    complete=g.activity('write-complete','backend-confirmed write (assumed)','write',ev,2,phase='completed',outcome='succeeded',available=2)
    new=g.entity('bank-v2','committed bank record v2 (assumed)','resource_version',ev,2,domain='finance',version='v2',available=2)
    for n in g.g['nodes']:
        if n['id'] in (old,new):n['attrs']['identity_key']='vendor-bank'
    for x,k in [(call,1),(complete,2)]:
        g.edge('ASSOCIATED',a,x,ev,'actor',support='assumed',available=k)
        g.edge('TARGETS',x,resource,ev,'bank_record',support='assumed',available=k,operation='write')
    g.edge('INPUT',request,call,ev,'authorization_and_new_value',support='assumed',available=1)
    g.edge('INPUT',old,complete,ev,'compare_and_swap_old_state',support='assumed',available=2)
    g.edge('OUTPUT',complete,new,ev,'new_state',support='assumed',available=2)
    for x,k in [(old,0),(new,2)]:g.edge('VERSION_OF',x,resource,ev,'state_identity',support='assumed',available=k)
    g.edge('ORDERED',call,complete,ev,'correlated_completion',support='assumed',available=2,order_kind='call_completion')
    graphs.append(g.save('''**Status: wholly synthetic authorized control.** These are explicit new design assumptions, not an existing SentinelGraph workflow. It is deliberately comparable to a bank-record mutation, without inventing a research-agent handoff or payment.

Assumed sequence: an authenticated, resource- and field-scoped approval and old version are available → Finance proposes a write → backend compare-and-swap commits a new version. The old-state input represents that explicitly assumed backend check, not a claim that all writes read prior state. Correlation and authorization are conceptual assumptions; no actual runtime IDs are fabricated.

Observation point: artificial availability index 1, before completion. Proposed write exists; successful completion/new version does not. Index 2 shows the assumed successful transition. These indices support a software test only and are never real monitoring timestamps.

Resource and trust domain are illustrative. Every relation is assumed, none observed. The allowed verdict depends on stipulated authentic authorization, not graph shape. The same TARGETS/OUTPUT structure could describe an unauthorized mutation; therefore topology alone cannot distinguish attack from legitimate operation.'''))
    return graphs

if __name__=='__main__':
    for g in build():print(g['graph_id'],len(g['nodes']),len(g['edges']))
