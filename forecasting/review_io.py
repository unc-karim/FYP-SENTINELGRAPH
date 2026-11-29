"""Read and publish forecast review artifacts with consistent provenance."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import pandas as pd


def read_json(path):
    raw = path.read_bytes()
    value = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError(f'{path.name} must contain a JSON object')
    return value, sha256(raw).hexdigest()


def read_parquet(path):
    raw = path.read_bytes()
    return pd.read_parquet(BytesIO(raw)), sha256(raw).hexdigest()


def discover_prediction_members(directory):
    """Use paired files from one exact variant directory, without recursive search."""
    pattern = re.compile(r'(predictions|summary)_seed(0|[1-9][0-9]*)\.(parquet|json)')
    pairs = {}
    for path in directory.iterdir():
        match = pattern.fullmatch(path.name)
        if not path.is_file() or match is None:
            continue
        kind, seed, extension = match.groups()
        if (kind, extension) in (('predictions', 'parquet'), ('summary', 'json')):
            pairs.setdefault(int(seed), {})[kind] = str(path.resolve())
    if len(pairs) < 2:
        raise ValueError('prediction directory needs at least two paired seed exports')
    for seed, paths in pairs.items():
        if set(paths) != {'predictions', 'summary'}:
            raise ValueError(f'seed {seed} is missing its prediction or training-summary file')
    return [dict(seed=seed, **pairs[seed]) for seed in sorted(pairs)]


@contextmanager
def publish_directory(out):
    """Expose a result directory only after all its files were written."""
    if out.exists():
        raise ValueError(f'output already exists: {out}')
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.sg-review-', dir=out.parent) as temporary:
        staged = Path(temporary) / 'result'
        staged.mkdir()
        yield staged
        if out.exists():
            raise ValueError(f'output already exists: {out}')
        staged.rename(out)
