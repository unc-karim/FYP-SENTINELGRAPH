"""Verify the frozen forecasting bundles and package them, with a manifest, for clean-clone use.

    python experiments/final_live_forecasting/package_model.py --members <sg>/context/w10/train/hn-train \
        --smoke-run <live run dir> --out <package dir> --manifest docs/validation/final-live-forecasting/model-manifest.json

For each bundle (``sg-default-b1``, ``sg-fallback-graph-only``) the script checks the following:

- the file SHA-256 against the card's ``bundle_sha256`` and the pre-registered hash;
- schema, context, arm, model and training provenance;
- all 10 members: seeds, the stored member weights equal the training ``state.pt`` tensors exactly, the card's
  ``state_sha256`` equals the SHA-256 of that file, and the Platt coefficients and thresholds equal the member's training
  ``summary.json``;
- the feature order: the ``static_columns`` list (with its SHA-256) is what the current ``fasttrain.static_block``
  produces for a real live run;
- compatibility: the current ``context_features.pipeline`` loads the bundle and scores the smoke run
  (``rgcn-encoding/2`` guard, column and context-width checks).

It then writes ``<out>/`` (the ``.pt`` and ``.json`` files, ``MANIFEST.json``, ``VERIFY.md``) and a ZIP of that
directory. The manifest (no weights) is also written to ``--manifest`` for the repository. Nothing is retrained or
re-frozen, and nothing is uploaded.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
PLAN = json.loads((ROOT / "docs/validation/final-live-forecasting/analysis_plan.json").read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--members", required=True, help="<sg>/context/w10/train/hn-train (seed directories per arm)")
    ap.add_argument("--smoke-run", required=True)
    ap.add_argument("--policies", default=str(ROOT / "experiments/live_identifier_validation/policies.json"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest", required=True)
    args = ap.parse_args()
    import torch
    from context_features import fasttrain as ft
    from context_features import pipeline as p
    import forecasting.exporter as exporter
    import forecasting.rgcn as rgcn
    out = Path(args.out)
    if out.exists():
        raise SystemExit(f"{out} exists")
    out.mkdir(parents=True)
    registry = p.registry_from(Path(args.policies))
    frame, cache, b, store, _, _ = p.run_inputs(Path(args.smoke_run), registry, "b1")
    git = lambda *a: __import__("subprocess").run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()  # noqa: E731
    manifest = dict(schema="sg-forecast-bundle-manifest/1.0", code_commit=git("rev-parse", "HEAD"),
                    code_base=git("rev-parse", "origin/main"), pipeline_schema=p.PIPELINE_SCHEMA,
                    config=json.loads((ROOT / "configs/forecasting/default.json").read_text(encoding="utf-8")),
                    config_sha256=sha(ROOT / "configs/forecasting/default.json"), encoding=rgcn.ENCODING,
                    torch=torch.__version__, bundles={}, checks={})
    ok = True
    for name, ctx in (("b1", "b1"), ("graph", "none")):
        path = p.bundle_path(ctx)
        card = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        bundle = p.load_bundle(path)  # raises if the card hash differs
        digest = sha(path)
        checks = dict(sha256_matches_card=digest == card["bundle_sha256"],
                      sha256_matches_preregistered=digest == PLAN["models"][name]["sha256"],
                      schema=bundle["schema"] == p.BUNDLE_SCHEMA, context=bundle["context"] == ctx,
                      members=len(bundle["members"]), seeds=[m["seed"] for m in bundle["members"]])
        member_checks = []
        for m in bundle["members"]:
            src = Path(args.members) / bundle["arm"] / f"seed{m['seed']}"
            summary = json.loads((src / "summary.json").read_text(encoding="utf-8"))
            stored = torch.load(io.BytesIO(m["state"]), map_location="cpu")
            trained = torch.load(src / "state.pt", map_location="cpu")
            same = stored.keys() == trained.keys() and all(torch.equal(stored[k], trained[k]) for k in stored)
            cal = {int(k): list(v) for k, v in summary["calibration"].items()}
            thr = {int(k): float(v) for k, v in summary["thresholds"].items()}
            member_checks.append(dict(seed=m["seed"], weights_equal_training_state=bool(same),
                                      state_sha256_matches=m["state_sha256"] == sha(src / "state.pt"),
                                      calibration_matches={k: list(v) for k, v in m["calibration"].items()} == cal,
                                      thresholds_match=m["thresholds"] == thr, best_epoch=summary.get("best_epoch"),
                                      training_cohort=summary.get("cohort")))
        _, cols, _ = ft.static_block(frame, exporter, b if bundle["binding"] else None,
                                     stats=(bundle["static_mean"], bundle["static_std"]))
        fc = p.Forecaster(bundle, "cpu")
        f, _ = fc.score(frame, cache, b if bundle["binding"] else None, None)
        checks.update(member_checks=member_checks,
                      all_members_ok=all(c["weights_equal_training_state"] and c["state_sha256_matches"]
                                         and c["calibration_matches"] and c["thresholds_match"] for c in member_checks),
                      feature_order_matches_current_code=cols == bundle["static_columns"],
                      smoke_score_rows=len(f), smoke_score_finite=bool(f[[f"p_{k}" for k in (1, 3, 5)]].notna().all().all()))
        ok &= checks["sha256_matches_card"] and checks["sha256_matches_preregistered"] and checks["all_members_ok"] \
            and checks["feature_order_matches_current_code"] and checks["members"] == 10
        manifest["bundles"][name] = dict(
            file=path.name, card=path.with_suffix(".json").name, bytes=path.stat().st_size, sha256=digest,
            card_sha256=sha(path.with_suffix(".json")), config_path=manifest["config"]["bundles"][ctx],
            context=bundle["context"], arm=bundle["arm"], binding=bundle["binding"], model=bundle["model"],
            trained_on=bundle["trained_on"], epochs=bundle["epochs"], seeds=bundle["seeds"],
            training_code=bundle["training_code"], frozen_at=bundle["frozen_at"], ctx_dim=bundle["ctx_dim"],
            thresholds=bundle["thresholds"], static_columns=bundle["static_columns"],
            static_columns_sha256=hashlib.sha256(json.dumps(bundle["static_columns"]).encode()).hexdigest(),
            members=[dict(seed=m["seed"], state_sha256=m["state_sha256"], calibration=m["calibration"],
                          thresholds=m["thresholds"]) for m in bundle["members"]])
        manifest["checks"][name] = checks
        shutil.copy2(path, out / path.name)
        shutil.copy2(path.with_suffix(".json"), out / path.with_suffix(".json").name)
    manifest["all_checks_pass"] = bool(ok)
    text = json.dumps(manifest, indent=1, default=str) + "\n"
    (out / "MANIFEST.json").write_text(text, encoding="utf-8", newline="\n")
    Path(args.manifest).write_text(text, encoding="utf-8", newline="\n")
    (out / "VERIFY.md").write_text(
        "# Frozen SentinelGraph forecasting bundles\n\n"
        "Place the four files in `<clone>/.runtime/forecasting/models/` (paths from `configs/forecasting/default.json`).\n"
        "Then check, from the clone root:\n\n"
        "```\npython -c \"import hashlib,json;m=json.load(open('MANIFEST.json'));"
        "[print(b['file'], hashlib.sha256(open('.runtime/forecasting/models/'+b['file'],'rb').read()).hexdigest()==b['sha256']) "
        "for b in m['bundles'].values()]\"\n"
        "python -m context_features.pipeline run <run_dir>            # default B1\n"
        "python -m context_features.pipeline run <run_dir> --context none\n```\n\n"
        "`context_features.pipeline.load_bundle` also refuses a bundle whose SHA-256 differs from its card.\n",
        encoding="utf-8", newline="\n")
    z = out.with_suffix(".zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(out.iterdir()):
            zf.write(f, f.name)
    print(json.dumps(dict(all_checks_pass=ok, zip=str(z), zip_sha256=sha(z),
                          checks={n: {k: v for k, v in c.items() if k != "member_checks"} for n, c in manifest["checks"].items()}),
                     indent=1))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
