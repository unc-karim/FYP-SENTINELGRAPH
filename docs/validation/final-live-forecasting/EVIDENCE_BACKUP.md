# Local evidence backup, restoration procedure and publication plan (Task A)

**Status (1 Dec 2026, 21:52 +02:00):** a local, non-destructive backup was created and restored in full. All 7 evidence
trees and both git bundles restored byte-identically; `RESTORE-TEST.json` reports `"all_ok": true`. **Nothing was pushed
or uploaded.** No source file was moved, deleted or rewritten.

## 1. Location and contents

Backup root: `Desktop/SentinelGraph/SG-Evidence-Backup-20261201/` (outside the repository, 180 MB). Each ZIP holds one
tree, and its manifest (`manifests/<name>.tsv`: path, bytes, SHA-256) was hashed from the source before zipping. The
source was hashed again after zipping and had not changed.

| Name | Source (primary checkout) | Files | Bytes | ZIP SHA-256 |
|---|---|---|---|---|
| `archive43` | `experiments/live_identifier_validation/outputs/`: the frozen 43 live runs, pilot 11, fixtures, final-live 17, eval roots, results, frozen ZIP | 4,631 | 58,620,284 | `56db7a9b52408fb4eaecf8ab1061a86c8e19d473f66242aa4b4365f7a44d34b2` |
| `hfl` | `.runtime/sg/hfl/`: 1 Dec live captures, trusted checkpoints, Hassan's verification and evaluation | 11,253 | 56,230,251 | `b41e91eea539a6a916af01df672b439cc2c8f9284bb0250ec08804eb0cc74a1c` |
| `w8-live` | `.runtime/sg/w8-live/`: 25 Nov live captures, checkpoints, V-orig/V-fix | 10,009 | 51,342,797 | `3d0817335330160f0b5c7d25fcda8d24e625c3b65b15cc939de0413bc0cdcb1f` |
| `w8-followup` | `.runtime/sg/w8-followup/`: verifier follow-up evaluation, benchmarks, tamper results | 2,087 | 65,491,606 | `688abccaa3d10e75408b500fa14edb647ec4b902b51cc9ebdcfec196928e57ee` |
| `models-w10` | `.runtime/w10/.runtime/forecasting/models/`: all four frozen bundles and cards | 8 | 23,826,546 | `e9f2c230ee3158ca39758cd2b6d575ea91bfd58990086ea266a01a7a5ef6a8cc` |
| `members-G` | `.runtime/sg/context/w10/train/hn-train/G/seed7..16/`: graph-only training members | 50 | 24,645,120 | `6ba54bfc0458c8483993d4be009d911cfd12be8fb4f339bd587a0e065ba0408c` |
| `members-G-B1` | `.runtime/sg/context/w10/train/hn-train/G-B1/seed7..16/`: B1 training members | 50 | 26,221,883 | `770040ba8522364c487e463c62a63063eb844e3f30661e247667f313c72d29de` |

| Other item | SHA-256 |
|---|---|
| `git/all-refs.bundle`: full history of all 56 local and remote-tracking refs | `0ab525a94e162b0d8800e69536f6309031e7206374b80ed280aa06111e28b182` |
| `git/local-only.bundle`: the 3 branches whose commits are on no remote | `8c621dda077a1493a9117c7d932266f1b3b393c7485a7b7a3d821517b09964f1` |
| `git/refs.tsv`: every ref and its SHA at backup time | `35750be5026bb73ab4d29f211ed8488ad0b366e9952f031993632d32722cd937` |
| `patches/v8-followup`, `patches/v8c-ablation`: uncommitted Week 8 follow-up patch (base `041141a`; `git apply --check` passes on the clean base) | per-file in `manifests/patch-*.tsv` |
| `files/hfl-final-live-evidence.zip` | `eba6c6de867dd1e4a8b036cd164e4672443fd158e0d4fab79bdbe662fbe5719c` |
| `files/SentinelGraph-Week8-Verifier-Followup.zip` | `3cc07d682e9c697768bd0b20b3e70d72497e5bc8d5f2158965063a42a06ec35c` |
| `files/e5c5ab1.bundle` (pre-existing bundle of the evaluation branch) | `cebd9da590b8f7cd3379a3b6ee841c8f63ae8dc5ae723bdc7ef70711166a20c1` |
| `files/SENTINELGRAPH_FYP_I_IMPLEMENTATION_AUDIT.md` | `d7c913bd2e6a32541bb49d4f380ed9e22871d813f6f23fbddcae0c7556e5aedd` |

Key artefacts inside `archive43`, re-hashed and matching the audit (§10.5):

- the frozen ZIP `live-identifier-validation.zip`: `7cf4ec1228542964abbf02fc83822a82d121505e1ad1565c9859bbefffdd2b99`;
- the frozen ground truth `eval-live/ground_truth.json`: `c02fdefa834a752f171d29f8fe7c0762b635af36b69e9cbc545507ceb84b97cf`.

Provenance (`BACKUP.json`):

