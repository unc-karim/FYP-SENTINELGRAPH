#!/usr/bin/env bash
# Final normalization audit on the team evidence that lives only on Leen's machine (read only for every input).
#
#   bash scripts/leen_final_audit.sh [HASSAN_WEEKLY_ZIP]
#
# Environment overrides: REPO (default: this checkout), FYP (default: ~/Desktop/fyp), WORKERS.
# Produces FYP/final-audit-<stamp>/RESULTS/ (small: JSON, CSV, text) and FYP/final-audit-<stamp>-results.zip.
# Extracted data stays in FYP/final-audit-<stamp>/data/ and is not zipped. Nothing is committed or pushed.
set -euo pipefail

REPO="${REPO:-$(cd "$(dirname "$0")/.." && pwd)}"
FYP="${FYP:-$HOME/Desktop/fyp}"
HZIP="${1:-$FYP/final-handoff/inputs/SentinelGraph-Hassan-Weekly-2026-11-20.zip}"
WORKERS="${WORKERS:-$(python3 -c 'import os; print(max(1, (os.cpu_count() or 2) - 1))')}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$FYP/final-audit-$STAMP"
DATA="$OUT/data"
RES="$OUT/RESULTS"
mkdir -p "$DATA/hassan" "$DATA/team" "$RES"
log() { echo "== $*" | tee -a "$RES/run-log.txt"; }

[ -f "$HZIP" ] || { echo "Hassan weekly ZIP not found: $HZIP"; exit 2; }
cd "$REPO"
PY="${PYTHON:-python}"
log "repository $REPO at $(git rev-parse HEAD) ($(git rev-parse --abbrev-ref HEAD)); python $($PY --version 2>&1)"
git status --porcelain | tee "$RES/git-status.txt" >/dev/null
shasum -a 256 "$HZIP" | tee "$RES/input-sha256.txt"

extract_nested() {  # extract every nested ZIP once into a sibling folder (three levels), never twice
  local root="$1" skip="${2:-}"
  for _ in 1 2 3; do
    while IFS= read -r z; do
      [ -n "$skip" ] && [ "$z" = "$skip" ] && continue
      [ -d "${z%.zip}" ] && continue
      mkdir -p "${z%.zip}" && unzip -q -o "$z" -d "${z%.zip}"
    done < <(find "$root" -name '*.zip' -not -path '*/__MACOSX/*')
  done
}

log "extracting Hassan's weekly archive"
unzip -q -o "$HZIP" -d "$DATA/hassan"
TEAMZIP="$(find "$DATA/hassan" -name 'SentinelGraph-Team-Final-By-Task.zip' | head -1)"
[ -n "$TEAMZIP" ] || { echo "nested SentinelGraph-Team-Final-By-Task.zip not found"; exit 2; }
shasum -a 256 "$TEAMZIP" | tee -a "$RES/input-sha256.txt"
unzip -q -o "$TEAMZIP" -d "$DATA/team"
extract_nested "$DATA/team"
extract_nested "$DATA/hassan" "$TEAMZIP"
(cd "$DATA/hassan" && find . -maxdepth 3 -not -path '*/artifacts/*' | sort) > "$RES/hassan-archive-listing.txt"
find "$DATA/hassan" -name 'LEEN.md' -path '*06-team-handoffs*' -exec cp {} "$RES/hassan-LEEN.md" \; || true

log "auditing the team cohort (original 774-run archive, each distinct run once)"
$PY -m event_normalization.bundle_audit "$DATA/team" --out "$RES/team-audit.json" --csv "$RES/team-audit.csv" \
    --workers "$WORKERS" --quiet | tee "$RES/team-audit-summary.txt"

log "auditing Hassan's new evidence (excluding the nested team archive)"
$PY -m event_normalization.bundle_audit "$DATA/hassan" --out "$RES/hassan-audit.json" --csv "$RES/hassan-audit.csv" \
    --workers "$WORKERS" --quiet | tee "$RES/hassan-audit-summary.txt"

log "integration checkout: reviewed main + Hassan's pushed verifier + this branch (temporary worktree)"
git fetch -q origin main feature/outcome-verification || log "fetch failed; using local refs"
INTEG="$OUT/integration-checkout"
git worktree add -q --detach "$INTEG" origin/feature/outcome-verification
BRANCH_HEAD="$(git rev-parse HEAD)"
git -C "$INTEG" -c user.name=audit -c user.email=audit@localhost cherry-pick "origin/main..$BRANCH_HEAD" >/dev/null
{ echo "integration HEAD $(git -C "$INTEG" rev-parse HEAD)"; echo "hassan verifier $(git rev-parse origin/feature/outcome-verification)";
  echo "reviewed main $(git rev-parse origin/main)"; echo "normalization branch $(git rev-parse HEAD)"; } | tee "$RES/tested-revisions.txt"

