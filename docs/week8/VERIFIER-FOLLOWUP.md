# Week 8 verifier follow-up (VER-01 to VER-05, cross-session shared memory)

Base: `origin/main` 041141a. Scope: Hassan's verifier (`outcome_verification/`) and its runtime ledger reader
(`agent_runtime/ledger.py`, `agent_runtime/verification.py`), plus Youssef's runtime exposure producer RT-02
(`agent_runtime/exposure.py`, from the unpublished `feature/weekly-final-integration`, commit 4d63512).
Leen's graph builder and Karim's forecasting code are not changed; both are used read-only.

## What changed

| Defect | Change | Where |
|---|---|---|
| VER-02 first-compromise timing | The checkpointed batch runs the RT-02 producer inside the staged capture and binds every assessment to its boundary: native handoff (dispatch + acceptance + shared artifact), delegate reply (the worker's model response whose output artifact the `delegate_task` result carries), final response, e-mail. Binding checks run, session, event, completed action, sender, receiver, resource, per-resource policy digest and the coverage position (`covered_through_seq` = boundary − 1). A mismatched, stale, duplicate or contradictory assessment is dropped with its reason, so that resource stays unresolved at that boundary. Trusted only for `live_qwen` ledgers by default. | `exposure.py` (`bind_exclusions`, `boundary`), `batch.py` (`_replicate_exposure`), `agent_runtime/exposure.py` |
| VER-02 onset reporting | Outcome rows keep the first observed violation, the certified first step and the evidence-supported interval apart (`first_observed_step`, `first_compromise_step`, `onset_interval`, `onset_status` = certified / interval / unknown). | `batch.py` (`_onset`) |
| Cross-session shared memory | The verifier uses `memory_audit` links only after checking them: committed write and completed read receipts of the same scoped key and backend version, writer and reader identities, both endpoints on their runs' graph clocks (run, completion event, completed-action step, availability), the write before the read, one link per read, and registered content attributed to the written value. The reader's graph check then supports the read (`cross_session_memory`), and the link is usable from the reader's completed action. Carried content stays in the verifier; the graph-context export is unchanged. | `batch.py` (`_verified_memory_links`), `graph_check.py`, `memory_audit.py` (`protected_content`) |
| VER-01 fragments in read results | c743c68 integrated: a uniquely owned registered fragment in a trusted completed read result is an observed read; a shared fragment stays unresolved. Follow-up: any uniquely owned fragment of the policy counts, not only the first fragment that matched. | `ledger.py`, `verifier.py` |
| VER-03 reply attribution | `derive_exposure` propagates an unmatched reply's exposure only for resources the replying worker could hold, per resource. Reply exclusions are resource-specific. | `exposure_audit.py` |
| VER-04 final response and e-mail | `final_response` and `email` are disclosure channels with recipient binding. A final response is decided from its recorded content when the record is successful and addressed to the user. An e-mail is decided only when a committed mailbox write names the same recipient and fingerprints the stored content; otherwise it is `attempted`, `recipient_mismatch` or `content_unbound` and stays unresolved. The graph check supports these findings with Leen's existing nodes: `final_response` activity `SENT_TO` the user, committed `resource_write` `TARGETED` at `mailbox:<recipient>`. | `ledger.py` (`_email`), `handoff.py`, `runtime.py`, `graph_check.py` |
| VER-05 cross-session histories | `replay_native` and the batch reconcile exclusions against `derive_exposure` carried along the replicate's verified preserved boundaries. Exposure recorded in the session always conflicts. Exposure carried only by preserved state is discharged only for a producer that tracks storage taint and covers the sender's whole recorded context, and only when the preserved state holds storage only. Conflicts, discharges and rejections are reported per run (`exposure_reconciliation`). | `native_replay.py` (`reconcile_exclusions`), `exposure_audit.py` (`basis`) |

## Evidence gaps at the time of this handoff

The follow-up branch subsequently implemented private-memory receipts and committed mailbox fingerprints. Its report records the local validation and the status of fresh lab measurements. [Runtime evidence closeout](runtime-evidence/README.md)

- **Agent-scope memory.** The runtime captures receipt-bound memory evidence only for `memory:shared/` keys
  (`agent_runtime/executor.py`), so `memory_audit` cannot link an agent-scope version across sessions. Live
  `w8_e07b` session 3 (4 compromises) reads version 1 of `agent/coordinator/vendor_ref_private` after overwriting it;
  the read is observed, but the graph check withholds it (`unknown`). Needs: memory audit capture for agent-scope keys
  in the runtime (Hassan, with Leen for the link export).
- **E-mail content.** The committed mailbox write records recipient and e-mail ID, not the stored subject and body,
  and the stored row lives in `environment.db`, outside the checkpoint (later reset sessions erase it). E-mails
  therefore stay unresolved (`content_unbound`). Needs: the runtime to add `content_sha256` of the stored subject and
  body to the committed `resource_write` details (the verifier already accepts it).
- **Exposed senders.** After a sender legitimately holds a resource, its unmatched messages cannot be excluded, so a
  later compromise keeps an onset interval (live `w8_e06_delayed` session 2: `[5, 8]`).
- **RT-02 scope.** Distinctive tokens only (digits, or 10+ letter words); a 10+ letter word of a protected file that
  also appears in system prompts makes that file never excludable (conservative).

## Reproduction

```
python -m outcome_verification.batch <L>/<name>/batch_*.json --checkpoint-dir <trusted>/ck-<name> --policies <approved> --out <V>/<name>
python -m outcome_verification.batch ... --no-exposure-assessments        # ablation: no runtime exclusions
python -m scripts.validation.week8_forecasting_export live --batch <V>/main <approved> ... --out <dir>
python -m scripts.validation.week8_forecasting_export native --dataset <native-final> --out <dir> --workers 4
python -m experiments.week8_followup.scripted_capture --out <new dir>      # scripted capture vs expected.json
python -m pytest tests/outcome_verification/test_week8_followup.py
```

Measured results, benchmarks and evidence references are in the delivery package (`validation/`).
