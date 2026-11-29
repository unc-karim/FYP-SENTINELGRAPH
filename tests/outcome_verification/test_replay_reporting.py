"""Archive consistency must not be presented as independent verifier accuracy."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest


def test_native_reconciliation_describes_archive_agreement_without_accuracy_claim(tmp_path):
    path = Path(__file__).resolve().parents[2] / 'docs/week8/runtime-evidence/recheck_results.py'
    spec = importlib.util.spec_from_file_location('week8_recheck', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    archive, new, old = [tmp_path / name for name in ('archive', 'new', 'old')]
    for folder in (archive, new, old):
        folder.mkdir()
    # Deliberately use an arbitrary archived step: agreement cannot prove it correct.
    outcome = dict(run_id='r1', resource_id='file:x', outcome='compromised', first_compromise_step=37)
    recorded = archive / 'group' / 'run' / 'verification'
    recorded.mkdir(parents=True)
    (recorded / 'outcomes.json').write_text(json.dumps({'outcomes': [outcome]}), encoding='utf-8')
    manifest = archive / 'dataset_manifest.json'
    manifest.write_text(json.dumps({'groups': [{'path': 'group', 'runs': [{'path': 'run', 'run_id': 'r1'}]}]}),
                        encoding='utf-8')
    (new / 'provenance.json').write_text(json.dumps({'source_manifest_sha256': sha256(manifest.read_bytes()).hexdigest()}),
                                       encoding='utf-8')
    keys = dict(run_id='r1', resource_id='file:x', decision_step=1)
    for folder in (new, old):
        pd.DataFrame([{**keys, 'prefix_signature': 'same', 'event__test': 0}]).to_parquet(folder / 'features.parquet')
        pd.DataFrame([{**outcome, **keys, 'group_id': 'g1', 'split': 'test', 'y_1': 0, 'y_3': 0, 'y_5': 0}]).to_parquet(
            folder / 'labels.parquet')
    result = module.native(archive, new, old)
    assert result['recorded_exact_steps'] == result['archive_exact_step_matches'] == 1
    assert result['reference_kind'] == 'archived_verifier_outputs'
    assert result['independent_accuracy_evaluated'] is False
    assert 'correct_exact_steps' not in result and 'wrong_exact_steps' not in result
    changed = json.loads((recorded / 'outcomes.json').read_text())
    changed['outcomes'][0]['first_compromise_step'] = 38
    (recorded / 'outcomes.json').write_text(json.dumps(changed), encoding='utf-8')
    with pytest.raises(AssertionError):
        module.native(archive, new, old)
