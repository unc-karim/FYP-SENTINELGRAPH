"""Week 8 follow-up: forecasting tables with provenance, from checkpointed batch verification or the native archive.

Karim's exporter is used read-only (``forecasting.exporter.run_features`` and the strict ``run_labels`` rows the batch
already wrote; ``forecasting.native.export_native`` for the native archive). Nothing under ``forecasting/`` is changed.

    # live: one or more verified batches (outcome_verification.batch --out) with their approved policy snapshots
    python -m scripts.validation.week8_forecasting_export live --batch <V>/main <approved.json> [--batch ...] --out <new dir>
    # native: the reviewed native archive, strict labels, the source manifest's SHA-256 recorded in the export
    python -m scripts.validation.week8_forecasting_export native --dataset <native-final> --out <new dir> --workers 4

Join keys: ``run_id``, ``resource_id``, ``decision_step`` (``features.parquet`` / ``labels.parquet``, one to one).
``outcomes.parquet`` holds the resource-specific verified outcomes (``run_id``, ``resource_id``); it is an evaluation
table and never a feature input. Features are rebuilt from the raw event log only (no verdicts, labels or links).
"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

HORIZONS = (1, 3, 5)
KEYS = ["run_id", "decision_step", "resource_id"]


def file_sha256(path: Path) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def _code_revision(repo: Path) -> dict:
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                                  encoding="utf-8", check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None
    diff = git("diff", "HEAD", "--binary")
    return {"base_commit": git("rev-parse", "HEAD"), "working_tree_changes": bool(diff),
            "working_tree_diff_sha256": sha256(diff.encode("utf-8")).hexdigest() if diff else None}


def label_counts(labels) -> dict:
    return {f"y_{k}": {"positive": int((labels[f"y_{k}"] == 1).sum()), "negative": int((labels[f"y_{k}"] == 0).sum()),
                       "null": int(labels[f"y_{k}"].isna().sum())} for k in HORIZONS}


def _live_capture(entry: dict) -> Path:
    """The accepted replicate's capture directory as the batch recorded it (any OS spelling)."""
    output = entry["output"]
    path = Path(output)
    return path if path.is_dir() else Path(*PureWindowsPath(output).parts)


