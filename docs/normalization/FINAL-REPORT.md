# Normalization: final implementation report (Leen)

Branch `feature/normalization-graph-alignment` on reviewed `main` `1a6fd1f` (= `83720f9` content plus the merge).
Detailed design and audit: [`../normalization-graph-alignment.md`](../normalization-graph-alignment.md). Field
dispositions: [`FIELD-DISPOSITIONS.md`](FIELD-DISPOSITIONS.md). Cross-session proposal:
[`CROSS-SESSION-CONTRACT.md`](CROSS-SESSION-CONTRACT.md). Team handoffs: [`YOUSSEF.md`](YOUSSEF.md),
[`HASSAN.md`](HASSAN.md), [`KARIM.md`](KARIM.md).

## Commits (author `leennabdallah <abdallahleen33@gmail.com>`, no AI trailers)

The earlier commits were rebuilt unchanged on reviewed `main`. Trees are identical to the reviewed contribution
(`25f8776`, `f86a053` in `leen-normalization-contribution.zip`). They had never been published.

1. **Align agent_runtime normalization with the incremental graph builder:**
   - own-artifact rule;
   - explicit dispositions;
   - commit receipts;
   - handoff link checks;
   - identity component view;
   - scripted corpus and tests.
2. **Require a full ledger-clock match in the bundle audit;** pin the own-artifact rule.
3. **Classify the team-ZIP producer fields;** occurrence suffix for reused source call IDs.
4. **Status-based bundle audit** with integrity, ledger mapping and source-specific handoff checks.
5. **Documentation** (this folder) and the disposition-inventory test.

## What changed this round

- **P0 fields.** Hassan's 7 synthetic fields and all 9 framework-replay fields have explicit dispositions:
  - simulator lineage (`delivery.read_event_id`, `delivery.resource_id`) is quarantined;
  - delivered bytes are raw evidence only;
  - link IDs are kept audit-only and checked against earlier records.

  There is no catch-all: an unknown leaf still fails `field_accounting`.
- **P0 call IDs.** A request reusing a **completed** call's ID (same run, session and actor) becomes `<id>#n`, and the
  producer ID is kept in `extensions.source_call_id`. Rejected or marked:
  - overlapping reuse (the action tracker rejects it);
  - literal collisions with generated IDs (rejected);
  - orphan results and records by another actor (gaps, never joined).

  Tests cover sequential, concurrent, repeated, failed and denied operations, with completed-action counts.
- **P0 audit.** Per-check status with reasons and denominators. Unreached checks are INCOMPLETE, never passing. The
  audit adds:
  - artifact integrity;
  - the full ordered ledger mapping, scoped framework ledgers and named unsupported formats;
  - separate native, framework and legacy handoff contracts;
  - one count per distinct run (copies are detected by content hash);
  - workers, progress and CSV output.

  Negative tests cover missing artifacts, tampered bytes, ledger disagreement, sender/recipient/content/link
  mismatches, future links, duplicate acceptances, missing acceptances, orphan receipts and legacy linkage.

## Evidence

| Evidence | Result |
|---|---|
| Full regression (Linux, Python 3.13, CPU, no Qwen server) | **991 passed**, 3 skipped. 955 baseline + 36 new; the 26 earlier new tests are kept. The same 10 non-passing as baseline: 7 need the live Qwen server, 2 environment pins (Python 3.12, CUDA), 1 pre-existing `test_committed_report_is_reproducible` with an identical diff on base and branch |
| Combined with Hassan's pushed verifier (`main` + `f85e53d` + branch) | 405 focused tests pass, including `test_exposure_assessment.py`; `replay_native` passes on all 7 scripted runs; cross-session mapping: offsets 0 → 14 → reset segment 0 |
| Scripted corpus (7 runs, 438 records, 15 tools; not live Qwen) | 7/7 PASS; ledger step = decision step (37, 9, 14, 6, 3, 8, 4) |
| Framework replays regenerated locally (`replay-call`) | handoff variant PASS (Hassan's `handoff_prompt` contract); read-only variant INCOMPLETE: it records no receiver, so it is honestly not counted as delivered |
| 27 committed sources vs base | 24 byte-identical; 3 with event-dump changes only (snapshot IDs); edges, relations, boundaries and all feature rows identical |
| Performance (same corpus, same load, 2 alternating repeats) | normalize 0.134–0.141 s vs base 0.139–0.144 s; `build_run` 0.657 s vs 0.651–0.654 s; artifact loads 437 vs 467 |
| Team archive, run on Leen's Mac at `b55f902` (Hassan's nested `SentinelGraph-Team-Final-By-Task.zip`, sha256 `1a53727f…`) | **774 distinct runs** (144 byte-identical copies counted once): **469 PASS, 305 INCOMPLETE, 0 FAIL, 0 unmapped fields**. All 307 earlier failures are resolved as failures (before: 467 pass / 307 fail). The 305 INCOMPLETE are honest evidence gaps, below |
| Hassan's new native disclosure proof (2 groups × 5 sessions) | **10/10 PASS** on every audit check (integrity, fields, normalization, clock, incremental = reference, ledger step = decision step, native handoffs) |
| Live Qwen archive (43 executions), `leen-runtime-raw-bundles.zip`, evaluation code `e5c5ab1` | **not supplied**; no live validation is claimed |

