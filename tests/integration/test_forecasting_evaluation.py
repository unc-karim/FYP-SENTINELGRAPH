"""Forecasting evaluation harness: the simulator adapter keeps hidden truth out, the decision clock matches the
simulator's action count, and labels/partitions follow Karim's rules without group leakage."""
import copy
import json
from collections import Counter

import pytest

from integration import forecasting_evaluation as fe
from integration.graph_representation import FULL, decision_clock, events_source


@pytest.fixture(scope='module')
def poc():
    return fe.karim_poc()


def sample(poc, per_family=6):
    seen, out = Counter(), []
    for run in poc['runs']:
        if seen[run.family] < per_family:
            seen[run.family] += 1
            out.append(run)
    return out


def test_simulator_is_karims_seeded_population(poc):
    runs = poc['runs']
    assert (len(runs), sum(r.step for r in runs), sum(bool(r.compromise) for r in runs)) == (1080, 29980, 500)


def test_adapter_reads_no_hidden_truth(poc):
    for run in sample(poc):
        blind = copy.copy(run)
        blind.compromise, blind.sens, blind.markers, blind.family, blind.targets = {}, {}, {}, 'benign', []
        assert fe.canonical_events(run) == fe.canonical_events(blind)
        text = json.dumps(fe.canonical_events(run))
        assert 'malicious' not in text and run.family not in text


def test_decision_clock_matches_simulator_steps(poc):
    for run in sample(poc, 3):
        events = fe.canonical_events(run)
        clock = decision_clock(events_source(events, 'poc-sim/x').snapshot(FULL))
        assert len(clock['boundaries']) == run.step and clock['timing'] == 'reconstructed'
        completions = [e['available_seq'] for e in events if e['phase'] in ('complete', 'instant')]
        assert [b['available_seq'] for b in clock['boundaries']] == completions


def test_labels_and_partitions_follow_karims_rules(poc):
    labels = fe.label_rows(poc['runs'], poc)
    assignment = fe.partitions(poc['runs'], fe.karim_week6())
    labels['partition'] = labels['scenario_group'].map(assignment)
    assert labels.groupby('scenario_group')['partition'].nunique().max() == 1
    assert set(labels.loc[labels.family == 'relay_attack', 'partition']) == {'transfer'}
    assert set(labels['partition']) == {'train', 'calibration', 'validation', 'test', 'transfer'}
    compromised = labels[labels.first_compromise > 0]
    assert (compromised.cutoff < compromised.first_compromise).all()  # no post-compromise rows
    for k in fe.HORIZONS:
        expected = (labels.first_compromise > labels.cutoff) & (labels.first_compromise <= labels.cutoff + k)
        assert labels[f'y_{k}'].astype(bool).equals(expected)


def test_v2_columns_reach_week6_graph_model_under_its_prefix(poc):
    import pandas as pd
    frame = pd.DataFrame([dict(event__a=0.0, graph__b=1.0, graphx__c=2.0)])
    event, graph = fe.feature_columns(frame, 'C')
    assert event == ['event__a'] and graph == ['graph__b', 'graphx__c']
    assert fe.feature_columns(frame, 'B')[1] == ['graph__b']


def test_week6_notebook_local_setup_only_guards_colab():
    cells = json.loads(fe.WEEK6.read_text(encoding='utf-8'))['cells']
    install, config = ''.join(cells[2]['source']), ''.join(cells[3]['source'])
    assert "if 'google.colab' in sys.modules:" in install and '%pip' not in install
    assert '"/content/sentinelgraph_outputs" if "google.colab" in sys.modules else' in config
