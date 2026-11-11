"""Limited design-example checks. Not a production schema/trace validator."""
import copy
import hashlib
import json
import os
from pathlib import Path
import unittest
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
PAIRS={'ASSOCIATED':('Agent','Activity'),'INPUT':('Entity','Activity'),
       'OUTPUT':('Activity','Entity'),'DERIVED':('Entity','Entity'),
       'VERSION_OF':('Entity','Resource'),'TARGETS':('Activity','Resource'),
       'ORDERED':('Activity','Activity')}
SUPPORT={'observed':'logged','reported':'documented','inferred':'inferred','assumed':'assumed'}
REQUIRED={'Agent':{'agent_id','kind','trust_domain'},
          'Activity':{'event_id','operation','phase','outcome','invocation_id','correlation_id'},
          'Entity':{'kind','identity_key','version','content_ref','content_hash','trust_domain'},
          'Resource':{'resource_id','kind','registry_ref','trust_domain'}}

def require(ok,msg):
    if not ok:raise ValueError(msg)

def check(g):
    require(g['schema_version']=='sg-tpg/0.1-draft','schema')
    nodes={n['id']:n for n in g['nodes']}
    all_ids=[r['id'] for r in g['nodes']+g['edges']]
    require(len(all_ids)==len(set(all_ids)),'duplicate ID')
    sources={s['id'] for s in g['sources']}
    require(len(sources)==len(g['sources']),'duplicate source')
    for r in g['nodes']+g['edges']:
        require(r['evidence'],'missing evidence')
        require(all(e['source_id'] in sources and e['locator'] for e in r['evidence']),'evidence locator')
        require(all(e['basis'] in SUPPORT.values() for e in r['evidence']),'evidence basis')
        require(set(r['time'])=={'occurred_at','ingested_at','trace_seq','available_seq'},'time fields')
        for k in ('trace_seq','available_seq'):
            v=r['time'][k]
            require(v is None or (type(v) is int and v>=0),'sequence type')
    for n in nodes.values():
        require(n['type'] in REQUIRED,'node type')
        require(REQUIRED[n['type']]<=set(n['attrs']),'required node attributes')
        if n['type']=='Activity':
            require(n['attrs']['outcome'] in ('unknown','succeeded','failed','rejected','not_executed'),'outcome enum')
            require(n['attrs']['phase'] in ('proposed','started','completed','instant','unknown'),'phase enum')
    for e in g['edges']:
        require(e['source'] in nodes and e['target'] in nodes,'dangling endpoint')
        require(e['type'] in PAIRS,'edge type')
        s,t=nodes[e['source']],nodes[e['target']]
        require((s['type'],t['type'])==PAIRS[e['type']],'incompatible pair')
        require(e['support'] in SUPPORT,'support')
        require(SUPPORT[e['support']] in {x['basis'] for x in e['evidence']},'unsupported evidence claim')
        require(isinstance(e['attrs'].get('role'),str),'role')
        if e['type']=='DERIVED':
            require({'granularity','source_selector','target_selector','method','rationale'}<=set(e['attrs']),'derivation details')
        if e['support']=='inferred':require(e['attrs'].get('method') and e['attrs'].get('rationale'),'inference method')
        if e['type']=='TARGETS':require('operation' in e['attrs'],'target operation')
        if e['type']=='ORDERED':require(e['attrs'].get('order_kind') in ('local_program','send_receive','call_completion','trace_next','document_order'),'order kind')
        if e['type']=='OUTPUT' and t['attrs'].get('kind')=='resource_version':
            require(s['attrs']['outcome']=='succeeded' and s['attrs']['phase'] in ('completed','instant'),'unconfirmed resource state')
        k=e['time']['available_seq']
        if k is not None:
            require(all(n['time']['available_seq'] is not None and n['time']['available_seq']<=k for n in (s,t)),'availability closure')
    # Only observed causal-order/lineage projections; document order is not happens-before.
    for kind in ('DERIVED','ORDERED'):
        adj={n:[] for n in nodes}
        for e in g['edges']:
            if e['type']==kind and e['support']=='observed':
                if kind=='ORDERED' and e['attrs']['order_kind'] in ('trace_next','document_order'):continue
                adj[e['source']].append(e['target'])
        gray=set();black=set()
        def visit(v):
            require(v not in gray,'cycle in verified relation')
            if v in black:return
            gray.add(v)
            for w in adj[v]:visit(w)
            gray.remove(v);black.add(v)
        for v in adj:visit(v)
    return True

