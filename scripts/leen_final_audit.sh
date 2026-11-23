#!/usr/bin/env bash
# Final normalization audit on the team evidence that lives only on Leen's machine (read only for every input).
#
#   bash scripts/leen_final_audit.sh [HASSAN_WEEKLY_ZIP]
#
# Environment overrides: REPO (default: this checkout), FYP (default: ~/Desktop/fyp), WORKERS.
# Produces FYP/final-audit-<stamp>/RESULTS/ (small: JSON, CSV, text) and FYP/final-audit-<stamp>-results.zip.
# Hassan compatibility (both integration variants) is delegated to scripts/leen_hassan_check.sh.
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

log "Hassan compatibility: pushed verifier, and reviewed main + his archive patches"
FYP="$FYP" REPO="$REPO" bash "$REPO/scripts/leen_hassan_check.sh" "$DATA/hassan" | tee "$RES/hassan-check.txt" || true
cp -R "$(ls -d "$FYP"/hassan-check-*/ | sort | tail -1)" "$RES/hassan-check" 2>/dev/null || true

(cd "$OUT" && zip -qr "../final-audit-$STAMP-results.zip" RESULTS)
log "done: $FYP/final-audit-$STAMP-results.zip (send this file; data stays in $DATA)"
