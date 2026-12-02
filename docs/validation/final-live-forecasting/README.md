# Final live forecasting validation (FYP I closeout, 1 Dec 2026)

Offline evaluation of the frozen forecasters on **genuine live Qwen executions**, a live overhead benchmark, model
artifact packaging and the evidence backup. The report is [`REPORT.md`](REPORT.md).

| File | Content |
|---|---|
| [`REPORT.md`](REPORT.md) | report-ready results and limits |
| [`ANALYSIS_PLAN.md`](ANALYSIS_PLAN.md), `analysis_plan.json` | analysis plan, committed (`c129887`) before either model was scored |
| [`DATASET.md`](DATASET.md) | live-cohort provenance, labels, eligibility and exclusions |
| [`EVIDENCE_BACKUP.md`](EVIDENCE_BACKUP.md) | backup contents and hashes, restoration procedure (tested), publication plan |
| [`HANDOFF_HASSAN.md`](HANDOFF_HASSAN.md) | clean-clone model loading and the shared contracts |
| [`JOURNAL.md`](JOURNAL.md) | working journal: decisions, deviations, problems |
| [`rootcause/ROOT_CAUSE.md`](rootcause/ROOT_CAUSE.md) | root-cause investigation (2 Dec) of the 0/122 early-warning result |
| `model-manifest.json` | `sg-forecast-bundle-manifest/1.0` for both frozen bundles (no weights) |
| `data/` | derived tables: sessions, resources, per-row labels (`rows.parquet`), per-row predictions of both models (`predictions.parquet`), exclusions, `SHA256SUMS` |
| `results/` | metrics, breakdowns, sensitivity, member AP, early-warning cases and summary, false alarms, post-hoc diagnostics, overhead summaries |
| `figures/` | publication figures (PNG, 200 dpi) and `case-selection.json` |
| `logs/` | experiment logs (absolute paths replaced by `<root>`) |

Code: `experiments/final_live_forecasting/`; tests: `tests/final_live_forecasting/`. Raw captures, verifier outputs,
member predictions, benchmark captures and model weights stay in the git-ignored data root `.runtime/sg/flv/`.

## Reproduce

From the repository root in the `fyp-ai` environment, with `SG=<primary checkout>/.runtime/sg` and `FLV=$SG/flv`:

```text
# Task A: backup and restore test (writes outside the repository)
python experiments/final_live_forecasting/backup_evidence.py create --repo <primary checkout> --dest <new dir> \
    --tree archive43=experiments/live_identifier_validation/outputs --tree hfl=.runtime/sg/hfl \
    --tree w8-live=.runtime/sg/w8-live --tree w8-followup=.runtime/sg/w8-followup \
    --tree models-w10=.runtime/w10/.runtime/forecasting/models \
    --tree members-G=.runtime/sg/context/w10/train/hn-train/G --tree members-G-B1=.runtime/sg/context/w10/train/hn-train/G-B1 \
    --worktree-patch v8-followup=.runtime/v8 --worktree-patch v8c-ablation=.runtime/v8c --file ...
python experiments/final_live_forecasting/backup_evidence.py verify --dest <backup> --scratch <empty short dir>

# Task B: re-verify, inventory, dataset
python experiments/final_live_forecasting/cohorts.py verify    --sg $SG --out $FLV
python experiments/final_live_forecasting/cohorts.py inventory --sg $SG --archive <primary>/experiments/live_identifier_validation/outputs --out $FLV
python experiments/final_live_forecasting/cohorts.py dataset   --sg $SG --out $FLV

# Task C/D: score both frozen bundles (installed in .runtime/forecasting/models/), evaluate, diagnose, figures
python experiments/final_live_forecasting/score.py --out $FLV --device cuda
python experiments/final_live_forecasting/evaluate.py --data $FLV/data --out docs/validation/final-live-forecasting/results
python experiments/final_live_forecasting/diagnostics.py --results docs/validation/final-live-forecasting/results --data $FLV/data

# Task E: live overhead (needs the Qwen server: python scripts/model_server/manage_server.py start) and offline scaling
python experiments/final_live_forecasting/benchmark_live.py --out $FLV/bench/live --reps 5
python experiments/final_live_forecasting/analyze_bench.py --bench $FLV/bench/live --out docs/validation/final-live-forecasting/results/benchmark_live.json
python experiments/final_live_forecasting/benchmark_scale.py --run <a live e09 run dir> --tiles 25 --out $FLV/bench/scale --device cuda

# Task F: verify and package the frozen bundles
python experiments/final_live_forecasting/package_model.py --members $SG/context/w10/train/hn-train \
    --smoke-run <a live run dir> --out $FLV/model-package/sg-forecast-bundles-final \
    --manifest docs/validation/final-live-forecasting/model-manifest.json

python experiments/final_live_forecasting/make_figures.py --results docs/validation/final-live-forecasting/results \
    --data $FLV/data --bench $FLV/bench --out docs/validation/final-live-forecasting/figures
python experiments/final_live_forecasting/export_tables.py --flv $FLV --sg $SG --out docs/validation/final-live-forecasting/data
pytest tests/final_live_forecasting
```
