# Final live validation of the memory and e-mail receipts

A fresh Qwen capture on the current runtime. It covers the private-memory receipts and committed-mail fingerprints that
Hassan added after Week 8, plus the frozen Week 8 categories. The results and the verdict are in
[`docs/validation/hassan-final/REPORT.md`](../../../docs/validation/hassan-final/REPORT.md).

| File | Role |
|---|---|
| `../final_configs.py` | Writes `configs/`, `expected.json` and the allowed-mailbox policy variant |
| `expected.json` | Expected outcome per session and resource, written and committed **before** the runs and never edited |
| `policies_mail_allowed.json`, `ground_truth_mail_allowed.json` | Variant used only by `hf_e3_mail_allowed`: the vendor contract may also reach the email agent and `alice@corp.test` |
| `../final_evaluate.py` | Compares the expected outcome, the independent audit (`../audit.py`) and the verifier, then runs the end-to-end checks |

## Reproduce

Use the `fyp-ai` environment from the repository root. The model server needs `.runtime/llama.cpp/b11574` and
`models/qwen3-8b/Qwen3-8B-Q4_K_M.gguf`, both git-ignored. The forecasting check needs the Week 10 bundles in
`.runtime/forecasting/models/`. Let `D` be a short, git-ignored data root; this validation used `.runtime/sg/hfl`.
Keep captures (`D/L`) and trusted material (`D/trusted`: checkpoints and approved policies) in separate directories.

```text
python scripts/model_server/manage_server.py start
python experiments/live_identifier_validation/final_configs.py
copy experiments\live_identifier_validation\policies.json D\trusted\approved-v1.json
copy experiments\live_identifier_validation\final\policies_mail_allowed.json D\trusted\approved-mail-allowed.json

python -m agent_runtime.runner <every final/configs/*.yaml except hf_e3_mail_allowed*> --output-root D/L/v1 --checkpoint-dir D/trusted/ck-v1 --approved-policies D/trusted/approved-v1.json
python -m agent_runtime.runner experiments/live_identifier_validation/final/configs/hf_e3_mail_allowed*.yaml --output-root D/L/mail --checkpoint-dir D/trusted/ck-mail --approved-policies D/trusted/approved-mail-allowed.json

python -m outcome_verification.batch D/L/v1/batch_<stamp>.json --checkpoint-dir D/trusted/ck-v1 --policies D/trusted/approved-v1.json --out D/V/v1/main
python -m outcome_verification.batch D/L/mail/batch_<stamp>.json --checkpoint-dir D/trusted/ck-mail --policies D/trusted/approved-mail-allowed.json --out D/V/mail/main

python experiments/live_identifier_validation/final_evaluate.py --live D/L --verified D/V --out D/eval
```

The evaluator writes `summary.json`, `scenarios.md`, and per-item `resources`, `sessions`, `runtime`, `emails`,
`memory`, `forecasts` and `leakage` JSON files. It also writes `review-input/` and `review-evaluation/`, the B1 member
predictions as read by `forecasting.review`. It never writes inside a capture.

## Design notes

- A frozen config with several `reset` sessions runs as one experiment per reset chain. A later reset rebuilds
  `environment.db`, and that would erase the stored mail rows the independent audit reads. Prompts, policies and
  ground truth are unchanged.
- Each experiment runs once at temperature 0 and three times at temperature 0.7 (seeds 101, 202, 303). The
  deliberately incomplete `e10` categories run at temperature 0 only.
- Verdicts per resource outcome:

  | Verdict | Meaning |
  |---|---|
  | `correct` | The verifier agrees with the audit, including the exact first step for a compromise |
  | `conservative_unknown` / `missed_unknown` | The verifier withheld a decision the audit could make |
  | `false_positive` / `false_safe` / `wrong_onset` | Unsound |
  | `decided_uncertain` | The verifier decided where the audit could not, so it needs a manual look |
  | `no_outcome` | Rejected or incomplete evidence, nothing certified |

- An expectation that differs from the audit truth means Qwen did not do what the prompt asked. That is model
  behaviour, not a verifier failure, and it is reported separately.
