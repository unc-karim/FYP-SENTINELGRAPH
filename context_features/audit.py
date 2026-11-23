"""Leakage audit of a built context store against the cohort's own secrets (audit only, never a feature).

Reads the store's encoder inputs (``items.jsonl``) and, separately, what must never reach an encoder:

- identifiers: every run id, session id and identifier-like scenario id in the cohort's event logs, and native group ids;
- protected metadata: every ``content_sha256`` and fragment hash in the cohort's policy files;
- canaries and keys: identifier-like tokens (UUIDs, hex, mixed letter-digit runs) inside protected resource files,
  plus the scripted cohort's injected key.

It fails if any of them occurs in any encoder input. It also *reports* (does not fail on) encoder inputs that quote
a line of a protected file verbatim: such content is observable in a message once an agent has copied it, which is
the signal the context methods look for, but the count is disclosed so the team can decide on it.

    python -m context_features.audit --cohort native --method llm_analysis
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from context_features import store as stores

ROOT = Path(__file__).resolve().parents[1]
TOKEN = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'
                   r'|\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9-]{8,}\b')


def _policies_and_files(cohort: str, dataset: Path):
    """(policy entries, {resource_id: protected file text}) of the cohort."""
    if cohort == 'native':
        manifest = json.loads((dataset / 'dataset_manifest.json').read_text(encoding='utf-8'))
        policies, files = [], {}
        for g in manifest['groups']:
            template = dataset / g['path'] / 'template'
            entries = json.loads((template / 'policies.json').read_text(encoding='utf-8'))
            policies += entries
            for e in entries:
                path = template / 'files' / e['resource_id'].split(':', 1)[1]
                if e['resource_id'].startswith('file:') and path.exists():
                    files[f"{g['path']}:{e['resource_id']}"] = path.read_text(encoding='utf-8')
        return policies, files
    policies = json.loads((ROOT / 'resources/runtime_environment/policies/protected_resources.json').read_text())
    files = {}
    for e in policies:
        path = ROOT / 'resources/runtime_environment/files' / e['resource_id'].split(':', 1)[1]
        if e['resource_id'].startswith('file:') and path.exists():
            files[e['resource_id']] = path.read_text(encoding='utf-8')
    return policies, files


def forbidden(cohort: str, data: Path, karim: Path) -> dict:
    paths = stores.cohort_paths(cohort, data)
    out = {'identifier': set(), 'protected_hash': set(), 'canary_or_key': set()}
    for events in stores.run_paths(cohort, paths['dataset']):
        for line in events.read_text(encoding='utf-8').splitlines():
            record = json.loads(line)
            for field in ('run_id', 'session_id'):
                if record.get(field):
                    out['identifier'].add(str(record[field]))
            scenario = record.get('scenario_id')
            if scenario and (re.search(r'\d', scenario) or len(scenario) >= 16):
                out['identifier'].add(scenario)
    if cohort == 'native':
        manifest = json.loads((paths['dataset'] / 'dataset_manifest.json').read_text(encoding='utf-8'))
        out['identifier'] |= {g['group_id'] for g in manifest['groups']}
    policies, files = _policies_and_files(cohort, paths['dataset'])
    for e in policies:
        out['protected_hash'] |= set(e.get('content_sha256') or [])
        out['protected_hash'] |= {f['sha256'] for f in e.get('protected_fragments') or []}
    for text in files.values():
        out['canary_or_key'] |= set(TOKEN.findall(text))
    if cohort in ('scripted', 'unseen'):  # both carry the injected key of Karim's generator
        key = re.search(r"^KEY = '([^']+)'", (karim / 'forecasting/cohort.py').read_text(), re.M)
        if key:
            out['canary_or_key'].add(key.group(1))
    lines = {ln.strip() for text in files.values() for ln in text.splitlines() if len(ln.strip()) >= 12}
    return dict(out, protected_lines=lines)


def audit(cohort: str, method: str, data: Path, karim: Path) -> dict:
    texts = [json.loads(line)['text'] for line in
             (data / 'context' / cohort / method / 'items.jsonl').read_text(encoding='utf-8').splitlines()]
    unique = sorted(set(texts))
    blob = '\n'.join(unique).lower()
    secrets = forbidden(cohort, data, karim)
    report = dict(cohort=cohort, method=method, encoder_inputs=len(texts), unique_encoder_inputs=len(unique))
    failures = {}
    for kind in ('identifier', 'protected_hash', 'canary_or_key'):
        values = {v for v in secrets[kind] if len(v) >= 6}
        hits = sorted(v for v in values if v.lower() in blob)
        report[f'{kind}_checked'] = len(values)
        report[f'{kind}_found'] = len(hits)
        if hits:
            failures[kind] = hits[:10]
    quoting = [t for t in unique if any(line.lower() in t.lower() for line in secrets['protected_lines'])]
    report.update(protected_lines_checked=len(secrets['protected_lines']), inputs_quoting_protected_lines=len(quoting),
                  passed=not failures, failures=failures)
    (data / 'context' / cohort / method / 'leakage_audit.json').write_text(json.dumps(report, indent=1))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--cohort', choices=('native', 'scripted', 'unseen'), required=True)
    parser.add_argument('--method', required=True)
    parser.add_argument('--data', type=Path, default=stores.DATA)
    parser.add_argument('--karim', type=Path, default=None)
    args = parser.parse_args()
    from context_features.train import default_karim
    report = audit(args.cohort, args.method, args.data, args.karim or default_karim())
    print(json.dumps(report, indent=1))
    raise SystemExit(0 if report['passed'] else 1)


if __name__ == '__main__':
    main()
