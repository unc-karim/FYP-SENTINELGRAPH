"""Local installation and verification of immutable forecasting bundles."""
from __future__ import annotations

import hashlib
import io
import json
import re
import tempfile
from pathlib import Path

import numpy as np

BUNDLE_SCHEMA = 'sg-forecast-bundle/1.0'
HORIZONS = (1, 3, 5)
MODEL = {'name': 'E6-L4-static', 'layers': 4, 'hidden': 32, 'ctx_width': 16}
INSTALL = 'python -m context_features.pipeline install --context <context> --source <bundle.pt>'
CONTEXTS = {
    'none': dict(method='none', binding=False, arm='G', status='fallback'),
    'b1': dict(method='none', binding=True, arm='G-B1', status='alternative'),
    'b1+unixcoder': dict(method='enc_unix_kv', binding=True, arm='CSK-B1', status='experimental'),
    # Registry-aware B1 (context_features.binding_registry): default since the forecasting recovery
    # (docs/validation/forecasting-recovery). An advisory forecasting signal, never a blocking control.
    'b1r': dict(method='none', binding='registry', arm='G-B1r', status='default'),
}


def binding_columns(binding):
    """Ordered binding columns for a context's ``binding`` kind: B1 (True), B1r ('registry') or none."""
    if not binding:
        return ()
    if binding == 'registry':
        from context_features.binding_registry import COLUMNS
    else:
        from context_features.binding import COLUMNS
    return tuple(COLUMNS)
MODEL_FIELDS = ('schema', 'context', 'arm', 'method', 'binding', 'model', 'seeds',
                'trained_on', 'ctx_dim', 'static_columns', 'frozen_at', 'training_code')


class PipelineError(RuntimeError):
    pass


def _json_card(path):
    try:
        raw = path.read_bytes()
        card = json.loads(raw.decode('utf-8'))
    except (OSError, UnicodeError, ValueError) as exc:
        raise PipelineError(f'{path}: a readable JSON artifact manifest is required. Use {INSTALL}') from exc
    if not isinstance(card, dict):
        raise PipelineError(f'{path}: expected a JSON manifest object')
    return card, hashlib.sha256(raw).hexdigest()


def _compatible(bundle, card, path, expected_context, strict):
    def require(condition, message):
        if not condition:
            raise PipelineError(f'{path}: {message}')

    require(isinstance(bundle, dict) and bundle.get('schema') == BUNDLE_SCHEMA,
            f'expected bundle schema {BUNDLE_SCHEMA}')
    context = bundle.get('context')
    require(isinstance(context, str) and context in CONTEXTS, 'unknown bundle context')
    require(expected_context is None or context == expected_context,
            f'bundle context {context!r} differs from requested {expected_context!r}')
    spec = CONTEXTS[context]
    kind = bundle.get('binding')
    same_binding = kind is spec['binding'] if isinstance(spec['binding'], bool) else kind == spec['binding']
    require(bundle.get('method') == spec['method'] and same_binding,
            'bundle context and feature mechanism disagree')
    COLUMNS = binding_columns(spec['binding'])
    cols = bundle.get('static_columns')
    require(isinstance(cols, list) and all(isinstance(c, str) and c for c in cols)
            and len(cols) == len(set(cols)), 'invalid ordered static_columns')
    core = cols[:-len(COLUMNS)] if spec['binding'] else cols
    require(len(core) == 117 and all(c.startswith(('graph__', 'graphx__', 'event__', 'lin__')) for c in core)
            and (not spec['binding'] or tuple(cols[-len(COLUMNS):]) == COLUMNS),
            'feature block or B1 column order incompatible with E6-L4-static')
    for name in ('static_mean', 'static_std'):
        values = bundle.get(name)
        require(isinstance(values, np.ndarray) and values.dtype == np.float32
                and values.shape == (len(cols),) and np.isfinite(values).all()
                and (name != 'static_std' or (values >= 0).all()), f'invalid {name}')
    if strict or 'model' in bundle:
        require(bundle.get('model') == MODEL, 'incompatible model architecture')
    width = bundle.get('ctx_dim')
    require(type(width) is int and (width > 0 if spec['method'] != 'none' else width == 1),
            'incompatible encoder width')
    members, seeds = bundle.get('members'), bundle.get('seeds')
    require(isinstance(seeds, list) and seeds and all(type(s) is int for s in seeds)
            and len(seeds) == len(set(seeds)) and isinstance(members, list)
            and all(isinstance(m, dict) for m in members)
            and [m.get('seed') for m in members] == seeds, 'inconsistent ensemble members and seeds')
    thresholds = bundle.get('thresholds')
    require(isinstance(thresholds, dict) and set(thresholds) == set(HORIZONS)
            and all(type(v) in (int, float) and np.isfinite(v) and v >= 0 for v in thresholds.values()),
            'invalid frozen thresholds')
    for member in members:
        cal = member.get('calibration')
        member_thresholds = member.get('thresholds')
        require(isinstance(member.get('state'), bytes) and isinstance(cal, dict) and set(cal) == set(HORIZONS)
                and isinstance(member_thresholds, dict) and set(member_thresholds) == set(HORIZONS)
                and all(type(v) in (int, float) and np.isfinite(v) and v >= 0 for v in member_thresholds.values())
                and all(isinstance(v, (list, tuple)) and len(v) == 2
                        and all(type(x) in (int, float) and np.isfinite(x) for x in v) for v in cal.values()),
                f'invalid state or calibration for seed {member["seed"]}')
    for name in MODEL_FIELDS:
        if strict or name in card:
            require(name in card and name in bundle and card[name] == bundle[name],
                    f'manifest field {name} disagrees with the bundle')
    if strict:
        require(card.get('thresholds') == {str(k): v for k, v in thresholds.items()},
                'manifest frozen thresholds disagree with the bundle')
        summaries = card.get('members')
        require(isinstance(summaries, list) and len(summaries) == len(members)
                and all(isinstance(summary, dict) for summary in summaries), 'invalid ensemble in manifest')
        for member, summary in zip(members, summaries):
            # state_sha256 describes the original training checkpoint. The outer digest
            # protects the embedded, reserialized member state.
            require(summary.get('seed') == member['seed']
                    and summary.get('state_sha256') == member.get('state_sha256')
                    and isinstance(summary.get('state_sha256'), str)
                    and re.fullmatch(r'[0-9a-f]{64}', summary['state_sha256']) is not None
                    and summary.get('calibration') == {str(k): list(v) for k, v in member['calibration'].items()}
                    and summary.get('thresholds') == {str(k): v for k, v in member['thresholds'].items()},
                    f'manifest member metadata disagrees for seed {member["seed"]}')
        require(isinstance(card['training_code'], dict) and bool(card['trained_on']) and bool(card['frozen_at']),
                'manifest is missing training provenance')