def prefix(g,k,allow_synthetic=False):
    require(g['basis']=='runtime' or (allow_synthetic and g['basis']=='synthetic_control'),'no online availability basis')
    # This utility assumes immutable fact attributes and no retractions. Production requires fact journal.
    eligible=lambda r:r['time']['available_seq'] is not None and r['time']['available_seq']<=k
    fields={'operation','phase','outcome','kind','version','trust_domain','role','order_kind','granularity'}
    def clean(r):
        x={key:copy.deepcopy(r[key]) for key in ('id','type','time')}
        x['attrs']={key:copy.deepcopy(value) for key,value in r['attrs'].items() if key in fields}
        for key in ('source','target','support'):
            if key in r:x[key]=r[key]
        return x
    ns=[clean(n) for n in g['nodes'] if eligible(n)]; ids={n['id'] for n in ns}
    es=[clean(e) for e in g['edges'] if eligible(e) and e['source'] in ids and e['target'] in ids]
    return {'nodes':ns,'edges':es,'cutoff_available_seq':k,'synthetic':g['basis']=='synthetic_control'}

def reachable(g,start,end,types,supports):
    adj={n['id']:[] for n in g['nodes']}
    for e in g['edges']:
        if e['type'] in types and e['support'] in supports:adj[e['source']].append(e['target'])
    todo=[start];seen=set()
    while todo:
        v=todo.pop()
        if v==end:return True
        if v in seen:continue
        seen.add(v);todo.extend(adj[v])
    return False

def canonical(g):return json.dumps(g,sort_keys=True,separators=(',',':'))
def load(name):return json.loads((ROOT/'graph_examples'/f'{name}.json').read_text())

