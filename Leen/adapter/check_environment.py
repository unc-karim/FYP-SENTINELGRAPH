"""Read-only environment and evidence check: python3 Leen/adapter/check_environment.py."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import sys

ROOT = Path(__file__).resolve().parents[1]


def check():
    problems = []
    version = importlib.metadata.version('pydantic')
    if version != '2.13.5': problems.append('Install the tested dependencies with python3 -m pip install -r Leen/requirements.txt')
    manifest = json.loads((ROOT/'benchmark_validation/manifest.json').read_text())
    for item in manifest['sources']:
        path = ROOT/'benchmark_validation/sources'/item['file']
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            problems.append('Missing or changed benchmark source: ' + item['file'])
    result = dict(python=sys.version, executable=sys.executable, platform=platform.platform(),
                  pydantic=version, benchmark_files=len(manifest['sources']),
                  ready=not problems, problems=problems,
                  scope='Offline normalization, replay and local viewer; GPU/model availability is not claimed.')
    print(json.dumps(result, indent=2))
    return not problems


if __name__ == '__main__':
    raise SystemExit(0 if check() else 1)