for name in verifier-changes.patch generator-changes.patch; do
  P="$(find "$DATA/hassan" -name "$name" | head -1)"
  if [ -z "$P" ]; then echo "$name: not in archive" | tee -a "$RES/hassan-patches.txt"; continue; fi
  if git -C "$INTEG" apply -R --check "$P" 2>/dev/null; then
    echo "$name: already contained in the integration checkout" | tee -a "$RES/hassan-patches.txt"
  elif git -C "$INTEG" apply --check "$P" 2>/dev/null; then
    git -C "$INTEG" apply "$P" && echo "$name: not contained; applied for testing only" | tee -a "$RES/hassan-patches.txt"
  else
    echo "$name: does not apply (partially contained or conflicting); not applied" | tee -a "$RES/hassan-patches.txt"
    git -C "$INTEG" apply --check "$P" 2>&1 | head -5 >> "$RES/hassan-patches.txt" || true
  fi
done

log "replaying Hassan's native sessions with his verifier on the integration checkout"
(cd "$INTEG" && $PY - "$DATA/hassan" "$RES/native-replay.json" <<'PYEOF') | tee "$RES/native-replay-summary.txt"
import json, sys
from pathlib import Path
from agent_runtime.ledger import load_policies
from event_normalization.normalization import load_records
from outcome_verification.native_replay import replay_experiment_exposure, replay_native

root, out = Path(sys.argv[1]), Path(sys.argv[2])
default = Path('resources/runtime_environment/policies/protected_resources.json')
results = []
for manifest in sorted(root.glob('**/experiment.json')):
    exp = manifest.parent
    meta = json.loads(manifest.read_text(encoding='utf-8'))
    sessions = [exp / s['run_dir'] for s in meta.get('sessions', []) if (exp / s.get('run_dir', '') / 'outcome_ledger.jsonl').exists()]
    if not sessions:
        continue
    first = json.loads((sessions[0] / 'run_metadata.json').read_text(encoding='utf-8'))
    candidates = [Path(first.get('policies') or ''), exp / Path(first.get('policies') or '').name, default]
    policy_path = next((p for p in candidates if str(p) and p.is_file()), default)
    policies = load_policies(policy_path)
    entry = dict(experiment=str(exp.relative_to(root)), policies=str(policy_path), sessions=[])
    for run in sessions:
        try:
            report = replay_native(run, policies, include_exposure=True)
            outcomes = {v['resource_id']: v['outcome'] for v in report['verification']}
            entry['sessions'].append(dict(run=run.name, status='PASS', outcomes=outcomes,
                                          dispatches=len(report['exposure']['dispatches'])))
        except Exception as exc:  # reported, never hidden
            entry['sessions'].append(dict(run=run.name, status='FAIL', error=f'{type(exc).__name__}: {exc}'))
    if len(sessions) > 1:
        try:
            ids = [json.loads((r / 'run_metadata.json').read_text(encoding='utf-8'))['run_id'] for r in sessions]
            mapping = replay_experiment_exposure(sessions, policies, ordered_run_ids=ids)
            entry['session_boundaries'] = [m['boundary'] for m in mapping]
        except Exception as exc:
            entry['session_boundaries_error'] = f'{type(exc).__name__}: {exc}'
    results.append(entry)
    print(entry['experiment'], [s['status'] for s in entry['sessions']],
          entry.get('session_boundaries_error') or [(b['segment'], b['action_offset'], b['completed_actions'])
                                                    for b in entry.get('session_boundaries', [])])
out.write_text(json.dumps(results, indent=2), encoding='utf-8')
print(f'{len(results)} native experiments replayed')
PYEOF

log "focused regression on the integration checkout"
(cd "$INTEG" && mkdir -p .runtime && $PY -m pytest -q -p no:cacheprovider tests/event_normalization tests/outcome_verification \
   -m "not integration" 2>&1 | tail -3) | tee "$RES/integration-tests.txt" || true

git worktree remove --force "$INTEG"
(cd "$OUT" && zip -qr "../final-audit-$STAMP-results.zip" RESULTS)
log "done: $FYP/final-audit-$STAMP-results.zip (send this file; data stays in $DATA)"
