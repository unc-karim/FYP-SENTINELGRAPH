# Week 9 — alternative frozen context encoders (Youssef)

| File | Contents |
|---|---|
| [../../models/context/alternative_encoders.md](../../models/context/alternative_encoders.md) | technical report (method, protocol, results, decision) |
| [JOURNAL.md](JOURNAL.md) | chronological research journal, including the failed validations |
| [PRESENTATION.md](PRESENTATION.md) | weekly presentation notes and suggested visuals |
| [results/](results/) | machine-readable results (`results.json`, CSV tables, input audit, build log) |
| [figures/](figures/) | figures made by `make_figures.py` |
| [../../report/system-architecture.md](../../report/system-architecture.md), [../../report/context-handling.md](../../report/context-handling.md) | final-report drafts |

## Code

| Path | Role |
|---|---|
| `context_features/hf_encoder.py` | frozen Hugging Face encoders (UniXcoder, ModernLogBERT, all-mpnet-base-v2), pinned revisions, masked-mean pooling, fp32, `inference_mode` |
| `context_features/encoder_methods.py`, `context_features/methods/enc_*.py` | six context methods; each reads byte-identical input to `frozen_embedding`, `sc_json` or `sc_kv` |
| `experiments/context_encoders/study.py` | build (one extraction pass per cohort, pinned graph code), train (`fast-train/1`), screen, score (sealed set once) |
| `experiments/context_encoders/audit_inputs.py` | team leakage audit + encoder-string audit + input identity against the reference store |
| `experiments/context_encoders/report.py` | aggregation, paired seed differences, group bootstrap, costs |
| `experiments/context_encoders/review_disagreement.py` | P2: cross-model disagreement as a review signal (Hassan's review metrics) |
| `tests/context_features/test_encoder_methods.py` | 28 unit tests + 3 GPU tests |

## Reproduce

Environment: the `fyp-ai` conda environment (Python 3.12, PyTorch 2.13 + CUDA 13.2, transformers 5.19,
sentence-transformers 6.1); Karim's forecasting worktree at `5aacfc0`; cohort data under `<repo>/.runtime/sg`.
Weights are fetched once from the Hugging Face hub at the pinned revisions (about 1.5 GB) and then used offline.

```powershell
$env:SG_CONTEXT_DATA = "<repo>\.runtime\sg"
$env:HF_HUB_OFFLINE = "1"
$K = "<repo>\.runtime\worktrees\karim"
python experiments/context_encoders/study.py build --cohorts native scripted hn-train unseen hn-final --methods enc_unix_msg sc_hash sc_kv enc_unix_json enc_unix_kv enc_log_json enc_log_kv enc_mpnet_kv --workers 10 --karim $K
python experiments/context_encoders/audit_inputs.py --karim $K
python experiments/context_encoders/study.py train --cohort native --arms G M SH SK CM --seeds 7 8 9 10 11 12 13 14 15 16 --karim $K
python experiments/context_encoders/study.py train --cohort native --arms CSJ CSK LSJ LSK PSK --seeds 7 8 9 --karim $K
# the same two train commands for --cohort scripted and --cohort hn-train
python experiments/context_encoders/study.py screen
# extend the arms the screening rule advanced to seeds 10-16 on every cohort, train the B1 arms on hn-train
python experiments/context_encoders/study.py score --set unseen --arms <scripted arms> --karim $K
python experiments/context_encoders/study.py score --set final --arms <hn-train arms> --karim $K   # once
python experiments/context_encoders/report.py --karim $K
python experiments/context_encoders/review_disagreement.py --arm SH --karim $K
python docs/week9/context-encoders/make_figures.py
python -m pytest tests/context_features -m "not integration"
```

The exact arm lists used are recorded in `results/results.json` (`arms`, `screening`, `evaluations`).
Outputs outside git: `<data>/context/<cohort>/<method>/` (stores) and `<data>/context/w9-enc/` (runs, evaluations,
build log; `_quarantine_maincode/` holds the discarded first build, see the journal, entry 3).