## Remaining INCOMPLETE runs in the team archive (evidence gaps, not normalization defects)

| Runs | Check | Reason | Owner |
|---:|---|---|---|
| 303 synthetic (phase 1: 2, phase 2: 105, phase 3: 196) | `legacy_handoffs` | sender, recipient, receipt linkage and operation identity verify, but the generator's sender receipt (`agent_handoff`) does not record the content, so the delivered bytes cannot be compared from the sender side | Hassan (generator) |
| 446 synthetic (all phases) | `ledger_alignment` UNSUPPORTED (does not block PASS) | `sg-synthetic-ledger/1.0` has no reader in the repository, so its clock cannot be checked | Hassan (reader or format note) |
| 2 framework runtime replays | `framework_handoffs` | the older read-only replay format records a handoff with no receiver record | none: historical format, kept INCOMPLETE |

Reproducer (any of the 303): `python -m event_normalization.bundle_audit <run folder> --out x.json` →
`legacy_handoffs.unverified.content > 0`.

## Acceptance criteria

| Criterion | Status | Note |
|---|---|---|
| Existing work recovered, rebuilt on reviewed main, authorship preserved | PASS | trees identical; no reset or force-push |
| All remaining producer fields classified, manifest and normalizer consistent | PASS | pinned by the inventory and dispositions tests |
| Reused call IDs: deterministic occurrences, original ID kept, ambiguity rejected | PASS | |
| `bundle_audit` strengthened, no vacuous success, positive and negative tests | PASS | |
| Legacy synthetic acceptance graph mapping | PARTIAL | validated as linkage; the channel decision belongs to Youssef and Hassan (quantified in YOUSSEF.md); no edge invented |
| Original 774 runs re-audited once with the new code | PASS | 469 PASS / 305 INCOMPLETE / 0 FAIL; the remaining INCOMPLETE are source evidence gaps owned by Hassan (below) |
| Hassan's verifier compatibility | PASS (pushed `f85e53d`) / PENDING (archive patches, 10-session proof) | the script checks whether his archive patches are already contained and replays the proof |
| Hassan's finalized disclosure cohort | BLOCKED | not delivered |
| Live Qwen frozen executions (43 / 215 pairs / 18 fixtures) | BLOCKED | archive not supplied (YOUSSEF.md) |
| Cross-session continuity contract | PASS (contract) / PARTIAL (graph view) | graph-side join is Youssef's decision |
| Graph: incremental = reference, prefix invariance, effects vs deltas, identity joins | PASS | |
| Leakage: content, extensions, scenario IDs, fingerprints, simulator lineage, future records | PASS | tested |
| Regression vs baseline, performance | PASS | |
| Committed and pushed | PENDING | push of `feature/normalization-graph-alignment` once Leen confirms |

**Recommendation:** approve the normalization branch for Youssef's integration review, conditional on the Mac audit
results (774-run cohort and Hassan's proof) being attached. Only this branch needs merging: it sits directly on
`main` `1a6fd1f`, and no historical lab merge is required. Hassan's verifier branch is independent and merges cleanly
alongside it (tested).

## Reproduce

```bash
python -m pytest tests/event_normalization -q
python -m tests.event_normalization.runtime_corpus .runtime/corpus
python -m event_normalization.bundle_audit .runtime/corpus/bundles --out .runtime/corpus-audit.json --csv .runtime/corpus-audit.csv
bash scripts/leen_final_audit.sh ~/Desktop/fyp/final-handoff/inputs/SentinelGraph-Hassan-Weekly-2026-11-20.zip
```

Regenerate `FIELD-DISPOSITIONS.md` from `integration.evidence_manifest.FIELD_MAPS`. The table format is pinned by
`test_field_disposition_inventory_matches_the_code`.