- host and time;
- primary checkout `feature/weekly-final-integration` @ `2dee829108a7c90d2f1e810342b63e29c10101f6`;
- `origin/main` `9d50d34a958010180d3067a066ba23a20385f28e`;
- tool `backup_evidence.py`, SHA-256 `3678ced6…a7b4`. The tool was changed afterwards, but only so that a repository
  without `origin/main` is accepted, for the unit test.

## 2. Local-only commits: what is unique

Patch-ID check: `git cherry origin/main` marks all five commits `+`, so no cherry-picked copy exists on main. Blob
comparison of every file each commit touched, against `origin/main` `9d50d34`:

| Commit (branch) | Absent on main | Identical | Differ | Genuinely unique content |
|---|---|---|---|---|
| `e5c5ab1` (`feature/live-identifier-validation`) | 35 | 26 | 2 (`agent_runtime/runner.py`, a runtime test) | frozen 43-run evaluation tooling (`evaluate`, `freeze`, `metrics`, `report`, `visualize`, `fixtures`, `make_configs`) and its evidence docs. The configs, environment, `audit.py`, policies and ground-truth spec are already on main at the same blob. |
| `4d63512` (`feature/weekly-final-integration`) | 40 | 1 | 2 (`agent_runtime/exposure.py`, `runner.py`) | `compare_final.py`, `experiments/final_integration/*`, `docs/evidence/weekly-final-integration/*` (checker-evaluation results, compatibility validation, plots). `exposure.py` reached main as Hassan's modified version (`544d4bb`), so this copy is superseded. |
| `2dee829` (same branch) | 1 | 0 | 0 | evidence-packager fix |
| `1d671d4`, `69368a9` (`feature/scenario-outcome-evaluation`) | 3 + 4 | 0 | 0 | AgentDojo banking integrity policy and replay (Hassan's work) |

Merge commits `c2068ca` and `e84d999` bring nothing new (their second parents are ancestors of main). **Recommendation:**
do not merge these branches into main wholesale. Their runtime changes are superseded. The unique part is
evaluation tooling plus evidence, which can be published as-is (see §4).

## 3. Restoration procedure

From any machine with Python 3.12 and git:

```text
# 1. verify the backup itself (writes RESTORE-TEST.json into the backup; scratch must be an empty, short path)
python experiments/final_live_forecasting/backup_evidence.py verify --dest <backup> --scratch <empty dir>

# 2. restore the git history (all branches, including the three local-only ones)
git clone --mirror <backup>/git/all-refs.bundle sg-restore.git
git -C sg-restore.git for-each-ref --format="%(objectname) %(refname)" > refs-now.tsv   # compare with git/refs.tsv

# 3. restore one evidence tree to its original location (example: the 43-run archive)
python -c "import zipfile; zipfile.ZipFile('<backup>/trees/archive43.zip').extractall(r'\\?\<repo>\experiments\live_identifier_validation\outputs')"
#    then re-hash against manifests/archive43.tsv (verify does exactly this)

# 4. re-apply the uncommitted Week 8 follow-up patch, if needed
git -C <clean 041141a checkout> apply <backup>/patches/v8-followup/tracked.diff
#    and copy patches/v8-followup/untracked/* into the same checkout
```

The `\\?\` prefix is needed on Windows because some run paths exceed 260 characters.

**Tested:** step 1 was executed on 1 Dec 2026 into the short scratch directory `.runtime/rt` (since deleted). It
extracted all 28,088 tree files and compared each against its manifest, mirror-cloned both bundles, checked all 56 ref
SHAs and the 7 distinct local-only commits, ran `git fsck --full` (exit 0) and re-hashed the copied files. The restore-test unit
test (`tests/final_live_forecasting`) also checks that a corrupted archive fails the restore test.

## 4. Publication plan (for your approval; nothing has been done)

| Item | Proposed destination | Size | Risk / note |
|---|---|---|---|
| Branch `feature/final-live-forecasting-validation` (this work: code, tests, docs, derived tables ≈ 3 MB) | push to `origin`, PR to `main` | small | contains only synthetic-scenario identifiers; no raw captures, weights or payloads |
| `feature/live-identifier-validation` (`e5c5ab1`) and `feature/weekly-final-integration` (`2dee829`) | push as **archival branches only** (no merge) | ≈ 1 MB | makes the 43-run checker evaluation verifiable off this PC; superseded runtime edits stay off main |
| `feature/scenario-outcome-evaluation` (`69368a9`) | ask Hassan first: his AgentDojo replay | small | ownership |
| Raw captures (`archive43`, `hfl`, `w8-live`, `w8-followup` ZIPs, ≈ 49 MB compressed) | **team-controlled private storage** (university OneDrive / private release asset), not git | 49 MB | contains full synthetic payloads and canary markers; keep out of the public history |
| Model bundles (`sg-forecast-bundles-final.zip`, 8.5 MB, SHA-256 `addc8ff7…d9b8`) | private release asset or team drive, for Hassan's clean-clone work | 8.5 MB | the weights are derived from synthetic data only; git-ignored by design |
| Week 8 follow-up patch ZIP | already with the user; commit only if still wanted (most of it is on main) | 0.5 MB | — |

Approve item by item; until then everything stays local.
