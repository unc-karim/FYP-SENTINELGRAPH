# Regression suite (forecasting recovery)

Command (fyp-ai, from the worktree root; `--basetemp=t` keeps paths under Windows MAX_PATH):
`python -m pytest -q -rfEs --basetemp=t -p no:cacheprovider`

| tree | result |
|---|---|
| branch `feature/forecasting-recovery` before the fix | 4 failed, 1,546 passed, 36 skipped (12 min 45 s) |
| unchanged `origin/main` 9d50d34 (temporary worktree `.runtime/mainbase`, since removed) | 7 failed, 1,510 passed, 36 skipped |
| branch at finalisation (1d07126), default environment | 3 failed (the encoder tests, item 1), 1,547 passed, 36 skipped (11 min 27 s) |
| branch at finalisation (1d07126), `HF_HUB_OFFLINE=1` | **1,552 passed, 0 failed**, 34 skipped (11 min 13 s) |
| Karim-dependent files with his worktree linked (see below) | **88 passed**, 3 skipped (cohorts not on this machine) |

## Failures

1. `test_encoder_methods.py::test_real_encoders_are_frozen_normalised_and_batch_order_independent[unixcoder|logbert|mpnet]`
   — **pre-existing, environmental** (fails identically on origin/main). `transformers` 5.19.0 /
   `huggingface_hub` 1.33.0: `AutoTokenizer.from_pretrained` calls `list_repo_templates` (a Hub listing) even when the
   pinned weights are in the local cache; the repository's `tests/conftest.py` network guard rightly refuses the socket
   ("Non-integration tests cannot open real network connections"). With `HF_HUB_OFFLINE=1` the same three tests
   **pass** on origin/main and on the branch (3 passed each). Not an encoder defect and not caused by this work; the
   encoder code, the test and the guard are unchanged. Suggested team fix (not applied): `HF_HUB_OFFLINE=1` for the
   gpu-marked encoder tests, or `local_files_only=True` when loading the pinned tokenizer.
2. `test_forecast_pipeline.py::test_default_configuration_is_b1_with_graph_only_fallback` — **regression introduced
   by this work, fixed.** The invariant "every pipeline context has a configured bundle" broke when the additive `b1r`
   context was registered. Fix: `configs/forecasting/default.json` lists `b1r` as an experimental, not adopted context
   with its bundle path (`.runtime/forecasting/models/sg-experimental-b1r.pt`, packaged at finalisation), exactly as
   `b1+unixcoder` is listed. Default (`b1`) and fallback (`none`) unchanged. Re-run: 15/15 pipeline tests pass.
3. origin/main only: `test_qwen_memory_acceptance.py` (4 tests) — environmental: `FileNotFoundError` on capture
   artefacts under `.runtime\mainbase\t\...` (the longer worktree name pushes the paths past MAX_PATH). They pass on
   the branch (`.runtime\fr`).

Skipped (36): 30 tests needing Karim's read-only worktree, `cryptography` (evidence seal, 1), symlink privilege (1),
the native forecasting dataset (1) and others; identical on origin/main. The Karim-dependent tests resolve his worktree
as `<worktree>/.runtime/worktrees/karim` (`context_features.train.default_karim`; the `SG_KARIM_WORKTREE` variable is
not read by these files), which does not exist in the `.runtime/fr` layout. At finalisation a git-ignored directory
junction `.runtime/fr/.runtime/worktrees/karim -> .runtime/worktrees/karim` (Karim `5aacfc0`, read-only, 0 changes
before and after) was added and the six files were run: `test_binding`, `test_fasttrain`, `test_hardneg`,
`test_lineage`, `test_rounding`, `test_unseen_phrasing` — 88 passed, 3 skipped (hard-negative / B2 sealed cohorts not
present under this worktree). Logs: `$SG/fr/logs/pytest-final-{default,offline-karim,karim-files}.log`.

Conclusion: no failing test remains that is attributable to this work; the only failures are the three
environment-dependent encoder tests, which fail identically on the unchanged origin/main and pass offline.
