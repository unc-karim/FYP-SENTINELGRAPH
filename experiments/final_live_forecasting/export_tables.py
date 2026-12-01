"""Copy the derived (non-raw) evaluation tables into the repository evidence directory, without local absolute paths.

    python experiments/final_live_forecasting/export_tables.py --flv <flv> --sg <sg> --out docs/validation/final-live-forecasting/data

Raw captures, verifier outputs, model weights and benchmark captures stay in the git-ignored data root. This copies:

- ``sessions.csv`` (provenance per session; capture paths relative to the data root);
- ``resources.csv``, ``rows.parquet`` (labels), ``predictions.parquet`` (both models, every step);
- ``exclusions.json``, ``dataset-summary.json``, ``inventory-summary.json``, ``verify-log.json``;
- ``scoring-checks.json`` (summary only);
- ``SHA256SUMS``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import pandas as pd


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--flv", required=True)
    ap.add_argument("--sg", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    flv, sg, out = Path(args.flv), Path(args.sg).resolve(), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    root = str(sg.parent.parent)  # the primary checkout

    def scrub(text):
        for prefix in (str(sg), root, root.replace("\\", "/"), str(sg).replace("\\", "/")):
            text = text.replace(prefix.replace("\\", "\\\\"), "<root>").replace(prefix, "<root>")
        return re.sub(r"C:[\\/]+Users[\\/]+[^\\/\"]+", "<home>", text)

    s = pd.DataFrame(json.loads((flv / "data/sessions.json").read_text(encoding="utf-8")))
    s["capture"] = [scrub(x) for x in s.run_dir]
    s.drop(columns=["run_dir"]).to_csv(out / "sessions.csv", index=False)
    r = pd.read_parquet(flv / "data/resources.parquet")
    r.assign(onset_interval=r.onset_interval.astype(str)).to_csv(out / "resources.csv", index=False)
    pd.read_parquet(flv / "data/rows.parquet").to_parquet(out / "rows.parquet", index=False)
    pd.read_parquet(flv / "data/predictions.parquet").to_parquet(out / "predictions.parquet", index=False)
    for name in ("exclusions.json", "dataset-summary.json", "inventory-summary.json"):
        (out / name).write_text(scrub((flv / "data" / name).read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    (out / "verify-log.json").write_text(scrub((flv / "V/verify-log.json").read_text(encoding="utf-8")),
                                         encoding="utf-8", newline="\n")
    chk = json.loads((flv / "data/scoring-checks.json").read_text(encoding="utf-8"))
    (out / "scoring-checks.json").write_text(json.dumps(chk["summary"], indent=1) + "\n", encoding="utf-8", newline="\n")
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(out.iterdir())
                   if p.name != "SHA256SUMS")
    (out / "SHA256SUMS").write_text(sums, encoding="utf-8", newline="\n")
    print(sums)


if __name__ == "__main__":
    main()
