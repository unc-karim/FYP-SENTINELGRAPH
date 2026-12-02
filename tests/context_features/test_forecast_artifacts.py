"""Disk installation and dashboard contract using deterministic fixture weights."""
import hashlib
import json

import numpy as np
import pytest

from context_features import pipeline as P
from tests.context_features.helpers import RUN
from tests.context_features.test_forecast_pipeline import _bundle


def fixture_bundle(root, context, seeds=(7, 8)):
    """Create a trusted local bundle with an explicit fixture-only configuration."""
    import torch
    from context_features.artifacts import MODEL, MODEL_FIELDS

    root.mkdir(parents=True, exist_ok=True)
    path = root / f'sg-fixture-{context}.pt'
    bundle = _bundle(context, seeds=seeds)
    for member in bundle['members']:
        member['state_sha256'] = hashlib.sha256(member['state']).hexdigest()
    bundle.update(model=MODEL, frozen_at='fixture', training_code={'trainer': 'random-initialization'})
    torch.save(bundle, path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    card = {key: bundle[key] for key in MODEL_FIELDS}
    card.update(bundle_sha256=digest, thresholds=bundle['thresholds'],
                members=[{k: v for k, v in m.items() if k != 'state'} for m in bundle['members']])
    path.with_suffix('.json').write_text(json.dumps(card), encoding='utf-8')
    return path, digest


@pytest.fixture(scope='module')
def fixture_pair(tmp_path_factory):
    root = tmp_path_factory.mktemp('bundles')
    config = P.load_config()
    sources = {}
    for context in ('b1r', 'b1', 'none'):
        src, sha = fixture_bundle(root, context)
        config['bundles'][context] = src.name
        config['bundle_sha256'][context] = sha
        sources[context] = src
    path = root / 'config.json'
    path.write_text(json.dumps(config), encoding='utf-8')
    return path, sources


def test_install_run_repeatability_and_fallback(fixture_pair, tmp_path, monkeypatch):
    config_path, sources = fixture_pair
    config = P.load_config(config_path)
    monkeypatch.setenv('SG_FORECAST_ARTIFACT_ROOT', str(tmp_path))
    for context, source in sources.items():
        dest = P.bundle_path(context, config)
        P.install_bundle(source, dest, context=context, digest=config['bundle_sha256'][context])
        P.install_bundle(source, dest, context=context, digest=config['bundle_sha256'][context])
    kw = dict(config_path=config_path, device='cpu', upto_step=2)
    first = P.forecast_document(P.forecast_run(RUN, **kw))
    second = P.forecast_document(P.forecast_run(RUN, **kw))
    assert first == second
    row = first['forecasts'][0]
    assert all(f'{key}_{k}' in row for key in ('p', 'alert', 'spread', 'threshold') for k in (1, 3, 5))
    assert first['model_provenance']['bundle_sha256'] == config['bundle_sha256']['b1r']
    graph = P.forecast_document(P.forecast_run(RUN, use_fallback=True, **kw))
    assert first['context'] == 'b1r'
    assert graph['context'] == graph['forecasts'][0]['context'] == 'none'
    assert graph['model_provenance']['bundle_sha256'] != first['model_provenance']['bundle_sha256']
    b1 = P.forecast_document(P.forecast_run(RUN, context='b1', **kw))  # B1 stays selectable
    assert b1['context'] == 'b1' and b1['model_provenance']['bundle_sha256'] == config['bundle_sha256']['b1']


def test_missing_default_fails_even_with_fallback_installed(fixture_pair, tmp_path):
    config_path, sources = fixture_pair
    config = P.load_config(config_path)
    P.install_bundle(sources['none'], P.bundle_path('none', config, tmp_path), context='none',
                     digest=config['bundle_sha256']['none'])
    with pytest.raises(P.PipelineError, match='no forecasting bundle'):
        P.forecast_run(RUN, config_path=config_path, artifact_root=tmp_path)


def test_integrity_is_checked_before_torch_deserialization(fixture_pair, tmp_path, monkeypatch):
    import torch

    _, sources = fixture_pair
    source = sources['b1']
    target = tmp_path / source.name
    target.write_bytes(source.read_bytes() + b'corruption')
    target.with_suffix('.json').write_bytes(source.with_suffix('.json').read_bytes())

    def reject(*args, **kwargs):
        pytest.fail('torch.load used before SHA-256 check')

    monkeypatch.setattr(torch, 'load', reject)
    with pytest.raises(P.PipelineError, match='SHA-256'):
        P.load_bundle(target)
    target.with_suffix('.json').unlink()
    with pytest.raises(P.PipelineError, match='manifest'):
        P.load_bundle(target)


def test_frozen_bundle_decodes_in_weights_only_mode(fixture_pair, monkeypatch):
    import torch

    _, sources = fixture_pair
    original = torch.load

    def require_restricted_load(*args, **kwargs):
        assert kwargs.get('weights_only') is True
        return original(*args, **kwargs)

    monkeypatch.setattr(torch, 'load', require_restricted_load)
    assert P.load_bundle(sources['b1'])['static_mean'].dtype == np.float32


def test_freeze_builds_valid_fresh_pair_without_replacing_it(fixture_pair, tmp_path):
    _, sources = fixture_pair
    bundle = P.load_bundle(sources['b1'])
    member = bundle['members'][0]
    seed = member['seed']
    source = tmp_path / bundle['arm'] / f'seed{seed}'
    source.mkdir(parents=True)
    (source / 'state.pt').write_bytes(member['state'])
    np.savez(source / 'static_stats.npz', mean=bundle['static_mean'], std=bundle['static_std'])
    summary = {name: bundle[name] for name in ('binding', 'method', 'ctx_dim', 'static_columns')}
    summary.update(calibration=member['calibration'], thresholds=member['thresholds'],
                   cohort=bundle['trained_on'], epochs_run=bundle['epochs'])
    (source / 'summary.json').write_text(json.dumps(summary), encoding='utf-8')
    destination = tmp_path / 'rebuilt.pt'
    card = P.freeze('b1', tmp_path, destination, seeds=(seed,))
    installed = (destination.read_bytes(), destination.with_suffix('.json').read_bytes())
    assert P.load_bundle(destination, expected_sha256=card['bundle_sha256'], strict=True)['seeds'] == [seed]
    with pytest.raises(P.PipelineError, match='fresh .pt path'):
        P.freeze('b1', tmp_path, destination, seeds=(seed,))
    assert installed == (destination.read_bytes(), destination.with_suffix('.json').read_bytes())


def test_an_empty_forecast_retains_its_capture_identity(fixture_pair):
    config_path, sources = fixture_pair
    bundle = P.load_bundle(sources['b1'])
    result = P.forecast_run(RUN, bundle=bundle, config_path=config_path, device='cpu', upto_step=0)
    document = P.forecast_document(result)
    assert document['run_id'] == RUN.name.removeprefix('run_')
    assert document['steps_scored'] == 0 and document['forecasts'] == []


@pytest.mark.parametrize('field', ['schema', 'static_columns', 'context', 'model'])
def test_manifest_mismatch(fixture_pair, tmp_path, field):
    config, sources = fixture_pair
    source = sources['b1']
    path = tmp_path / 'wrong.json'
    card = json.loads(source.with_suffix('.json').read_text(encoding='utf-8'))
    card[field] = 'modified'
    path.write_text(json.dumps(card), encoding='utf-8')
    digest = P.load_config(config)['bundle_sha256']['b1']
    with pytest.raises(P.PipelineError, match=field):
        P.load_bundle(source, manifest=path, expected_sha256=digest, expected_context='b1', strict=True)


def test_feature_order_checked_against_runtime_before_standardization(fixture_pair):
    _, sources = fixture_pair
    bundle = P.load_bundle(sources['b1'])
    cols = bundle['static_columns']
    cols[0], cols[1] = cols[1], cols[0]
    with pytest.raises(P.PipelineError, match='column order'):
        P.forecast_run(RUN, bundle=bundle, upto_step=1, device='cpu')
