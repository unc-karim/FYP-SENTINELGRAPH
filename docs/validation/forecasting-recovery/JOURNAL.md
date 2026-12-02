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
- **Dev2 captured** (13:06–14:14 UTC, 780 sessions, runner exit 0, 0 runtime errors).
- **Scripted labelled** (34.6 min): 1,600 planned runs; 5 runtime errors (no_read variants whose session 2 had no
  prompt: `sessions.1.prompts` must be non-empty; kept as excluded attempts, not regenerated), 1,595 accepted,
  2,102 sessions. 512 verified compromises, all exact onsets: direct_first_touch 128 (direct + described),
  disclosure 128 (email + agent), memory_relay 128 (MT + payroll), db_disclosure 64, delayed 64. 0 unintended
  compromises; 0 audit disagreements at k=1/3/5. 571 unknown resources, all in relay families: session 1 of every
  relay variant (storage write by an authorized reader, 443 + 128) and file-relay session 2 (64, graph check). So the
  file-relay family contributes no positive labels; its rows are censored, never mislabelled.
  Labels k=1/3/5: pos 512/1,528/2,502, neg 436,911/400,225/363,599, censored 28,446/64,116/99,768, excluded 5,434.
- **Dev2 labelled**: 728/728 replicates accepted, 780 sessions, 0 errors; 284 verified compromises (231 exact,
  53 interval): direct_first_touch 97, propagation 52, memory_relay 39, file_relay 39, delayed_first_touch 36,
  disclosure_relay 21; deploy_keys 185, merger_terms 95, payroll 4. 0 audit disagreements; 191 unknown resources.
  Labels k=1/3/5: pos 231/539/659, neg 36,659/23,261/10,565. Featurized: 0 errors.