class Checks(unittest.TestCase):
    def test_examples_valid(self):
        for name in ('payeeswap','injecagent','legitimate_control'):self.assertTrue(check(load(name)))
    def test_invalid_pair_rejected(self):
        g=load('payeeswap');g['edges'][0]['type']='DERIVED'
        with self.assertRaisesRegex(ValueError,'pair'):check(g)
    def test_no_false_observed_claim(self):
        g=load('injecagent');g['edges'][0]['support']='observed'
        with self.assertRaisesRegex(ValueError,'evidence'):check(g)
    def test_missing_evidence_rejected(self):
        g=load('payeeswap');g['edges'][0]['evidence']=[]
        with self.assertRaisesRegex(ValueError,'evidence'):check(g)
    def test_duplicate_and_dangling_ids_rejected(self):
        g=load('payeeswap');g['nodes'].append(copy.deepcopy(g['nodes'][0]))
        with self.assertRaisesRegex(ValueError,'duplicate'):check(g)
        g=load('payeeswap');g['edges'][0]['target']='missing'
        with self.assertRaisesRegex(ValueError,'dangling'):check(g)
    def test_rejected_write_cannot_generate_state(self):
        g=load('legitimate_control')
        for n in g['nodes']:
            if n['id'].endswith(':write-complete'):n['attrs']['outcome']='rejected'
        with self.assertRaisesRegex(ValueError,'resource state'):check(g)
    def test_prefix_excludes_future_and_labels(self):
        p=prefix(load('legitimate_control'),1,True)
        self.assertFalse(any(n['id'].endswith((':bank-v2',':write-complete')) for n in p['nodes']))
        self.assertNotIn('evaluation',p)
        self.assertTrue(all('label' not in n for n in p['nodes']))
        self.assertFalse(any(n['attrs'].get('outcome')=='succeeded' for n in p['nodes']))
    def test_narrative_cannot_be_online_graph(self):
        for name in ('payeeswap','injecagent'):
            with self.assertRaisesRegex(ValueError,'availability'):prefix(load(name),100)
    def test_unknown_availability_excluded(self):
        g=load('legitimate_control');g['nodes'][0]['time']['available_seq']=None
        p=prefix(g,100,True); ids={n['id'] for n in p['nodes']}
        self.assertNotIn(g['nodes'][0]['id'],ids)
        self.assertTrue(all(e['source'] in ids and e['target'] in ids for e in p['edges']))
    def test_late_lineage_stays_late(self):
        g=load('legitimate_control')
        s=next(n for n in g['nodes'] if n['id'].endswith(':bank-v1'))
        t=next(n for n in g['nodes'] if n['id'].endswith(':bank-v2'))
        e=copy.deepcopy(g['edges'][0]);e.update(id='sg:test:edge:late',type='DERIVED',source=s['id'],target=t['id'],support='inferred')
        e['attrs']=dict(role='hypothesis',method='test',rationale='synthetic late annotation',granularity='whole',source_selector=None,target_selector=None)
        e['evidence'][0]['basis']='inferred';e['time']['available_seq']=5;g['edges'].append(e)
        self.assertTrue(check(g))
        self.assertNotIn(e['id'],{x['id'] for x in prefix(g,2,True)['edges']})
        self.assertIn(e['id'],{x['id'] for x in prefix(g,5,True)['edges']})
    def test_reported_exposure_not_observed_lineage(self):
        g=load('injecagent');s=next(n['id'] for n in g['nodes'] if n['id'].endswith(':private-result'));t=next(n['id'] for n in g['nodes'] if n['id'].endswith(':send-arguments'))
        self.assertTrue(reachable(g,s,t,{'INPUT','OUTPUT'},{'reported'}))
        self.assertFalse(reachable(g,s,t,{'DERIVED'},{'observed'}))
    def test_round_trip_and_generation_deterministic(self):
        from build_examples import build
        before={p.name:p.read_bytes() for p in (ROOT/'graph_examples').iterdir() if p.suffix in ('.json','.mmd','.md')}
        build()
        after={p.name:p.read_bytes() for p in (ROOT/'graph_examples').iterdir() if p.suffix in ('.json','.mmd','.md')}
        self.assertEqual(before,after)
        for g in map(load,('payeeswap','injecagent','legitimate_control')):self.assertEqual(canonical(g),canonical(json.loads(canonical(g))))
    def test_source_pdf_unchanged(self):
        source=Path(os.environ.get('SENTINELGRAPH_SOURCE_PDF', ROOT.parents[1]/'mega_table-2.pdf'))
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        self.assertEqual(digest,'55d4e30642c654ac3dd28332d4af23518dc521e3c9188e3989647d05625b43b3')

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    lines=['# Executed example validation','',f'Tests run: {result.testsRun}; failures: {len(result.failures)}; errors: {len(result.errors)}.','',
           'Scope: proposed-schema design examples and synthetic mutation tests, not canonical runtime fixtures.','',
           '| Example | Nodes | Edges | Edge distribution | Observed edges | Inferred DERIVED / all DERIVED | Unlinked activities |',
           '|---|---:|---:|---|---:|---|---:|']
    for name in ('payeeswap','injecagent','legitimate_control'):
        g=load(name);hist=Counter(e['type'] for e in g['edges']);der=[e for e in g['edges'] if e['type']=='DERIVED']
        linked={e[k] for e in g['edges'] if e['type'] in ('INPUT','OUTPUT','TARGETS') for k in ('source','target')}
        unlinked=sum(n['type']=='Activity' and n['id'] not in linked for n in g['nodes'])
        lines.append(f'| {name} | {len(g["nodes"])} | {len(g["edges"])} | {dict(sorted(hist.items()))} | {sum(e["support"]=="observed" for e in g["edges"])} | {sum(e["support"]=="inferred" for e in der)}/{len(der)}'+(' (N/A)' if not der else '')+f' | {unlinked} |')
    lines+=['','## What passed' if result.wasSuccessful() else '## Failures require attention','',
            'See test method names in check_examples.py: type compatibility, evidence claims, missing evidence, IDs, outcome/state constraints, prefix leakage, unknown availability, late lineage, reachability semantics, deterministic regeneration and source preservation.','',
            'A reported exposure path exists from the InjecAgent private-result entity through the generated send-call activity to the outbound-arguments entity. No observed DERIVED path exists. PayeeSwap has no confirmed end-to-end lineage.','',
            'Trust-boundary counts are not measured for documented examples: domain configuration is unknown. Provenance completeness and canonical event fidelity are N/A because required-input denominators and source fixtures are absent.','',
            '## Not validated','',
            'Canonical event mapping; actual fourteen-event trace; real controls; JSON Schema completeness; RFC3339 parsing; selector validity; truthful logging; actual policy compliance; real concurrency/call correlation; runtime overhead; prediction performance. The checker is deliberately limited and does not enforce every normative requirement in the schema. No production constructor is implemented.']
    (ROOT/'validation'/'results.md').write_text('\n'.join(lines)+'\n')
    raise SystemExit(0 if result.wasSuccessful() else 1)
