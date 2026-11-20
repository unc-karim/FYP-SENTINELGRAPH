"""SentinelGraph resource-specific compromise forecasting on the team's runtime, graph and verifier (Karim).

- ``cohort``      scripted-runtime development cohort: matched scenario groups executed by ``agent_runtime``.
- ``exporter``    run bundle -> aligned (features, labels) samples, kept in separate structures.
- ``projection``  exact vectorized horizon-consistency projection (P1 <= P3 <= P5).
- ``experiment``  Methods A/B (LR, XGBoost), GRU sequence baseline, evaluation and costs.
- ``predict``     frozen-model inference on a new run bundle or cutoff: per-resource P1/P3/P5.
- ``dashboard``   static HTML forecasting demonstration.
"""
