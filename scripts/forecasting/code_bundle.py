"""Cut a code-only bundle for a Colab run from the committed HEAD (the data stays in the existing data bundle).

The zip holds the repository's code at HEAD (``git archive``, without docs/, notebooks/ and research/) plus a
``BUNDLE.json`` naming the commit, so ``dynamic_rgcn.provenance`` records it on Colab where there is no git.
Uncommitted changes are refused: every result must name the code that produced it.

    python scripts/forecasting/code_bundle.py --out ~/Desktop/sg_week10_code.zip
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXCLUDE = ('docs', 'notebooks', 'research')


def git(*args):
    return subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True, text=True, check=True).stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if git('status', '--porcelain'):
        raise SystemExit('the working tree has uncommitted changes; commit first')
    commit = git('rev-parse', '--short', 'HEAD')
    out = args.out.expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['git', '-C', str(ROOT), 'archive', '--format=zip', '-o', str(out), 'HEAD', '--', '.',
                    *[f':(exclude){d}' for d in EXCLUDE]], check=True)
    with zipfile.ZipFile(out, 'a') as bundle:
        bundle.writestr('BUNDLE.json', json.dumps(dict(commit=commit, dirty=False, kind='code-only',
                                                       excluded=list(EXCLUDE), made=time.strftime('%Y-%m-%d %H:%M'))))
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f'{out}\ncommit {commit}\nsha256 {digest}')


if __name__ == '__main__':
    main()
