"""HTTP integration tests against a running local frontend; no fixture writes."""
import json
import sys
import unittest
import http.client
from urllib.parse import urlsplit
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
BASE = sys.argv.pop(1) if len(sys.argv)>1 and sys.argv[1].startswith('http') else 'http://127.0.0.1:8765'
LAB=Path(__file__).resolve().parent;REPO=LAB.parents[1];RESEARCH=REPO/'research/temporal-provenance'
# The frozen graph contract lives in the external attackscenariotest project, next to this repository.
CONTRACT=REPO.parent/'attackscenariotest/sentinelgraph/contracts/graph_types.py'
sys.path.insert(0,str(LAB))
from server import SCENARIOS, make_graph, load_trace

def request(path,data=None,headers=None):
    req=Request(BASE+path,data=None if data is None else json.dumps(data).encode(),headers=headers or ({'Content-Type':'application/json'} if data is not None else {}))
    try:
        with urlopen(req,timeout=15) as r:return r.status,r.read(),dict(r.headers)
    except HTTPError as e:
        with e:return e.code,e.read(),dict(e.headers)

class FrontendTests(unittest.TestCase):
    def test_assets_and_security_headers(self):
        for path,kind in [('/','text/html'),('/forecast.js','text/javascript'),('/style.css','text/css')]:
            code,body,headers=request(path);self.assertEqual(code,200);self.assertIn(kind,headers['Content-Type']);self.assertTrue(body);self.assertIn("script-src 'self'",headers['Content-Security-Policy'])
    def test_catalog_and_report_availability(self):
        code,body,_=request('/api/catalog');self.assertEqual(code,200);c=json.loads(body);self.assertEqual(len(c['scenarios']),4)
        for name in c['reports']:
            code,b,_=request('/api/report?name='+name);self.assertEqual(code,200);self.assertTrue(json.loads(b)['markdown'])
    def test_every_http_prefix_matches_adapter(self):
        for sid,(_,path) in SCENARIOS.items():
            trace=load_trace(path)
            for k in range(len(trace)+1):
                code,b,_=request(f'/api/graph?scenario={sid}&cutoff={k}')
                self.assertEqual(code,200);self.assertEqual(json.loads(b),make_graph(trace,k,str(path)))
    def test_zero_and_precommit(self):
        self.assertEqual(json.loads(request('/api/graph?cutoff=0')[1])['nodes'],[])
        for k,expected in [(11,0),(12,1),(13,2)]:
            g=json.loads(request(f'/api/graph?cutoff={k}')[1]);self.assertEqual(sum(n['attrs'].get('resource_effect',{}).get('committed',False) for n in g['nodes']),expected)
    def test_trace_endpoint_respects_cutoff(self):
        trace=json.loads(request('/api/trace?cutoff=6')[1])['trace'];self.assertEqual(len(trace),6);self.assertTrue(all(e['action_index']<=6 for e in trace))
    def test_conversion_and_determinism(self):
        trace=load_trace(SCENARIOS['ATK-1'][1]);d={'trace':trace,'cutoff':14}
        a=request('/api/convert',d);b=request('/api/convert',d);self.assertEqual(a[0],200);self.assertEqual(a[1],b[1]);self.assertEqual(json.loads(a[1]),make_graph(trace,14,'user-supplied-jsonl'))
    def test_missing_event_id_and_missing_action_index(self):
        trace=load_trace(SCENARIOS['ATK-1'][1])[:1];trace[0]['event_id']=None
        code,b,_=request('/api/convert',{'trace':trace,'cutoff':1});self.assertEqual(code,200);self.assertTrue(json.loads(b)['gaps'])
        del trace[0]['action_index'];self.assertEqual(request('/api/convert',{'trace':trace,'cutoff':1})[0],400)
    def test_bad_cutoffs_and_requests(self):
        for value in ['-1','999','abc','1.5']:self.assertEqual(request('/api/graph?cutoff='+value)[0],400)
        for d in [{},None,{'trace':[1],'cutoff':1},{'trace':{},'cutoff':0},{'trace':[],'cutoff':True}]:
            if d is None:continue
            self.assertEqual(request('/api/convert',d)[0],400)
    def test_whitelist_no_file_traversal(self):
        for path in ['/api/report?name=../../secret.txt','/api/graph?scenario=../ATK-1','/source_assessment/progress_report_fields.json','/../README.md']:
            self.assertEqual(request(path)[0],404)
    def test_external_origin_rejected(self):
        self.assertEqual(request('/api/convert',{'trace':[],'cutoff':0},{'Origin':'https://example.com','Content-Type':'application/json'})[0],403)
    def test_overlarge_body_rejected(self):
        u=urlsplit(BASE);conn=http.client.HTTPConnection(u.hostname,u.port)
        conn.putrequest('POST','/api/convert');conn.putheader('Content-Length','2000001');conn.endheaders()
        response=conn.getresponse();self.assertEqual(response.status,413);response.read();conn.close()

    # ---- "What goes in the graph" specification page and data ----
    def inventory(self):
        code,b,h=request('/api/inventory');self.assertEqual(code,200);self.assertIn("script-src 'self'",h['Content-Security-Policy']);return json.loads(b)
    def contract(self):
        import ast
        if not CONTRACT.exists(): self.skipTest(f'external contract not available: {CONTRACT}')
        tree=ast.parse(CONTRACT.read_text(encoding='utf-8'));c={}
        for n in tree.body:
            if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id in ('NODE_TYPES','EDGE_TYPES'):c[n.targets[0].id]=ast.literal_eval(n.value)
        return c
    def test_page_is_wired_and_self_contained(self):
        html=request('/')[1].decode()
        self.assertIn('id="fcFrame"',html);self.assertIn('/forecast.js',html)
        for removed in ['/app.js','/graph_spec.js','/pipeline.js','/history_graph.js']:self.assertEqual(request(removed)[0],404)
        js=request('/forecast.js')[1].decode();self.assertNotIn('http://',js);self.assertNotIn('eval(',js);self.assertNotIn('style="',js)
        for needle in ['src="http','href="http']:self.assertNotIn(needle,html)
    def test_inventory_matches_frozen_contract(self):
        d=self.inventory();c=self.contract();core=[e for e in d['edges'] if e['tier']=='core']
        self.assertEqual([(e['source'],e['relation'],e['target']) for e in core],[tuple(t) for t in c['EDGE_TYPES']]);self.assertEqual(len(core),19)
        self.assertEqual([n['id'] for n in d['nodes'] if n['tier']=='core'],list(c['NODE_TYPES']));self.assertEqual(len(c['NODE_TYPES']),9)
        self.assertEqual([n['id'] for n in d['nodes'] if n['tier']=='proposed'],['ArtifactVersion','RetrievalQuery','AuthorizationRecord'])
        proposed={(e['source'],e['relation'],e['target']) for e in d['edges'] if e['tier']=='proposed'};self.assertFalse(proposed&{tuple(t) for t in c['EDGE_TYPES']})
        self.assertEqual(len({e['relation'] for e in d['edges'] if e['kind']=='new_relation'}),12)
        self.assertEqual((d['stats']['frozen_triples'],d['stats']['proposed_triples'],len(d['edges'])),(19,27,46));self.assertEqual(sum(e['kind']=='new_endpoint' for e in d['edges']),10)
    def test_gap_claims_are_true_of_the_contract(self):
        d=self.inventory();frozen={tuple(t) for t in self.contract()['EDGE_TYPES']};checked=[t for g in d['gap_findings'] for t in g['triples']]
        self.assertEqual(len(checked),5)
        for t in checked:self.assertNotIn(tuple(t),frozen)
    def test_every_cascade_edge_is_valid_and_time_ordered(self):
        d=self.inventory();frozen={tuple(t) for t in self.contract()['EDGE_TYPES']};proposed={(e['source'],e['relation'],e['target']) for e in d['edges'] if e['tier']=='proposed'}
        self.assertEqual([c['id'] for c in d['cascades']],[a['id'] for a in d['attacks']]);self.assertEqual(len(d['cascades']),9)
        forward={'SENDS','RECEIVES','WRITES','READS','RETRIEVES','CALLS','INVOKES','TRIGGERS','GENERATED','USED','USED_AS_QUERY','ASSERTS'}
        for c in d['cascades']:
            nodes={n['id']:n for n in c['nodes']};self.assertEqual(len(nodes),len(c['nodes']))
            for e in c['edges']:
                a,b=nodes[e['source']],nodes[e['target']];tri=(a['type'],e['relation'],b['type'])
                self.assertIn(tri,frozen if e['kind']=='frozen' else proposed,f"{c['id']}: {tri}")
                if e['relation'] in forward:self.assertLessEqual(a['t'],b['t'],f"{c['id']}: {tri} runs backwards")
    def test_references_resolve_and_sources_are_https(self):
        d=self.inventory();src={s['id'] for s in d['sources']};atk={a['id'] for a in d['attacks']};hooks={h['id'] for h in d['logging']};ts={t['id'] for t in d['timestamps']};qs={q['id'] for q in d['questions']};ats={a['id'] for a in d['attributes']}
        self.assertEqual(len(src),len(d['sources']));self.assertTrue(all(s['url'].startswith('https://') and s['depth'] and s['limit'] for s in d['sources']))
        for r in d['requirements']:self.assertTrue(set(r['driven_by'])<=atk and set(r['support'])<=src)
        for q in d['questions']:self.assertTrue(set(q['rows'])<=atk and set(q['refs'])<=src)
        for a in d['attacks']:self.assertTrue(set(a['refs'])<=src and set(a['hooks'])<=hooks and set(a['timestamps'])<=ts and set(a['attributes'])<=ats and a['key_question'] in qs)
        for r in d['crosswalk']:self.assertIn(r['source'],src)
        self.assertEqual(len(d['attacks']),9);self.assertTrue(all(n['needed_by'] is not None for n in d['nodes']))
        for t in d['themes']:self.assertTrue([s for s in d['sources'] if s['theme']==t['id']],t['id'])
    def test_each_proposed_node_type_is_needed_by_an_attack(self):
        d=self.inventory()
        for n in d['nodes']:
            if n['tier']=='proposed':self.assertTrue(n['needed_by'],n['id'])
    def test_inventory_report_is_current(self):
        d=self.inventory();md=(RESEARCH/'General_Graph_Inventory.md').read_text(encoding='utf-8');self.assertIn('## Initial cascade sketches',md);self.assertEqual(md.count('```mermaid'),9)
        for e in d['edges']:
            if e['tier']=='proposed':self.assertIn(e['relation'],md)

if __name__=='__main__':unittest.main(verbosity=2)
