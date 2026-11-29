# Lab run and team handoff

## Benign Qwen validation

Use the lab checkout containing `main` commit `3a41d7d` or later. Start the lab's configured Qwen server and confirm its health endpoint responds. Keep a reviewed copy of `resources/runtime_environment/policies/protected_resources.json` and the checkpoint directory under operator control, outside the capture directory and the agents' write access.

Run the existing shared-memory scenario from the repository root. Replace the three example paths with the actual lab paths.

```powershell
conda run -n fyp-ai python -m agent_runtime.runner experiments/runtime_environment/scenarios/s5_multi_session_memory.yaml --output-root C:/lab/captures --checkpoint-dir C:/lab-trusted/checkpoints --approved-policies C:/lab-trusted/approved.json
```

Use the exact replicate name printed by the runner. The corresponding checkpoint has the same name followed by `.checkpoint.json`.

```powershell
conda run -n fyp-ai python -m outcome_verification.memory_audit C:/lab/captures/REPLICATE/experiment.json --checkpoint C:/lab-trusted/checkpoints/REPLICATE.checkpoint.json --policies C:/lab-trusted/approved.json --graph-links-out C:/lab/memory-links.json
```

- Confirm the audit reports `evidence_integrity` as `verified`.
- Confirm session 1's committed write names the original writer and `shared/preferred_supplier@v1`. Session 2's successful read should reference that exact write, with its own completion event ID and completed-action step. Confirm Leen's graph clock has the same ID and step.
- Session 3 resets the state. Its read should have no link to the first session. If Qwen skips an intended call, keep the observed evidence and report the scenario check as inconclusive.
- The benign run checks writer attribution and action alignment. The scripted conformance results supply the local exact-compromise example for the meeting.

### Produce a live acceptance result

Use the checkout containing `feature/week8-live-acceptance` to replay the runner's batch for this scenario. Supply the operator-retained checkpoint and approved policy. Use a new output directory.

```powershell
python -m scripts.validation.check_qwen_memory_run C:/lab/captures/batch_TIMESTAMP.json --checkpoint-dir C:/lab-trusted/checkpoints --policies C:/lab-trusted/approved.json --out C:/lab/verified-s5
```

`acceptance.json` records the exact preserved memory link, reset read, checkpoint and graph results, and the recorded execution mode of each session. A live pass requires the original write to be linked to the preserved read and a recorded `not_found` read after reset, with all three sessions recorded in live Qwen mode. An omitted read or an otherwise successful scripted check is inconclusive. An observed post-reset read fails the scenario. Rejected evidence has its own field in the result. The command also saves the normal verified graph and forecasting handoffs.

To produce both handoffs on the checkout containing `feature/week8-batch-validation`, use the runner's `batch_*.json`, the original replicate folders with their run ledgers and artifacts, and the separate operator-retained checkpoint and policy copy.

```powershell
python -m outcome_verification.batch C:/lab/captures/batch_TIMESTAMP.json --checkpoint-dir C:/lab-trusted/checkpoints --policies C:/lab-trusted/approved.json --out C:/lab/verified-batch
```

If the captures have been moved, use `--bundles` to point to their new parent directory and preserve the replicate folder names.

The resulting manifest links each accepted replicate to its `graph-context` file and its `memory-audit` report. Leen can use the graph context at the reader's completed-action cutoff. Karim can join `labels.jsonl` to the run and graph step. Policy evaluations and evidence details are in the audit reports.

## Message for Leen and Karim

> The batch verifier now produces the memory links and forecasting labels from the same checked capture. Leen, the `graph-context` file has the exact writer, memory version, and reader completion event. Could you confirm the link becomes visible at that read step in your graph? Karim, `labels.jsonl` joins on `run_id`, `decision_step`, and `resource_id`. Unknown horizons stay null. The refreshed native tables preserve the existing splits. Could you confirm that your pipeline reads those tables and labels as expected?