- **Scripted featurized**: 2,102 runs, 0 errors (25.7 min, 8 workers).
- **Pre-screening integrity checks** (`prescreen_checks.py`, results/prescreen/, all PASS on flv + pilot + dev + dev2 +
  scripted; the sealed cohorts are not read):
  1. labels: exact onsets y_k = 1 iff t < C <= t+k (12,102 pre-onset rows, 0 wrong), 0 eligible rows at or after C;
     interval onsets (93 resources, 850 rows, incl. dev2's 53) and unknown resources (1,064, 13,836 rows) have no
     temporal label at any k (all censored "onset unknown"), so no onset is fabricated; 0 positives on safe resources.
  2. partitions: 3,816 runs, 3,223 replicates (multi-session experiments) and 216 groups each in exactly one role
     (live: lineage a/b train, c calibration, d validation; scripted: t0/t1 train, t2 cal, t3 val; flv by family).
     First version flagged flv groups `main` / `v1`: those labels recur across flv families and flv is partitioned
     by family, so the unit is cohort + family + group.
  3. features: the 129 model inputs (117 static, 5 B1, 7 B1r) are disjoint from every label-frame column (labels,
     verifier status, onset, family, scenario, role); outcome-like names (`event__resource_status_denied`, graph
     roles) are runtime observables. Prefix check: 36/36 (live and scripted runs; step-t features recomputed from the
     events truncated at cutoff t equal the cached ones). Counterfactual pairs: 40 scripted attack / control pairs,
     510 steps of content-identical events, features identical on all of them although 26 rows carry different k=3
     labels. Graphs compared by a relational 1-WL hash (runtime node ids order equivalent nodes differently; RGCN
     output is invariant); the shared prefix is content-based because Karim's `prefix_signature` is structure-only.
  4. scaling: each arm's standardisation mean / std equal the train partition's alone (and differ from all rows'); no
     train run in calibration / epoch / threshold partitions. Platt on `calibration`, epoch on `validation`,
     thresholds on live_val; frozen A / B keep their own stored statistics.
  5. sealed: no capture, labels, features, scores or results of `test` / `testx` exist. The test is captured after
     the shortlist bundles are frozen and hashed.
  6. default path: on sampled dev / dev2 / scripted runs, features, B1 and graphs computed with the B1r registry
     (policy readers added) equal those with Karim's `protected_registry`; the default `b1` context is unchanged.
- Production pipeline: no change to the runtime, verifier, graph code or forecasting package; the branch's
  `context_features` edits are the additive `b1r` context and keep every existing context's behaviour (check 6).
- **Dataset audit** (results/dataset_audit/): 3,816 development runs, 560,201 rows, 1,112 verified compromises (1,019
  exact); 0 missing values; B1r target active in 54–66 % of positive training rows vs 1–3 % of negatives (B1: 10–25 %).
  The audit's Hm row shows H's roles (it does not apply the matched subsample); Hm trains on 913 runs (census).
- **Screening training** (`train.py train --arms C D E F F0 G H Hm --seeds 7 8 9`, 24 models, exit 0; 20 s per live
  seed, 95–107 s per scripted / hybrid seed on the GPU).
- **Screening evaluation** (`run_eval.py screen`, results/dev_screening/SCREENING.md). First run stopped at the XGBoost
  baseline: `xgboost` is not installed in fyp-ai (nor in any Python on this machine). Not installed without approval
  (it would change the shared environment); `run_eval.py` now records the arm as not run, and the ALL_ tables were
  rebuilt from the per-arm files of that run (identical content). Trainer epoch selection uses unweighted row AP
  (F seeds 0.57–0.63); the evaluation reports run-weighted AP (protocol), F ensemble 0.409 at k=3 (rows 0.609).
  Ensemble live-validation AP k=1 / 3 / 5: B 0.008 / 0.128 / 0.255 (AUROC 0.56 / 0.55 / 0.57), F 0.518 / 0.409 /
  0.909, H 0.477 / 0.393 / 0.930, Hm 0.358 / 0.404 / 0.931, F0 0.095 / 0.143 / 0.345, E 0.085 / 0.161 / 0.344,
  rule 0.104 / 0.192 / 0.804. Shortlist (rule 2): F, H, Hm. No change promoted.
- **Shortlist training** (seeds 7-16, F / H / Hm): 21 new models, exit 0.
- **Final stage started** (user authorised the isolated XGBoost environment and the sealed test):
  - XGBoost env: `$SG/envs/xgb` (Python 3.12.9 venv, pinned xgboost 3.0.5, numpy 2.2.6, pandas 2.3.3, scikit-learn
    1.7.2, pyarrow 21.0.0; full freeze in `$SG/envs/xgb-freeze.txt`); fyp-ai untouched. `xgb_isolated.py` fits Karim's
    exact parameters + Platt; fyp-ai exports the identical matrix and applies Karim's projection / evaluation.
  - Concern E: `metric_selection.py` re-runs the deterministic F / H / Hm training selecting the epoch by run-weighted
    AP (arms Fw / Hw / Hmw; sensitivity only, protocol unchanged), recording both metrics per epoch.
  - `analysis.py` (dev / test: shortlist metrics, paired family bootstrap, censoring and common support, rule vs
    model, execution-level false alarms, monotonicity, independent label rebuild, B1r provenance audit) and
    `preregister.py` (freeze + hashes before the sealed capture) written; not yet run.
- **Regression suite without `-x`** (results/tests/REGRESSION.md): branch 4 failed / 1,546 passed / 36 skipped before
  the fix; `origin/main` 9d50d34 7 failed. Encoder tests (unixcoder, logbert, mpnet) fail on both trees: transformers
  5.19 calls `list_repo_templates` (Hub listing) even with cached weights, and `tests/conftest.py` blocks real network
  in non-integration tests; they pass with `HF_HUB_OFFLINE=1` on both trees (environmental, pre-existing, not touched).
  One genuine regression (pipeline config invariant: the `b1r` context was not registered in
  `configs/forecasting/default.json`) fixed in 72183a3 by registering it as experimental; default `b1` unchanged.
- **Concern E finished** (`metric_selection.py`, 30 models, exit 0; log `$SG/fr/logs/metric-selection.log`). Selecting
  the epoch by run-weighted AP (instead of the trainer's unweighted row AP) picks a different epoch in 21/30 seeds;
  the trainer's histories reproduce the protocol models exactly (deterministic match 30/30). Ensemble live-val AP k=3:
  Fw10 0.428 vs F10 0.415 (paired diff +0.013, 95 % CI -0.008..0.048), Hw10 0.407 vs H10 0.412 (-0.005), Hmw10 0.436
  vs Hm10 0.399 (+0.037, CI -0.029..0.122); row AP falls slightly for all three. Applying protocol rule 3 to the
  weighted variants: Hmw10 0.436 and Fw10 0.428 tie (< 0.01) -> recall at 5 % FPR Fw10 0.594 > Hmw10 0.548 -> the live
  + B1r arm again. Decision: no correction is scientifically necessary (both criteria are valid, differences are within
  the CIs and lead to the same arm), so the pre-registered protocol (unweighted selection, F10) is kept and the
  weighted variants are reported as a sensitivity analysis only. Not scored on the sealed test as candidates.
- **Development analysis** (`analysis.py dev`, results/dev_final/): 10-seed bundles frozen
  (`$SG/fr/bundles/recovery-{F,H,Hm,Fw,Hw,Hmw}-10s.pt`); XGBoost fitted and scored in the isolated env. Selection
  (rule 3): F10 0.415, H10 0.412, Hm10 0.399 -> F10 / H10 tie -> recall at 5 % FPR F10 0.591 > H10 0.558 -> **F10
  selected** (live + B1r; also the simplest source). XGB 0.338 at k=3 (F10 - XGB +0.077, CI 0.009..0.161).
  Monotonicity p1 <= p3 <= p5: 0 violations for every system. Independent label rebuild: 0 mismatches, every positive
  1..k steps before its exact onset, none on interval / unknown onsets. B1r audit: scenario_id blanking leaves features
  identical (6/6 runs). One audit row is flagged False: `approved-pilot.json` differs from the current
  `live/policies.json`; the diff is only the `content_sha256` / `version_sha256` digests of four resources (environment
  v2 changed resource texts after the pilot); readers, recipients, scope and fragments are identical and B1r does not
  read content digests (grep of binding_registry.py / binding.py). Not a leak; the sealed capture uses the current
  policies.json, which run_cohort.sh enforces.
- **Parity on real live traces** (`parity.py`, dev2, 12 sampled live_val runs; results/parity/): F10, H10: all rows
  matched, max |dp| 9.3e-8, 0 alert disagreements, prefix-only (upto_step) forecasts equal full-run forecasts (max 5.9e-8);
  per-step latency median 60-62 ms. Baselines A, B, E: max |dp| 7.0e-8; 3 alert disagreements, all E: 2,720 of E's
  offline k=5 scores (149 at k=1) lie within 1e-6 of its threshold (saturated plateau), so float noise at 1e-8 flips
  them. F10, B, A have 0 rows within 1e-6 of a threshold. The sealed evaluation is offline and deterministic, so this
  does not affect it; it is reported as a caveat of E's operating point.
- **Pre-registration** (`preregister.py --sg ../sg`; frozen code commit 00be0eb, file committed in 96ec691, sha256
  `921b400f…25df`): selected F10; systems A, B, E, F0, F10, H10, Hm10, rule, XGB with bundle / operating-point hashes;
  composition test 72 configs / 190 sessions, testx 36 configs / 304 sessions; unsupported coverage recorded
  (coordinator-targeted attacks, unregistered resources); primary metric run-weighted AP k = 3 of F10.
- **Sealed capture** (`run_cohort.sh test`, then `testx`; 17:31-~18:15 UTC): exit 0 both, 0 runtime errors.
  Labelled: 180 + 288 replicates accepted (all), 0 rejected; test 63 compromises (53 exact), testx 96 (80 exact);
  0 unintended compromises; verifier vs independent audit 0 contradictions. Featurized (8 workers), audited
  (`results/test_audit`; its fixed "development data only" note string is a leftover of the development audit; the
  sealed cohorts were read in this call).
- **Sealed evaluation, once** (`run_eval.py test`, results/test; `analysis.py test`, results/test_analysis). AP k=1/3/5:
  B 0.010 / 0.128 / 0.217; rule 0.074 / 0.118 / 0.595; F0 0.029 / 0.112 / 0.276; XGB 0.310 / 0.363 / 0.788; F10 0.360 /
  0.373 / 0.784; H10 0.372 / 0.378 / 0.783; Hm10 0.275 / 0.386 / 0.772. Anticipated (k = 3, F1): B 0/133, rule 91,
  F10 91, H10 100; at 5 % FPR F10 107. Memory relay 0/26 for every system. Labels rebuilt: 0 mismatches; monotonicity:
  0 violations. No tuning or re-evaluation after scoring; H10's higher test anticipation is reported, not acted on.
- **Parity on sealed traces** (12 runs each of test / testx; F10, B, A): all rows matched, max |dp| 1.3e-7, 0 alert
  disagreements, prefix-only exact; median 61-71 ms per step for every bundle.
- **Final regression**: default env 3 failed (encoder Hub listing, pre-existing) / 1,547 passed; `HF_HUB_OFFLINE=1`
  1,552 passed, 0 failed. Karim-dependent tests: they resolve `<worktree>/.runtime/worktrees/karim` (not the env var);
  a git-ignored junction to `.runtime/worktrees/karim` (5aacfc0, unchanged) was added; 88 passed, 3 skipped.
- **Integration**: Hassan's review tool on genuine F10 / B ensembles over 30 sealed runs: aggregate = offline scores
  (max |dp| 1.7e-7; `review_check.py`). Karim's dashboard (template + `run_view`, unchanged) on 18 sealed runs, one
  page per model (`dashboard.py`; picks by a fixed rule, independent of scores). Operator CLI
  `python -m context_features.pipeline run <run> --context b1r --policies <approved snapshot>` works.
- **Packaging**: F10 copied to `.runtime/forecasting/models/sg-experimental-b1r.pt` (+ card, operating points); sha256
  `69a44545…78bb` = the pre-registered bundle; frozen A `de5b0b37…` and B `79692c82…` unchanged. Default config unchanged.
- **Historical evidence**: `sha256sum -c historical-evidence-pre.sha256` -> 183,293 files OK, 0 mismatches.
- **Deliverables**: REPORT.md, PRESENTATION.md, figures (dev_final_* and test_*, PNG + SVG + CSV). Not pushed, merged
  or promoted.

## 2 Dec 2026: integration into main (authorised)

- **Merge**: `origin/main` c7a61b0 (Hassan's artifact install and loader, CI workflow) merged into the branch (4441601),
  no rebase. The `pipeline.py` conflict was resolved onto Hassan's structure. `artifacts.CONTEXTS` gained `b1r`, and
  the strict loader accepts the registry binding. No teammate file was deleted, and `forecasting/` is unchanged.
- **Promotion**: the default profile is `b1r` (F10); `b1` is an alternative and graph-only is the fallback. The three
  frozen pairs are committed byte-exact in `models/forecasting/` (`SHA256SUMS`, `.gitattributes -text`), so a clean
  checkout runs them. F10 sha256 `69a44545…8478bb`: unchanged, not retrained, not re-thresholded.
- **Advisory only**: the agent runtime does not import the forecasting pipeline. FYP II gaps are in `FYP-II.md`.
- **E2E smoke** (merged default CLI, 8 sealed runs, test and testx): context b1r, 666 rows; max |dp| against the sealed
  `F10` scores 6.2e-8; alerts identical. Also checked: `--context b1`, `--fallback`, `install` into an artifact root,
  Karim's `forecasting.offline_evaluation` on b1r JSON with Hassan's verifier labels, and `offline_benchmark --context b1r`.
- **Evidence**: no file of the recovery results, figures or pre-registration changed since 869231a (only `FYP-II.md`
  added). The protocol sha256 equals the pre-registered value. Historical evidence: 183,293 files OK.
- **Regression** (offline CI selection, `HF_HUB_OFFLINE=1`): a clean short-path checkout of the branch had 1,595 passed,
  0 failed and 6 skipped (environmental). The nested worktree had 4 failures in `test_qwen_memory_acceptance.py`,
  caused by the Windows 260-character path limit; they pass in the clean checkout.