def load_bundle(path: Path, *, expected_sha256=None, expected_context=None, strict=False, manifest=None) -> dict:
    """Read the exact verified bytes. Legacy direct callers can use a SHA-only card."""
    path = Path(path)
    manifest = Path(manifest) if manifest is not None else path.with_suffix('.json')
    if not path.is_file():
        raise PipelineError(f'no forecasting bundle at {path}. Use {INSTALL}')
    card, manifest_digest = _json_card(manifest)
    stated = card.get('bundle_sha256')
    if not isinstance(stated, str) or not re.fullmatch(r'[0-9a-f]{64}', stated):
        raise PipelineError(f'{manifest}: missing or invalid bundle_sha256')
    if expected_sha256 is not None and stated != expected_sha256:
        raise PipelineError(f'{manifest}: digest differs from the configured frozen release ({expected_sha256})')
    try:
        blob = path.read_bytes()
    except OSError as exc:
        raise PipelineError(f'{path}: cannot read forecasting bundle') from exc
    digest = hashlib.sha256(blob).hexdigest()
    if digest != stated:
        raise PipelineError(f'{path}: SHA-256 does not match its manifest {manifest}')
    import torch
    try:
        from numpy._core.multiarray import _reconstruct
    except ImportError:  # NumPy 1.x encoded the same function under numpy.core.
        from numpy.core.multiarray import _reconstruct

    # The frozen format stores two float32 arrays alongside restricted state dicts.
    array_globals = [np.ndarray, np.dtype, type(np.dtype(np.float32)),
                     (_reconstruct, 'numpy.core.multiarray._reconstruct'),
                     (_reconstruct, 'numpy._core.multiarray._reconstruct')]
    try:
        with torch.serialization.safe_globals(array_globals):
            bundle = torch.load(io.BytesIO(blob), map_location='cpu', weights_only=True)
    except Exception as exc:
        raise PipelineError(f'{path}: verified bytes could not be decoded by this PyTorch runtime') from exc
    _compatible(bundle, card, path, expected_context, strict)
    bundle['bundle_sha256'] = digest
    bundle['manifest_sha256'] = manifest_digest
    return bundle


def install_bundle(source, destination, *, context, digest, manifest=None):
    """Stage and verify the local pair before publishing. A partial copy fails closed."""
    source, destination = Path(source), Path(destination)
    manifest = Path(manifest) if manifest is not None else source.with_suffix('.json')
    if destination.suffix.lower() != '.pt':
        raise PipelineError('forecasting bundle destination must use the .pt extension')
    if not source.is_file() or not manifest.is_file():
        raise PipelineError(f'expected both {source} and {manifest}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.install-', dir=destination.parent) as stage:
        stage = Path(stage) / destination.name
        stage.write_bytes(source.read_bytes())
        stage.with_suffix('.json').write_bytes(manifest.read_bytes())
        bundle = load_bundle(stage, expected_context=context, expected_sha256=digest, strict=True)
        for staged, target in ((stage, destination), (stage.with_suffix('.json'), destination.with_suffix('.json'))):
            if target.exists() and staged.read_bytes() != target.read_bytes():
                raise PipelineError(f'{target}: installation would overwrite different bytes; choose another artifact root')
        # Publish exclusively, so another installer cannot overwrite a checked file.
        for staged, target in ((stage, destination), (stage.with_suffix('.json'), destination.with_suffix('.json'))):
            try:
                target.hardlink_to(staged)
            except FileExistsError:
                if target.read_bytes() != staged.read_bytes():
                    raise PipelineError(f'{target}: another installation published different bytes') from None
    return bundle