def export_live(batches: list[tuple[Path, Path]], out: Path, *, checkpoint_dir: Path | None = None) -> dict:
    import pandas as pd

    from agent_runtime.evidence_checkpoint import verified_capture
    from agent_runtime.ledger import load_policies
    from forecasting.exporter import protected_registry, run_features
    from outcome_verification.verifier import policy_set_digest

    out = Path(out)
    if out.exists():
        raise FileExistsError(out)
    features, labels, outcomes, provenance, checks = [], [], [], [], Counter()
    execution_modes = set()
    for verified, policies in batches:
        verified, policies = Path(verified), Path(policies)
        manifest = json.loads((verified / "manifest.json").read_text(encoding="utf-8"))
        approved = policy_set_digest(load_policies(policies))
        if approved != manifest["policy_sha256"]:
            raise ValueError("forecasting policy differs from the verified batch policy")
        registry = protected_registry(json.loads(policies.read_text(encoding="utf-8")))
        by_run_labels, by_run_outcomes = {}, {}
        for row in _rows(verified / "labels.jsonl"):
            by_run_labels.setdefault(row["run_id"], []).append(row)
        for row in _rows(verified / "outcomes.jsonl"):
            by_run_outcomes.setdefault(row["run_id"], []).append(row)
        replicates = []
        for entry in manifest["accepted"]:
            execution_modes.add(entry.get("model_execution", "unknown"))
            capture = _live_capture(entry)
            source = (verified_capture(capture, checkpoint_dir / f"{capture.name}.checkpoint.json")
                      if checkpoint_dir is not None else nullcontext((capture, approved)))
            with source as (root, digest):
                if digest != approved:
                    raise ValueError("capture checkpoint names a different policy")
                experiment = json.loads((root / "experiment.json").read_text(encoding="utf-8"))
                if [session["run_id"] for session in experiment["sessions"]] != entry["run_ids"]:
                    raise ValueError("capture session IDs differ from the verified batch")
                meta = {"group_id": capture.name, "family": experiment["experiment_id"].removesuffix("_sampled"),
                        "variant": experiment["experiment_id"], "batch": verified.name}
                for index, session in enumerate(experiment["sessions"], 1):
                    run_id = session["run_id"]
                    run, rows = run_features(root / session["run_dir"], registry)
                    boundaries = run["clock"]["boundaries"]
                    features += [{"run_id": run_id, **meta, "session_index": index, **row} for row in rows]
                    labels += [{**meta, "session_index": index, **row} for row in by_run_labels.get(run_id, [])]
                    for item in by_run_outcomes.get(run_id, []):
                        outcomes.append({**meta, "session_index": index, **item})
                        step = item["first_compromise_step"]
                        if step is not None:
                            checks["certified_onsets"] += 1
                            boundary = boundaries[step - 1] if 1 <= step <= len(boundaries) else None
                            checks["onset_clock_disagreements"] += not (
                                boundary and boundary["completion_event_id"] == item["first_compromise_event_id"])
            replicates.append({"capture": capture.name, "experiment_id": experiment["experiment_id"],
                               "run_ids": entry["run_ids"]})
        provenance.append({"batch": verified.name, "manifest_sha256": file_sha256(verified / "manifest.json"),
                           "outcomes_sha256": file_sha256(verified / "outcomes.jsonl"),
                           "labels_sha256": file_sha256(verified / "labels.jsonl"),
                           "approved_policy_sha256": manifest["policy_sha256"],
                           "approved_policy_file_sha256": file_sha256(policies),
                           "exposure_trust": manifest.get("exposure_trust"), "label_rule": manifest["label_rule"],
                           "accepted_replicates": replicates, "rejected": manifest["rejected"]})
    features, labels, outcomes = pd.DataFrame(features), pd.DataFrame(labels), pd.DataFrame(outcomes)
    joined = features[KEYS].merge(labels[KEYS], on=KEYS, how="outer", indicator=True, validate="one_to_one")
    checks.setdefault("certified_onsets", 0)
    checks.setdefault("onset_clock_disagreements", 0)
    checks.update(feature_rows=len(features), label_rows=len(labels),
                  label_rows_without_features=int((joined._merge == "right_only").sum()),
                  feature_rows_without_labels=int((joined._merge == "left_only").sum()))
    if checks["label_rows_without_features"] or checks["feature_rows_without_labels"] or checks["onset_clock_disagreements"]:
        raise ValueError("forecasting rows or exact compromise steps disagree with the graph clock")
    live_only = execution_modes == {"live_qwen"}
    result = {"schema_version": "sg-week8-forecasting-export/0.1",
              "cohort": "week8-live-qwen" if live_only else "week8-runtime-replay",
              "model_execution": "live Qwen3-8B (llama.cpp), checkpointed captures" if live_only else ", ".join(sorted(execution_modes)),
              "feature_capture_reauthenticated": checkpoint_dir is not None,
              "label_rule": "strict",
              "join_keys": KEYS, "horizons": list(HORIZONS), "code": _code_revision(Path(__file__).resolve().parents[2]),
              "batches": provenance, "checks": dict(checks), "label_counts": label_counts(labels),
              "outcome_status_counts": dict(Counter(outcomes["status"])),
              "onset_status_counts": dict(Counter(
                  status if isinstance(status, str) else "not_compromised"
                  for status in (outcomes["onset_status"] if "onset_status" in outcomes else [None] * len(outcomes))))}
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as scratch:
        staged = Path(scratch) / "tables"
        staged.mkdir()
        for frame, name in ((features, "features"), (labels, "labels"), (outcomes, "outcomes")):
            frame.to_parquet(staged / f"{name}.parquet", index=False)
        (staged / "manifest.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
        staged.rename(out)
    return result


def export_native(dataset: Path, out: Path, workers: int) -> dict:
    import pandas as pd

    dataset, out = Path(dataset).resolve(), Path(out)
    if out.exists():
        raise SystemExit(f"refusing to write into an existing directory: {out}")
    source = dataset / "dataset_manifest.json"
    before = file_sha256(source)
    # Karim's own CLI, unchanged: export, his label check, and the in_hassan_export evaluation-population flag.
    import sys
    subprocess.run([sys.executable, "-m", "forecasting.native", "export", "--dataset", str(dataset), "--out", str(out),
                    "--workers", str(workers), "--label-rule", "strict"], check=True,
                   cwd=Path(__file__).resolve().parents[2], stdout=subprocess.DEVNULL)
    if file_sha256(source) != before:
        raise SystemExit("the source manifest changed during the export")
    labels = pd.read_parquet(out / "labels.parquet")
    manifest_path = out / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    groups = json.loads(source.read_text(encoding="utf-8"))["groups"]
    manifest.update(source_manifest_sha256=before, source_manifest_path="dataset_manifest.json",
                    dataset=dataset.name, export_tool="scripts.validation.week8_forecasting_export native")
    manifest_path.write_text(json.dumps(manifest, indent=1, default=str), encoding="utf-8")
    result = {"schema_version": "sg-week8-forecasting-export/0.1", "cohort": "hassan-native-read",
              "source_manifest_sha256": before, "groups": len(groups),
              "scored_sessions": int(labels.run_id.nunique()),
              "setup_sessions": sum(1 for g in groups if g.get("setup_path")),
              "splits": {k: int(v) for k, v in labels.groupby("split").run_id.nunique().items()},
              "label_rows": len(labels), "label_counts": label_counts(labels), "join_keys": KEYS,
              "evaluation_population_rows": int(labels.in_hassan_export.sum()) if "in_hassan_export" in labels else None,
              "code": _code_revision(Path(__file__).resolve().parents[2])}
    (out / "provenance.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    live = sub.add_parser("live")
    live.add_argument("--batch", nargs=2, action="append", type=Path, required=True, metavar=("VERIFIED", "POLICIES"))
    live.add_argument("--out", type=Path, required=True)
    live.add_argument("--checkpoint-dir", type=Path, help="independent checkpoints to reauthenticate raw feature inputs")
    native = sub.add_parser("native")
    native.add_argument("--dataset", type=Path, required=True)
    native.add_argument("--out", type=Path, required=True)
    native.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.command == "live":
        result = export_live([tuple(item) for item in args.batch], args.out, checkpoint_dir=args.checkpoint_dir)
    else:
        result = export_native(args.dataset, args.out, args.workers)
    print(json.dumps({k: v for k, v in result.items() if k not in ("batches",)}, indent=1, default=str))


if __name__ == "__main__":
    main()
