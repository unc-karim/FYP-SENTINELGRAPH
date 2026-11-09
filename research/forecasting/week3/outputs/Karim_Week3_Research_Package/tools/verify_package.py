"""Standard-library consistency checks; not a full JSON Schema validator."""
import json
import re
from pathlib import Path
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]

def main():
    schema=json.loads((ROOT/'runtime_trace.schema.json').read_text())
    sources=json.loads((ROOT/'sources.json').read_text())
    traces=json.loads((ROOT/'demo/synthetic_traces.json').read_text())
    rows=json.loads((ROOT/'demo/labeled_examples.json').read_text())
    stats=json.loads((ROOT/'demo/verification_results.json').read_text())
    report=(ROOT/'Research_Report.md').read_text()
    ids={x['id'] for x in sources['sources']}|{'U1','U2','U3'}
    cited=set(re.findall(r'\[([RADU]\d+)\]',report))
    assert cited <= ids, cited-ids
    assert len(sources['sources'])==27
    assert len(sources['user_inputs'])==8
    assert len(traces)==12 and len(rows)==36
    for trace in traces:
        assert set(schema['$defs']['trace']['required']) <= set(trace)
        events=trace['events']
        assert len({e['event_id'] for e in events})==len(events)
        assert len({e['event_seq'] for e in events})==len(events)
        for e in events:
            assert set(schema['$defs']['event']['required']) <= set(e)
            assert e['observed_at'] >= e['event_time'] >= 0
            assert isinstance(e['event_seq'],int) and e['event_seq']>=0
        for impact in trace['oracle']['impacts']:
            assert set(schema['$defs']['impact']['required']) <= set(impact)
            assert 0 <= impact['impact_time'] <= trace['follow_up_end']
            assert impact['impact_type'] in ('confidentiality','integrity','availability')
    for row in rows:
        assert all(e['event_time'] <= row['cutoff'] and e['observed_at'] <= row['cutoff'] for e in row['input']['prefix_events'])
        assert 'oracle' not in row['input'] and 'attack_status' not in row['input']
    counts=dict(Counter(r['outcome']['status'] for r in rows))
    assert counts == stats['row_counts']
    assert stats['checks_passed']==15 and not stats['trained_model']
    assert stats['hypothetical_brier_example']['brier']==0.0575
    assert not any(token in report for token in ('TODO','TBD','turn18view0','Week4_Research_Package'))
    result={
        'source_reference_integrity':'passed',
        'minimal_trace_required_fields_and_semantic_checks':'passed',
        'prefix_visibility_and_oracle_separation':'passed',
        'synthetic_counts':'passed',
        'full_json_schema_engine_validation':'not_run_engine_unavailable',
        'external_sources':len(sources['sources']),
        'research_works':sum(x['source_type']=='paper' for x in sources['sources']),
        'supplied_inputs':len(sources['user_inputs']),
        'synthetic_rows':len(rows),
        'predictive_models_trained':0,
    }
    print(json.dumps(result,indent=2))
    return result

if __name__=='__main__':
    main()
