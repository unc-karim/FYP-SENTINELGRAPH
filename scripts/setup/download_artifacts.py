"""Download pinned official artifacts; verify size and SHA-256 before use."""

import argparse
import hashlib
import json
import re
import sys
import time
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]


def download_model_ranges(artifact: dict, partial: Path) -> None:
    """Resume a large artifact using bounded parallel HTTP byte ranges."""
    prefix_size = partial.stat().st_size if partial.exists() else 0
    parts_dir = partial.parent / ".download-parts"
    parts_dir.mkdir(exist_ok=True)
    segment_size = 64 * 1024 * 1024
    segments = [(start, min(start + segment_size, artifact["size"]) - 1)
                for start in range(prefix_size, artifact["size"], segment_size)]
    worker_state = threading.local()

    def fetch(segment: tuple[int, int]) -> Path:
        start, end = segment
        part = parts_dir / f"{start}-{end}.partial"
        expected = end - start + 1
        if part.exists() and part.stat().st_size == expected:
            return part
        if not hasattr(worker_state, "session"):
            worker_state.session = requests.Session()
        for attempt in range(10):
            try:
                # Different query strings keep intermediary signed-URL caches range-specific.
                url = artifact["url"] + f"?download=true&range_start={start}"
                with worker_state.session.get(url, headers={"Range": f"bytes={start}-{end}"},
                                  stream=True, timeout=(30, 120)) as response:
                    response.raise_for_status()
                    if response.status_code != 206:
                        raise ValueError("Server did not honor the requested byte range")
                    if not response.headers.get("Content-Range", "").startswith(f"bytes {start}-{end}/"):
                        raise ValueError("Server returned a different byte range")
                    with part.open("wb") as stream:
                        for chunk in response.iter_content(8 * 1024 * 1024):
                            stream.write(chunk)
                if part.stat().st_size != expected:
                    raise ValueError("Incomplete download segment")
                return part
            except requests.RequestException as error:
                print(f"Range {start}-{end}: retry {attempt + 1}/10 after {type(error).__name__}", flush=True)
                if attempt == 9:
                    raise
                time.sleep(min(2 ** attempt, 15))
        raise RuntimeError("Unreachable download state")

    completed_bytes = prefix_size
    pool = ThreadPoolExecutor(max_workers=8)
    try:
        futures = {pool.submit(fetch, segment): segment for segment in segments}
        for future in as_completed(futures):
            future.result()
            start, end = futures[future]
            completed_bytes += end - start + 1
            print(f"{artifact['name']}: {completed_bytes / 1e9:.2f}/{artifact['size'] / 1e9:.2f} GB verified ranges", flush=True)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    with partial.open("ab") as target:
        for start, end in segments:
            part = parts_dir / f"{start}-{end}.partial"
            with part.open("rb") as stream:
                while chunk := stream.read(8 * 1024 * 1024):
                    target.write(chunk)
    # Keep segments until the combined file has passed the publisher's hash check.
    verify(partial, artifact)
    for part in parts_dir.iterdir():
        if re.fullmatch(r"\d+-\d+\.partial", part.name) and part.is_file():
            part.unlink()
    parts_dir.rmdir()


def verify(path: Path, artifact: dict) -> str:
    if path.stat().st_size != artifact["size"]:
        raise ValueError(f"Unexpected size for {path.name}")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != artifact["sha256"]:
        raise ValueError(f"SHA-256 mismatch for {path.name}")
    return digest


def download(artifact: dict) -> dict:
    path = ROOT / artifact["destination"]
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        partial = path.with_suffix(path.suffix + ".partial")
        if artifact["name"].endswith(".gguf"):
            download_model_ranges(artifact, partial)
            partial.replace(path)
            return download(artifact)
        for attempt in range(3):
            try:
                offset = partial.stat().st_size if partial.exists() else 0
                headers = {"Range": f"bytes={offset}-"} if offset else {}
                with requests.get(artifact["url"], headers=headers, stream=True,
                                  timeout=(30, 120)) as response:
                    response.raise_for_status()
                    resume = offset > 0 and response.status_code == 206
                    current = offset if resume else 0
                    last_report = time.monotonic()
                    with partial.open("ab" if resume else "wb") as stream:
                        for chunk in response.iter_content(8 * 1024 * 1024):
                            stream.write(chunk)
                            current += len(chunk)
                            if time.monotonic() - last_report > 15:
                                print(f"{path.name}: {current / 1e9:.2f}/{artifact['size'] / 1e9:.2f} GB", flush=True)
                                last_report = time.monotonic()
                verify(partial, artifact)
                partial.replace(path)
                break
            except requests.RequestException:
                if attempt == 2:
                    raise
                time.sleep(2)
    digest = verify(path, artifact)
    if artifact.get("extract_to"):
        target = (ROOT / artifact["extract_to"]).resolve()
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                destination = (target / member.filename).resolve()
                if not destination.is_relative_to(target):
                    raise ValueError("Archive member escapes destination")
            archive.extractall(target)
    print(f"Verified: {artifact['name']} ({path.stat().st_size} bytes)", flush=True)
    return {"name": artifact["name"], "path": str(path), "sha256": digest,
            "size_bytes": path.stat().st_size, "url": artifact["url"]}


def main() -> None:
    if Path(sys.prefix).name != "fyp-ai":
        raise RuntimeError("Use conda run -n fyp-ai for project setup")
    parser = argparse.ArgumentParser()
    parser.add_argument("--component", choices=["runtime", "model", "all"], default="all")
    args = parser.parse_args()
    manifest = json.loads((ROOT / "configs/model/artifact-manifest.json").read_text())
    records = []
    for artifact in manifest["artifacts"]:
        is_model = artifact["name"].endswith(".gguf")
        if args.component == "all" or (args.component == "model") == is_model:
            records.append(download(artifact))
    evidence = ROOT / "docs/evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / f"{args.component}-downloads.json").write_text(
        json.dumps(records, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
