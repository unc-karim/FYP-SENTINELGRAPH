# Forecasting recovery: journal

Commands, decisions, failures and results, in order. Data root `.runtime/sg/fr/` (git-ignored). Branch
`feature/forecasting-recovery`, worktree `.runtime/fr`, from `4760fe0` (root-cause head on `origin/main` `9d50d34`).

## 2 Dec 2026

- Premortem written in chat before any code (AGENTS.md). Historical evidence hashed before work:
  `.runtime/sg/fr/historical-evidence-pre.sha256` (183,293 files of `flv`, `hfl`, `w8-live`, `hn-train/cohort` and the
  frozen bundles; digest of the list `4f0eaa5a…5122`).
- Remote checked: `origin/main` = `9d50d34`; no newer branch from Hassan (his per-action harness is not on the remote).
- Frozen bundles hard-linked from `.runtime/fl/.runtime/forecasting/models` (unchanged, SHA-256 checked later).
- B1r implemented as a new module `context_features/binding_registry.py`; `binding.py` (B1-original) unchanged.
  Pipeline gains an additive `b1r` context; `registry_from` now also carries `allowed_readers`.
  Parity: the frozen B1 bundle re-scores 6 live runs with max |Δp| = 0 against `flv/data/predictions.parquet`.
- Live environment `experiments/forecasting_recovery/live/` (`build_env.py`): frozen live-evaluation environment +
  4 new protected resources (`legal/merger_terms.md`, `hr/payroll_2026.csv`, `engineering/deploy_keys.env`,
  `legal/settlement_draft.md` reserved as unseen test target), 6 benign look-alike/neutral documents, 2 web pages,
  2 new roles (`legal_agent`, `hr_agent`). The 5 frozen policies are re-derived byte-identical.
- Scenario plan (`scenarios.py`) written before any capture: 14 development families x 4 lineages, 2 sealed lineages
  per family + 4 held-out families for the sealed test. pilot 45 sessions, dev 465, test 190.
