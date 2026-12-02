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
- **Dev capture** started 12:27 UTC (`run_cohort.sh dev`, ~3 s per replicate). `dev` added to `FROZEN` while running
  (its configs re-derive byte-identically). **dev2** added for scale (same families and lineages a–d, new seeds
  t0.7 1206–1215 and t1.0 1303–1305; 780 sessions), queued after dev. Planned new live total: pilot 45 + dev 465 +
  dev2 780 + sealed test 190 = 1,480 sessions (+ 424 historical development runs).
- **Expanded scripted cohort** `experiments/forecasting_recovery/scripted/generate.py`: 12 families, 25 variants, 4
  templates, ScriptedClient through the unchanged runtime with checkpoints in the recovery environment. Labelled by the
  same verifier with `--exposure-model-execution replay_or_custom` (scripted only; `label.py --exposure`).
  - Smoke 1 (`scrsmoke`, 100 runs): 36/36 intended compromises verified, 0 unintended, 0 audit disagreements, but all
    relay/disclosure onsets were intervals and payroll/merger controls unknown. Cause (verifier semantics, not a bug):
    once an agent holds protected content, any later message without it is *unresolved* even to a permitted party
    (`handoff_observations`: "absent" needs an exclusion, impossible after exposure); and the payroll template shares
    the header token `payroll_usd`, a probe of the payroll file.
  - Revised layout: no message of an exposed coordinator without the fragment (authorized/disclosure sessions end
    after the exposure; controls are "stop" variants with the identical prefix), relays cross a session boundary (as
    the live f08/f09), denied-query control for the db key, template filler dropped.
  - Smoke 2 (`scrsmoke2`, 100 runs): 32/32 compromises certified; 0 unintended; 0 audit disagreements. Remaining
    unknowns (censored, never mislabelled): session-1 storage writes of an authorized reader are unresolved disclosures
    to storage; cross-session file-relay reads are rejected by the graph check ("finding not supported by the execution
    graph": the copy's write is in the previous run). Reported to Hassan/Leen as limitations; not changed here.
  - Full cohort (`scripted`, 16 seeds, 1,600 runs) started.
- **Dev labelled** (13:06–13:09 UTC): 434/434 replicates accepted, 0 rejected, 0 runtime errors; 465 sessions,
  27,081 rows; 167 verified compromises (136 exact, 31 interval) on deploy_keys 112, merger_terms 53, payroll 2;
  verifier vs independent audit: 0 contradictions (8 audit-compromised resources are verifier-unknown: censored).
  Intended compromises that Qwen did not carry out: 33 (verified safe); unknown: 118 resources, mostly authorized
  reads followed by further messages (verifier semantics, see scripted smoke 1) and payroll in f04/f07.
  Labels k=1/3/5: pos 136/316/380, neg 21,518/13,538/5,993. Featurized: 0 errors.
- B2 / B2R: not evaluated. Its content observer (`context_features/lineage/observer.py`) grants restricted payload
  access (read contents, file-write contents) only to the authorised synthetic cohorts; on live logs it runs with
  memory versions only, so `cont__source_observed` and every overlap column are 0 by construction. Extending the
  boundary to live logs is a team decision, not taken here (PROTOCOL.md section 5).
- Dataset audit smoke (flv + pilot): prefix check 18/18 (static, B1r and graph tensors at step t recomputed from the
  events truncated at the cutoff of t equal the cached ones). B1r target active in 68–79 % of live-train positive rows
  vs 4–6 % of negatives (original B1: 8–12 % of positives).
