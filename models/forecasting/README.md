# Forecasting bundles

These are the frozen forecasting models, distributed with the repository so that every clone can run the default
pipeline without a separate transfer. The files are byte-exact copies of the released bundles. Their SHA-256 values
are listed in `SHA256SUMS` and pinned in `configs/forecasting/default.json` (`bundle_sha256`). The loader refuses a
file whose digest differs.

| file | context | status | SHA-256 |
|---|---|---|---|
| `sg-default-b1r.pt` + `.json` | `b1r` | **default**: F10, live-trained, registry-aware B1r | `69a44545…8478bb` |
| `sg-default-b1.pt` + `.json` | `b1` | alternative: Week 10 B1 default | `79692c82…5b4978` |
| `sg-fallback-graph-only.pt` + `.json` | `none` | fallback: graph only (E6-L4-static) | `de5b0b37…122c05cb` |

`sg-default-b1r.operating_points.json` holds F10's alternative thresholds (F1 and 1 / 5 / 10 % FPR per horizon). They
were calibrated on the live validation partition. The bundle's own thresholds are the F1 thresholds.

## Advisory use only

The default forecast is an advisory signal for review and triage. It is **not** an automatic blocking control. On the
sealed live test it anticipated 91 of 133 exact-onset compromises at the F1 threshold (k = 3). However, 54 % of benign
executions received at least one false alert, and memory-relay compromises were never anticipated (0 / 26). See
`docs/validation/forecasting-recovery/REPORT.md` and `docs/validation/forecasting-recovery/FYP-II.md`.

## Use

```powershell
python -m context_features.pipeline run <run_dir> --out forecast.json                 # default: b1r
python -m context_features.pipeline run <run_dir> --context b1 --out forecast.json    # alternative
python -m context_features.pipeline run <run_dir> --fallback --out forecast.json      # graph only
```

A run directory must contain Leen's runtime events. The binding features read the trusted protected-resource registry
(`resources/runtime_environment/policies/protected_resources.json`), including `allowed_readers`.

An artifact root set by `--artifact-root` or `SG_FORECAST_ARTIFACT_ROOT` replaces these paths. Install the bundles
there first:

```powershell
python -m context_features.pipeline install --context b1r --source models/forecasting/sg-default-b1r.pt --artifact-root <root>
```

## Provenance

- **F10:** arm F of the forecasting recovery, 10 seeds (7–16), 25 epochs, trainer `fast-train/1`. Selected by the
  pre-registered protocol (`docs/validation/forecasting-recovery/PREREGISTRATION.json`) before the sealed test, which
  was scored once. Do not retrain or re-threshold it for the default.
- **B1 and graph-only:** the Week 10 bundles (`docs/models/context/final_context.md`).
