# Week 10: the final context-handling experiment

**Outcome: B1 resource binding is the default context of the forecasting pipeline; graph only is the fallback.**

- Report: [`docs/models/context/final_context.md`](../../models/context/final_context.md).
- Tables: [`tables.md`](tables.md). Raw CSVs and `decision.json` are in [`results/`](results/).
- Figures: [`figures/`](figures/), made by `make_figures.py`:

| figure | shows |
|---|---|
| `fig_sealed_ap.png` | AP per configuration, k = 1 / 3 / 5, sealed cohort |
| `fig_contrasts.png` | what each change adds on top of B1, with the +0.02 adoption margin |
| `fig_seed_strips.png` | the 10 seeds of each configuration |
| `fig_wording_gap.png` | familiar vs sealed wording on the same groups (≈ 0 everywhere) |
| `fig_journey.png` | the context line from Week 7 to Week 10 |
| `fig_latency.png` | pipeline cost per decision step by context |

- Journal, failures included: [`JOURNAL.md`](JOURNAL.md).
- Notes for teammates: [`HANDOFF.md`](HANDOFF.md).
- Pre-registration: [`experiments/final_context/PREREGISTRATION.json`](../../../experiments/final_context/PREREGISTRATION.json).

Regenerate:

```
python experiments/final_context/report.py --karim .runtime/worktrees/karim
python docs/week10/final-context/make_figures.py
```
