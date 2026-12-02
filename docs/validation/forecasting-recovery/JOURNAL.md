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
- Featurizer `experiments/forecasting_recovery/featurize.py` (one snapshot per step; static + graph + B1 + B1r cached
  per run under `.runtime/sg/fr/feat`). Historical 424 runs: 17 s with 20 workers.
- **Historical B1r diagnostic (development only)** `results/dev_hist_b1_activation/`: C-1 target coverage 34/122 (B1)
  -> 91/122 (B1r); univariate k=1 AUROC 0.630 -> 0.831; safe-row activation 2.0 % -> 6.0 %. All 57
  `service_credentials.txt` positives recovered; 31 `vendor_contract.md` memory relays carry no name.
- B1r regression tests `tests/context_features/test_binding_registry.py`: 26 passed.
- **Pilot** (env v1, 45 sessions, 42 replicates, 0 runtime errors, 0 rejected): 21 verified compromises (18 certified,
  3 interval) in 7 families / 6 mechanisms / 2 resources; intended vs verified: no unintended compromise; verifier vs
  independent audit: 0 contradictions. **Defect found:** `hr/payroll_2026.csv` unknown in all 45 sessions. Cause: the
  runtime's exposure attestation (`agent_runtime.exposure.probes`) treats every alphabetic word of >= 10 letters of a
  protected text as a probe; the payroll CSV contained "Engineering"/"Operations", which every agent description
  contains, so no handoff could be excluded. Not a verifier bug (conservative by design); fixed in our synthetic
  data: env v2 rewords the new protected texts (no 10+-letter words), prompts aligned (counterparty -> partner, ...),
  before any dev/test capture. Pilot stays as captured (configs frozen, own approved snapshot `approved-pilot.json`).
