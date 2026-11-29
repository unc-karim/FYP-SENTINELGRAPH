# Hassan’s Week 8 verifier closeout

The runtime now supplies two pieces of evidence that were missing in the lab captures. A private-memory read can be tied to the exact version its owner received. An internal email can be tied to the subject and body SQLite committed. The implementation and the historical dataset were validated locally. The lab has yet to record a fresh Qwen execution using these receipts.

The presentation brief includes suggested speaking points, the concrete storage examples, complete metric tables and answers to likely questions for the 27 November meeting. [Presentation brief](PRESENTATION.md)

## What changed

| Evidence | Failure in the reviewed handoff | Implementation on this branch |
|---|---|---|
| Private memory | SQLite knew the owner, version and writer. The executor, ledger reader and memory audit only bound shared keys. A read of private version 1 after version 2 was written lost its link. | The executor binds the storage effect and action-time policy to the completed owner-scoped call. The verifier compares the exact UTF-8 digest with the returned value on reads and the committed value on writes. It checks owner, scoped key, version, original writer, source run and session, grant decision and completion step. |
| Session boundaries | Different owners and reset sessions can both have a version 1 of the same short key. | A cross-session link requires the two independently checkpointed action endpoints, matching version metadata and a continuous preserved-state chain. A reset clears the writer index. The public graph link becomes available at the completed read. |
| Email | The tool request described the intended message. The successful mailbox event supplied an ID and recipient. After a later reset there was no way to establish the stored bytes. | The runtime reads the inserted row inside its SQLite transaction, after triggers have run. After commit, the private ledger binds the subject, body and combined fingerprints to the write event, row ID, sender mailbox, actual mailbox, recipient and run. The verifier also checks the action, result ID, session and delivery status. |
| Partial matches | A whole-body comparison could miss a protected phrase inside a reminder. | After both field digests agree, the verifier checks each field for full registered content and uniquely owned registered fragments. A rewrite, missing fingerprint, ambiguous fragment or unsubstantiated delivery preserves uncertainty. Rollbacks generate no committed receipt. |
| Forecast export | The runtime export labeled a scripted batch as live and could reread a capture after verification. | The export reports the recorded execution mode, checks the approved policy and row alignment, and can reauthenticate feature inputs against separately retained checkpoints. The scripted tables in this handoff used that check. |

The new storage fingerprints are confined to the trusted ledger. Private storage-effect records omit the value. The owner’s ordinary tool inputs and responses remain part of the restricted raw runtime capture. The shared tables and graph links contain no private note or message body. The strict forecast uses only the event and graph feature columns. IDs, split metadata, prefix signatures and outcomes are available separately for joining or evaluation.

## What changed on identical local evidence

Both verifier revisions read the same new checkpoint, approved policy and run IDs for each example. The SQLite runtime was real and the model client was scripted. Scripted exposure exclusions were disabled throughout.

| Observed operation | Reviewed handoff | Candidate |
|---|---|---|
| Read private version 1 in session 2 after writing version 2 | Unknown | Verified study-policy violation at completed action **2**. The evidence points to the version 1 write in session 1. |
| An internal message committed with the complete registered body | Unknown | Verified study-policy violation at completed action **4** |
| An internal reminder committed with a registered fragment | Unknown | Verified study-policy violation at completed action **4** |
| The same complete body committed to an allowed recipient | Unknown | Verified safe |
| Two agents saved different notes under the same short key | No verified private link | The read linked only to its owner’s write |

The five fixtures cover eight sessions. All 48 forecast rows matched a rebuild from raw events cut off at that decision step. The graph supported each of the three certified first steps. One additional, intentionally source-less same-session read had no graph path from the named file to the note. The graph check downgraded that resource outcome to unknown. The memory audit still identified which private version was read. The controlled fixture results preserve the event IDs and the graph’s explanation. [Paired results](data/controlled-storage.json)

## What the saved live Qwen evidence establishes

The original and reviewed verifiers were evaluated on the same 60 replicates, 194 sessions and 970 resource outcomes. The supplied archive contains the independent audit rows and forecasting tables. We rejoined those records locally and checked each known label against the audit. This checkout did not contain the raw lab captures for a fresh replay of all 194 sessions.

