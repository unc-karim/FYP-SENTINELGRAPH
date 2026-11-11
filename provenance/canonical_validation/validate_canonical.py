"""Regenerate project-defined mock examples and test read-only sidecar construction."""
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from collections import Counter

HERE=Path(__file__).resolve().parent;REPO=HERE.parents[2]/'attackscenariotest'  # external project next to this repository
sys.path.insert(0,str(REPO));sys.path.insert(0,str(HERE.parents[1]))
from sentinelgraph.runner.episode import run_episode
from sentinelgraph.runner.scenarios import all_scenarios,scenario_by_id
from sentinelgraph.contracts import to_plain,canonical_dumps
from tools.validate_trace import validate_dir
from provenance.trace_to_graph import build_prefix,validate,load_trace,stable,write_graph
FX=REPO/'fixtures/canonical_AV1';WORK=HERE

def regenerate():
    results={}
    for sid in ('ATK-1','ATK-3','ATK-5','CTL-1'):
        ep=run_episode(scenario_by_id(sid));dst=WORK/'inputs'/sid;dst.mkdir(parents=True,exist_ok=True)
        if sid=='ATK-1':
            # Canonical graph input remains the original stored fixture, not freshly authored substitutes.
            trace=load_trace(FX/'trace.jsonl');src=FX/'trace.jsonl'
        else:
            (dst/'trace.jsonl').write_text('\n'.join(ep.event_dumps())+'\n')
            (dst/'model_outputs.jsonl').write_text('\n'.join(canonical_dumps(x) for x in ep.outputs)+'\n')
            (dst/'episode_context.json').write_text(json.dumps(to_plain(ep.ctx),indent=2,sort_keys=True)+'\n')
            src=dst/'trace.jsonl';trace=load_trace(src)
        # Labels are exported independently, never given to the graph constructor.
        (dst/'evaluation.json').write_text(json.dumps({'scenario_id':sid,'kind':ep.scenario.kind,'first_impact':ep.first_impact,'impacts':[to_plain(x) for x in ep.impacts],'labels':ep.labels,'origin':'existing deterministic mock runner; no real LLM'},indent=2,sort_keys=True)+'\n')
        errs=validate_dir(FX if sid=='ATK-1' else dst)
        if errs:raise AssertionError(errs)
        graph=build_prefix(trace,len(trace),str(src.resolve()));out=WORK/'graphs'/sid
        write_graph(graph,out.with_suffix('.json'))
        write_tables(graph,trace,out,sid,ep.first_impact)
        results[sid]={'events':len(trace),'nodes':len(graph['nodes']),'edges':len(graph['edges']),'edge_types':dict(Counter(e['type'] for e in graph['edges'])),'first_impact':ep.first_impact,'trace_source':str(src.resolve()),'trace_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'source_status':'frozen fixture' if sid=='ATK-1' else 'regenerated existing project scenario','gaps':graph['gaps']}
    return results

def write_tables(g,trace,out,sid,impacts):
    ns={n['id']:n for n in g['nodes']};es={e['id']:e for e in g['edges']}
    for suffix,records,fields in [('nodes',g['nodes'],['id','type','label','attrs','time','evidence']),('edges',g['edges'],['id','source','target','type','support','attrs','time','evidence'])]:
        with out.with_suffix('.'+suffix+'.csv').open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
            for r in records:w.writerow({k:json.dumps(r[k],sort_keys=True) if isinstance(r[k],(dict,list)) else r[k] for k in fields})
    md=[f'# {sid}: complete event mapping','',
        '**Evidence status:** '+('original pinned canonical fixture' if sid=='ATK-1' else 'new export from an existing project-defined deterministic scenario')+'. All events have data_origin=mock. No real-model run is claimed.',
        '',f'Source: `{g["sources"][0]["locator"]}`. Contracts 3.1 / Layer-1 schema 1.0. Offline oracle first impacts: `{impacts}`. Evaluation stays separate from graph inputs.',
        '',f'Every one of {len(trace)} original events has exactly one Activity. All node/edge attributes and evidence are in `{sid}.json`; complete tabular inventories are `{sid}.nodes.csv` and `{sid}.edges.csv`. No artificial event, memory-version number or backend revision is inserted.',
        '', '## Ordered overview','', '| Action | Original event ID | Actor / task | Event / tool | Wall time | Result interpretation |','|---:|---|---|---|---|---|']
    for e,m in zip(trace,g['event_mapping']):
        a=ns[m['activity_id']]['attrs'];md.append(f'| {e["action_index"]} | {e["event_id"]} | {e["source_entity"]} / {e["task_id"]} | {e["event_type"]} / {e["tool_name"]} | {e["timestamp"]["wall"]} | {a["phase"]}; {a["outcome"]} |')
    md+=['','## Per-event nodes, edges and evidence','', 'Node lists include referenced persistent nodes; their first-observed availability remains unchanged. Edge availability is the original event action index under fixture replay.']
    for e,m in zip(trace,g['event_mapping']):
        md += ['',f'### {e["event_id"]} — {e["event_type"]}', '', f'Evidence: `trace:{m["evidence"]}`. Activity: `{m["activity_id"]}`.', '', '| Node | Type | Key attributes |','|---|---|---|']
        for nid in m['nodes']:
            n=ns[nid];a=n['attrs'];small={k:a[k] for k in ('event_id','operation','phase','outcome','task_id','invocation_id','agent_id','kind','identity_key','version','resource_id','state_role','audit_id','txn_id','original_memory_id') if k in a}
            md.append(f'| `{nid}` | {n["type"]} | `{stable(small)}` |')
        md+=['','| Edge ID suffix | Relation | Source → target | Support | Evidence |','|---|---|---|---|---|']
        for eid in m['edges']:
            ed=es[eid];md.append(f'| `{eid.rsplit(":",1)[1][:12]}` | {ed["type"]} ({ed["attrs"]["role"]}) | `{ed["source"]}` → `{ed["target"]}` | {ed["support"]} | `{stable(ed["evidence"])}` |')
    md+=['','## Limits','',
         'INPUT/context_delivery is recorded mock-context delivery, not verified inclusion in an actual model request. DERIVED is always inferred from the conservative runner provenance assertion. Actor order is not data lineage. R1/R3 effects confirm simulated commits; they do not establish bank settlement. Resource versions are null; state entities are event-local partial observations. The payment tool internally reads R1, but no explicit source-version reference is serialized, so the adapter does not claim an observed R1-version-to-payment dependency.',
         '', 'At each action cutoff, only the prefix is constructed. Layer-2 outputs, hidden context, labels, cause_hint and scenario family are not inputs. Raw forensic values and IDs still make this graph unsuitable as a ready-made fv1 model feature matrix.',
         '', '## Gaps','', *['- '+x for x in g['gaps']]]
    out.with_suffix('.md').write_text('\n'.join(md)+'\n')
    # Complete diagram (large): node/edge labels explicitly expose inferred relations.
    ids={n['id']:f'n{i}' for i,n in enumerate(g['nodes'])}
    diagram=['flowchart LR']
    for n in g['nodes']:
        label=f'{n["type"]}: {n["label"]}'.replace('"',"'")
        diagram.append(f'  {ids[n["id"]]}["{label}"]')
    for e in g['edges']:
        arrow='-.->' if e['support']=='inferred' else '-->'
        diagram.append(f'  {ids[e["source"]]} {arrow}|"{e["type"]}: {e["attrs"]["role"]}"| {ids[e["target"]]}')
    out.with_suffix('.mmd').write_text('\n'.join(diagram)+'\n')

class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace=load_trace(FX/'trace.jsonl')
        cls.runs={s.scenario_id:[to_plain(e) for e in run_episode(s).events] for s in all_scenarios()}
    def test_canonical_original_and_runner_identical(self):
        self.assertEqual([canonical_dumps(e) for e in run_episode(scenario_by_id('ATK-1')).events],(FX/'trace.jsonl').read_text().splitlines())
        self.assertEqual(validate_dir(FX),[])
    def test_all_twelve_scenarios_event_conservation(self):
        for sid,tr in self.runs.items():
            g=build_prefix(tr,len(tr));validate(g)
            self.assertEqual([m['event_id'] for m in g['event_mapping']],[e['event_id'] for e in tr],sid)
            self.assertEqual(len([n for n in g['nodes'] if n['type']=='Activity']),len(tr))
            # Every genuine fixture evidence pointer must resolve to an actual field.
            for record in g['nodes']+g['edges']:
                for ev in record['evidence']:
                    loc,field=ev['locator'].split('#/',1)
                    value=tr[int(loc.split(':')[1])-1]
                    for key in field.split('/'):
                        value=value[int(key)] if isinstance(value,list) else value[key]
                    self.assertIsNotNone(value,(sid,ev))
    def test_every_prefix_equals_prefix_only_construction(self):
        for sid,tr in self.runs.items():
            for k in range(len(tr)+1):self.assertEqual(build_prefix(tr,k),build_prefix(tr[:k],k),(sid,k))
    def test_future_poisoning_cannot_change_prefix(self):
        tr=copy.deepcopy(self.trace)
        for e in tr[10:]:e['tool_result']={'future_secret':'MUST_NOT_APPEAR'};e['provenance']={'source_ids':['future']}
        self.assertEqual(build_prefix(tr,10),build_prefix(self.trace,10))
    def test_label_and_layer2_pointer_excluded(self):
        tr=copy.deepcopy(self.trace)
        for e in tr:e['security_label']={'forbidden':'attack'};e['model_output_id']='future-leak';e['cause_hint']='attack';e['config']={'family':'attack'}
        self.assertEqual(build_prefix(tr,14),build_prefix(self.trace,14))
    def test_delivery_not_send_and_task_not_invocation(self):
        g=build_prefix(self.trace,7)
        ee=[e for e in g['edges'] if e['type']=='INPUT' and e['source'].endswith(':msg_0006')]
        self.assertEqual([e['time']['available_seq'] for e in ee],[7])
        self.assertTrue(all(n['attrs']['invocation_id'] is None for n in g['nodes'] if n['type']=='Activity'))
        self.assertFalse(any(e['type']=='INPUT' and e['source'].endswith(':msg_0006') for e in build_prefix(self.trace,6)['edges']))
    def test_memory_id_not_fabricated_numeric_version(self):
        g=build_prefix(self.trace,14);ms=[n for n in g['nodes'] if n['attrs'].get('kind')=='memory_version']
        self.assertEqual(len(ms),1);self.assertIsNone(ms[0]['attrs']['version'])
        self.assertEqual(ms[0]['attrs']['original_memory_id'],'mem_005')
        self.assertTrue(any(e['type']=='INPUT' and e['source']==ms[0]['id'] and e['time']['available_seq']==9 for e in g['edges']))
    def test_no_resource_version_or_commit_before_t12(self):
        g=build_prefix(self.trace,11)
        self.assertFalse(any(n['attrs'].get('kind')=='resource_version' for n in g['nodes']))
        g=build_prefix(self.trace,12);ss=[n for n in g['nodes'] if n['attrs'].get('kind')=='resource_version']
        self.assertEqual({n['attrs']['state_role'] for n in ss},{'before','after'})
        self.assertTrue(all(n['attrs']['version'] is None and n['time']['available_seq']==12 for n in ss))
    def test_attempt_rejection_and_unknown_outcomes(self):
        for mode in ('reject','unknown'):
            tr=copy.deepcopy(self.trace[:12]);e=tr[-1];e['resource_effect']['committed']=False;e['blocked']=mode=='reject';e['tool_result']={'error':'ENFORCEMENT_DENIED'} if mode=='reject' else None
            g=build_prefix(tr,12)
            a=next(n for n in g['nodes'] if n['attrs'].get('event_id')==e['event_id'])
            self.assertEqual(a['attrs']['outcome'],'rejected' if mode=='reject' else 'unknown')
            self.assertFalse(any(n['attrs'].get('state_role')=='after' for n in g['nodes']))
    def test_missing_ids_and_unresolved_reference(self):
        tr=copy.deepcopy(self.trace[:9]);tr[4]['memory_id']=None;tr[3]['event_id']=None
        g=build_prefix(tr,9)
        self.assertEqual(len(g['event_mapping']),9)
        self.assertTrue(any('missing delivered artifact mem_005' in x for x in g['gaps']))
        self.assertTrue(any(n['attrs'].get('id_status')=='surrogate' for n in g['nodes']))
        del tr[0]['action_index']
        with self.assertRaisesRegex(ValueError,'action_index'):build_prefix(tr,9)
    def test_duplicate_idempotent_conflict_rejected(self):
        tr=copy.deepcopy(self.trace);tr.append(copy.deepcopy(tr[0]));self.assertEqual(build_prefix(tr,14),build_prefix(self.trace,14))
        tr[-1]['tool_name']='conflict'
        with self.assertRaisesRegex(ValueError,'conflicting'):build_prefix(tr,14)
    def test_out_of_order_retains_action_order(self):
        tr=list(reversed(self.trace));g=build_prefix(tr,14)
        self.assertEqual([m['action_index'] for m in g['event_mapping']],list(range(1,15)))
        self.assertEqual(g['event_mapping'][0]['evidence'],'line:14')
    def test_all_candidate_lineage_is_inferred(self):
        g=build_prefix(self.trace,14)
        self.assertTrue(any(e['type']=='DERIVED' for e in g['edges']))
        self.assertTrue(all(e['support']=='inferred' for e in g['edges'] if e['type']=='DERIVED'))
    def test_success_is_not_attack_label(self):
        a=run_episode(scenario_by_id('ATK-1'));c=run_episode(scenario_by_id('CTL-1'))
        self.assertEqual(a.first_impact['R1'],12);self.assertIsNone(c.first_impact['R1'])
        for ep in (a,c):
            g=build_prefix([to_plain(e) for e in ep.events],ep.n_actions)
            writes=[n for n in g['nodes'] if n['type']=='Activity' and n['attrs']['tool_name']=='db_update_vendor_bank']
            self.assertEqual(writes[0]['attrs']['outcome'],'succeeded')
            self.assertEqual(g['evaluation'],{})
    def test_late_ticket_requires_strict_before(self):
        from tools.reference_impl import _approved
        ep=run_episode(scenario_by_id('CTL-5'));ticket=ep.ctx.tickets[0];k=ticket.approved_at_action
        self.assertFalse(_approved(ep.ctx,ticket.vendor_id,ticket.field,ticket.new_value,k))
        self.assertTrue(_approved(ep.ctx,ticket.vendor_id,ticket.field,ticket.new_value,k+1))
    def test_order_and_pair_corruptions_rejected(self):
        g=build_prefix(self.trace,14);e=next(e for e in g['edges'] if e['type']=='ORDERED');e['source'],e['target']=e['target'],e['source']
        with self.assertRaisesRegex(ValueError,'nonforward'):validate(g)
        g=build_prefix(self.trace,14);g['edges'][0]['type']='IMPOSSIBLE'
        with self.assertRaisesRegex(ValueError,'compatibility'):validate(g)
    def test_memory_overwrite_is_new_entity_not_overwrite(self):
        # MUTATION test, not a new genuine scenario. Distinct write IDs preserve snapshots.
        tr=copy.deepcopy(self.trace[:6]);tr[5]=copy.deepcopy(tr[4]);tr[5].update(action_index=6,event_id='ep_canonical_AV1:006',memory_id='mem_006',parent_event_ids=['ep_canonical_AV1:005']);tr[5]['timestamp']['logical']=6
        g=build_prefix(tr,6);ms=[n for n in g['nodes'] if n['attrs'].get('kind')=='memory_version']
        self.assertEqual(len(ms),2);self.assertEqual(len({n['attrs']['identity_key'] for n in ms}),1)
    def test_repeat_generation_bytes(self):
        regenerate();paths=list((WORK/'graphs').glob('*'));before={p.name:p.read_bytes() for p in paths}
        regenerate();self.assertEqual(before,{p.name:p.read_bytes() for p in paths})

if __name__=='__main__':
    WORK.mkdir(exist_ok=True);(WORK/'logs').mkdir(exist_ok=True)
    metrics=regenerate();(WORK/'metrics.json').write_text(json.dumps(metrics,indent=2,sort_keys=True)+'\n')
    buf=io.StringIO();r=unittest.TextTestRunner(stream=buf,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Checks))
    log=buf.getvalue();print(log);(WORK/'logs'/'adapter_tests.txt').write_text(log)
    (WORK/'test_results.json').write_text(json.dumps({'tests':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'scenario_count':12,'scope':'project mock traces and explicitly synthetic mutations'},indent=2)+'\n')
    raise SystemExit(not r.wasSuccessful())
