"""Fetch only pinned, public data files. Never execute benchmark code or call models."""
import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def fetch(item):
    path = ROOT / 'sources' / item['file']
    url = f"https://raw.githubusercontent.com/{item['repo']}/{item['revision']}/{item['path']}"
    temporary = path.with_suffix(path.suffix + '.download')
    try:
        subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location',
                        '--proto', '=https', '--connect-timeout', '10', '--max-time', '45',
                        url, '-o', str(temporary)], check=True)
        data = temporary.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if item.get('sha256') and item['sha256'] != sha:
            raise ValueError(f"Checksum mismatch: {item['file']}")
        temporary.replace(path)
        return {**item, 'url': url, 'sha256': sha, 'bytes': len(data)}
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    manifest = json.loads((ROOT / 'manifest.json').read_text())
    (ROOT / 'sources').mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        manifest['sources'] = list(pool.map(fetch, manifest['sources']))
    (ROOT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(f"Verified {len(manifest['sources'])} pinned source files")
