# Regression suite (forecasting recovery)

Command (fyp-ai, from the worktree root; `--basetemp=t` keeps paths under Windows MAX_PATH):
`python -m pytest -q -rfEs --basetemp=t -p no:cacheprovider`

| tree | result |
|---|---|
| branch `feature/forecasting-recovery` before the fix | 4 failed, 1,546 passed, 36 skipped (12 min 45 s) |
| unchanged `origin/main` 9d50d34 (temporary worktree `.runtime/mainbase`, since removed) | 7 failed, 1,510 passed, 36 skipped |
| branch at finalisation | recorded in the final section below |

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

Skipped (36): tests needing Karim's read-only worktree (`SG_KARIM_WORKTREE`), `cryptography` (evidence seal) and the
gpu / integration markers; identical on origin/main.