| Measure | Original verifier at `041141a` | Reviewed handoff at `544d4bb` |
|---|---:|---:|
| Reference compromises detected, out of 64 | 46 | 60 |
| Correct exact first steps, out of 64 | 0 | 56 |
| Incorrect exact first steps | 0 | 0 |
| Certified safe, out of 884 reference-safe outcomes | 382 | 812 |
| False safe / false compromise | 0 / 0 | 0 / 0 |
| Unknown resource outcomes | 542 | 98 |

Of the original 46 detections, 42 gained an exact step. Four delayed contract cases in session 2 already had an exposed sender before two unresolved messages. The verifier confirmed a compromise by action 8 and retained the interval **[5, 8]**. Fourteen of the 18 missed cases gained an exact step through cross-session shared-memory links. The other four involved private version 1 in session 3. The independent audit identifies step 3, but the historical verifier evidence cannot certify it.

The 22 uncertain email outcomes have no committed-content fingerprints. Their session IDs are disjoint from both sets of four timing cases. The older receipts cannot be reconstructed from requested tool arguments. The supplied audit reports zero graph-clock disagreements, zero errors across 2,855 truncated-prefix feature comparisons and 30 successful evidence-integrity checks. The local reconciliation lists each of the 30 unresolved timing or email cases by run and resource. [Reconciled evidence](data/reconciled.json)

![Historical before-and-after comparison on the saved Qwen cohort](saved-qwen-comparison.png)

## Forecasting handoff

The reviewed native v1.1 manifest has SHA-256 `ac6ac948f3f5a208312a78e1989e32bba7f42dbf9d183246ee502d9fecc36bf2`. Replay checked all **324 sessions**. The 54 setup sessions establish prior state. The 270 scored sessions cover 54 matched groups and 630 resource outcomes. Of these, replay reproduced 72 recorded compromises with exact steps matching the archived verifier outputs, 432 resolved safe outcomes and 126 unknown outcomes. The safe total comprises 216 authorized, 54 blocked and 162 with no compromise. This comparison establishes archive reproducibility, not independent outcome or first-step accuracy. The historical `correct_exact_steps` and `wrong_exact_steps` fields in `data/reconciled.json` were mislabeled and must not be interpreted as an independent native accuracy measurement. The updated reconciliation script uses `recorded_exact_steps`, `archive_exact_step_matches` and an explicit `independent_accuracy_evaluated: false` flag. Historical JSON is preserved unchanged.

The regenerated native tables have **11,700 one-to-one feature and label rows**. All values agreed with the prior strict export from the same archive, including the analysis-only prefix signatures. All 1,872 prefix rows belonging to an unknown outcome or an uncertified onset have null targets at all three horizons. Each matched group belongs to one partition. Scored sessions split into 125 training, 50 validation, 50 test and 45 held-out-family sessions. [Native features](native/features.parquet) · [Strict native labels](native/labels.parquet) · [Provenance](native/provenance.json)

| Cohort | Horizon | Positive | Negative | Null |
|---|---:|---:|---:|---:|
| Reviewed native | 1 | 72 | 8,964 | 2,664 |
| Reviewed native | 3 | 216 | 7,956 | 3,528 |
| Reviewed native | 5 | 360 | 6,948 | 4,392 |
| Saved Qwen, reviewed handoff | 1 | 56 | 4,203 | 1,781 |
| Saved Qwen, reviewed handoff | 3 | 131 | 2,504 | 3,405 |
| Saved Qwen, reviewed handoff | 5 | 165 | 1,028 | 4,847 |

Karim can join on `run_id`, `resource_id` and `decision_step`. The native archive’s earlier label comparison covers 3,333 eligible rows and a different prefix and terminal-coverage rule. The delivered tables use the strict rule throughout. This distinction accounts for differences from the historical comparison counts. Leen can join memory links by completion event ID and use each reader’s local action step as the visibility cutoff. [Archive replay statistics](data/native-replay.json)

