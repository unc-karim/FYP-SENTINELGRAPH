#!/usr/bin/env bash
# Compatibility with Hassan's final submission, in two temporary integration checkouts:
#   A  Hassan's pushed verifier branch (origin/feature/outcome-verification) + this normalization branch
#   B  reviewed main + Hassan's archive patches (verifier, then generator, each only if not already present)
#      + this normalization branch
# Each runs Hassan's native replay (scripts/native_replay_audit.py) on his evidence and the focused tests.
#
#   bash scripts/leen_hassan_check.sh [EXTRACTED_HASSAN_DIR]
#
# Default: data/hassan of the newest FYP/final-audit-* folder (written by leen_final_audit.sh). Read only for every
# input; nothing is committed or pushed. Results: FYP/hassan-check-<stamp>/ and FYP/hassan-check-<stamp>.zip.
set -euo pipefail

REPO="${REPO:-$(cd "$(dirname "$0")/.." && pwd)}"
FYP="${FYP:-$HOME/Desktop/fyp}"
PY="${PYTHON:-python}"
HASSAN="${1:-$(ls -d "$FYP"/final-audit-*/data/hassan 2>/dev/null | sort | tail -1)}"
[ -d "$HASSAN" ] || { echo "extracted Hassan evidence not found: run leen_final_audit.sh first or pass its data/hassan"; exit 2; }
STAMP="$(date +%Y%m%d-%H%M%S)"
RES="$FYP/hassan-check-$STAMP"
mkdir -p "$RES"
log() { echo "== $*" | tee -a "$RES/run-log.txt"; }

cd "$REPO"
BRANCH_HEAD="$(git rev-parse HEAD)"
git fetch -q origin main feature/outcome-verification || log "fetch failed; using local refs"
VERIFIER_PATCH="$(find "$HASSAN" -name 'verifier-changes.patch' | head -1)"
GENERATOR_PATCH="$(find "$HASSAN" -name 'generator-changes.patch' | head -1)"
{ echo "normalization branch $BRANCH_HEAD"; echo "reviewed main $(git rev-parse origin/main)";
  echo "hassan pushed verifier $(git rev-parse origin/feature/outcome-verification)";
  for p in "$VERIFIER_PATCH" "$GENERATOR_PATCH"; do [ -n "$p" ] && shasum -a 256 "$p"; done; } | tee "$RES/tested-revisions.txt"

apply_patch() {  # apply_patch <checkout> <patch> <label>: only when not already present; record the decision
  local dir="$1" patch="$2" label="$3"
  if [ -z "$patch" ]; then echo "$label: not in archive"; return; fi
  if git -C "$dir" apply -R --check "$patch" 2>/dev/null; then echo "$label: already present"
  elif git -C "$dir" apply --check "$patch" 2>/dev/null; then git -C "$dir" apply "$patch"; echo "$label: applied (testing only)"
  else echo "$label: DOES NOT APPLY"; git -C "$dir" apply --check "$patch" 2>&1 | head -8; return 1; fi
}

run_variant() {  # run_variant <name> <base-ref> <apply-archive-patches: yes|no>
  local name="$1" base="$2" patches="$3" dir="$RES/checkout-$1"
  log "variant $name: base $base"
  git worktree add -q --detach "$dir" "$base"
  local ok=yes
  if [ "$patches" = yes ]; then
    { apply_patch "$dir" "$VERIFIER_PATCH" verifier-changes.patch && apply_patch "$dir" "$GENERATOR_PATCH" generator-changes.patch; } \
      2>&1 | tee "$RES/$name-patches.txt" || ok=no
    grep -q 'DOES NOT APPLY' "$RES/$name-patches.txt" && ok=no
    git -C "$dir" add -A && git -C "$dir" -c user.name=audit -c user.email=audit@localhost commit -q -m "hassan archive patches (testing only)" \
      >/dev/null 2>&1 || true
  fi
  if [ "$ok" = yes ] && git -C "$dir" -c user.name=audit -c user.email=audit@localhost cherry-pick "origin/main..$BRANCH_HEAD" \
       >"$RES/$name-cherry-pick.txt" 2>&1; then
    echo "integration HEAD $(git -C "$dir" rev-parse HEAD)" | tee -a "$RES/tested-revisions.txt"
    (cd "$dir" && PYTHONPATH="$dir" $PY "$REPO/scripts/native_replay_audit.py" "$HASSAN" "$RES/$name-native-replay.json") \
      2>&1 | tee "$RES/$name-native-replay.txt" || true
    (cd "$dir" && mkdir -p .runtime && $PY -m pytest -q -p no:cacheprovider tests/event_normalization \
       tests/outcome_verification -m "not integration" 2>&1 | tail -4) | tee "$RES/$name-tests.txt" || true
  else
    log "variant $name not built (see $name-patches.txt / $name-cherry-pick.txt)"
    git -C "$dir" cherry-pick --abort >/dev/null 2>&1 || true
  fi
  git worktree remove --force "$dir"
}

run_variant A-pushed-verifier origin/feature/outcome-verification no
run_variant B-main-plus-archive-patches origin/main yes
(cd "$FYP" && zip -qr "hassan-check-$STAMP.zip" "hassan-check-$STAMP")
log "done: $FYP/hassan-check-$STAMP.zip"
