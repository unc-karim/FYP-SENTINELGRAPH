# Week 8 verifier handoff

The batch verifier uses one authenticated capture for cross-session memory links and strict forecasting labels. This package contains the checked scripted outputs, the regenerated native synthetic dataset, and the evidence for Friday's comparison.

| Deliverable | File |
| --- | --- |
| Before-and-after results and remaining validation | [Friday comparison](Friday-comparison.md) |
| Commands for the benign lab run and team handoff | [Lab and team handoff](Lab-run-and-team-handoff.md) |
| Example of the combined graph and forecasting output | [Combined batch manifest](unified-batch/manifest.json) |
| Native dataset schema, provenance, and splits | [Native dataset manifest](native-dataset/manifest.json) |
| Regenerated feature and label tables | [Features](native-dataset/features.parquet), [labels](native-dataset/labels.parquet) |
| Archived evidence and regenerated-table checks | [Archive replay](native-verification.json), [table checks](native-qa.json) |
| Raw timings | [Labels-only benchmark](performance.json), [combined handoff benchmark](combined-performance.json) |

The native export contains 11,700 feature rows and 11,700 label rows from 270 scored synthetic sessions. The archive replay also checked 54 setup sessions. Strict forecasting labels stay null for unknown outcomes. The native manifest records the SHA-256 of the reviewed v1.1 archive manifest.

The measured checkpointed examples use scripted captures. Live Qwen validation remains pending on the lab PC.
