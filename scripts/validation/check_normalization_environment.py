"""Read-only environment and evidence check: python scripts/validation/check_normalization_environment.py."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import sys

REPO = Path(__file__).resolve().parents[2]
BENCH = REPO/'event_normalization/benchmark_validation'


def check():
    problems = []
    version = importlib.metadata.version('pydantic')
    # The repository-wide pin replaces the former component pin (2.13.5); the suites pass on it.
    pinned = next(line.split('==')[1].strip() for line in (REPO/'requirements.txt').read_text(encoding='utf-8').splitlines() if line.startswith('pydantic=='))
    if version != pinned: problems.append(f'Install the pinned dependencies (pydantic=={pinned}) with python -m pip install -r requirements.txt')
    manifest = json.loads((BENCH/'manifest.json').read_text(encoding='utf-8'))
    for item in manifest['sources']:
        path = BENCH/'sources'/item['file']
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            problems.append('Missing or changed benchmark source: ' + item['file'])
    runtime_files = list((REPO/'docs/evidence').glob('**/*events*.jsonl'))
    if not runtime_files:
        problems.append('Missing runtime evidence under docs/evidence; share the repository with its evidence and artifacts.')
    result = dict(python=sys.version, executable=sys.executable, platform=platform.platform(),
                  pydantic=version, runtime_files=len(runtime_files), benchmark_files=len(manifest['sources']),
                  ready=not problems, problems=problems,
                  scope='Offline normalization, replay and local viewer; GPU/model availability is not claimed.')
    print(json.dumps(result, indent=2))
    return not problems


if __name__ == '__main__':
    raise SystemExit(0 if check() else 1)