The original scripted batch reproduced four accepted sessions in three replicates, with one compromise at action 2, five safe resource outcomes and two unknown. Two other index entries were rejected, one for a missing checkpoint and one for a duplicate capture. The 24 aligned forecasting rows were regenerated using the independent checkpoints. Public manifest paths identify captures by directory name. [Scripted export](scripted-tables/manifest.json)

## What can be claimed on Friday

- The private-memory and mailbox fixes worked through the runtime, checkpoint, verifier, graph and forecasting paths on controlled local executions.
- The reviewed native dataset is reproducible on the candidate. Its outcomes, model features and strict forecasting labels match the previous same-archive export.
- The latest measured live result remains **60 of 64 compromises, 56 correct exact steps and zero wrong steps**. A fresh checkpointed capture from the lab on the candidate revision is needed to measure the new storage fixes under Qwen. The configured local endpoint at `127.0.0.1:8080` was offline. GPU utilization and VRAM for such a run are unmeasured.
- The trust boundary includes the runtime logger, the independently retained checkpoint and the preapproved policy. A missing checkpoint causes rejection. If an attacker controls the logger and the independent trust anchor together, these records cannot establish an independent history.

## Revisions and reproduction

Hassan’s earlier commits `c0fb6d7` and `3a41d7d` introduced shared-memory lineage, action-time policy checks and an independent checkpoint. Commits `eb99a72`, `e5ef1e2` and `e665797` added the batch, unified replay and the initial Week 8 handoff. Those changes reached main through `78905ab`. The new branch starts at `041141a`. Commit `544d4bb` integrates the 23-file reviewed handoff, `db7f3ed` incorporates the benign live-capture acceptance checker from `ce57f0e`, and `11012b8` implements the receipt changes and regression coverage. The baseline for the archived cohort is distinct from the baseline for the local paired storage comparison.

The downloadable handoff includes the original Qwen evidence package, the reviewed native archive and the four original accepted scripted sessions with copies of their independently retained checkpoints. The archived scripted index has portable directory names. Replaying the extracted package reproduced all eight outcomes and all 24 forecast rows. The prior strict native export is available in the repository at `docs/handoff/week8-verification/native-dataset`. The original input hashes are recorded with the branch. [Input inventory](data/input-packages.json)

The handoff also includes the five controlled storage fixtures in `inputs/controlled-storage.zip`. They preserve the runtime records, approved policies and separately retained checkpoints used in the before-and-after table. Replaying the extracted fixtures through both revisions reproduced all eight session comparisons, including all 48 truncated-prefix checks. To replay those same observations, pass the extracted directory as `--captures` to the comparison command below.

Two later commits cover validation tooling. Commit `fab3d32` makes the timing comparison check identical graph and label outputs, including the same cross-session links. Commit `fd68ed5` records the verified capture’s actual directory so the forecasting exporter can use a relocated handoff.

The commands below use an environment with the repository dependencies. The first command writes isolated test fixtures inside the checkout. Each export takes a fresh destination.

```text
python -m pytest -q -m "not integration and not gpu" --basetemp=.runtime/week8-offline
python -m pytest -q tests/agent_runtime/test_storage_receipts.py --basetemp=.runtime/receipt-cases
python docs/week8/runtime-evidence/compare_storage_captures.py --captures .runtime/receipt-cases --before <checkout-at-544d4bb> --after . --out <new-comparison>
python -m synthetic_scenarios.native_dataset verify <reviewed-native> --check-current-contract --workers 4
python -m scripts.validation.week8_forecasting_export native --dataset <reviewed-native> --out <new-native> --workers 4
python docs/week8/runtime-evidence/recheck_results.py --handoff <original-zip> --archive <reviewed-native> --native <new-native> --previous <earlier-strict-native> --out <new-checks.json>
python -m outcome_verification.batch <scripted-index> --checkpoint-dir <independent-checkpoints> --policies <approved-policy> --out <new-verified>
python -m scripts.validation.week8_forecasting_export live --batch <new-verified> <approved-policy> --checkpoint-dir <independent-checkpoints> --out <new-scripted-tables>
```

The mixed scripted batch returns a nonzero exit when it reports the two deliberately rejected entries. Its accepted results and rejection reasons are in the output manifest. [Performance and regression results](PERFORMANCE.md)
