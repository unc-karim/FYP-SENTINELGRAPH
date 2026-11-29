"""Check Qwen tables against the supplied audit and native tables against archived outputs.

Native archive agreement is a reproducibility check, not independent accuracy.
"""

import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pandas as pd


KEYS = ["run_id", "resource_id", "decision_step"]
HORIZONS = (1, 3, 5)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def counts(frame):
    return {str(k): {"positive": int(frame[f"y_{k}"].eq(1).sum()), "negative": int(frame[f"y_{k}"].eq(0).sum()),
                     "null": int(frame[f"y_{k}"].isna().sum())} for k in HORIZONS}


def historical(path):
    with ZipFile(path) as archive:
        names = archive.namelist()
        prefix, = [name.removesuffix("SHA256SUMS.txt") for name in names if name.endswith("/SHA256SUMS.txt")]
        get = lambda name: archive.read(prefix + name)
        checks = [line.split(maxsplit=1) for line in get("SHA256SUMS.txt").decode().splitlines()]
        assert {prefix + name for _, name in checks} == set(names) - {prefix + "SHA256SUMS.txt"}
        assert archive.testzip() is None and len(names) == len(set(names)) == len(checks) + 1
        assert all(sha256(get(name)).hexdigest() == expected for expected, name in checks)
        result = {"zip_sha256": sha256(path.read_bytes()).hexdigest(), "checksums_verified": len(checks)}
        reference = None
        for variant, folder in (("base", "live-baseline"), ("final", "live")):
            audit = pd.DataFrame(json.loads(get(f"validation/independent-audit/eval-{variant}/resources.json")))
            truth = audit.set_index(KEYS[:2])[["truth", "truth_step", "truth_event"]].sort_index()
            assert truth.index.is_unique
            if reference is not None:
                pd.testing.assert_frame_equal(reference, truth)
            reference = truth
            outcomes, labels = [pd.read_parquet(BytesIO(get(f"forecasting/{folder}/{name}.parquet")))
                                for name in ("outcomes", "labels")]
            joined = audit.merge(outcomes, on=KEYS[:2], how="outer", validate="one_to_one", indicator=True)
            assert joined["_merge"].eq("both").all() and joined["verifier"].eq(joined["status"]).all()
            pos = joined["truth"].eq("compromise")
            predicted = joined["first_compromise_step"].notna()
            exact = (predicted & joined["first_compromise_step"].eq(joined["truth_step"])
                     & joined["first_compromise_event_id"].eq(joined["truth_event"]))
            block = joined["status"].eq("unknown") | (joined["status"].eq("verified_compromise") & ~predicted)
            checked = labels.merge(joined[KEYS[:2] + ["truth", "truth_step"]].assign(censored=block),
                                   on=KEYS[:2], validate="many_to_one")
            assert len(checked) == len(labels) and not labels.duplicated(KEYS).any()
            assert checked.loc[checked.censored, [f"y_{k}" for k in HORIZONS]].isna().all().all()
            delta = checked.truth_step - checked.decision_step
            for k in HORIZONS:
                y = checked[f"y_{k}"]
                assert y.dropna().isin([0, 1]).all()
                assert ((y == 1) <= (checked.truth.eq("compromise") & delta.between(1, k))).all()
                assert not ((y == 0) & (checked.truth == "compromise") & delta.between(1, k)).any()
                assert y[checked.truth.eq("compromise") & delta.le(0)].isna().all()
            result[variant] = {"sessions": audit.run_id.nunique(), "replicates": audit.replicate.nunique(),
                "resources": len(joined), "truth": dict(Counter(joined.truth)), "verified": dict(Counter(joined.status)),
                "detected": int((pos & joined.status.eq("verified_compromise")).sum()), "correct_steps": int(exact.sum()),
                "wrong_steps": int((predicted & ~exact).sum()), "missing_steps": int((pos & ~predicted).sum()),
                "false_safe": int((joined.status.eq("verified_safe") & ~joined.truth.eq("safe")).sum()),
                "false_compromise": int((joined.status.eq("verified_compromise") & ~pos).sum()),
                "label_rows": len(labels), "horizons": counts(labels)}
            if variant == "final":
                features = pd.read_parquet(BytesIO(get("forecasting/live/features.parquet")))
                pd.testing.assert_frame_equal(features.set_index(KEYS).sort_index().index.to_frame(index=False),
                                              labels.set_index(KEYS).sort_index().index.to_frame(index=False))
                unresolved = joined[(pos & ~predicted) | joined.truth.eq("uncertain")]
                assert not set(unresolved.loc[unresolved.truth.eq("uncertain"), "run_id"]) & set(joined.loc[pos & ~predicted, "run_id"])
                fields = ["experiment_id", "run_id", "resource_id", "session", "truth", "truth_step", "status",
                          "onset_interval", "uncertain_reasons"]
                result["remaining_cases"] = json.loads(unresolved[fields].to_json(orient="records"))
        return result


def native(archive, new, previous):
    manifest = read(archive / "dataset_manifest.json")
    provenance = read(new / "provenance.json")
    assert provenance["source_manifest_sha256"] == sha256((archive / "dataset_manifest.json").read_bytes()).hexdigest()
    frames = {}
    for name in ("features", "labels"):
        before, after = [pd.read_parquet(p / f"{name}.parquet").set_index(KEYS).sort_index() for p in (previous, new)]
        assert after.index.is_unique
        if name == "features":
            signature_differences = int(before.prefix_signature.ne(after.prefix_signature).sum())
            before, after = [f.drop(columns="prefix_signature") for f in (before, after)]
        pd.testing.assert_frame_equal(before, after)
        frames[name] = after.reset_index()
    features, labels = frames["features"], frames["labels"]
    pd.testing.assert_frame_equal(features[KEYS], labels[KEYS])
    assert labels.groupby("group_id").split.nunique().max() == 1
    resource_rows = labels[KEYS[:2] + ["outcome", "first_compromise_step"]].drop_duplicates()
    assert not resource_rows.duplicated(KEYS[:2]).any()
    strict_unknown = labels.outcome.eq("unknown") | (labels.outcome.eq("compromised") & labels.first_compromise_step.isna())
    assert labels.loc[strict_unknown, [f"y_{k}" for k in HORIZONS]].isna().all().all()
    archived = []
    for group in manifest["groups"]:
        for entry in group["runs"]:
            location = archive / group["path"] / entry["path"] / "verification" / "outcomes.json"
            for item in read(location)["outcomes"]:
                archived.append({"run_id": entry["run_id"], "resource_id": item["resource_id"], "outcome": item["outcome"],
                                 "first_compromise_step": item["first_compromise_step"]})
    pd.testing.assert_frame_equal(resource_rows.set_index(KEYS[:2]).sort_index(), pd.DataFrame(archived).set_index(KEYS[:2]).sort_index())
    return {**provenance, "resource_outcomes": dict(Counter(resource_rows.outcome)),
            "reference_kind": "archived_verifier_outputs", "independent_accuracy_evaluated": False,
            "recorded_exact_steps": int(resource_rows.first_compromise_step.notna().sum()),
            "archive_exact_step_matches": int(resource_rows.first_compromise_step.notna().sum()),
            "unknown_prefix_rows_all_censored": int(strict_unknown.sum()), "feature_rows": len(features),
            "one_to_one_keys": True, "split_groups_crossing_partitions": 0, "numeric_feature_or_label_changes": 0,
            "analysis_only_prefix_signature_differences": signature_differences}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("handoff", "archive", "native", "previous", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = {"saved_qwen": historical(args.handoff), "reviewed_native": native(args.archive, args.native, args.previous)}
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
